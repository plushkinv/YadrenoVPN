"""Linux host enrolment. Only a dedicated balancer accepts local client traffic."""
from __future__ import annotations

import argparse
from hashlib import sha256
import http.client
import hmac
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
import uuid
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


def _connect(address: str, port: int, timeout: float | None,
             source_address: tuple[str, int] | None = None, device: str | None = None) -> socket.socket:
    if not device:
        return socket.create_connection((address, port), timeout, source_address)
    if not hasattr(socket, 'SO_BINDTODEVICE'):
        raise ValueError('ReportInterface requires Linux SO_BINDTODEVICE')
    family = socket.AF_INET6 if ':' in address else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        if timeout is not None:
            sock.settimeout(timeout)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, (device + '\0').encode('ascii'))
        if source_address:
            sock.bind(source_address)
        sock.connect((address, port))
        return sock
    except OSError:
        sock.close()
        raise


def fetch(config: dict, name: str) -> bytes:
    origin = urlsplit(config['Origin'])
    if (origin.scheme != 'https' or not origin.hostname or origin.username or origin.path
            or origin.query or origin.fragment):
        raise ValueError('canonical HTTPS origin required')
    address = str(ipaddress.ip_address(config['Address']))
    device = config.get('ReportInterface')
    conn = http.client.HTTPSConnection(origin.hostname, origin.port or 443,
                                       context=ssl.create_default_context(), timeout=45)
    conn._create_connection = lambda remote, timeout, source_address=None: _connect(
        address, remote[1], timeout, source_address, device)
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
    for row in config.get('Checks', []):
        key = row['ID']
        protocol = row['Protocol']
        if protocol in TUNNELS:
            continue
        profile = profiles.get(key)
        expected = 'hysteria' if protocol == 'hysteria2' else protocol
        if protocol not in PROXIES or not profile or profile.get('protocol') != expected:
            raise ValueError('missing or mismatched proxy profile')
        if protocol == 'hysteria2':
            stream = profile.get('streamSettings', {})
            if (profile.get('settings', {}).get('version') != 2 or stream.get('network') != 'hysteria'
                    or stream.get('security') != 'tls' or stream.get('hysteriaSettings', {}).get('version') != 2):
                raise ValueError('Hysteria 2 over QUIC/TLS required')
        tag = 'Checks-' + key
        row['Socket'] = str(RUN / (tag+'.sock'))
        inbounds.append(dict(listen=row['Socket']+',0600', protocol='http', tag=tag, settings={}))
        if config.get('Balancer'):
            identity = hmac.digest(config['Token'].encode(), ('route:'+key).encode(), 'sha256')[:16]
            inbound = 'Auto-' + key
            inbounds.append(dict(listen=row['Socket']+'.auto,0600', protocol='vless', tag=inbound,
                                 settings={'decryption':'none','clients':[{'id':str(uuid.UUID(bytes=identity))}]}))
            rules.append(dict(type='field', inboundTag=[inbound], outboundTag=tag))
        outbounds.append(dict(profile, tag=tag))
        rules.append(dict(type='field', inboundTag=[tag], outboundTag=tag))
    if not rules:
        return None
    return dict(log={'loglevel':'warning','access':'none'},inbounds=inbounds,outbounds=outbounds,
                routing={'rules':rules})


def unit(command: str, *, proxy: bool = False, raw: bool = False, bind: bool = False) -> bytes:
    extra = 'RuntimeDirectory=yadreno-monitor\nRuntimeDirectoryMode=0700' if proxy else (
        'StateDirectory=yadreno-monitor\nStateDirectoryMode=0700\nWorkingDirectory=/var/lib/yadreno-monitor')
    caps = 'CAP_NET_RAW CAP_NET_ADMIN' if raw else ('CAP_NET_RAW' if bind else '')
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


