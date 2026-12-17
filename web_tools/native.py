"""Assemble browser-native modules and data, without executing project code."""
from __future__ import annotations

import json
import posixpath
import re
from pathlib import Path

from web_tools.compatibility import bounds, check_requirements
from web_tools.editor_files import scan_sources
from web_tools.errors import WebSourceError
from web_tools.package import EXTENSIONS, _json
from web_tools.paths import atomic_write, canonical, local_path
from web_tools.view_inventory import REGISTRY, build_inventory

ENTRY = 'src/main.js'
NATIVE = 4
LEGACY = 3
_IMPORT = re.compile(
    r'''(?mx) ^[ \t]*(?:import|export)\s+(?:(?:[\w$*,\s]+)?(?:\{[^}]*\})?\s*from\s*)?["']([^"'\n]+)["'] '''
    r'''| \bimport\s*\(\s*["']([^"'\n]+)["']\s*\)''')
_CSS = re.compile(r'''(?:@import\s+|url\(\s*)["']?([^"'\s)]+)''')
_CATALOG = re.compile(r'([a-z]{2}(?:-[A-Z]{2})?)\.json$')


def _invalid(name, reason, line=None):
    raise WebSourceError('web_project_invalid', f'{name}: {reason}', file=name, line=line)


def _json_file(files, name):
    if name not in files:
        _invalid(name, 'required file is missing')
    try:
        return _json(files[name])
    except ValueError as exc:
        _invalid(name, str(exc), getattr(exc, 'lineno', None))


def declaration(files):
    info = _json_file(files, 'manifest.json')
    try:
        if (not isinstance(info, dict) or set(info) != {
                'format_version', 'version', 'api', 'frontend_api', 'environment_contract', 'modules'}
                or info['format_version'] != 2 or info['environment_contract'] != 1
                or not re.fullmatch(r'\d{1,20}\.\d{1,20}\.\d{1,20}', info['version'])):
            raise ValueError('invalid project manifest')
        return {'version': info['version'], 'api': bounds(info['api'], 1, 'core API'),
                'requirements': check_requirements({'frontend_api': info['frontend_api'], 'modules': info['modules']})}
    except (TypeError, ValueError) as exc:
        _invalid('manifest.json', str(exc))


def _dictionaries(files, directory):
    result = {}
    for name in sorted(files):
        if posixpath.dirname(name) != directory + '/i18n/locales':
            continue
        match = _CATALOG.fullmatch(posixpath.basename(name))
        if match:
            value = _json_file(files, name)
            if not isinstance(value, dict):
                _invalid(name, 'expected a translation dictionary')
            result[match[1]] = value
    return result


def _module(data):
    # JSON.parse also keeps a literal "__proto__" property as data.
    return b'export default JSON.parse(' + canonical(canonical(data).decode()) + b');\n'


def _sdk(root):
    files = {'sdk/' + name: data for name, data in scan_sources(root / 'web/sdk').items()}
    files['sdk/i18n/languages.js'] = _module(_json(local_path(root, 'locales/languages.json').read_bytes()))
    return files


def _check_links(files):
    for name, data in files.items():
        if not name.endswith(('.js', '.css', '.mjs')):
            continue
        if name.endswith(('/dictionaries.js', '/registry-data.js')):
            continue
        try:
            text = data.decode('utf-8')
        except UnicodeError as exc:
            _invalid(name, str(exc))
        css = name.endswith('.css')
        for match in (_CSS if css else _IMPORT).finditer(text):
            ref = next(x for x in match.groups() if x)
            if css and ref.startswith(('data:', '#')):
                continue
            path = posixpath.normpath(posixpath.join(posixpath.dirname(name), ref))
            if (not css and not ref.startswith(('./', '../'))) or path not in files:
                _invalid(name, 'unresolved local resource ' + ref, text.count('\n', 0, match.start()) + 1)


def _write(target, files):
    _check_links(files)
    for name, content in files.items():
        atomic_write(local_path(target, name), content)


def platform_files(root, stage):
    root = Path(root)
    files = _sdk(root)
    for name, data in scan_sources(root / 'web/platform').items():
        files[name if name in ('index.html', 'frame.html') else 'platform/' + name] = data
    files['platform/i18n/dictionaries.js'] = _module(_dictionaries(files, 'platform'))
    _write(stage / 'platform', files)


def application_files(root, stage, sources, *, custom=None):
    """Keep local paths intact for relative imports, CSS, preview and publication."""
    root = Path(root)
    declaration_data = declaration(sources)
    build_inventory(root, custom, declaration_data)
    registry = _json_file(sources, REGISTRY)
    files = _sdk(root)
    templates = {}
    for name, data in sources.items():
        if not name.startswith(('src/', 'public/')):
            continue
        if name in ('src/i18n/dictionaries.js', 'src/runtime/registry-data.js'):
            _invalid(name, 'reserved runtime data path')
        if name.endswith(('.ts', '.tsx', '.jsx')):
            _invalid(name, 'use native JavaScript modules with a .js extension')
        if name.endswith('.html'):
            templates[name] = data.decode('utf-8')
        elif Path(name).suffix in EXTENSIONS:
            files[name] = data
    if ENTRY not in files:
        _invalid(ENTRY, 'entry module missing')
    pages = registry['pages']
    dictionaries = _dictionaries(sources, 'src')
    titles = {lang: {p['id']: p.get('title') or phrases.get('app.' + p.get('title_key', '')) or p['id']
                     for p in pages} for lang, phrases in dictionaries.items()}
    files['src/i18n/dictionaries.js'] = _module(dictionaries)
    files['src/runtime/registry-data.js'] = (
        b'const data = JSON.parse(' + canonical(canonical({'pages': pages, 'templates': templates}).decode()) +
        b');\nexport const {pages, templates} = data;\n')
    files['page-titles.json'] = canonical({'format_version': 1, 'languages': titles})
    files['application.json'] = canonical({
        'format_version': 1, 'entry': ENTRY,
        'styles': [item if isinstance(item, str) else item['file'] for item in registry['styles']],
        'pages': [{'id': p['id'], 'title': titles.get('ru', {}).get(p['id'], p['id']),
                   **({'preview_parameter': p['preview_parameter']} if 'preview_parameter' in p else {})}
                  for p in pages],
    })
    _write(stage / 'files', files)
    return declaration_data
