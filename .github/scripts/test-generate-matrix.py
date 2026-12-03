#!/usr/bin/env python3
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('generate-matrix.py').resolve()


class MatrixTests(unittest.TestCase):
    def test_compiled_and_generic_targets(self):
        recipes = {
            'go-app': "arch=('x86_64')\nbuild() { go build ./cmd/app; }\n",
            'rust-app': "arch=('x86_64')\nbuild() { cargo build --release; }\n",
            'maturin-app': "arch=('x86_64')\nbuild() { maturin build --release; }\n",
            'official-binary': "arch=('x86_64')\nsource=('app.pkg.tar.zst')\npackage() { bsdtar -xf app.pkg.tar.zst -C $pkgdir usr; }\n",
            'data': "arch=('any')\npackage() { install data; }\n",
        }
        with tempfile.TemporaryDirectory() as root:
            for name, recipe in recipes.items():
                directory = Path(root) / name
                directory.mkdir()
                (directory / 'PKGBUILD').write_text(recipe)
            result = subprocess.run(
                [sys.executable, str(SCRIPT), *recipes], cwd=root,
                check=True, capture_output=True, text=True,
            )
        matrix = json.loads(result.stdout)
        targets = {
            name: [(entry['target']['arch'], entry['target']['pkgcarch'], entry['target']['db'])
                   for entry in matrix if entry['package'] == name]
            for name in recipes
        }
        optimized = [('v3', 'x86_64_v3', 'tinhiem'), ('v4', 'x86_64_v4', 'tinhiem-v4')]
        self.assertEqual(targets['go-app'], optimized)
        self.assertEqual(targets['rust-app'], optimized)
        self.assertEqual(targets['maturin-app'], optimized)
        self.assertEqual(targets['official-binary'], [('generic', 'x86_64', 'tinhiem')])
        self.assertEqual(targets['data'], [('generic', 'any', 'tinhiem')])


if __name__ == '__main__':
    unittest.main()
