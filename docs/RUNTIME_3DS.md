# Experimental 3DS native runtime (ABI 6)

The native execution proof of concept is independent of the subprocess adapter.
It uses the generated ABI from the pinned
[3dsrecomp multi-jeux revision](https://github.com/zeranemesis/3dsrecomp/tree/f12caa7361279225a78737e27f88e6dc3e505d1e).
The ABI header is read from that external checkout at build time.

## Reproduce on Linux x86-64

Prerequisites: Git, Cargo/Rust, CMake, Python 3.10+, C++17 and Clang (for generated C).
Run from the project root:

```sh
git clone https://github.com/zeranemesis/3dsrecomp.git upstream/3dsrecomp
git -C upstream/3dsrecomp checkout f12caa7361279225a78737e27f88e6dc3e505d1e
cargo build --manifest-path upstream/3dsrecomp/Cargo.toml --release --locked
cmake -S . -B build-runtime -DDSN_BUILD_3DS_PROBE=ON \
  -DDSN_3DSRECOMP_ABI_DIR="$PWD/upstream/3dsrecomp/abi" -DCMAKE_BUILD_TYPE=Release
cmake --build build-runtime
ctest --test-dir build-runtime --output-on-failure
python -m tools.smoke_3ds --recompiler upstream/3dsrecomp/target/release/3dsrecomp \
  --runtime build-runtime/dsn_runtime3ds_probe
```

All temporary guest code is deliberately original and synthetic; no game files are required.
The smoke script constructs synthetic NCCH containers, translates them into C,
builds native libraries, and executes the following independent scenarios:

| Scenario | Expected |
|---|---|
| Arithmetic | ARM mov/add/bx returns r0=12 |
| Guest memory | ARM store/load round-trip gives memory=12 and r2=12 |
| SVC | Intercept service 0x42 with r0=9 and correct next PC |
| Budget | Stop at the generated code's block budget boundary |
| Missing entry | Stop without dispatching a function |
| Fingerprint mismatch | Refuse to execute when original code differs |

Each run verifies the original code pieces against the mapped read-only
guest bytes, initializes the ABI context, then invokes native code via its
entry table. There is no interpreter fallback: requests for one stop execution.
The ABI uses a 4 GiB reserved virtual address range; only explicit page mappings
consume writable/committed memory. An invalid raw generated memory access can
fault the host process. Memory mapping and origin checks are **not a security
sandbox**, instruction budgets are cooperative, and native libraries must be
trusted local build outputs. Never load arbitrary downloaded shared libraries.

Out of scope: general image loading beyond the limited plaintext NCCH/NCSD loader, Thumb-specific validation, VFP correctness,
thread scheduling, most HLE services, GPU/audio/input, CRO modules, real game execution,
Android runtime, and Windows execution validation. macOS is not a target. The SVC callback stops
at the boundary; it does not emulate the 3DS kernel or claim service success.
The guest-memory core is portable independently of the optional probe.

## 0.4.0-dev: plaintext process loader and first HLE services

`dsn_run3ds` loads text, rodata, data, BSS, stack and one TLS block from an
authorized local plaintext, uncompressed NCCH (or first NCSD partition) with
fixed-address segments. It only accepts 4 KiB host pages. It does not implement
3DSX/ELF, signature/hash authentication, encrypted/compressed code, CRO or
full 3DS memory layout. The original code fingerprint still must match the
trusted native library.

The optional HLE kernel handles process/sole-thread exit, bounded SleepThread
(up to 100 ms, no multitasking), approximate GetSystemTick from host monotonic
time, and a bounded local OutputDebugString buffer. Other requests stop rather
than pretending success. The default probe remains fail-closed with no HLE.

The original process fixture uses ARM TLS access, stack, initialized data, BSS,
debug output, tick and process exit. CI can reproduce it using:
```sh
python -m tools.smoke_3ds --recompiler upstream/3dsrecomp/target/release/3dsrecomp \
  --runtime build-runtime/dsn_runtime3ds_probe --process-runner build-runtime/dsn_run3ds
```
No game or full GPU pipeline is present. Format and SVC references:
[NCCH](https://3dbrew.org/wiki/NCCH), [extended header](https://3dbrew.org/wiki/NCCH/Extended_Header),
[ExeFS](https://3dbrew.org/wiki/ExeFS), [SVC ABI](https://3dbrew.org/wiki/Kernel_ABI),
[TLS](https://3dbrew.org/wiki/Thread_Local_Storage).

## Original playable scoring demo

`Eco de Sinais` is an original text-mode memory game whose score and hit/miss
rules execute in recompiled ARM. The host supplies selections in registers
through a **custom test ABI**, not through the Nintendo 3DS HID or GSP services.
The four-round scripted game is checked in the real AOT workflow. For an
interactive terminal demo, obtain the same original test fixture and build it:

```sh
mkdir -p build-demo
python -c "from pathlib import Path; from tools.smoke_3ds import make_game_fixture; make_game_fixture(Path('build-demo/eco.cxi'))"
upstream/3dsrecomp/target/release/3dsrecomp build build-demo/eco.cxi build-demo/native
find build-demo/native -name '*.so'
# Supply the exact generated library printed above:
build-runtime/dsn_run3ds build-demo/eco.cxi /path/to/generated.so --play-demo
```

This is not a 3DS hardware-valid interactive homebrew and does not establish
GPU, HID, audio, or commercial compatibility. The guest logic is native;
the terminal input/presentation is a host harness.
