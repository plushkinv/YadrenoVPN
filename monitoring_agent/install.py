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


def extend(additions: dict) -> dict:
    """Keep installed profiles local when a new channel or Master check is added."""
    config = json.loads((ETC/'config.json').read_bytes())
    profiles = {}
    if (ETC/'proxy.json').is_file():
        old = json.loads((ETC/'proxy.json').read_bytes())
        profiles = {p['tag'].split('-',1)[1]:p for p in old['outbounds'] if p['protocol']=='vless'}
    for k in ('Origin','Address','Xray'):
        if k in additions and config.get(k, additions[k]) != additions[k]:
            raise ValueError(f'conflicting {k}')
        if k in additions:
            config[k] = additions[k]
    if 'AWGInterfaces' in additions:
        config['AWGInterfaces'] = list(dict.fromkeys(awg_interfaces(config) + awg_interfaces(additions)))
    for group in ('Links','Checks'):
        routes = config.setdefault(group, [])
        for item in additions.get(group, []):
            key = item['ID']
            existing = next((r for r in routes if r['ID']==key), None)
            if existing is None:
                routes.append(item)
            elif any(existing.get(k) != v for k,v in item.items()):
                raise ValueError('conflicting route')
    for key, profile in additions.get('Profiles',{}).items():
        if key in profiles and dict(profile, tag=profiles[key]['tag']) != profiles[key]:
            raise ValueError('conflicting profile')
        profiles[key] = profile
    config['Profiles'] = profiles
    return config


def apply(config: dict, public: str) -> None:
    import pwd

    awg_interfaces(config)
    config['Token'] = TOKEN.read_text().strip()
    profiles = config.pop('Profiles',{})
    proxy = proxy_config(config,profiles)
    raw = any(r.get('Interface') for r in config.get('Links',[]))
    binary = verified_binary(config, public)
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
    services = []
    if proxy:
        xray = Path(config['Xray']).resolve(strict=True)
        if not re.fullmatch(r'/[a-zA-Z0-9/._-]+', str(xray)):
            raise ValueError('invalid Xray executable path')
        with tempfile.TemporaryDirectory() as work:
            test = Path(work)/'proxy.json'
            test.write_text(json.dumps(proxy))
            subprocess.run([str(xray),'run','-test','-config',str(test)], check=True, stdout=subprocess.DEVNULL)
        put(ETC/'proxy.json', json.dumps(proxy).encode(), gid=gid)
        put(SYSTEMD/(USER+'-proxy.service'), unit(f'{xray} run -config {ETC}/proxy.json',proxy=True),0o644)
        services.append(USER+'-proxy.service')
    elif (SYSTEMD/(USER+'-proxy.service')).exists():
        subprocess.run(['systemctl','disable','--now',USER+'-proxy.service'], check=True)
    put(BIN/'monitor',binary,0o755)
    put(ETC/'public.hex',public.encode(),0o600)
    put(ETC/'config.json',json.dumps(config).encode(),gid=gid)
    put(SYSTEMD/(USER+'.service'),unit(f'{BIN}/monitor {ETC}/config.json supervise', raw=raw),0o644)
    services.append(USER+'.service')
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable',*services],check=True)
    subprocess.run(['systemctl','restart',*services],check=True)
    subprocess.run(['systemctl','is-active',*services],check=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['prepare','apply','extend'])
    parser.add_argument('--config',type=Path)
    parser.add_argument('--public')
    args=parser.parse_args()
    if os.getuid()!=0:
        parser.error('root required for systemd installation')
    if args.action=='prepare':
        ETC.mkdir(mode=0o700,parents=True,exist_ok=True)
        if not TOKEN.exists():
            put(TOKEN,secrets.token_hex(32).encode(),0o600)
        print(sha256(TOKEN.read_bytes()).hexdigest())
    elif not args.config or not args.public:
        parser.error('apply requires --config and --public')
    else:
        config = json.loads(args.config.read_bytes())
        apply(extend(config) if args.action == 'extend' else config,args.public)


if __name__ == '__main__':
    main()