TUNNELS = {'awg','wireguard'}
PROXIES = {'vless','hysteria2','trojan','shadowsocks','vmess'}
LISTS = {'Inbounds','Interfaces','Services','Listeners'}
HOST = {'Origin','Address','Interface','ReportInterface','Xray','Stats','DNS','ExpectedIP','Revision','Balancer'} | LISTS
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
            for p in old['outbounds'] if p['tag'].startswith('Checks-')}


def _updated(old: dict, changes: dict) -> dict:
    result = {k:v for k,v in {**old, **changes}.items() if v is not None}
    if old and (revision(result) < revision(old) or
                (result != old and revision(result) == revision(old))):
        raise ValueError('changed settings require a fresh receiver revision')
    return result


def patch(changes: dict) -> dict:
    """Merge only addressed fields on this host. Private outbound material never leaves it."""
    if changes.keys() - HOST - {'Checks','RemoveChecks','Profiles'}:
        raise ValueError('unknown patch field')
    old = json.loads((ETC/'config.json').read_bytes())
    config = _updated({k:v for k,v in old.items() if k in HOST},
                      {k:v for k,v in changes.items() if k in HOST})
    profiles = _profiles()
    supplied = changes.get('Profiles', {})
    seen = set()
    routes = {r['ID']: {k:v for k,v in r.items() if k!='Socket'} for r in old.get('Checks', [])}
    removed = changes.get('RemoveChecks', [])
    if not isinstance(removed, list) or not all(isinstance(k,str) for k in removed):
        raise ValueError('invalid route removals')
    for key in removed:
        if routes.pop(key, None) is not None:
            profiles.pop(key, None)
    for item in changes.get('Checks', []):
        key = item['ID']
        if key in seen or key in removed:
            raise ValueError('duplicate or conflicting route')
        seen.add(key)
        saved = routes.get(key, {})
        updated = _updated(saved, item)
        if saved and any(saved[k] != updated.get(k) for k in ('Purpose','Protocol')):
            raise ValueError('use a new check ID for another purpose or protocol')
        if key in supplied:
            profile = {k:v for k,v in supplied[key].items() if k != 'tag'}
            if saved and revision(updated) == revision(saved) and profiles.get(key) != profile:
                raise ValueError('changed profile requires a fresh receiver revision')
            profiles[key] = profile
        routes[key] = updated
    if routes:
        config['Checks'] = list(routes.values())
    if supplied.keys() - seen:
        raise ValueError('each profile requires its route')
    config['Profiles'] = profiles
    return config


