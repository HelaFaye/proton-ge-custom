#!/usr/bin/env python3
"""Regression tests for GE-Proton's FEX telemetry config mapping."""

import ast
import os
from pathlib import Path
import unittest

PROTON = Path(__file__).resolve().parents[1] / "proton"


def load_mapping_helper():
    source = ast.parse(PROTON.read_text(encoding="utf-8"), filename=str(PROTON))
    helpers = [
        node for node in source.body
        if isinstance(node, ast.FunctionDef) and node.name == "apply_fex_telemetry_options"
    ]
    if len(helpers) != 1:
        raise AssertionError("expected exactly one apply_fex_telemetry_options helper")
    module = ast.Module(body=helpers, type_ignores=[])
    namespace = {"os": os}
    exec(compile(module, str(PROTON), "exec"), namespace)
    return namespace["apply_fex_telemetry_options"]


apply_options = load_mapping_helper()


class FexTelemetryOptionsTests(unittest.TestCase):
    def test_unset_options_preserve_fex_defaults(self):
        config = {"Config": {"TSOEnabled": "1"}}
        apply_options(config, {})
        self.assertEqual(config, {"Config": {"TSOEnabled": "1"}})

    def test_memory_access_opt_in_is_mapped(self):
        config = {"Config": {}}
        apply_options(config, {"PROTON_FEX_MEMORY_ACCESS_TELEMETRY": "1"})
        self.assertEqual(config["Config"]["EnableMemoryAccessTelemetry"], "1")

    def test_explicit_memory_access_opt_out_is_mapped(self):
        config = {"Config": {}}
        apply_options(config, {"PROTON_FEX_MEMORY_ACCESS_TELEMETRY": "0"})
        self.assertEqual(config["Config"]["EnableMemoryAccessTelemetry"], "0")

    def test_global_disable_is_preserved_with_memory_opt_in(self):
        config = {"Config": {}}
        apply_options(config, {
            "PROTON_FEX_MEMORY_ACCESS_TELEMETRY": "1",
            "PROTON_FEX_DISABLE_TELEMETRY": "1",
        })
        self.assertEqual(config["Config"]["EnableMemoryAccessTelemetry"], "1")
        self.assertEqual(config["Config"]["DisableTelemetry"], "1")

    def test_telemetry_directory_is_mapped(self):
        config = {"Config": {}}
        path = "/tmp/fex-telemetry"
        apply_options(config, {"PROTON_FEX_TELEMETRY_DIRECTORY": path})
        self.assertEqual(config["Config"]["TelemetryDirectory"], path)

    def test_non_boolean_values_are_rejected_without_partial_updates(self):
        for name in (
            "PROTON_FEX_MEMORY_ACCESS_TELEMETRY",
            "PROTON_FEX_DISABLE_TELEMETRY",
        ):
            with self.subTest(name=name):
                config = {"Config": {"TSOEnabled": "1"}}
                with self.assertRaises(ValueError):
                    apply_options(config, {
                        "PROTON_FEX_MEMORY_ACCESS_TELEMETRY": "1",
                        name: "true",
                    })
                self.assertEqual(config, {"Config": {"TSOEnabled": "1"}})

    def test_empty_or_relative_telemetry_directory_is_rejected(self):
        for path in ("", "relative/path"):
            with self.subTest(path=path):
                config = {"Config": {}}
                with self.assertRaises(ValueError):
                    apply_options(config, {"PROTON_FEX_TELEMETRY_DIRECTORY": path})
                self.assertEqual(config, {"Config": {}})


if __name__ == "__main__":
    unittest.main(verbosity=2)
