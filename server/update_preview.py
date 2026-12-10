"""Offline, read-only preview of the selected source and the normal Build workflow."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import incremental
import manager
import solo_world


def read_receipt(path):
    """An old or incomplete receipt cannot certify that a build is current."""
    try:
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            return {}
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def source_identity(data):
    if not isinstance(data, dict):
        return {}
    return {key: data[key][:1000] for key in ('origin', 'repository', 'ref', 'commit', 'snapshot_id')
            if isinstance(data.get(key), str) and data[key]}


def selection(input_dir):
    data = source_identity(read_receipt(input_dir / 'source-identity.json'))
    if not data:
        # Source imports made before acquisition receipts had a human-readable report.
        path = input_dir / 'source-report.txt'
        if path.is_file() and path.stat().st_size < 32768:
            lines = path.read_text(errors='replace').splitlines()
            origin = next((line[8:].strip()[:1000] for line in lines if line.startswith('Source: ')), '')
            if origin:
                data['origin'] = origin
                match = re.fullmatch(r'([\w.-]+/[\w.-]+) @ ([0-9a-f]{40})', origin)
                if match:
                    data.update(repository=match[1], commit=match[2])
    return data


def deployment(state, generation):
    if not isinstance(generation, str) or not re.fullmatch(r'[a-f0-9-]{36}', generation):
        return {}
    record = read_receipt(state / 'generations' / generation / 'deployment.json')
    return record if record.get('generation') == generation else {}


def describe(build, deployed=None):
    deployed = deployed or {}
    if not build and not deployed:
        return None
    source = source_identity(build.get('selected_source') or deployed.get('selected_source'))
    info = build.get('source')
    return dict(selected_source=source, build_id=build.get('build_id') or deployed.get('build_id'),
                generation=deployed.get('generation'), solo_world=build.get('solo_world', 0) if build else None,
                expected_client=deployed.get('expected_client') or (info.get('expected_client') if isinstance(info, dict) else None))


def same_selection(candidate, record):
    if not record or record.get('solo_world') != candidate['solo_world']:
        return False
    source = record['selected_source']
    if candidate.get('expected_client') != record.get('expected_client'):
        return False
    # ZIP names and branch names do not identify a source revision. A new
    # acquisition of the same pinned Git commit can have a different snapshot ID.
    if source.get('commit') and candidate.get('commit'):
        return (bool(re.fullmatch(r'[a-f0-9]{40}', source['commit'])) and
                source['commit'] == candidate['commit'] and bool(source.get('repository')) and
                source['repository'].lower() == candidate.get('repository', '').lower())
    return bool(source.get('snapshot_id')) and source['snapshot_id'] == candidate.get('snapshot_id')


def preview_workspace(state):
    directory = state / 'source-build/incremental'
    if not directory.exists() and not directory.is_symlink():
        return dict(state='missing', message='No saved compiler workspace. Step 2 will start a fresh build.')
    hook = Path(manager.__file__).with_name('android-build.cmake').resolve()
    root = directory / 'server'
    try:
        options = manager.build_options(root, hook) + manager.compiler_launcher_options(shutil.which('ccache'))
        key = incremental.configuration(root, options, hook)
        if incremental.workspace_mode(directory, key) == 'incremental' and (root / 'build/CMakeCache.txt').is_file():
            return dict(state='reusable', message='Step 2 can reuse the saved workspace. CMake determines which files need recompiling.')
        return dict(state='reset', message='The saved workspace is incomplete, interrupted, or its build configuration changed. Plan for a fresh compile.')
    except (OSError, ValueError):
        return dict(state='unknown', message='The saved build configuration could not be verified. Step 2 will check it again.')


def preview_patches(root):
    # Run the actual installer against a small disposable copy. Later patches
    # can depend on earlier changes, so independent git apply --check invocations
    # on the original source would give a different answer to Step 2.
    checked = []
    total = len(solo_world.PATCHES)
    try:
        paths = {Path('modules/init.txt'), Path('modules/module_utils.lua'),
                 Path('settings') / solo_world.settings.NAME}
        for name in solo_world.PATCHES:
            patch = (solo_world.ASSETS / 'patches' / name).read_text()
            for line in patch.splitlines():
                if line.startswith(('--- a/', '+++ b/')):
                    paths.add(Path(line[6:].split('\t')[0]))
        for name in solo_world.MODULES:
            module = root / 'modules' / name
            if module.is_symlink() or (root / 'modules').is_symlink():
                raise ValueError('Check the linked modules directory before building.')
            if module.is_dir():
                for item in module.rglob('*'):
                    if item.is_symlink():
                        raise ValueError('Check the linked file in modules/' + name + ' before building.')
                    if not item.is_dir():
                        paths.add(item.relative_to(root))
        with tempfile.TemporaryDirectory(prefix='lsb-update-preview-') as work:
            shadow = Path(work)
            for rel in sorted(paths):
                source = root / rel
                if not source.resolve().is_relative_to(root.resolve()):
                    raise ValueError('Source path leaves the selected folder: ' + rel.as_posix())
                if source.exists():
                    if not source.is_file():
                        raise ValueError('Expected a source file at ' + rel.as_posix())
                    target = shadow / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy(source, target)
            if (root / 'settings').is_dir():
                (shadow / 'settings').mkdir(exist_ok=True)
            try:
                solo_world.install(shadow, checked.append)
            except ValueError as exc:
                return dict(state='incompatible', total=total, checked=len(checked),
                            message=str(exc).replace(str(shadow) + '/', ''))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return dict(state='unavailable', total=total, checked=len(checked),
                    message='Could not complete the solo compatibility check: ' + str(exc))
    return dict(state='compatible', total=total, checked=len(checked),
                message=f'All {total} solo patches match the selected files. Existing managed modules and settings are compatible.')


def recommended_step(candidate, patches, active, built, staged, current):
    if not candidate:
        return 1, 'Select a server source in Step 1 to preview this update.'
    if patches['state'] == 'incompatible':
        return 1, 'Choose the supported solo source in Step 1 or turn off handheld solo features.'
    if patches['state'] == 'unavailable':
        return 1, 'Check the source and server tools, then refresh the preview.'
    if same_selection(candidate, active):
        return 0, 'The active deployment already matches the selected source and solo setting in its receipts.'
    if not same_selection(candidate, built) or not built.get('build_id'):
        return 2, 'Build the selected source in Step 2. Your active world stays available until you deploy.'
    if (staged and staged.get('build_id') == built['build_id'] and staged.get('generation') != current and
            staged.get('staged_from_generation') == current and not staged.get('stale_database')):
        if staged.get('state') == 'checked':
            return 5, 'The matching staged build and database passed Step 4. Review and deploy them in Step 5.'
        if staged.get('state') == 'staged':
            return 4, 'The matching build and database are staged. Check them in Step 4.'
    return 3, 'A matching successful build is available. Choose the database to stage in Step 3.'


def preview(input_dir, state, solo):
    current = read_receipt(state / 'active.json').get('current')
    active = deployment(state, current)
    build_dir = state / 'source-build'
    passed = read_receipt(build_dir / 'server/android-build.json')
    if not (build_dir / 'server').exists():
        passed = read_receipt(build_dir / 'previous/android-build.json')
    if passed.get('state') != 'passed' or passed.get('allocator') != 'jemalloc':
        passed = {}
    installed = describe(active.get('build') or {}, active)
    built = describe(passed)
    staged_id = read_receipt(state / 'staged.json').get('generation')
    staged = deployment(state, staged_id)
    selected = None
    patches = dict(state='unavailable' if solo else 'disabled', checked=0, total=len(solo_world.PATCHES),
                   message='Select a source to check the solo patches.' if solo else 'Handheld solo features are off.')
    try:
        root = manager.source_root(input_dir)
    except (ValueError, OSError):
        root = None
    if root:
        selected = selection(input_dir)
        selected['expected_client'] = manager.source_info(root)['expected_client']
        selected['solo_world'] = solo_world.FORMAT if solo else 0
        if solo:
            patches = preview_patches(root)
    step, reason = recommended_step(selected, patches, installed, built, staged, current)
    return dict(format=1, selected=selected, installed=installed, built=built,
                patches=patches, workspace=preview_workspace(state), next_step=step, reason=reason)


if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('--solo', action='store_true')
    print(json.dumps(preview(manager.INPUT, manager.STATE, cli.parse_args().solo)))
