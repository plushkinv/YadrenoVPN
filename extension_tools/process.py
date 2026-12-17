"""Private transient process and filesystem for the Python extension checker."""
from __future__ import annotations

import os
import re
import selectors
import shutil
import stat
import subprocess
import sys
import time
import uuid
from pathlib import Path

from web_tools.package import MAX_BYTES, MAX_FILES

HOST_ENV = {'PATH': '/usr/sbin:/usr/bin:/sbin:/bin', 'LANG': 'C', 'LC_ALL': 'C'}
MEMORY_BYTES = 640 * 1024 * 1024
SCRATCH_BYTES = 128 * 1024 * 1024
STREAM_BYTES = 4 * 1024 * 1024
TASKS = 64


def prerequisites():
    """Fail closed before creating a sandbox on unsupported installations."""
    if sys.platform != 'linux' or os.geteuid() != 0:
        raise RuntimeError('Extension checking requires a root-managed Linux systemd installation.')
    commands = {name: shutil.which(name, path=HOST_ENV['PATH'])
                for name in ('systemd-run', 'systemctl', 'mount', 'umount', 'ldd', 'env')}
    if not all(commands.values()) or not Path('/run/systemd/system').is_dir():
        raise RuntimeError('Extension checking requires running systemd and the systemd-run, systemctl, mount, umount, ldd and env utilities.')
    try:
        version = subprocess.run([commands['systemd-run'], '--version'], env=HOST_ENV,
                                 capture_output=True, text=True, check=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        raise RuntimeError('The installed systemd version could not be checked.') from None
    match = re.match(r'systemd (\d+)', version)
    if not match:
        raise RuntimeError('The installed systemd version could not be recognized.')
    if int(match[1]) < 249:
        raise RuntimeError(f'Extension checking requires systemd 249 or newer; installed version: {int(match[1])}.')
    controllers = Path('/sys/fs/cgroup/cgroup.controllers')
    try:
        available = set(controllers.read_text().split())
    except OSError:
        available = set()
    if not {'cpu', 'memory', 'pids'} <= available:
        raise RuntimeError('Extension checking requires CPU, memory and PID cgroup v2 controllers.')
    return commands


def _directory(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o755)
    # The enclosing host task directory is root-only. Namespace directories must
    # remain traversable after chroot by the transient DynamicUser.
    path.chmod(0o755)


def _destination(rootfs, absolute):
    path = rootfs / Path(absolute).relative_to('/')
    for parent in reversed(path.parent.parents):
        if parent == rootfs or parent.is_relative_to(rootfs):
            _directory(parent)
    _directory(path.parent)
    return path


def _trusted_tree(root):
    """Allow only dependency-internal links; never bind a package's escape."""
    root = Path(root).resolve(strict=True)
    native = []
    for directory, subdirs, files in os.walk(root, followlinks=False):
        for name in [*subdirs, *files]:
            path = Path(directory) / name
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                if not path.resolve(strict=True).is_relative_to(root):
                    raise ValueError('extension checker dependencies must not link outside their pinned tree')
                continue
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('extension checker dependencies require regular local files')
            with path.open('rb') as source:
                if source.read(4) == b'\x7fELF':
                    native.append(path)
    return root, native


def _libraries(binaries, ldd):
    libraries = set()
    for binary in binaries:
        result = subprocess.run([ldd, str(binary)], env=HOST_ENV, capture_output=True,
                                text=True, timeout=10)
        if 'not found' in result.stdout:
            raise ValueError('incomplete extension checker shared-library dependencies')
        if result.returncode and not any(text in result.stdout + result.stderr
                                        for text in ('not a dynamic executable', 'statically linked')):
            raise ValueError('cannot inspect extension checker shared-library dependencies')
        for line in result.stdout.splitlines():
            match = re.search(r'(?:=>\s*)?(/[^\s]+)\s+\(0x', line)
            if match:
                libraries.add(Path(match[1]))
    return sorted(libraries)


def reclaim_output(folder):
    """After all processes exit, validate before chown/read; never follow links."""
    pending = [Path(folder)]
    files = []
    size = directories = 0
    while pending:
        directory = pending.pop()
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError('extension checker output requires regular directories')
        os.chown(directory, 0, 0, follow_symlinks=False)
        directory.chmod(0o700)
        with os.scandir(directory) as entries:
            for entry in entries:
                info = entry.stat(follow_symlinks=False)
                if stat.S_ISDIR(info.st_mode):
                    directories += 1
                    if directories > MAX_FILES:
                        raise ValueError('extension checker output exceeds directory limits')
                    pending.append(Path(entry.path))
                elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                    size += info.st_size
                    if len(files) >= MAX_FILES or size > MAX_BYTES:
                        raise ValueError('extension checker output exceeds package limits')
                    files.append(Path(entry.path))
                else:
                    raise ValueError('extension checker output requires regular files without links')
    for path in files:
        os.chown(path, 0, 0, follow_symlinks=False)
        path.chmod(0o600)
    return files


def _property_word(value):
    # systemd's property parser, not a shell. All mount paths are core-generated.
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'


class Process:
    def __init__(self, root):
        self.root = root
        self.commands = prerequisites()
        self.token = uuid.uuid4().hex
        self.mounted = False
        self.calls = 0
        self.output_bytes = 0
        self.unit = None

    def _properties(self, timeout):
        return {
            'Type': 'exec', 'RootDirectory': str(self.rootfs), 'MountAPIVFS': 'yes',
            'DynamicUser': 'yes',
            'RuntimeDirectory': self.public_work.relative_to('/run').as_posix(),
            'RuntimeDirectoryMode': '0700', 'RuntimeDirectoryPreserve': 'yes',
            'PrivateNetwork': 'yes', 'PrivateIPC': 'yes', 'PrivateDevices': 'yes', 'PrivateTmp': 'yes',
            'ProtectProc': 'invisible', 'ProcSubset': 'pid',
            'NoNewPrivileges': 'yes', 'CapabilityBoundingSet': '', 'AmbientCapabilities': '',
            'ProtectSystem': 'strict', 'ProtectHome': 'read-only',
            'ProtectKernelTunables': 'yes', 'ProtectKernelModules': 'yes',
            'ProtectKernelLogs': 'yes', 'ProtectControlGroups': 'yes',
            'RestrictSUIDSGID': 'yes', 'RestrictRealtime': 'yes', 'RestrictNamespaces': 'yes',
            'LockPersonality': 'yes', 'RemoveIPC': 'yes', 'UMask': '0077',
            'LimitCORE': '0', 'NotifyAccess': 'none',
            'InaccessiblePaths': '-+/sys',
            'MemoryMax': str(MEMORY_BYTES), 'MemorySwapMax': '0', 'TasksMax': str(TASKS),
            'CPUQuota': '100%', 'OOMPolicy': 'kill', 'RuntimeMaxSec': str(timeout),
            'TimeoutStartSec': '10', 'TimeoutStopSec': '2', 'KillMode': 'control-group',
            'SendSIGKILL': 'yes', 'Restart': 'no',
        }

    def _stop(self):
        if self.unit is None:
            return
        unit = self.unit
        # Stop waits for all children, including detached descendants. Do not
        # export files or unmount scratch if this boundary cannot be confirmed.
        subprocess.run([self.commands['systemctl'], 'stop', unit], env=HOST_ENV,
                       capture_output=True, timeout=10)
        state = subprocess.run([self.commands['systemctl'], 'show', unit,
                                '--property=LoadState,ActiveState,MainPID'], env=HOST_ENV,
                               capture_output=True, text=True, timeout=10)
        values = dict(line.split('=', 1) for line in state.stdout.splitlines() if '=' in line)
        if (values.get('LoadState') != 'not-found'
                and (state.returncode or values.get('ActiveState') not in {'inactive', 'failed'}
                     or values.get('MainPID') != '0')):
            raise ValueError('extension checker process group did not stop')
        events = Path('/sys/fs/cgroup/system.slice') / unit / 'cgroup.events'
        if events.exists() and 'populated 1' in events.read_text():
            raise ValueError('extension checker descendants are still running')
        subprocess.run([self.commands['systemctl'], 'reset-failed', unit], env=HOST_ENV,
                       capture_output=True, timeout=10)
        self.unit = None

    def _execute(self, args, environment, timeout):
        self.calls += 1
        self.unit = f'{self.unit_prefix}-{self.token}-{self.calls}.service'
        # A previous DynamicUser may be reused. Reset only this protected scratch
        # root so RuntimeDirectory also chowns newly written root-owned files.
        os.chown(self.work, 0, 0)
        properties = self._properties(timeout)
        command = [self.commands['systemd-run'], '--system', '--quiet', '--wait', '--pipe',
                   '--no-ask-password', '--slice=system.slice',
                   '--unit=' + self.unit, '--description=' + self.unit_description]
        command += ['--property=' + name + '=' + value for name, value in properties.items()]
        # systemd 249 expands command arguments too. Its documented $$ escape
        # preserves literal values without the switch introduced in systemd 254.
        arguments = ['/usr/bin/env', '-i', *[name + '=' + value for name, value in environment.items()], *args]
        command += ['--', *[argument.replace('$', '$$') for argument in arguments]]
        process = None
        buffers = [bytearray(), bytearray()]
        try:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=HOST_ENV, close_fds=True)
            deadline = time.monotonic() + timeout
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ, 0)
                selector.register(process.stderr, selectors.EVENT_READ, 1)
                while selector.get_map():
                    now = time.monotonic()
                    if now >= deadline:
                        raise subprocess.TimeoutExpired(args, timeout, output=bytes(buffers[0]), stderr=bytes(buffers[1]))
                    for key, _ in selector.select(timeout=min(0.2, max(0, deadline - time.monotonic()))):
                        chunk = os.read(key.fileobj.fileno(), 65536)
                        if not chunk:
                            selector.unregister(key.fileobj)
                        else:
                            buffers[key.data].extend(chunk)
                            self.output_bytes += len(chunk)
                            if self.output_bytes > STREAM_BYTES:
                                error = ValueError('extension checker diagnostic output exceeds resource limits')
                                error.output, error.stderr = bytes(buffers[0]), bytes(buffers[1])
                                raise error
            returncode = process.wait(timeout=max(0.1, deadline - time.monotonic()))
        finally:
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=10)
                process.stdout.close()
                process.stderr.close()
            self._stop()
        return subprocess.CompletedProcess(args, returncode, bytes(buffers[0]), bytes(buffers[1]))

    def __exit__(self, *_):
        self._stop()
        if self.mounted:
            subprocess.run([self.commands['umount'], str(self.work)], env=HOST_ENV,
                           capture_output=True, check=True, timeout=10)
            self.mounted = False
        if self.private_folder.exists():
            shutil.rmtree(self.private_folder)
        if self.folder.exists():
            shutil.rmtree(self.folder)
