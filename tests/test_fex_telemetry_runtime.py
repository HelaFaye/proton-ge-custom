#!/usr/bin/env python3
"""Exercise Proton's FEX config mapping and the real ARM64 Wine/FEX guest path.

Runs the same small x86-64 Windows PE with memory telemetry disabled and
enabled, then verifies the enabled run writes structured FEX JSONL events.
This is a hosted ARM64 integration smoke, not a physical-device benchmark.
"""

import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import tempfile


FIXTURE_SOURCE = r"""
#include <stdint.h>

static volatile uint8_t slot8;
static volatile uint16_t slot16;
static volatile uint32_t slot32;
static volatile uint64_t slot64;

int main(void) {
    for (uint32_t i = 0; i < 512; ++i) {
        slot8 = (uint8_t)(slot8 + 1u);
        slot16 = (uint16_t)(slot16 + 2u);
        slot32 = slot32 + 3u;
        slot64 = slot64 + 4u;
    }

    return (slot8 == 0 &&
            slot16 == 1024 &&
            slot32 == 1536 &&
            slot64 == 2048) ? 0 : 42;
}
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def pe_machine(path):
    with path.open("rb") as image:
        require(image.read(2) == b"MZ", f"{path} is not a PE image (missing MZ)")
        image.seek(0x3C)
        pe_offset = struct.unpack("<I", image.read(4))[0]
        image.seek(pe_offset)
        require(image.read(4) == b"PE\0\0", f"{path} is not a PE image (missing PE signature)")
        return struct.unpack("<H", image.read(2))[0]


def run_proton_case(proton, dist, fixture, work, mode):
    case_root = work / mode
    compatdata = case_root / "compatdata"
    prefix = compatdata / "pfx"
    telemetry_dir = case_root / "telemetry"
    steam_dir = case_root / "steam"
    compatdata.mkdir(parents=True)
    telemetry_dir.mkdir(parents=True)
    steam_dir.mkdir(parents=True)

    default_prefix = dist / "share" / "default_pfx_arm64"
    require(default_prefix.is_dir(), f"Missing packaged ARM64 default prefix: {default_prefix}")
    shutil.copytree(default_prefix, prefix, symlinks=True)
    guest_executable = prefix / "drive_c" / "fex-telemetry-smoke.exe"
    guest_executable.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(fixture, guest_executable)

    env = os.environ.copy()
    for name in (
        "FEX_APP_CONFIG",
        "FEX_APP_CONFIG_LOCATION",
        "PROTON_LOG_DIR",
        "SteamAppId",
        "SteamGameId",
    ):
        env.pop(name, None)

    env.update({
        "STEAM_COMPAT_DATA_PATH": str(compatdata),
        "STEAM_COMPAT_INSTALL_PATH": str(case_root),
        "STEAM_COMPAT_CLIENT_INSTALL_PATH": str(steam_dir),
        "PROTON_FEX_MEMORY_ACCESS_TELEMETRY": mode == "enabled" and "1" or "0",
        "PROTON_FEX_DISABLE_TELEMETRY": "0",
        "PROTON_FEX_TELEMETRY_DIRECTORY": str(telemetry_dir),
        "PROTON_LOG": "0",
        "WINEDEBUG": "-all",
    })

    command = [
        sys.executable,
        str(proton),
        "runinprefix",
        r"C:\fex-telemetry-smoke.exe",
    ]
    result = subprocess.run(
        command,
        cwd=str(proton.parent),
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Proton runinprefix failed in {mode} mode (exit {result.returncode}).\n"
            f"stdout:\n{result.stdout[-8000:]}\nstderr:\n{result.stderr[-12000:]}"
        )

    config_path = compatdata / "proton-fex-config.json"
    require(config_path.is_file(), f"Proton did not create {config_path}")
    config = json.loads(config_path.read_text(encoding="utf-8"))["Config"]
    expected_enable = "1" if mode == "enabled" else "0"
    require(
        config.get("EnableMemoryAccessTelemetry") == expected_enable,
        f"Proton mapped EnableMemoryAccessTelemetry incorrectly: {config!r}",
    )
    require(config.get("DisableTelemetry") == "0", f"Proton global FEX kill switch mapping is wrong: {config!r}")
    require(
        config.get("TelemetryDirectory") == str(telemetry_dir),
        f"Proton mapped the telemetry directory incorrectly: {config!r}",
    )

    return result.returncode, telemetry_dir


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", type=Path, required=True, help="packaged Proton files/ directory")
    parser.add_argument("--work", type=Path, required=True, help="temporary smoke workspace")
    args = parser.parse_args()

    require(platform.machine() == "aarch64", f"Runtime smoke needs native ARM64, got {platform.machine()}")
    dist = args.dist.resolve()
    work = args.work.resolve()
    proton = dist.parent / "proton"
    require(proton.is_file(), f"Missing Proton launcher: {proton}")
    require((dist / "bin-arm64" / "wine").is_file(), "Missing packaged ARM64 Wine launcher")
    require((dist / "bin-arm64" / "wineserver").is_file(), "Missing packaged ARM64 wineserver")
    require((dist / "lib" / "wine" / "aarch64-windows").is_dir(), "Missing ARM64 Windows builtin DLLs")

    compiler = shutil.which("x86_64-w64-mingw32-gcc")
    require(compiler, "x86_64-w64-mingw32-gcc is required to build the no-dependency guest fixture")

    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fex-telemetry-smoke-", dir=work) as temporary:
        temporary_root = Path(temporary)
        source = temporary_root / "fixture.c"
        fixture = temporary_root / "fex-telemetry-smoke.exe"
        source.write_text(FIXTURE_SOURCE, encoding="utf-8")
        subprocess.run(
            [
                compiler,
                "-O0",
                "-g0",
                "-fno-stack-protector",
                "-static-libgcc",
                "-Wall",
                "-Wextra",
                "-o",
                str(fixture),
                str(source),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        machine = pe_machine(fixture)
        require(machine == 0x8664, f"Expected x86-64 PE machine 0x8664, got 0x{machine:04x}")

        baseline_rc, baseline_dir = run_proton_case(proton, dist, fixture, temporary_root, "disabled")
        telemetry_rc, telemetry_dir = run_proton_case(proton, dist, fixture, temporary_root, "enabled")
        require(baseline_rc == telemetry_rc == 0, "Telemetry changed the guest fixture's exit status")
        baseline_files = list(baseline_dir.glob("*.memory-access.jsonl"))
        require(not baseline_files, f"Telemetry-off run unexpectedly produced {baseline_files}")
        telemetry_files = sorted(telemetry_dir.glob("*.memory-access.jsonl"))
        require(telemetry_files, f"Telemetry-on run did not produce a memory-access JSONL file in {telemetry_dir}")

        lines = [
            json.loads(line)
            for telemetry_file in telemetry_files
            for line in telemetry_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        metadata = next((line for line in lines if line.get("type") == "metadata"), None)
        accesses = [line for line in lines if line.get("type") == "access"]
        summaries = [line for line in lines if line.get("type") == "summary"]
        summary = summaries[0] if summaries else None
        require(metadata and metadata.get("schema") == "fex-memory-access-jsonl-v1", "Missing FEX JSONL metadata header")
        require(metadata.get("backend") == "fex-aarch64-jit", f"Unexpected backend metadata: {metadata!r}")
        require(summary is not None, "Missing telemetry summary record")
        require(summary.get("events_written", 0) > 0, f"No memory access events were exported: {summary!r}")
        require(accesses, "Telemetry file has no access records")
        require(all(event.get("guest_isa") == "x86_64" for event in accesses), "Unexpected guest ISA in access records")
        widths = {event.get("size_bytes") for event in accesses}
        directions = {event.get("direction") for event in accesses}
        require({1, 2, 4, 8}.issubset(widths), f"Not all scalar widths observed: {sorted(widths)}")
        require({"read", "write"}.issubset(directions), f"Both read and write events were not observed: {directions}")
        require(summary.get("write_errors", 0) == 0, f"Telemetry exporter reported write errors: {summary!r}")

        print(f"Proton telemetry runtime smoke passed on native ARM64.")
        print(f"  Guest: x86-64 Windows PE, machine=0x{machine:04x}")
        print(f"  Telemetry-off/on exit codes: {baseline_rc}/{telemetry_rc}")
        print(f"  Access records: {len(accesses)}")
        print(f"  Widths: {sorted(widths)}")
        print(f"  Directions: {sorted(directions)}")
        print(f"  Output files: {[path.name for path in telemetry_files]}")
        print(f"  Export summaries: {summaries}")
        print("  Proven path: Proton env -> generated FEX_APP_CONFIG -> Wine ARM64EC FEXCore -> JSONL shutdown export")


if __name__ == "__main__":
    main()
