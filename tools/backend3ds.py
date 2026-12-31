#!/usr/bin/env python3
"""Local-only adapter for two external 3DS recompilation toolchains."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PINS = {
    "ctrnative": {
        "repo": "https://github.com/zeranemesis/ctrnative",
        "revision": "d6b0851c7017493b4139fcfd7fa0f98da4c9349e",
        "script": "tools/ctrn.py",
        "hosts": ("Windows",),
        "license": "MIT",
    },
    "nathsou": {
        "repo": "https://github.com/nathsou/3dsrecomp",
        "revision": "1649de2175fb5a83994917f8a9d78e44d27edbd9",
        "script": "tools/port.py",
        "hosts": ("Linux",),
        "license": "EUPL-1.2",
    },
}
CTRN_RECOMP_REV = "f12caa7361279225a78737e27f88e6dc3e505d1e"


class BackendError(Exception):
    pass


def tool(path: str, label: str) -> Path:
    candidate = shutil.which(path)
    if candidate is None:
        p = Path(path).expanduser()
        if not p.is_file():
            raise BackendError(f"{label} not found: {path}")
        candidate = str(p)
    p = Path(candidate).resolve(strict=True)
    if not p.is_file():
        raise BackendError(f"{label} is not a file: {p}")
    # On POSIX fail early when a program is not executable. Python scripts are
    # passed to sys.executable separately.
    if os.name != "nt" and not os.access(p, os.X_OK):
        raise BackendError(f"{label} is not executable: {p}")
    return p


def outside_repository(path: Path, label: str) -> Path:
    p = path.expanduser().resolve()
    if p == ROOT or ROOT in p.parents:
        raise BackendError(f"{label} must be outside the DualScreen Native source tree")
    return p


def read_exact(f, offset: int, length: int, size: int) -> bytes:
    if offset < 0 or length < 0 or offset > size or length > size - offset:
        raise BackendError("truncated or out-of-range container header")
    f.seek(offset)
    data = f.read(length)
    if len(data) != length:
        raise BackendError("truncated container header")
    return data


def inspect_cia(f, size: int) -> tuple[int, int, dict]:
    offset, length, info, _ = cia_layout(f, size)
    return offset, length, info


def cia_layout(f, size: int) -> tuple[int, int, dict, int]:
    """Read the CIA envelope and first TMD record, matching the pinned backend.
    No ticket keys, signature checks, decryption or extraction are performed.
    """
    h = read_exact(f, 0, 0x20, size)
    header, kind, version, cert, ticket, tmd, meta, total = struct.unpack("<IHHIIIIQ", h)
    if header < 0x2020 or header > size or kind != 0 or version != 0:
        raise BackendError("invalid or unsupported CIA header")
    if not read_exact(f, 0x20, 1, size)[0] & 0x80:
        raise BackendError("CIA program content (index 0) is not present")
    def align(n):
        return (n + 63) & ~63
    ticket_off = align(header) + align(cert)
    tmd_off = ticket_off + align(ticket)
    offset = tmd_off + align(tmd)
    if not ticket or not tmd or offset > size or total > size - offset:
        raise BackendError("invalid CIA section bounds")
    # The upstream reads both signature envelopes even for plaintext content.
    sig_sizes = {0x10000: 0x240, 0x10001: 0x140, 0x10002: 0x80,
                 0x10003: 0x240, 0x10004: 0x140, 0x10005: 0x80}
    def sig_size(start, length):
        if length < 4:
            raise BackendError("truncated CIA signature envelope")
        sig = struct.unpack(">I", read_exact(f, start, 4, size))[0]
        if sig not in sig_sizes or sig_sizes[sig] > length:
            raise BackendError("invalid CIA signature envelope")
        return sig_sizes[sig]
    ticket_sig = sig_size(ticket_off, ticket)
    if ticket < ticket_sig + 0xB2:
        raise BackendError("truncated CIA ticket")
    sig = sig_size(tmd_off, tmd)
    record = 0xC4 + 64 * 36
    if tmd < sig + record + 0x30:
        raise BackendError("truncated CIA TMD")
    body = tmd_off + sig
    title_id = struct.unpack(">Q", read_exact(f, body + 0x4C, 8, size))[0]
    count = struct.unpack(">H", read_exact(f, body + 0x9E, 2, size))[0]
    if not count or sig + record + count * 0x30 > tmd:
        raise BackendError("invalid CIA TMD content table")
    _, index, flags, length = struct.unpack(">IHHQ", read_exact(f, body + record, 16, size))
    if index != 0:
        raise BackendError("CIA first TMD content is not program index 0")
    if not 512 <= length <= total:
        raise BackendError("invalid CIA program content size")
    if meta and (align(offset + total) > size or meta > size - align(offset + total)):
        raise BackendError("invalid CIA metadata bounds")
    return offset, length, {"cia_title_id": f"{title_id:016X}",
                            "cia_content_count": count, "cia_content_index": index,
                            "cia_content_encrypted": bool(flags & 1)}, body


def exheader_status(f, h: bytes, offset: int, declared: int) -> str:
    """Compare only the standard ExHeader region as stored, within the NCCH."""
    length = struct.unpack_from("<I", h, 0x180)[0]
    if length == 0:
        return "absent"
    if length != 0x400:
        return "unsupported_size"
    # The caller already checked that the declared NCCH fits the container.
    # Bytes of a following CIA content or NCSD partition must never count.
    if 0x200 + length > declared:
        return "out_of_bounds"
    expected = h[0x160:0x180]
    if not any(expected):
        return "missing_hash"
    data = read_exact(f, offset + 0x200, length, offset + declared)
    return "match" if hashlib.sha256(data).digest() == expected else "mismatch"


def inspect_image(path: Path, provider: str | None = None) -> dict:
    """Read only bounded container headers; no keys, extraction or full hash."""
    suffix = path.suffix.lower()
    if suffix not in {".3ds", ".cci", ".cxi", ".3dsx", ".cia"}:
        raise BackendError("expected a local .3ds/.cci/.cxi (or .cia/.3dsx for nathsou)")
    if not path.is_file():
        raise BackendError("input must be a regular local file")
    note = ("Header inspection only. ExHeader SHA-256 checks stored bytes when available. "
            "It cannot establish encryption, authenticity or whole-image integrity.")
    with path.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        if suffix == ".3dsx":
            if provider is not None and provider != "nathsou":
                raise BackendError("3DSX homebrew is currently routed only to nathsou")
            h = read_exact(f, 0, 32, size)
            if h[:4] != b"3DSX":
                raise BackendError("invalid 3DSX signature")
            header_size = struct.unpack_from("<H", h, 4)[0]
            if not 32 <= header_size <= size:
                raise BackendError("invalid 3DSX header size")
            return {"input_format": "3DSX", "size_bytes": size, "header_valid": True,
                    "exheader_status": "not_applicable",
                    "encryption": "not_applicable", "ncch_flags": None,
                    "program_id": None, "ready_for_attempt": True, "note": note}
        extra = {}
        offset, count = 0, size
        if suffix == ".cia":
            if provider is not None and provider != "nathsou":
                raise BackendError("CIA is currently routed only to nathsou")
            fmt = "CIA"
            offset, count, extra = inspect_cia(f, size)
            if extra["cia_content_encrypted"]:
                return {**extra, "input_format": fmt, "size_bytes": size,
                        "exheader_status": "unavailable",
                        "header_valid": True, "ncch_offset": offset,
                        "ncch_size_bytes": None, "ncch_flags": None, "program_id": None,
                        "encryption": "encrypted", "ready_for_attempt": False, "note": note}
            h = read_exact(f, offset, 512, size)
            if h[0x100:0x104] != b"NCCH":
                raise BackendError("CIA program content is not NCCH")
        else:
            h = read_exact(f, 0, 512, size)
        if suffix == ".cia":
            pass  # Already located the program NCCH in the CIA envelope.
        elif h[0x100:0x104] == b"NCSD":
            fmt = "NCSD"
            # The pinned external extractors expect standard 512-byte media units.
            if h[0x18e] != 0:
                raise BackendError("unsupported NCSD media unit size (expected 512 bytes)")
            start, length = struct.unpack_from("<II", h, 0x120)
            offset, count = start * 512, length * 512
            if offset < 512 or count < 512 or offset > size or count > size - offset:
                raise BackendError("invalid first NCSD partition bounds")
            h = read_exact(f, offset, 512, size)
            if h[0x100:0x104] != b"NCCH":
                raise BackendError("first NCSD partition is not NCCH")
        elif h[0x100:0x104] == b"NCCH":
            fmt = "NCCH"
        else:
            raise BackendError("invalid 3DS container signature")
        if h[0x18e] != 0:
            raise BackendError("unsupported NCCH media unit size (expected 512 bytes)")
        declared = struct.unpack_from("<I", h, 0x104)[0] * 512
        if not 512 <= declared <= count:
            raise BackendError("invalid NCCH content size")
        flags = h[0x18f]
        no_crypto = bool(flags & 0x04)
        program_id = struct.unpack_from("<Q", h, 0x118)[0]
        return {**extra, "input_format": fmt, "size_bytes": size, "header_valid": True,
                "exheader_status": exheader_status(f, h, offset, declared),
                "ncch_offset": offset, "ncch_size_bytes": declared,
                "ncch_flags": f"0x{flags:02X}", "program_id": f"{program_id:016X}",
                "encryption": "plaintext_flag_set" if no_crypto else "encrypted",
                "ready_for_attempt": no_crypto, "note": note}


def inspect_input(path: Path, provider: str) -> str:
    """Compatibility helper for callers that only need the container format."""
    return inspect_image(path, provider)["input_format"]


def require_plaintext(inspection: dict) -> None:
    if not inspection["ready_for_attempt"]:
        layer = ("CIA program content marked encrypted" if inspection.get("cia_content_encrypted")
                 else f'NCCH marked encrypted (flags={inspection["ncch_flags"]})')
        raise BackendError(
            layer + "; "
            "use a locally prepared authorized plaintext backup. "
            "This adapter does not decrypt or load keys."
        )


def digest_file(path: Path) -> str:
    before = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise BackendError("input changed during hashing; retry")
    return digest.hexdigest()


def git_output(checkout: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(checkout), *args], capture_output=True, text=True,
        shell=False, check=False,
    )
    if result.returncode:
        raise BackendError(f"git {args[0]} failed for {checkout}: {result.stderr.strip()}")
    return result.stdout.strip()


def checkout_revision(checkout: Path, expected: str) -> str:
    if re.fullmatch(r"[0-9a-fA-F]{40}", expected) is None:
        raise BackendError("expected revision must be a full 40-digit git SHA")
    detected = git_output(checkout, "rev-parse", "HEAD")
    if detected.lower() != expected.lower():
        raise BackendError(f"checkout revision {detected} does not match {expected}")
    if git_output(checkout, "status", "--porcelain", "--untracked-files=no"):
        raise BackendError("upstream checkout has tracked changes; use a clean dedicated checkout")
    return detected


def probe_recompiler(executable: Path) -> None:
    """Check the trusted executable's usage, without loading a game."""
    result = subprocess.run([str(executable)], capture_output=True, text=True,
                            errors="replace", timeout=15, shell=False, check=False)
    usage = (result.stdout + result.stderr).lower()
    if "generate" not in usage or "--hints" not in usage:
        raise BackendError("incompatible 3dsrecomp executable: CTRNative requires the multi-jeux generate/--hints interface")


