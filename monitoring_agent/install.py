"""Linux host enrolment, run over the owner's SSH connection. No listening TCP ports."""
from __future__ import annotations

import argparse
from hashlib import sha256
import http.client
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
from urllib.parse import urlsplit

USER = 'yadreno-monitor'
ETC = Path('/etc') / USER
BIN = Path('/usr/local/lib') / USER
RUN = PurePosixPath('/run') / USER
SYSTEMD = Path('/etc/systemd/system')
TOKEN = ETC / 'token'


def put(path: Path, raw: bytes, mode: int = 0o640, gid: int = 0) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        try:
            f.write(raw)
            f.flush()
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), mode)
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def fetch(config: dict, name: str) -> bytes:
    origin = urlsplit(config['Origin'])
    if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.path
            or origin.query or origin.fragment):
        raise ValueError('canonical HTTPS origin required')
    address = str(ipaddress.ip_address(config['Address']))
    conn = http.client.HTTPSConnection(origin.hostname, origin.port or 443,
                                       context=ssl.create_default_context(), timeout=45)
    conn._create_connection = lambda remote, timeout, source_address=None: socket.create_connection(
        (address, remote[1]), timeout, source_address)
    try:
        conn.request('GET', '/monitoring/v1/'+name, headers={'Authorization':'Bearer '+config['Token']})
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError(f'bootstrap HTTP {res.status}')
        return res.read(32 << 20)
    finally:
        conn.close()


def verified_binary(config: dict, public: str) -> bytes:
    arch = {'x86_64':'amd64','aarch64':'arm64'}[platform.machine()]
    key = bytes.fromhex(public)
    if len(key) != 32:
        raise ValueError('pinned Ed25519 public key required')
    saved = ETC / 'public.hex'
    if saved.exists() and saved.read_text().strip() != public:
        raise ValueError('signer changed')
    manifest = json.loads(fetch(config, 'manifest'))
    version = manifest['version']
    if not re.fullmatch(r'[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}', version):
        raise ValueError('invalid release')
    entry = manifest['files'][arch]
    digest = entry['digest']
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        (root/'key').write_bytes(bytes.fromhex('302a300506032b6570032100')+key)
        (root/'sig').write_bytes(bytes.fromhex(entry['signature']))
        (root/'msg').write_bytes(f'yadreno-monitor:{version}:{arch}:{digest}'.encode())
        subprocess.run(['openssl','pkeyutl','-verify','-pubin','-inkey','key','-keyform','DER',
                        '-rawin','-in','msg','-sigfile','sig'], cwd=root, check=True, stdout=subprocess.DEVNULL)
    binary = fetch(config, 'agent/'+arch)
    if sha256(binary).hexdigest() != digest:
        raise ValueError('digest mismatch')
    return binary


def proxy_config(config: dict, profiles: dict) -> dict | None:
    """One HTTP Unix socket per outbound. No public listener and no default egress."""
    inbounds, outbounds, rules = [], [{'protocol':'blackhole','tag':'block'}], []
    for group in ('Links','Checks'):
        seen = set()
        for row in config.get(group, []):
            key = row['ID']
            if not re.fullmatch('[a-zA-Z0-9_-]{1,63}',key) or key in seen:
                raise ValueError('duplicate or invalid route')
            seen.add(key)
            if row.get('Interface') and group == 'Links':
                ipaddress.IPv4Address(row['Gateway'])
                continue
            profile = profiles.get(key)
            if not profile or profile.get('protocol') != 'vless':
                raise ValueError('missing VLESS profile')
            tag = group + '-' + key
            row['Socket'] = str(RUN / (tag+'.sock'))
            if row.get('ExpectedIP'):
                ipaddress.ip_address(row['ExpectedIP'])
            inbounds.append(dict(listen=row['Socket']+',0600', protocol='http', tag=tag, settings={}))
            outbounds.append(dict(profile, tag=tag))
            rules.append(dict(type='field', inboundTag=[tag], outboundTag=tag))
    if not rules:
        return None
    return dict(log={'loglevel':'warning','access':'none'},inbounds=inbounds,outbounds=outbounds,
                routing={'rules':rules})


