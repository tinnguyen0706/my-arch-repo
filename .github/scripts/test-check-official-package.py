#!/usr/bin/env python3
import importlib.util
from io import BytesIO
import fnmatch
from pathlib import Path
import tarfile
import subprocess
import tempfile
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('official_package', ROOT / 'check-official-package.py')
official_package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(official_package)
updater_spec = importlib.util.spec_from_file_location('checksum_updater', ROOT / 'update-checksums.py')
checksum_updater = importlib.util.module_from_spec(updater_spec)
updater_spec.loader.exec_module(checksum_updater)


class OfficialPackageTests(unittest.TestCase):
    def test_local_package_config_exposes_github_and_official_repositories(self):
        pkgbuild = (ROOT.parents[1] / 'net-merge' / 'PKGBUILD').read_text()
        self.assertRegex(pkgbuild, r'(?m)^url="https://github\.com/net-merge/net-merge"$', msg='PKGBUILD URL must be discoverable by local-package sync')
        self.assertIn('_official_repo="https://pkg.net-merge.org/arch/x86_64"', pkgbuild)

    def test_local_pkgrel_is_above_official_pkgrel(self):
        pkgbuild = (ROOT.parents[1] / 'net-merge' / 'PKGBUILD').read_text()
        fields = dict(line.split('=', 1) for line in pkgbuild.splitlines() if '=' in line and line.split('=', 1)[0] in {'pkgrel', '_upstream_pkgrel'})
        self.assertGreater(int(fields['pkgrel']), int(fields['_upstream_pkgrel']))

    def test_source_archives_are_not_mistaken_for_built_packages(self):
        package_dir = ROOT.parents[1] / 'net-merge'
        result = subprocess.run(
            ['bash', '-ec', 'source PKGBUILD; printf "%s\\n" "${source[@]}"'],
            cwd=package_dir, check=True, capture_output=True, text=True,
        )
        for source in result.stdout.splitlines():
            filename = source.split('::')[0].rsplit('/', 1)[-1]
            self.assertFalse(fnmatch.fnmatch(filename, '*.pkg.tar.zst'), filename)

    def test_sync_keeps_local_release_above_upstream_and_previous_build(self):
        workflow = (ROOT.parents[1] / '.github/workflows/sync-aur.yml').read_text()
        start = workflow.index('                  if [[ -n "$official_repo" ]]; then')
        end = workflow.index('                  if [[ "$pkg_changed" == "true" ]]; then', start)
        script = (
            'official_repo=https://example.invalid; pkg=$1; TEST_OFFICIAL_UPDATE=$2\n'
            'python3() { printf "%s\\n" "$TEST_OFFICIAL_UPDATE"; }\n'
            + textwrap.dedent(workflow[start:end])
        )
        cases = [
            ('0.4.2', 2, 1, '0.4.3', 1, 2),
            ('0.4.2', 9, 1, '0.4.3', 4, 5),
            ('0.4.3', 2, 1, '0.4.3', 2, 3),
            ('0.4.3', 7, 1, '0.4.3', 2, 8),
            ('0.4.3', 2, 1, '0.4.3', 5, 6),
        ]
        for version, release, upstream, new_version, new_upstream, expected in cases:
            with self.subTest(version=version, release=release, new_upstream=new_upstream):
                with tempfile.TemporaryDirectory() as directory:
                    pkgbuild = Path(directory) / 'PKGBUILD'
                    pkgbuild.write_text(
                        f'pkgver={version}\npkgrel={release}\n_upstream_pkgrel={upstream}\n'
                    )
                    subprocess.run(
                        ['bash', '-eu', '-c', script, 'sync-test', directory,
                         f'{new_version}\t{new_upstream}'],
                        check=True, capture_output=True, text=True,
                    )
                    self.assertEqual(
                        pkgbuild.read_text(),
                        f'pkgver={new_version}\npkgrel={expected}\n_upstream_pkgrel={new_upstream}\n',
                    )

    def test_reads_exact_package_version_from_repository_database(self):
        database = BytesIO()
        with tarfile.open(fileobj=database, mode='w:gz') as archive:
            for name, version in [('other', '2.0-1'), ('net-merge', '0.4.2-3')]:
                body = f'%NAME%\n{name}\n\n%VERSION%\n{version}\n'.encode()
                member = tarfile.TarInfo(f'{name}-{version}/desc')
                member.size = len(body)
                archive.addfile(member, BytesIO(body))
        self.assertEqual(
            official_package.repository_package_version(database.getvalue(), 'net-merge'),
            '0.4.2-3',
        )

    def test_reports_any_official_version_or_pkgrel_change(self):
        check = official_package.official_update
        self.assertEqual(check('0.4.2', 1, '0.4.2-2'), ('0.4.2', 2))
        self.assertEqual(check('0.4.2', 1, '0.4.3-1'), ('0.4.3', 1))
        self.assertIsNone(check('0.4.2', 1, '0.4.2-1'))
        self.assertIsNone(check('0.4.2', 1, '0.4.2-1.1'))

    def test_refreshes_pkgbuild_fields_in_srcinfo(self):
        update = checksum_updater.refresh_srcinfo
        with tempfile.TemporaryDirectory() as directory:
            srcinfo = Path(directory) / '.SRCINFO'
            srcinfo.write_text(
                'pkgbase = net-merge\n\tpkgver = 0.4.2\n\tpkgrel = 2\n'
                '\tsource = archive.pkg.tar.zst\n\tsha256sums = old\n\n'
                'pkgname = net-merge\n'
            )
            self.assertTrue(update(directory, '0.4.2', '3', ['archive2.pkg.tar.zst'], ['new']))
            self.assertIn('\tpkgrel = 3\n', srcinfo.read_text())
            self.assertIn('\tsource = archive2.pkg.tar.zst\n', srcinfo.read_text())
            self.assertIn('\tsha256sums = new\n', srcinfo.read_text())

    def test_checksum_refresh_updates_srcinfo_too(self):
        import hashlib
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = b'updated official package'
            (root / 'payload.tar').write_bytes(payload)
            (root / 'PKGBUILD').write_text(
                "pkgname=sample\npkgver=1.0\npkgrel=3\n"
                "source=('payload.tar')\nsha256sums=('old')\n"
            )
            (root / '.SRCINFO').write_text(
                'pkgbase = sample\n\tpkgver = 1.0\n\tpkgrel = 2\n'
                '\tsource = payload.tar\n\tsha256sums = old\n\n'
                'pkgname = sample\n'
            )

            checksum_updater.update_pkgbuild_checksums(directory)

            digest = hashlib.sha256(payload).hexdigest()
            self.assertIn(digest, (root / 'PKGBUILD').read_text())
            self.assertIn(f'\tsha256sums = {digest}\n', (root / '.SRCINFO').read_text())
            self.assertIn('\tpkgrel = 3\n', (root / '.SRCINFO').read_text())


if __name__ == '__main__':
    unittest.main()
