#!/usr/bin/env python3
"""Explicit, local-only compatibility trial with an external 3DS runtime.
This tool does not claim that a successful launch means gameplay works.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time
import tempfile
from tools import backend3ds as backend

WINDOWS_HOST_FILES = ("picanative_engine.dll", "webgpu_dawn.dll", "dxcompiler.dll",
                      "dxil.dll", "SDL3.dll", "pn_shaders.exe")


def check_windows_bundle(host: Path) -> None:
    """Check files named by the pinned CTRNative CMake build, not DLL ABI compatibility."""
    missing = [name for name in WINDOWS_HOST_FILES
               if not (host.parent / name).is_file()
               or not (host.parent / name).stat().st_size]
    if missing:
        raise backend.BackendError("incomplete CTRNative graphics/audio host bundle: " + ", ".join(missing))


def run_trial(args) -> int:
    if not args.confirm_local:
        raise backend.BackendError("explicit --confirm-local required for an authorized local input")
    if args.operation not in ("build", "run"):
        raise backend.BackendError("trial operation must be build or run")
    report_path = backend.outside_repository(Path(args.report), "trial report")
    if report_path.exists():
        raise backend.BackendError("report already exists; choose a new report path")
    if report_path.suffix.lower() != ".json":
        raise backend.BackendError("report path must end in .json")
    plan = backend.make_plan(args)
    if not plan["supported_host"]:
        raise backend.BackendError("trial provider is not supported on this host")
    if args.provider == "ctrnative":
        check_windows_bundle(backend.tool(args.host_exe, "ctrnative"))
    report = {
        "schema": 1,
        "backend": plan["provider"],
        "host": plan["host"],
        "upstream_revision": plan["revision"],
        "recompiler_revision": plan.get("recompiler_revision"),
        "input_format": plan["input_format"],
        "phase": plan["action"],
        "native_execution": "unverified",
        "gameplay": "not_verified",
        "note": "Local launch result only; inspect runtime diagnostics and verify gameplay manually. No upload.",
    }
    # Create the report exclusively before launching; avoid clobbering the input
    # or other files and leave an interrupted marker if the process is stopped.
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("x", encoding="utf-8") as file:
        json.dump({**report, "state": "started"}, file, indent=2)
    started = time.monotonic()
    rc = 2
    try:
        rc = backend.execute(plan)
        report.update(state="exited", exit_code=rc)
    except (backend.BackendError, OSError, ValueError) as error:
        report.update(state="failed", error_type=type(error).__name__)
        print(f"trial: {error}", file=sys.stderr)
    except KeyboardInterrupt:
        report["state"] = "interrupted"
        rc = 130
    finally:
        report["elapsed_seconds"] = round(time.monotonic()-started, 3)
        with tempfile.NamedTemporaryFile(mode="w", dir=report_path.parent, delete=False,
                                         encoding="utf-8", prefix=".dsn-trial-") as out:
            temporary = Path(out.name)
            json.dump(report, out, indent=2)
        try:
            os.replace(temporary, report_path)
        finally:
            if temporary.exists():
                temporary.unlink()
    return rc


def main(argv=None) -> int:
    parser = backend.parser()
    parser.description = __doc__
    parser.add_argument("--confirm-local", action="store_true",
                        help="Confirm authorized input; no image or generated data is uploaded")
    parser.add_argument("--report", required=True, help="New local JSON result file outside this repository")
    args = parser.parse_args(argv)
    try:
        return run_trial(args)
    except (backend.BackendError, OSError, ValueError) as error:
        print(f"trial: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