def unit(command: str, *, proxy: bool = False, raw: bool = False) -> bytes:
    extra = 'RuntimeDirectory=yadreno-monitor\nRuntimeDirectoryMode=0700' if proxy else (
        'StateDirectory=yadreno-monitor\nStateDirectoryMode=0700\nWorkingDirectory=/var/lib/yadreno-monitor')
    caps = 'CAP_NET_RAW CAP_NET_ADMIN' if raw else ''
    return f"""[Unit]
Description=YadrenoVPN monitoring
After=network-online.target{'' if proxy else ' yadreno-monitor-proxy.service'}

[Service]
User={USER}
Group={USER}
{extra}
ExecStart={command}
CapabilityBoundingSet={caps}
AmbientCapabilities={caps}
Restart=always
RestartSec=5
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
""".encode()


def awg_interfaces(config: dict) -> list[str]:
    names = config.get('AWGInterfaces', [])
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise ValueError('AWGInterfaces must be a list of interface names')
    return names


HOST = {'Origin','Address','Interface','Service','Listener','Xray','Stats','DNS','ExpectedIP',
        'Inbounds','AWGInterfaces','Revision'}
GROUPS = ('Links','Checks')
SERVICE = USER + '.service'
PROXY = USER + '-proxy.service'


def revision(row: dict) -> int:
    number = row.get('Revision')
    if type(number) is not int or not 0 < number < 2**53:
        raise ValueError('missing or invalid receiver revision')
    return number


def _profiles() -> dict:
    if not (ETC/'proxy.json').is_file():
        return {}
    old = json.loads((ETC/'proxy.json').read_bytes())
    return {p['tag'].split('-',1)[1]: {k:v for k,v in p.items() if k != 'tag'}
            for p in old['outbounds'] if p['protocol']=='vless'}


def _updated(old: dict, changes: dict) -> dict:
    result = {k:v for k,v in {**old, **changes}.items() if v is not None}
    if old and (revision(result) < revision(old) or
                (result != old and revision(result) == revision(old))):
        raise ValueError('changed settings require a fresh receiver revision')
    return result


def patch(changes: dict) -> dict:
    """Merge only addressed fields on this host. Private outbound material never leaves it."""
    if changes.keys() - HOST - {'Links','Checks','RemoveLinks','RemoveChecks','Profiles'}:
        raise ValueError('unknown patch field')
    old = json.loads((ETC/'config.json').read_bytes())
    config = _updated({k:v for k,v in old.items() if k in HOST},
                      {k:v for k,v in changes.items() if k in HOST})
    profiles = _profiles()
    supplied = changes.get('Profiles', {})
    seen = set()
    for group in GROUPS:
        routes = {r['ID']: {k:v for k,v in r.items() if k!='Socket'} for r in old.get(group, [])}
        removed = changes.get('Remove'+group, [])
        if not isinstance(removed, list) or not all(isinstance(k,str) for k in removed):
            raise ValueError('invalid route removals')
        for key in removed:
            if routes.pop(key, None) is not None:
                profiles.pop(key, None)
        for item in changes.get(group, []):
            key = item['ID']
            if key in seen or key in removed:
                raise ValueError('duplicate or conflicting route')
            seen.add(key)
            saved = routes.get(key, {})
            updated = _updated(saved, item)
            if key in supplied:
                profile = {k:v for k,v in supplied[key].items() if k != 'tag'}
                if saved and revision(updated) == revision(saved) and profiles.get(key) != profile:
                    raise ValueError('changed profile requires a fresh receiver revision')
                profiles[key] = profile
            routes[key] = updated
        if routes:
            config[group] = list(routes.values())
    if supplied.keys() - seen:
        raise ValueError('each profile requires its route')
    config['Profiles'] = profiles
    return config