def _validate(config: dict, profiles: dict) -> None:
    if config.keys() - HOST - {'Checks'}:
        raise ValueError('unknown configuration field')
    if not {'Origin', 'Address'} <= config.keys():
        raise ValueError('Origin and Address required')
    revision(config)
    for k in HOST - LISTS - {'Revision','Balancer'}:
        if k in config and (not isinstance(config[k], str) or not config[k].strip()):
            raise ValueError('invalid ' + k)
    if 'ReportInterface' in config:
        iface = config['ReportInterface']
        # Linux IFNAMSIZ-1 printable ASCII without whitespace or '/'.
        if iface in ('.', '..') or not re.fullmatch(r'[\x21-\x2e\x30-\x7e]{1,15}', iface):
            raise ValueError('invalid ReportInterface')
    for k in LISTS:
        values = config.get(k, [])
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError('invalid ' + k)
    if 'ExpectedIP' in config:
        ipaddress.ip_address(config['ExpectedIP'])
    seen, required, interfaces = set(), set(), {}
    for route in config.get('Checks', []):
        revision(route)
        key = route['ID']
        if not re.fullmatch('[a-zA-Z0-9_-]{1,63}',key) or key in seen:
            raise ValueError('duplicate or invalid check ID')
        seen.add(key)
        protocol, purpose = route['Protocol'], route['Purpose']
        if purpose not in ('link','probe') or protocol not in TUNNELS | PROXIES:
            raise ValueError('invalid check type')
        fields = {'ID','Revision','Purpose','Protocol','ExpectedIP'}
        if 'ExpectedIP' in route:
            ipaddress.ip_address(route['ExpectedIP'])
        if protocol in TUNNELS:
            if purpose == 'probe':
                fields.add('Tunnel')
                tunnel = route.get('Tunnel')
                if not isinstance(tunnel, dict) or tunnel.keys() - {
                    'Address','Endpoint','PrivateKey','PublicKey','PresharedKey','MTU','Options'
                } or not {'Address','Endpoint','PrivateKey','PublicKey'} <= tunnel.keys():
                    raise ValueError('missing or invalid client tunnel')
            else:
                fields.update(('Interface','Gateway','Peer'))
                ipaddress.IPv4Address(route['Gateway'])
                peers = interfaces.setdefault(route['Interface'],set())
                peer = route.get('Peer')
                if peers and (not peer or None in peers or peer in peers):
                    raise ValueError('distinct peer keys required on shared interface')
                peers.add(peer)
        else:
            required.add(key)
            if purpose == 'link':
                fields.add('Outbound')
                if not route.get('Outbound'):
                    raise ValueError('missing outbound')
        if route.keys() - fields or any(not isinstance(v,str) or not v.strip() for k,v in route.items()
                                        if k not in ('Revision','Tunnel')):
            raise ValueError('invalid check')
    if required != profiles.keys():
        raise ValueError('missing or unused proxy profile')
    if required and 'Xray' not in config:
        raise ValueError('Xray required for proxy checks')
    if 'Balancer' in config:
        b = config['Balancer']
        if (type(b) is not dict or set(b) != {'Port','Health','Resolver'}
                or type(b['Port']) is not int or not 1024 <= b['Port'] <= 65535
                or not seen or len(config.get('Inbounds', [])) != 1
                or not config.get('Stats') or not os.path.isabs(config.get('Xray',''))
                or any(len(peers) > 1 for peers in interfaces.values())
                or any(r['Purpose'] != 'link' or not r.get('ExpectedIP') for r in config['Checks'])):
            raise ValueError('invalid balancer settings')
        for route in config['Checks']:
            ipaddress.IPv4Address(route['ExpectedIP'])
        host, sep, port = config['Stats'].rpartition(':')
        if (not sep or not ipaddress.ip_address(host.strip('[]')).is_loopback
                or not port.isdecimal() or not 1 <= int(port) <= 65535 or int(port) == b['Port']):
            raise ValueError('dedicated loopback API required')
        for value in (b['Health'], b['Resolver']):
            if not isinstance(value, str) or not ipaddress.IPv4Address(value).is_global:
                raise ValueError('public IPv4 control and resolver required')
        if b['Health'] == config['Address']:
            raise ValueError('independent health target required')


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
    raw = any(r.get('Interface') for r in config.get('Checks',[]))
    bind = bool(config.get('ReportInterface'))
    services = [PROXY, SERVICE] if proxy else [SERVICE]
    previous = ETC/'config.json'
    if (previous.exists() and json.loads(previous.read_bytes()) == config
            and (ETC/'public.hex').read_text().strip() == public
            and (json.loads((ETC/'proxy.json').read_bytes()) if (ETC/'proxy.json').exists() else None) == proxy
            and all(_running(service) for service in services)):
        return
    binary = verified_binary(config, public)
    BIN.mkdir(mode=0o755,parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BIN) as work:
        candidate = Path(work)/'monitor'
        test = Path(work)/'config.json'
        put(candidate,binary,0o700)
        put(test,json.dumps(config).encode(),0o600)
        subprocess.run([str(candidate),str(test),'validate'], check=True,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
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
    files = {
        BIN/'monitor': (binary,0o755,0),
        ETC/'public.hex': (public.encode(),0o600,0),
        ETC/'config.json': (json.dumps(config).encode(),0o640,gid),
        SYSTEMD/SERVICE: (unit(f'{BIN}/monitor {ETC}/config.json supervise', raw=raw, bind=bind),0o644,0),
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