def recomp_checkout_revision(args) -> str:
    if not args.recompiler_checkout:
        raise BackendError("CTRNative requires --recompiler-checkout (pinned multi-jeux fork)")
    checkout = outside_repository(Path(args.recompiler_checkout), "recompiler checkout")
    return checkout_revision(checkout, args.recompiler_revision or CTRN_RECOMP_REV)


def lazy_path_ok(path: Path) -> bool:
    # The pinned runtime embeds the absolute CMake source directory in
    # shell arguments and stores the lazy output basename in char[256].
    return (re.fullmatch(r"[A-Za-z0-9_./+-]+", str(path)) is not None
            and len(os.fsencode(path)) + len("/build/lazy/lazy_ffffffff") < 256)


def linux_workspace(source: Path, revision: str, cache: Path) -> Path:
    """Choose a stable source/build root. This step is read-only, even for plan."""
    if lazy_path_ok(source):
        return source
    token = hashlib.sha256(os.fsencode(source) + b"\0" + revision.encode()).hexdigest()[:20]
    base = outside_repository(cache, "Linux backend cache")
    root = base / "nathsou" / ("linux-" + token)
    if root.is_symlink() or root.resolve() != root or not lazy_path_ok(root):
        raise BackendError("Linux lazy build needs a short cache path without spaces or special "
                           "characters. Set --cache to a suitable local directory.")
    if source in root.parents or root in source.parents or source == root:
        raise BackendError("Linux backend cache must be separate from the original checkout")
    return root