def _validate(config: dict, profiles: dict) -> None:
    if config.keys() - HOST - {'Links','Checks'}:
        raise ValueError('unknown configuration field')
    if not {'Origin', 'Address'} <= config.keys():
        raise ValueError('Origin and Address required')
    revision(config)
    awg_interfaces(config)
    for k in HOST - {'AWGInterfaces','Inbounds','Revision'}:
        if k in config and (not isinstance(config[k], str) or not config[k].strip()):
            raise ValueError('invalid ' + k)
    tags = config.get('Inbounds', [])
    if not isinstance(tags, list) or not all(isinstance(v, str) and v for v in tags):
        raise ValueError('invalid inbound tags')
    if 'ExpectedIP' in config:
        ipaddress.ip_address(config['ExpectedIP'])
    if config.get('Checks') and config.get('Links'):
        raise ValueError('only one probe role per host')
    required = set()
    for group in GROUPS:
        for route in config.get(group, []):
            revision(route)
            fields = {'ID','Revision','ExpectedIP'}
            if group == 'Links' and 'Interface' in route:
                fields = {'ID','Revision','Interface','Gateway'}
                ipaddress.IPv4Address(route['Gateway'])
            else:
                required.add(route['ID'])
                if group == 'Links':
                    fields.add('Outbound')
                    if not route.get('Outbound'):
                        raise ValueError('missing outbound')
            if route.keys() - fields or any(not isinstance(v,str) or not v for k,v in route.items()
                                             if k != 'Revision'):
                raise ValueError('invalid route')
    if required != profiles.keys():
        raise ValueError('missing or unused VLESS profile')
    if required and 'Xray' not in config:
        raise ValueError('Xray required for VLESS')


def _managed() -> tuple[Path, ...]:
    return (ETC/'config.json', ETC/'proxy.json', ETC/'public.hex', BIN/'monitor', SYSTEMD/SERVICE, SYSTEMD/PROXY)


def _systemctl(*args: str, check: bool = True) -> bool:
    return subprocess.run(['systemctl', *args], check=check, stdout=subprocess.DEVNULL).returncode == 0


def _running(service: str) -> bool:
    return _systemctl('is-active', '--quiet', service, check=False)


def _backup() -> None:
    with tempfile.TemporaryDirectory(dir=ETC) as tmp:
        folder = Path(tmp)
        states = {}
        for service in (PROXY, SERVICE):
            if (SYSTEMD/service).is_file():
                states[service] = [_systemctl('is-enabled', '--quiet', service, check=False), _running(service)]
        (folder/'services.json').write_text(json.dumps(states))
        for path in _managed():
            if path.exists():
                stat = path.stat()
                put(folder/path.name, path.read_bytes(), stat.st_mode & 0o777, stat.st_gid)
        folder.rename(ETC/'.applying')


def _finish() -> None:
    with tempfile.TemporaryDirectory(dir=ETC) as tmp:
        (ETC/'.applying').rename(Path(tmp)/'done')


def _recover() -> None:
    saved = ETC/'.applying'
    if not saved.exists():
        return
    states = json.loads((saved/'services.json').read_text())
    for service in (SERVICE, PROXY):
        if (SYSTEMD/service).is_file():
            _systemctl('disable','--now',service,check=False)
    for path in _managed():
        source = saved/path.name
        if source.is_file():
            stat = source.stat()
            put(path, source.read_bytes(), stat.st_mode & 0o777, stat.st_gid)
        else:
            path.unlink(missing_ok=True)
    _systemctl('daemon-reload')
    for service, (enabled, running) in states.items():
        if enabled:
            _systemctl('enable',service)
        if running:
            _systemctl('restart',service)
            _systemctl('is-active','--quiet',service)
    _finish()


