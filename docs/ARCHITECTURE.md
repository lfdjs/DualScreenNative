# Architecture

## Implemented milestone

- `dsn_core`: dependency-free C++17 library; bounded input-header inspection.
- `dsn`: minimal command-line interface.
- `dsn_tests`: original synthetic fixtures and negative tests.
- CMake targets and GitHub Actions desktop/Android compile matrix.
- `tools/backend3ds.py`: a local-only Python subprocess adapter that fingerprints input, checks upstream checkout revisions, validates basic container headers and delegates build/run to CTRNative or Nathan Soufflet's 3dsrecomp. No upstream source or binaries are distributed here.

- `GuestMemory`: a reserved 4 GiB guest address space with explicitly mapped pages and little-endian checked access.
- `dsn_runtime3ds` (optional): trusted native library loader, ABI and origin fingerprint checks, register context, dispatch and fail-closed callbacks for the pinned multi-jeux ABI 6.
- `dsn_runtime3ds_probe`: original synthetic execution scenarios, not a general game launcher.

## Design for future milestones

1. **Input inspection**: distinguish DS and 3DS containers and reject malformed input before invoking a backend. The current inspection is preliminary, not authentication or full format validation.
2. **Backend interface**: explicit capabilities (console, host OS/architecture, AOT/JIT/interpreter modes). Choose a pinned, license-audited backend, never infer execution support from a file extension.
3. **Local build**: isolated per-input cache, bounded resource limits, subprocess argument lists instead of shell evaluation, versioned manifest keyed by content hash and toolchain.
4. **Runtime**: separate game logic, host services, audio, timing, display and input. DS needs ARM7/ARM9 scheduling and MMIO; 3DS needs ARM11 services and PICA200 translation.
5. **Presentation**: shared core plus platform-specific frontend. Android can use JNI with Java and native rendering; desktop can use SDL after dependency review.
6. **Measurement**: independent AOT/JIT/interpreter counters, CPU and GPU frame time, startup time, memory; do not classify JIT as AOT.

Generated guest-derived code remains local. CI builds project code and validates only synthetic/homebrew fixtures with compatible licenses. Never fetch commercial games or assets.
