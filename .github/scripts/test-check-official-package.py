#!/usr/bin/env python3
import importlib.util
from io import BytesIO
from pathlib import Path
import tarfile
import tempfile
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
