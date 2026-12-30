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

Out of scope: general image loading, Thumb-specific validation, VFP correctness,
thread scheduling, HLE of SVCs, GPU/audio/input, CRO modules, real game execution,
Android runtime, and Windows execution validation. macOS is not a target. The SVC callback stops
at the boundary; it does not emulate the 3DS kernel or claim service success.
The guest-memory core is portable independently of the optional probe.
