#!/usr/bin/env python3
"""Exercise real AOT translation and optional native execution on original NCCH fixtures."""
from pathlib import Path
import argparse
import struct
import subprocess
import tempfile

from tools.backend3ds import inspect_input, probe_recompiler


def make_fixture(path: Path, scenario: str = "arithmetic") -> None:
    # Original ARM snippet: mov r0,#7; add r0,r0,#5; bx lr.
    # This is not a ROM/game dump, playable image or reproduction of any title.
    scenarios = {
        "arithmetic": (0xE3A00007, 0xE2800005, 0xE12FFF1E),
        "memory": (0xE3A00007, 0xE2800005, 0xE5810000, 0xE5912000, 0xE12FFF1E),
        "svc": (0xE3A00009, 0xEF000042, 0xE12FFF1E),
    }
    words = scenarios[scenario]
    code = struct.pack(f"<{len(words)}I", *words)
    image = bytearray(0x1800)
    image[0x100:0x104] = b"NCCH"
    struct.pack_into("<I", image, 0x104, len(image) // 512)
    struct.pack_into("<Q", image, 0x118, 0x00040000D5000001 + list(scenarios).index(scenario))
    struct.pack_into("<I", image, 0x180, 0x400)
    image[0x18F] = 0x04
    struct.pack_into("<II", image, 0x1A0, 3, 9)
    image[0x200:0x208] = b"DSNSMOKE"
    struct.pack_into("<III", image, 0x210, 0x00100000, 1, len(code))
    struct.pack_into("<III", image, 0x220, 0x00101000, 0, 0)
    struct.pack_into("<III", image, 0x230, 0x00101000, 0, 0)
    image[0x600:0x605] = b".code"
    struct.pack_into("<II", image, 0x608, 0, 0x1000)
    image[0x800:0x800+len(code)] = code
    path.write_bytes(image)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recompiler", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, help="Optional native fixture probe")
    args = parser.parse_args()
    recomp = args.recompiler.resolve(strict=True)
    probe_recompiler(recomp)
    runtime = args.runtime.resolve(strict=True) if args.runtime else None
    scenarios = {"arithmetic": ("arithmetic", "budget", "missing")}
    if runtime:
        scenarios.update({"memory": ("memory", "mismatch"), "svc": ("svc",)})
    with tempfile.TemporaryDirectory(prefix="dsn-aot-") as tmp:
        root = Path(tmp)
        for fixture, probes in scenarios.items():
            case = root / fixture
            case.mkdir()
            image = case / f"{fixture}.cxi"
            hints = case / "hints.txt"
            generated = case / "generated"
            compiled = case / "compiled"
            make_fixture(image, fixture)
            hints.touch()
            if inspect_input(image, "ctrnative") != "NCCH":
                raise RuntimeError("synthetic fixture failed preflight")
            subprocess.run([str(recomp), "generate", str(image), str(generated),
                            "--hints", str(hints)], check=True, timeout=120)
            sources = list(generated.glob("code_*.c"))
            if not sources or not all(p.stat().st_size for p in sources):
                raise RuntimeError("translator did not emit nonempty code_*.c")
            print(f"{fixture}: AOT generator emitted {len(sources)} C translation unit(s)", flush=True)
            subprocess.run([str(recomp), "build", str(image), str(compiled)],
                           check=True, timeout=120)
            libraries = [p for p in compiled.iterdir()
                         if p.suffix in (".so", ".dll", ".dylib") and p.stat().st_size]
            if len(libraries) != 1:
                raise RuntimeError("expected exactly one native shared library")
            if runtime:
                for probe in probes:
                    subprocess.run([str(runtime), str(libraries[0]), probe],
                                   check=True, timeout=30)
        print("Real AOT smoke passed: synthetic ARM -> C -> native shared library"
              + (" -> native execution (6 scenarios)." if runtime else "; no guest code executed."), flush=True)


if __name__ == "__main__":
    main()
