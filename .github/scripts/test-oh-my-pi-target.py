#!/usr/bin/env python3
import os
from pathlib import Path
import resource
import subprocess
import tempfile
import unittest

RECIPE = Path(__file__).resolve().parents[2] / "oh-my-pi/PKGBUILD"
PROBE = r"""
#include <stdio.h>
#include <stdlib.h>
#ifdef TARGET_V4
#include <immintrin.h>
#endif
int main(int argc, char **argv) {
    int value = atoi(argv[1]);
#ifdef TARGET_V4
    __m512i lanes = _mm512_set1_epi32(value);
    __asm__ volatile("vpaddd %0, %0, %0" : "+v"(lanes));
    value = _mm_cvtsi128_si32(_mm512_castsi512_si128(lanes));
#else
    value *= 2;
#endif
    printf("%d\n", value);
    return argc > 2 ? atoi(argv[2]) : 0;
}
"""


class TargetExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        root = Path(temporary.name)
        source = root / "probe.c"
        source.write_text(PROBE)
        cls.probes = {}
        for cpu in ("v3", "v4"):
            probe = root / cpu
            flags = ["-DTARGET_V4", "-mavx512f"] if cpu == "v4" else []
            subprocess.run(["cc", "-O2", *flags, str(source), "-o", str(probe)], check=True)
            cls.probes[cpu] = str(probe)

    def run_target(self, cpu, arguments, status=0):
        result = subprocess.run(
            ["bash", "-euc", 'source "$1"; shift; _run_target "$@"',
             "--", str(RECIPE), *arguments],
            env={**os.environ, "RUSTFLAGS": f"-C target-cpu=x86-64-{cpu}"},
            cwd=Path(self.probes[cpu]).parent,
            capture_output=True, text=True,
            preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_CORE, (0, 0)),
        )
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertEqual(result.stdout, "42\n")

    def test_v3_native_execution(self):
        self.run_target("v3", [self.probes["v3"], "21"])

    def test_v4_avx512_execution(self):
        self.run_target("v4", [self.probes["v4"], "21"])

    def test_v4_exec_child(self):
        self.run_target("v4", ["/usr/bin/env", self.probes["v4"], "21"])

    def test_failure_status_is_preserved(self):
        for cpu in ("v3", "v4"):
            with self.subTest(cpu=cpu):
                self.run_target(cpu, [self.probes[cpu], "21", "37"], status=37)


if __name__ == "__main__":
    unittest.main()