def prepare_linux_workspace(plan: dict) -> None:
    """Materialize just the verified local commit, never copy user images or builds."""
    source = Path(plan["source_checkout"])
    root = Path(plan["cwd"])
    revision = plan["revision"]
    checkout_revision(source, revision)
    if root.is_symlink() or root.resolve() != root or not lazy_path_ok(root):
        raise BackendError("unsafe Linux backend workspace path")
    if not root.exists():
        if plan["action"] != "build":
            raise BackendError("New Linux workspace required. Click Recompilar before Executar.")
        root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root.parent, prefix=".dsn-") as temp:
            stage = Path(temp) / "src"
            stage.mkdir(mode=0o700)
            git_output(stage, "init", "--quiet")
            git_output(stage, "fetch", "--quiet", "--depth=1", "--no-tags",
                       "--no-recurse-submodules", "--", str(source), revision)
            git_output(stage, "checkout", "--quiet", "--detach", revision)
            checkout_revision(stage, revision)
            # Keep the same saves, runtime-discovered functions and optional
            # system archives. Other generated files get a fresh CMake cache.
            for name in ("save", "system_archives"):
                shared = source / name
                if not (stage / name).exists() and not (stage / name).is_symlink():
                    if name == "save":
                        shared.mkdir(exist_ok=True)
                    if shared.is_dir():
                        (stage / name).symlink_to(shared, target_is_directory=True)
            try:
                stage.rename(root)
            except OSError:
                if not root.is_dir():
                    raise
    if not (root / ".git").is_dir() or (root / ".git").is_symlink():
        raise BackendError("invalid managed Linux workspace; choose another --cache directory")
    checkout_revision(root, revision)
    print(f"[DSN] Diretório compatível com recompilação sob demanda: {root}", flush=True)