def _activate(files: dict[Path, tuple[bytes,int,int]], services: list[str]) -> None:
    _backup()
    try:
        if PROXY not in services and (SYSTEMD/PROXY).exists():
            _systemctl('disable','--now',PROXY)
            (SYSTEMD/PROXY).unlink()
        if PROXY not in services:
            (ETC/'proxy.json').unlink(missing_ok=True)
        for path, args in files.items():
            put(path, *args)
        _systemctl('daemon-reload')
        _systemctl('enable',*services)
        _systemctl('restart',*services)
        # A failed exec can briefly appear active before systemd enters RestartSec.
        time.sleep(1)
        for service in services:
            _systemctl('is-active','--quiet',service)
    except (OSError, subprocess.SubprocessError):
        _recover()
        raise
    _finish()


def apply(config: dict, public: str) -> None:
    import pwd

    profiles = config.pop('Profiles', {})
    _validate(config, profiles)
    config['Token'] = TOKEN.read_text().strip()
    if not re.fullmatch('[a-f0-9]{64}', config['Token']):
        raise ValueError('invalid host token')
    proxy = proxy_config(config,profiles)
    raw = any(r.get('Interface') for r in config.get('Links',[]))
    services = [PROXY, SERVICE] if proxy else [SERVICE]
    previous = ETC/'config.json'
    if (previous.exists() and json.loads(previous.read_bytes()) == config
            and (ETC/'public.hex').read_text().strip() == public
            and (json.loads((ETC/'proxy.json').read_bytes()) if (ETC/'proxy.json').exists() else None) == proxy
            and all(_running(service) for service in services)):
        return
    binary = verified_binary(config, public)
    if proxy:
        xray = Path(config['Xray']).resolve(strict=True)
        if not re.fullmatch(r'/[a-zA-Z0-9/._-]+', str(xray)):
            raise ValueError('invalid Xray executable path')
        with tempfile.TemporaryDirectory() as work:
            test = Path(work)/'proxy.json'
            test.write_text(json.dumps(proxy))
            subprocess.run([str(xray),'run','-test','-config',str(test)], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        account = pwd.getpwnam(USER)
    except KeyError:
        subprocess.run(['useradd','--system','--user-group','--home-dir','/var/lib/'+USER,
                        '--shell','/usr/sbin/nologin',USER], check=True)
        account = pwd.getpwnam(USER)
    gid = account.pw_gid
    os.chown(ETC,0,gid)
    ETC.chmod(0o750)
    BIN.mkdir(mode=0o755,parents=True,exist_ok=True)
    files = {
        BIN/'monitor': (binary,0o755,0),
        ETC/'public.hex': (public.encode(),0o600,0),
        ETC/'config.json': (json.dumps(config).encode(),0o640,gid),
        SYSTEMD/SERVICE: (unit(f'{BIN}/monitor {ETC}/config.json supervise', raw=raw),0o644,0),
    }
    if proxy:
        files[ETC/'proxy.json'] = (json.dumps(proxy).encode(),0o640,gid)
        files[SYSTEMD/PROXY] = (unit(f'{xray} run -config {ETC}/proxy.json',proxy=True),0o644,0)
    _activate(files, services)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['prepare','apply','patch'])
    parser.add_argument('--config',type=Path)
    parser.add_argument('--public')
    args=parser.parse_args()
    if os.getuid()!=0:
        parser.error('root required for systemd installation')
    import fcntl
    ETC.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock = os.open(ETC, os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        _recover()
        if args.action=='prepare':
            if not TOKEN.exists():
                put(TOKEN,secrets.token_hex(32).encode(),0o600)
            print(sha256(TOKEN.read_bytes()).hexdigest())
        elif not args.config or not args.public:
            parser.error('apply and patch require --config and --public')
        else:
            config = json.loads(args.config.read_bytes())
            apply(patch(config) if args.action == 'patch' else config,args.public)
    finally:
        os.close(lock)


if __name__ == '__main__':
    main()
