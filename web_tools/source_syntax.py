"""Advisory syntax feedback on saved Web files, using the installed parsers."""
from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path

from web_tools.editor_files import read_regular, source_name
from web_tools.package import MAX_BYTES, MAX_FILES
from web_tools.paths import CUSTOM_SOURCE_IGNORED
from web_tools.toolchain import resolve

SUFFIXES = {'.css', '.js', '.jsx', '.mjs', '.ts', '.tsx', '.json'}
PARSER = Path(__file__).resolve().parents[1] / 'web/source-syntax.mjs'


def file_stamps(custom):
    """A shell can write indirectly or fail after writing. Compare metadata only."""
    stamps = {}
    if custom.is_symlink():
        return stamps
    entries = 0
    for directory, children, files in os.walk(custom, followlinks=False):
        children[:] = [name for name in children if name not in CUSTOM_SOURCE_IGNORED]
        entries += len(children) + len(files)
        if entries > 2 * MAX_FILES:
            return None
        for name in files:
            path = Path(directory) / name
            if path.suffix not in SUFFIXES:
                continue
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                stamps[path] = (info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return stamps


def syntax_issues(root, changed):
    custom = root / 'custom_web'
    sources = {}
    remaining = MAX_BYTES
    for path in changed:
        path = Path(path)
        if path.suffix not in SUFFIXES or not path.is_relative_to(custom):
            continue
        try:
            name = source_name(path.relative_to(custom).as_posix())
            content = read_regular(custom, name, maximum=remaining)
            sources[name] = content.decode('utf-8')
            remaining -= len(content)
        except (OSError, ValueError):
            continue
    if not sources:
        return []

    try:
        node, _ = resolve(root)
        result = subprocess.run(
            [node, '--max-old-space-size=256', str(PARSER)], cwd=PARSER.parent,
            input=json.dumps(sources, ensure_ascii=False).encode('utf-8'),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=5,
            env={key: os.environ[key] for key in ('SystemRoot',) if key in os.environ},
        )
        return json.loads(result.stdout)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        # Syntax hints are optional. A saved edit keeps its original receipt.
        return []
