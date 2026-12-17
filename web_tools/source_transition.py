"""One-time conversion of the unreleased overlay format to ordinary project files."""
from __future__ import annotations

import json
import re
import shutil
import uuid

from web_tools.editor_files import read_regular, scan_sources
from web_tools.paths import atomic_write, canonical, local_path
from web_tools.source_tree import archive_bytes, fingerprint, replace_tree, template, read_archive


def materialize(root, *, overlay=None):
    """Called under installation lock; keep evidence and all task source archives."""
    folder = local_path(root, 'custom_web')
    before = scan_sources(folder)
    runtime = local_path(root, 'web_runtime')
    marker = runtime / 'source-transition.json'
    if not marker.exists():
        backup_id = 'web-' + uuid.uuid4().hex
        atomic_write(local_path(root, 'backup/' + backup_id + '.zip'), archive_bytes(before))
        after = template(root)
        atomic_write(runtime / 'source-transition-after.zip', archive_bytes(after))
        atomic_write(marker, canonical({'backup_id': backup_id}))
    else:
        record = json.loads(read_regular(runtime, marker.name))
        if not re.fullmatch(r'web-[a-f0-9]{32}', record['backup_id']):
            raise ValueError('invalid source transition metadata')
        before = read_archive(read_regular(root / 'backup', record['backup_id'] + '.zip'))
        after = read_archive(read_regular(runtime, 'source-transition-after.zip'))
        actual = scan_sources(folder)
        if any(actual.get(name) not in (before.get(name), after.get(name))
               for name in set(actual) | set(before) | set(after)):
            raise ValueError('working files changed during source transition')
    published_sources = [before, *([overlay] if overlay is not None else [])]
    tasks = runtime / 'editor_tasks'
    obsolete_trees = []
    if tasks.exists():
        for task in tasks.iterdir():
            old = task / 'editor/custom_web'
            if re.fullmatch(r'[a-f0-9]{32}', task.name) and old.is_dir() and not old.is_symlink():
                draft = scan_sources(old)
                published_sources.append(draft)
                baseline = task / 'editor/baseline'
                if baseline.exists():
                    published_sources.append(scan_sources(baseline))
                content = draft
                archive = local_path(root, 'backup/web-' + task.name + '.zip')
                state_path = task / 'editor/state.json'
                old_state = json.loads(state_path.read_bytes()) if state_path.exists() else {}
                if old_state.get('format_version') == 2 and archive.exists():
                    content = read_archive(read_regular(archive.parent, archive.name))
                else:
                    atomic_write(archive, archive_bytes(content))
                from web_tools.build import source_version
                atomic_write(task / 'editor/state.json', canonical({
                    'format_version': 2,
                    'source_revision': {'base': source_version(root, include_commit=False)[0], 'custom': fingerprint(after)},
                    'backup': {'created': True, 'id': 'web-' + task.name, 'path': str(archive), 'source_hash': fingerprint(content)},
                }))
                for name in ('candidate.json', 'publication.json'):
                    (task / 'editor' / name).unlink(missing_ok=True)
                for name in ('custom_web', 'baseline'):
                    obsolete = local_path(task, 'editor/' + name)
                    if obsolete.exists():
                        obsolete_trees.append(obsolete)
    # Finish the old archive journal without synthesizing removed editor modules.
    # Preserve old overlays in the archives above and seed a native working tree.
    after = template(root)
    replace_tree(folder, after)
    from web_tools.source_tree import inventory, STATE
    atomic_write(runtime / STATE, canonical({'format_version': 1, 'template_version': fingerprint(after),
                                             'template': inventory(after)}))
    from web_tools.publication import read_pointer
    selected = read_pointer(runtime)['current']
    if selected:
        publication = local_path(runtime, 'publications/' + selected)
        proof_path = publication / 'source.json'
        if proof_path.exists():
            proof = json.loads(read_regular(publication, 'source.json'))
            for candidate in published_sources:
                if not (publication / 'sources.zip').exists() and proof.get('custom_fingerprint') == fingerprint(candidate):
                    atomic_write(publication / 'sources.zip', archive_bytes(candidate))
                    break
            if proof.get('custom_fingerprint') is None and proof.get('customization_version') == 'base':
                from web_tools.build import source_version
                if proof.get('base_build_id') == source_version(root)[0]:
                    atomic_write(publication / 'sources.zip', archive_bytes(template(root)))
    legacy_journal = runtime / 'editor-activation.json'
    if legacy_journal.exists():
        journal = json.loads(read_regular(runtime, legacy_journal.name))
        if journal.get('format_version') == 1:
            atomic_write(legacy_journal, canonical({**journal, 'completed_source_hash': fingerprint(after)}))
    # All recovery material and the current publication snapshot are durable
    # before any obsolete task tree is removed.
    for obsolete in obsolete_trees:
        shutil.rmtree(obsolete)
    marker.unlink()
    (runtime / 'source-transition-after.zip').unlink(missing_ok=True)


def recover_legacy(root, journal):
    """Finish the single old write-ahead operation before removing its editor trees."""
    from web_tools.publication import read_pointer
    runtime = root / 'web_runtime'
    if (journal.get('format_version') != 1 or not re.fullmatch(r'[a-f0-9]{32}', journal.get('task_id', ''))
            or journal.get('operation') not in {'publish', 'rollback'}):
        raise ValueError('invalid legacy publication recovery metadata')
    pointer = read_pointer(runtime)
    if pointer not in (journal['before'], journal['after']):
        raise ValueError('another publication followed the legacy interrupted operation')
    if (runtime / 'source-transition.json').exists():
        materialize(root)
        (runtime / 'editor-activation.json').unlink()
        return
    if journal.get('completed_source_hash'):
        if fingerprint(scan_sources(root / 'custom_web')) != journal['completed_source_hash']:
            raise ValueError('sources changed after legacy recovery')
        (runtime / 'editor-activation.json').unlink()
        return
    task = local_path(runtime, 'editor_tasks/' + journal['task_id'] + '/editor')
    baseline = scan_sources(task / 'baseline') if (task / 'baseline').exists() else {}
    draft = scan_sources(task / 'custom_web')
    before, after = (baseline, draft) if journal['operation'] == 'publish' else (draft, baseline)
    folder = local_path(root, 'custom_web', directory=True)
    current = scan_sources(folder)
    if any(current.get(name) not in (before.get(name), after.get(name))
           for name in set(current) | set(before) | set(after)):
        raise ValueError('sources changed outside the legacy interrupted operation')
    materialize(root, overlay=after if pointer == journal['after'] else before)
    (runtime / 'editor-activation.json').unlink()
