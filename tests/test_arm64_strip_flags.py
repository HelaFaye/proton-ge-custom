#!/usr/bin/env python3
"""Guard against passing linker-only strip flags to compiler feature probes."""

from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class Arm64StripFlagTests(unittest.TestCase):
    def test_early_strip_patch_uses_linker_flags_not_cflags(self):
        patch = (ROOT / ".github/patches/0001-build-strip-binaries-early.patch").read_text(
            encoding="utf-8"
        )
        self.assertIn("+LDFLAGS += -Wl,-s", patch)
        self.assertIn("-CFLAGS += -ggdb -ffunction-sections", patch)
        self.assertIn("+CFLAGS += -ffunction-sections", patch)
        self.assertNotIn("+CFLAGS += -s", patch)
        self.assertNotIn("-s -ffunction-sections", patch)

    def test_early_strip_patch_applies_to_the_candidate_makefile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".github/patches").mkdir(parents=True)
            (root / "Makefile.in").write_text(
                (ROOT / "Makefile.in").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            patch = root / ".github/patches/0001-build-strip-binaries-early.patch"
            patch.write_text(
                (ROOT / ".github/patches/0001-build-strip-binaries-early.patch").read_text(
                    encoding="utf-8"
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                ["patch", "-Np1", "-i", str(patch.relative_to(root))],
                cwd=root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            patched = (root / "Makefile.in").read_text(encoding="utf-8")
            self.assertIn("LDFLAGS += -Wl,-s", patched)
            self.assertIn("CFLAGS += -ffunction-sections -fdata-sections", patched)
            self.assertNotIn("CFLAGS += -ggdb -ffunction-sections", patched)
            self.assertNotIn("CFLAGS += -s", patched)

    def test_meson_rules_keep_compile_and_link_arguments_separate(self):
        rules = (ROOT / "make/rules-meson.mk").read_text(encoding="utf-8")
        c_args = next(line for line in rules.splitlines() if "c_args = [" in line)
        c_link_args = next(line for line in rules.splitlines() if "c_link_args = [" in line)
        self.assertIn("$(CFLAGS)", c_args)
        self.assertNotIn("$(LDFLAGS)", c_args)
        self.assertIn("$(LDFLAGS)", c_link_args)
        self.assertIn("$(MESON_STRIP_ARG)", rules)

    def test_arm64_atomic_preflight_covers_c99_and_strict_unused_arg_check(self):
        probe = (ROOT / "tests/probe_arm64_atomics.sh").read_text(encoding="utf-8")
        self.assertIn('for language_standard in c99 c11 gnu17', probe)
        self.assertIn("-Werror=unused-command-line-argument", probe)
        self.assertIn('probe_compiler aarch64-linux-gnu-gcc yes', probe)
        self.assertIn('[ "$language_standard" = "c99" ]', probe)


if __name__ == "__main__":
    unittest.main(verbosity=2)
