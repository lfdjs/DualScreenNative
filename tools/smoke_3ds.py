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


def make_process_fixture(path: Path) -> None:
    # Original ARM11 test executable, no content from any game. It reads
    # TLS, uses stack, reads initialized data, writes BSS, emits debug output,
    # reads the tick clock and exits via the real ARM11 SVC ABI.
    words = (
        0xEE1D4F70,  # mrc p15,0,r4,c13,c0,3 (TLS)
        0xE3A0502A,  # mov r5,#42
        0xE5845000,  # str r5,[r4]
        0xE52D5004,  # push {r5}
        0xE49D6004,  # pop {r6}
        0xE59F7020,  # ldr r7,[pc,#32] -> data address
        0xE5970000,  # ldr r0,[r7]
        0xE2800005,  # add r0,#5
        0xE5870004,  # str r0,[r7,#4] (BSS)
        0xE59F0014,  # ldr r0,[pc,#20] -> rodata address
        0xE3A01014,  # mov r1,#20 (debug text length)
        0xEF00003D,  # svc OutputDebugString
        0xEF000028,  # svc GetSystemTick
        0xEF000003,  # svc ExitProcess
        0xE12FFF1E,  # bx lr (unreachable)
        0x00102000,  # data address
        0x00101000,  # rodata address
    )
    code = struct.pack(f"<{len(words)}I", *words)
    message = b"DSN native homebrew\n"
    assert len(message) == 20
    image = bytearray(0x3800)
    image[0x100:0x104] = b"NCCH"
    struct.pack_into("<I", image, 0x104, len(image)//512)
    struct.pack_into("<Q", image, 0x118, 0x00040000D5000004)
    struct.pack_into("<I", image, 0x180, 0x400)
    image[0x18F] = 4
    struct.pack_into("<II", image, 0x1A0, 3, 25)
    image[0x200:0x208] = b"DSNPROC!"
    struct.pack_into("<IIII", image, 0x210, 0x100000, 1, len(code), 0x2000)
    struct.pack_into("<III", image, 0x220, 0x101000, 1, len(message))
    struct.pack_into("<IIII", image, 0x230, 0x102000, 1, 4, 8)
    image[0x600:0x605] = b".code"
    struct.pack_into("<II", image, 0x608, 0, 0x3000)
    image[0x800:0x800+len(code)] = code
    image[0x1800:0x1800+len(message)] = message
    struct.pack_into("<I", image, 0x2800, 7)
    path.write_bytes(image)


def make_game_fixture(path: Path) -> None:
    # "Eco de Sinais": original ARM guest game scoring routine.
    # The host supplies the player's and target direction in r0/r1;
    # the guest computes the hit and updates its own persistent score.
    # This is a custom test-harness ABI, not the 3DS HID/GSP interfaces.
    words = (
        0xE1500001,  # cmp r0,r1
        0x03A02001,  # moveq r2,#1
        0x13A02000,  # movne r2,#0
        0xE59F3010,  # ldr r3,[pc,#16] (score address)
        0xE5934000,  # ldr r4,[r3]
        0xE0844002,  # add r4,r4,r2
        0xE5834000,  # str r4,[r3]
        0xE1A00004,  # mov r0,r4
        0xE12FFF1E,  # bx lr
        0x00101000,  # score address (initialized data)
    )
    code = struct.pack(f"<{len(words)}I", *words)
    image = bytearray(0x2800)
    image[0x100:0x104] = b"NCCH"
    struct.pack_into("<I", image, 0x104, len(image)//512)
    struct.pack_into("<Q", image, 0x118, 0x00040000D5000005)
    struct.pack_into("<I", image, 0x180, 0x400)
    image[0x18F] = 4
    struct.pack_into("<II", image, 0x1A0, 3, 17)
    image[0x200:0x208] = b"DSNGAME!"
    struct.pack_into("<IIII", image, 0x210, 0x100000, 1, len(code), 0x1000)
    struct.pack_into("<III", image, 0x220, 0x101000, 0, 0)
    struct.pack_into("<IIII", image, 0x230, 0x101000, 1, 4, 0)
    image[0x600:0x605] = b".code"
    struct.pack_into("<II", image, 0x608, 0, 0x2000)
    image[0x800:0x800+len(code)] = code
    path.write_bytes(image)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recompiler", type=Path, required=True)
    parser.add_argument("--runtime", type=Path, help="Optional native fixture probe")
    parser.add_argument("--process-runner", type=Path, help="Optional native process loader/runner")
    args = parser.parse_args()
    recomp = args.recompiler.resolve(strict=True)
    probe_recompiler(recomp)
    runtime = args.runtime.resolve(strict=True) if args.runtime else None
    process_runner = args.process_runner.resolve(strict=True) if args.process_runner else None
    scenarios = {"arithmetic": ("arithmetic", "budget", "missing")}
    if runtime:
        scenarios.update({"memory": ("memory", "mismatch"), "svc": ("svc",)})
    if process_runner:
        scenarios["process"] = ()
        scenarios["game"] = ()
    with tempfile.TemporaryDirectory(prefix="dsn-aot-") as tmp:
        root = Path(tmp)
        for fixture, probes in scenarios.items():
            case = root / fixture
            case.mkdir()
            image = case / f"{fixture}.cxi"
            hints = case / "hints.txt"
            generated = case / "generated"
            compiled = case / "compiled"
            if fixture == "process":
                make_process_fixture(image)
            elif fixture == "game":
                make_game_fixture(image)
            else:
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
                         if p.suffix in (".so", ".dll") and p.stat().st_size]
            if len(libraries) != 1:
                raise RuntimeError("expected exactly one native shared library")
            if fixture == "process":
                subprocess.run([str(process_runner), str(image), str(libraries[0]), "--synthetic-check"], check=True, timeout=30)
            if fixture == "game":
                subprocess.run([str(process_runner), str(image), str(libraries[0]), "--scripted-game"], check=True, timeout=30)
            if runtime:
                for probe in probes:
                    subprocess.run([str(runtime), str(libraries[0]), probe],
                                   check=True, timeout=30)
        print("Real AOT smoke passed: synthetic ARM -> C -> native shared library"
              + (" -> native execution (6 probe scenarios)." if runtime else "; no probe scenarios.")
              + (" Loaded original process and original game scoring demo executed." if process_runner else ""), flush=True)


if __name__ == "__main__":
    main()
