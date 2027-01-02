#!/usr/bin/env python3
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parents[2]


def sync_script():
    lines = (ROOT / '.github/workflows/sync-aur.yml').read_text().splitlines()
    start = lines.index('        id: sync')
    start = lines.index('        run: |', start) + 1
    end = start
    while end < len(lines) and (not lines[end].strip() or lines[end].startswith('          ')):
        end += 1
    return textwrap.dedent('\n'.join(lines[start:end]))


class ManualUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.work = self.root / 'work'
        self.work.mkdir()
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.output = self.root / 'output'
        self.calls = self.root / 'calls'
        scripts = self.work / '.github/scripts'
        scripts.mkdir(parents=True)
        shutil.copy(ROOT / '.github/scripts/update-checksums.py', scripts)
        self.command('git', '[[ "$1" == clone ]] || exit 90\nmkdir -p "${@: -1}"\n')
        self.command('gh', 'printf "%s\\n" "$*" >> "$CALLS"\nprintf "v2.0\\n"\n')
        self.packages = []

    def command(self, name, body):
        path = self.bin / name
        path.write_text('#!/bin/bash\nset -eu\n' + body)
        path.chmod(0o755)

    def package(self, name, pin='', version='1.0'):
        directory = self.work / name
        directory.mkdir()
        recipe = directory / 'PKGBUILD'
        recipe.write_text(f'pkgname={name}\npkgver={version}\npkgrel=7\n{pin}\n'
                          f'url="https://github.com/fixture/{name}"\n'
                          "source=('payload')\nsha256sums=('stale-checksum')\n")
        (directory / 'payload').write_text('fixture payload\n')
        self.packages.append(name)
        return recipe

    def run_sync(self):
        (self.work / 'packages.txt').write_text(''.join(f'local:{p}\n' for p in self.packages))
        script = sync_script()
        for name in ('sync-status', 'aur-clone', 'sync-logs', 'cachyos-pkgbuilds'):
            script = script.replace(f'/tmp/{name}', str(self.root / name))
        result = subprocess.run(['bash', '-c', script], cwd=self.work,
                                env={**os.environ, 'PATH': f'{self.bin}:{os.environ["PATH"]}',
                                     'CALLS': str(self.calls), 'GITHUB_OUTPUT': str(self.output),
                                     'GITHUB_STEP_SUMMARY': str(self.root / 'summary')},
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        outputs = dict(line.split('=', 1) for line in self.output.read_text().splitlines())
        self.assertEqual(outputs['failed'], '')
        self.assertEqual(outputs['removed'], '')
        return 'synced=' + outputs['synced'], self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_pinned_package_keeps_recipe_and_never_queries_upstream(self):
        recipe = self.package('pinned', '_manual_update=true')
        before = recipe.read_bytes()
        output, calls = self.run_sync()
        self.assertEqual(recipe.read_bytes(), before)
        self.assertEqual(calls, [])
        self.assertEqual(output, 'synced=')

    def test_unpinned_package_updates_version_release_and_checksums(self):
        recipe = self.package('automatic')
        output, calls = self.run_sync()
        self.assertIn('pkgver=2.0\npkgrel=1\n', recipe.read_text())
        self.assertIn('565b24bc77ebeee74f70f6c608e099956666c3589ed85146fcea7e77d9f25356', recipe.read_text())
        self.assertEqual(calls, ['api repos/fixture/automatic/releases/latest --jq .tag_name'])
        self.assertEqual(output, 'synced=automatic')

    def test_equal_latest_preserves_recipe_and_checksums(self):
        recipe = self.package('current', version='2.0')
        before = recipe.read_bytes()
        output, calls = self.run_sync()
        self.assertEqual(recipe.read_bytes(), before)
        self.assertEqual(len(calls), 1)
        self.assertEqual(output, 'synced=')

    def test_pin_does_not_abort_other_local_packages(self):
        pinned = self.package('pinned', '_manual_update=true')
        before = pinned.read_bytes()
        automatic = self.package('automatic')
        output, calls = self.run_sync()
        self.assertEqual(pinned.read_bytes(), before)
        self.assertIn('pkgver=2.0\npkgrel=1\n', automatic.read_text())
        self.assertEqual(output, 'synced=automatic')
        self.assertEqual(calls, ['api repos/fixture/automatic/releases/latest --jq .tag_name'])

    def test_indented_pin_with_comment_is_respected(self):
        recipe = self.package('pinned', '  _manual_update=true  # rebase required')
        before = recipe.read_bytes()
        output, calls = self.run_sync()
        self.assertEqual(recipe.read_bytes(), before)
        self.assertEqual((output, calls), ('synced=', []))

    def test_false_or_commented_pin_does_not_disable_updates(self):
        self.package('falsepin', '_manual_update=false')
        self.package('commented', '# _manual_update=true')
        output, calls = self.run_sync()
        self.assertEqual(set(output.removeprefix('synced=').split()), {'falsepin', 'commented'})
        self.assertEqual(len(calls), 2)
        for name in self.packages:
            self.assertIn('pkgver=2.0\npkgrel=1\n', (self.work / name / 'PKGBUILD').read_text())


if __name__ == '__main__':
    unittest.main()