def make_plan(args, host: str | None = None) -> dict:
    if not args.provider or not args.checkout:
        raise BackendError("--provider and --checkout are required for doctor/plan/build/run")
    provider = args.provider
    spec = PINS[provider]
    host = host or platform.system()
    checkout = outside_repository(Path(args.checkout), "upstream checkout")
    script = checkout / spec["script"]
    if not script.is_file():
        raise BackendError(f"upstream script missing: {script}")
    revision = checkout_revision(checkout, args.revision or spec["revision"])
    supported_host = host in spec["hosts"]
    recomp_revision = recomp_checkout_revision(args) if provider == "ctrnative" else None
    workspace = checkout
    if (provider == "nathsou" and host == "Linux"
            and (checkout / "runtime" / "core.cpp").is_file()):
        workspace = linux_workspace(checkout, revision, Path(args.cache))
    if args.operation == "doctor":
        missing = [x for x in (
            ("git", "cmake", "ninja", "sh") if provider == "nathsou" else ("git",)
        ) if shutil.which(x) is None]
        if provider == "nathsou":
            if not (shutil.which("clang") or shutil.which("cc")):
                missing.append("C compiler")
            if not (shutil.which("clang++") or shutil.which("c++")):
                missing.append("C++ compiler")
        if provider == "ctrnative":
            for field in ("recompiler", "compiler", "host_exe"):
                value = getattr(args, field)
                if not value:
                    missing.append(field)
                else:
                    try:
                        resolved = tool(value, field)
                        if field == "recompiler":
                            probe_recompiler(resolved)
                    except BackendError:
                        missing.append(field)
        return {"provider": provider, "revision": revision, "host": host,
                "build_workspace": str(workspace), "managed_workspace": workspace != checkout,
                "supported_host": supported_host, "missing_tools": missing,
                "recompiler_revision": recomp_revision,
                "ready_for_attempt": supported_host and not missing,
                "note": "This does not check all native libraries or game compatibility."}
    if not args.image:
        raise BackendError("an input image is required")
    image = Path(args.image).expanduser().resolve(strict=True)
    inspection = inspect_image(image, provider)
    if args.operation in ("build", "run"):
        require_plaintext(inspection)
    fmt = inspection["input_format"]
    digest = digest_file(image)
    action = args.action if args.operation == "plan" else args.operation
    if action not in ("build", "run"):
        raise BackendError("unsupported action")
    plan = {
        "provider": provider, "action": action, "revision": revision,
        "host": host, "supported_host": supported_host, "input_format": fmt,
        "input_inspection": inspection,
        "ready_for_attempt": supported_host and inspection["ready_for_attempt"],
        "image_sha256": digest, "cwd": str(checkout),
        "note": "Local only. An upstream exit code is not proof of gameplay.",
    }
    if provider == "ctrnative":
        missing = [x for x in ("recompiler", "compiler", "host_exe") if not getattr(args,x)]
        if missing:
            raise BackendError("CTRNative requires explicit --recompiler, --compiler, --host-exe")
        recomp = tool(args.recompiler, "3dsrecomp")
        compiler = tool(args.compiler, "clang")
        runtime = tool(args.host_exe, "ctrnative")
        cache = outside_repository(Path(args.cache), "cache")
        # Namespace by upstream revision, input, and compiler/runtime bytes:
        # replacing an executable never silently reuses a different toolchain's cache.
        tools_id = hashlib.sha256(
            (digest_file(recomp) + digest_file(compiler) + digest_file(runtime)).encode()
        ).hexdigest()[:24]
        cache = cache / provider / revision / recomp_revision / tools_id / digest
        command = [sys.executable, str(script), str(image), "--3dsrecomp", str(recomp),
                   "--compiler", str(compiler), "--host", str(runtime), "--cache", str(cache)]
        if action == "build":
            command.append("--build-only")
        plan.update(command=command, cache=str(cache), recompiler=str(recomp),
                    recompiler_revision=recomp_revision)
    else:
        if workspace != checkout:
            plan.update(source_checkout=str(checkout), cwd=str(workspace))
            checkout = workspace
            script = checkout / spec["script"]
        # The source root is embedded in the binary by CMake. Never reuse
        # a binary built with an incompatible path, including on manual run.
        name = "dsn" + revision[:12] + digest
        gamedir = checkout / "data" / name
        binary = checkout / ("build-" + name) / name
        command = (
            [sys.executable, str(script), str(image), name]
            if action == "build" else [str(binary), str(gamedir)]
        )
        plan.update(command=command, executable=str(binary), data=str(gamedir))
    return plan


