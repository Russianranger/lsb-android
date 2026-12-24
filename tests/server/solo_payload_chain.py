"""Install this release's solo payload over every source a player may select.

  python3 solo_payload_chain.py PRISTINE_SOURCE OLD_TOOLS [OLDER_TOOLS...]

PRISTINE_SOURCE is the pinned server source. OLD_TOOLS is the server folder of the
0.8.8 launcher and OLDER_TOOLS those of earlier ones. All of them stay unchanged. The
preview must predict every outcome before anything is written.
"""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parents[2] / 'server'
INSTALL = '''
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import manager, solo_world
manager.cancelled = lambda: None
solo_world.install(Path(sys.argv[2]))
manager.apply_source_patches(Path(sys.argv[2]))
'''


PREVIEW = '''
import json, sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from update_preview import preview_patches
print(json.dumps(preview_patches(Path(sys.argv[2]))))
'''


def install(tools, root):
    return subprocess.run([sys.executable, '-c', INSTALL, str(tools), str(root)], capture_output=True, text=True)


def predicted(root):
    """What Build → Preview update says about this source. It must not touch it."""
    before = files(root)
    result = subprocess.run([sys.executable, '-c', PREVIEW, str(TOOLS), str(root)], capture_output=True, text=True, check=True)
    assert files(root) == before, 'The preview changed the source'
    return json.loads(result.stdout)


def files(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file() and not path.is_symlink()}


def check(source, old_tools, *older_tools):
    original = files(source)
    with tempfile.TemporaryDirectory(prefix='lsb-payload-chain-') as work:
        work = Path(work)

        def copy(name):
            return Path(shutil.copytree(source, work / name, symlinks=True))

        def apply(tools, root):
            if tools == TOOLS:
                report = predicted(root)
                assert report['state'] == 'compatible' and report['checked'] == report['total'], report
            result = install(tools, root)
            assert result.returncode == 0, result.stderr[-3000:]
            return files(root)

        pristine = copy('pristine')
        expected = apply(TOOLS, pristine)
        assert expected != original
        assert apply(TOOLS, pristine) == expected, 'A second installation changed something'

        # A server exported by 0.8.8 carries that release's patches and modules.
        exported = copy('exported')
        previous = apply(old_tools, exported)
        assert previous != expected
        assert apply(TOOLS, exported) == expected, 'An exported 0.8.8 server ends differently'

        # A source that went through every earlier launcher on the way.
        for number, tools in enumerate(older_tools):
            travelled = copy(f'travelled-{number}')
            apply(tools, travelled)
            assert apply(TOOLS, travelled) == expected, f'An exported server from {tools} ends differently'
            stepwise = copy(f'stepwise-{number}')
            apply(tools, stepwise)
            apply(old_tools, stepwise)
            assert apply(TOOLS, stepwise) == expected, f'A server updated step by step from {tools} ends differently'

        # A checkout with Windows line endings in the managed modules is the same release.
        windows = copy('windows')
        apply(old_tools, windows)
        for path in (windows / 'modules/handheld_squad').rglob('*.lua'):
            path.write_bytes(path.read_bytes().replace(b'\n', b'\r\n'))
        assert apply(TOOLS, windows) == expected, 'Line endings were treated as an edit'

        # An edited managed file or patched source stops the installation before anything is written.
        refused = []
        for name, change in (('modules/handheld_squad/lua/squad.lua', '\n-- my own change\n'),
                             ('src/map/utils/battleutils.cpp', None)):
            edited = copy('edited-' + str(len(refused)))
            apply(old_tools, edited)
            target = edited / name
            text = target.read_text()
            if change:
                target.write_text(text + change)
            else:
                # Break the lines that the patch itself added.
                patch = (TOOLS / 'solo_world/patches/0013-mate-weapon-effects.patch').read_text()
                line = next(row[1:] for row in patch.splitlines() if row.startswith('-') and not row.startswith('---') and row[1:].strip())
                assert line in text, line
                target.write_text(text.replace(line, line + ' // my own change', 1))
            before = files(edited)
            report = predicted(edited)
            assert report['state'] == 'incompatible', report
            result = install(TOOLS, edited)
            assert result.returncode != 0, name + ' was overwritten'
            after = files(edited)
            assert after[name] == before[name], name + ' was changed'
            message = result.stderr.strip().splitlines()[-1].removeprefix('ValueError: ')
            assert report['message'] == message, (report['message'], message)
            refused.append(message)
    assert files(source) == original
    return dict(state='passed', files=len(expected), older_exports=len(older_tools), refused=refused)


if __name__ == '__main__':
    print(json.dumps(check(*map(Path, sys.argv[1:]))))
