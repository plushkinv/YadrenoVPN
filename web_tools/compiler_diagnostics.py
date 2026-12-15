"""Host-side observations for one transient Web compiler unit."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import time

from web_tools.errors import CompilerExecutionError

_PROC = Path('/proc')
_CGROUP = Path('/sys/fs/cgroup/system.slice')
_HEAP_FATAL = re.compile(rb'^FATAL ERROR: [^\r\n]{0,160}Allocation failed - JavaScript heap out of memory\b', re.M)
_PROGRESS = re.compile(rb'^(transforming\.\.\.|rendering chunks\.\.\.|computing gzip size\.\.\.)\r?$', re.M)
_STATES = {'LoadState': {'loaded'}, 'ActiveState': {'active', 'activating', 'deactivating', 'failed', 'inactive'},
           'Result': {'success', 'timeout', 'oom-kill', 'signal', 'core-dump', 'exit-code', 'resources',
                      'protocol', 'watchdog', 'start-limit-hit'}}


def node_heap_failure(output, returncode, state=None):
    if not _HEAP_FATAL.search(output):
        return False
    state = state or {}
    aborted = state.get('ExecMainCode') in {2, 3} and state.get('ExecMainStatus') == 6
    return (aborted or returncode in {-6, 134} or state.get('ExecMainStatus') == 134
            or (b'<--- Last few GCs --->' in output and b'----- Native stack trace -----' in output))


def _read(path):
    try:
        return path.read_text(encoding='ascii')
    except (OSError, UnicodeError):
        return ''


def _counts(path):
    fields = {}
    for line in _read(path).splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1].isdigit():
            fields[parts[0].rstrip(':')] = int(parts[1])
    return fields


def _pressure(path, level):
    for line in _read(path).splitlines():
        parts = line.split()
        if parts and parts[0] == level and parts[-1].startswith('total='):
            value = parts[-1][6:]
            if value.isdigit():
                return int(value)
    return None


def _unit_state(systemctl, unit, env):
    counters = ('MainPID', 'ExecMainCode', 'ExecMainStatus', 'MemoryPeak', 'CPUUsageNSec')
    names = (*_STATES, *counters)
    try:
        result = subprocess.run([systemctl, 'show', unit, '--property=' + ','.join(names)],
                                env=env, capture_output=True, timeout=1, text=True)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {}
    values = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
    if result.returncode or values.get('LoadState') != 'loaded':
        return {}
    state = {name: values[name] for name, allowed in _STATES.items() if values.get(name) in allowed}
    for name in counters:
        value = values.get(name, '')
        if value.isdigit() and int(value) < 2**64 - 1:
            state[name] = int(value)
    if not state.get('ExecMainCode'):
        # A running service has no exit status. systemd initializes Result to
        # success even when the parent is currently observing a timeout.
        state.pop('ExecMainCode', None)
        state.pop('ExecMainStatus', None)
        if state.get('Result') == 'success':
            state.pop('Result')
    return state


def _reason(data, heap_exhausted):
    state = data['systemd']
    result = state.get('Result')
    killed = result == 'oom-kill' or data.get('oom_kill', 0) > 0
    if killed:
        if data.get('oom', 0) > 0 or data.get('memory_peak_bytes', 0) >= data['memory_limit_bytes']:
            return 'memory_limit', 'Linux stopped the build for lack of memory. The compiler had reached its memory limit.'
        return 'oom_kill', 'Linux stopped the build because there was insufficient memory available to the compiler.'
    if heap_exhausted:
        return 'node_heap', 'The build stopped because Node.js ran out of the memory reserved for JavaScript.'
    if data['parent_deadline'] or result == 'timeout':
        elapsed_us = max(1, data['elapsed_ms'] * 1000)
        # PSI totals measure time stalled, not usage. Prefer a directly observed
        # stall in this group over a coincident host-wide shortage.
        if data.get('unit_memory_full_us', 0) >= 0.20 * elapsed_us:
            return 'timeout_memory', 'The build timed out after spending a substantial part of its time waiting for memory.'
        total, available = data.get('host_ram_kib'), data.get('host_available_min_kib')
        if (total and available is not None and available <= total * 0.10
                and data.get('host_memory_full_us', 0) >= 0.20 * elapsed_us):
            return 'timeout_host_memory', 'The build timed out while the server was low on available RAM and under sustained memory pressure.'
        if data.get('cpu_usage_us', 0) >= 0.85 * elapsed_us * data['cpu_quota_percent'] / 100:
            return 'timeout_cpu_busy', 'The build used nearly all its allotted CPU time and did not finish before the deadline.'
        if data.get('unit_cpu_full_us', 0) >= 0.20 * elapsed_us:
            return 'timeout_cpu_wait', 'The build timed out after spending a substantial part of its time waiting for CPU time.'
        return 'timeout', 'The build timed out. The available measurements do not establish the cause of the delay.'
    if result == 'core-dump' or (state.get('ExecMainCode') in {2, 3} and state.get('ExecMainStatus') in {4, 6, 7, 8, 11}):
        return 'crash', 'The compiler process crashed during the build.'
    if (result == 'signal' or state.get('ExecMainCode') in {2, 3}
            or data['runner_returncode'] in {-6, -9, -11, -15, 134, 137, 139, 143}):
        return 'terminated', 'The compiler process was terminated. The available measurements do not establish why.'
    if result in {'resources', 'protocol', 'watchdog', 'start-limit-hit'}:
        return 'unit_failed', 'The server could not complete the compiler process.'
    if not (data['stdout_bytes'] or data['stderr_bytes']):
        return 'unexplained_exit', 'The compiler exited without reporting a cause.'
    return None


class CompilerObservation:
    """Keep the last available counters even if systemd collects the cgroup."""

    def __init__(self, stage, unit, timeout, properties):
        self.started = time.monotonic()
        self.next_sample = self.started
        self.unit = unit
        self.group = _CGROUP / unit
        self.data = {'stage': stage, 'unit': unit, 'deadline_s': timeout,
                     'host_logical_cpus': os.cpu_count(),
                     'memory_limit_bytes': int(properties['MemoryMax']),
                     'swap_limit_bytes': int(properties['MemorySwapMax']),
                     'cpu_quota_percent': int(properties['CPUQuota'].rstrip('%'))}
        self.host_baseline = {name: _pressure(_PROC / 'pressure' / name, level) for name, level
                              in (('memory', 'full'), ('cpu', 'some'), ('io', 'full'))}
        self.sample(self.started)

    def sample(self, now):
        self.next_sample = now + 1
        data = self.data
        host = _counts(_PROC / 'meminfo')
        for field, key in (('MemTotal', 'host_ram_kib'), ('MemAvailable', 'host_available_kib'),
                           ('SwapTotal', 'host_swap_kib'), ('SwapFree', 'host_swap_free_kib')):
            if field in host:
                data[key] = host[field]
        if 'MemAvailable' in host:
            available = host['MemAvailable']
            data.setdefault('host_available_start_kib', available)
            data['host_available_min_kib'] = min(available, data.get('host_available_min_kib', available))
        for name, level in (('memory', 'full'), ('cpu', 'full'), ('io', 'full')):
            stalled = _pressure(self.group / (name + '.pressure'), level)
            if stalled is not None:
                data[f'unit_{name}_{level}_us'] = stalled
        events = _counts(self.group / 'memory.events')
        for name in ('max', 'oom', 'oom_kill'):
            if name in events:
                data['memory_max_events' if name == 'max' else name] = events[name]
        cpu = _counts(self.group / 'cpu.stat')
        for field, key in (('usage_usec', 'cpu_usage_us'), ('throttled_usec', 'cpu_throttled_us')):
            if field in cpu:
                data[key] = cpu[field]
        peak = _read(self.group / 'memory.peak').strip()
        if peak.isdigit():
            data['memory_peak_bytes'] = int(peak)
        current = _read(self.group / 'memory.current').strip()
        if current.isdigit():
            data['memory_sample_max_bytes'] = max(int(current), data.get('memory_sample_max_bytes', 0))

    def failure(self, systemctl, env, returncode, deadline, buffers, last_output):
        now = time.monotonic()
        self.sample(now)
        data = self.data
        data.update(elapsed_ms=round((now - self.started) * 1000), parent_deadline=deadline,
                    runner_returncode=returncode, stdout_bytes=len(buffers[0]), stderr_bytes=len(buffers[1]),
                    last_output_ms=round((last_output - self.started) * 1000) if last_output is not None else None)
        for name, level in (('memory', 'full'), ('cpu', 'some'), ('io', 'full')):
            end, start = _pressure(_PROC / 'pressure' / name, level), self.host_baseline[name]
            if end is not None and start is not None and end >= start:
                data[f'host_{name}_{level}_us'] = end - start
        state = data['systemd'] = _unit_state(systemctl, self.unit, env)
        if 'MemoryPeak' in state:
            data['memory_peak_bytes'] = max(state['MemoryPeak'], data.get('memory_peak_bytes', 0))
        if 'CPUUsageNSec' in state:
            data['cpu_usage_us'] = max(state['CPUUsageNSec'] // 1000, data.get('cpu_usage_us', 0))
        if data['stage'] == 'vite':
            for match in _PROGRESS.finditer(buffers[0]):
                data['last_vite_marker'] = match[1].decode('ascii').rstrip('.')
        reason = _reason(data, node_heap_failure(buffers[1], returncode, state))
        if reason is not None:
            data['reason'], message = reason
            return CompilerExecutionError(message, data)
        return None