def execute(plan: dict) -> int:
    if not plan["supported_host"]:
        raise BackendError(
            f"{plan['provider']} execution not enabled on {plan['host']}; "
            "supported desktop hosts: " + ", ".join(PINS[plan["provider"]]["hosts"])
        )
    require_plaintext(plan["input_inspection"])
    if plan["provider"] == "nathsou" and "source_checkout" in plan:
        prepare_linux_workspace(plan)
    if plan["provider"] == "ctrnative":
        probe_recompiler(Path(plan["recompiler"]))
        Path(plan["cache"]).mkdir(parents=True, exist_ok=True)
    elif plan["action"] == "run":
        if not Path(plan["executable"]).is_file() or not Path(plan["data"]).is_dir():
            raise BackendError("nathsou build output not found; build first")
    result = subprocess.run(plan["command"], cwd=plan["cwd"], shell=False, check=False)
    if result.returncode:
        print(f"Upstream exited with {result.returncode}", file=sys.stderr)
        return result.returncode if result.returncode > 0 else 1
    if plan["provider"] == "nathsou" and plan["action"] == "build":
        if not Path(plan["executable"]).is_file() or not Path(plan["data"]).is_dir():
            raise BackendError("upstream exited successfully but expected build output is missing")
    # CTRNative controls its own artifact format/cache; the adapter does not
    # claim artifact validation from a successful exit.
    return 0


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("operation", choices=("inspect", "doctor", "plan", "build", "run"))
    p.add_argument("image", nargs="?")
    p.add_argument("--action", choices=("build", "run"), default="build",
                   help="action to plan (no backend execution)")
    p.add_argument("--provider", choices=PINS, help="required except for standalone inspect")
    p.add_argument("--checkout", help="trusted dedicated upstream git checkout; required except for inspect")
    p.add_argument("--revision", help="explicit alternate full SHA (default is reviewed interface pin)")
    p.add_argument("--recompiler", help="trusted locally built multi-jeux 3dsrecomp executable")
    p.add_argument("--recompiler-checkout", help="dedicated zeranemesis/3dsrecomp multi-jeux checkout")
    p.add_argument("--recompiler-revision", help="alternate full SHA for the multi-jeux fork")
    p.add_argument("--compiler", help="trusted clang executable")
    p.add_argument("--host-exe", help="trusted compiled CTRNative host")
    p.add_argument("--cache", default=str(Path.home() / ".dualscreen-native" / "cache"))
    return p


def main(argv=None) -> int:
    try:
        args = parser().parse_args(argv)
        if args.operation == "inspect":
            if not args.image:
                raise BackendError("an input image is required")
            result = inspect_image(Path(args.image).expanduser(), args.provider)
            print(json.dumps(result, indent=2))
            return 0
        plan = make_plan(args)
        if args.operation in ("doctor", "plan"):
            print(json.dumps(plan, indent=2))
            return 0 if args.operation == "plan" or plan["ready_for_attempt"] else 1
        print(json.dumps(plan, indent=2), flush=True)
        return execute(plan)
    except (BackendError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        print(f"3DS backend: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
