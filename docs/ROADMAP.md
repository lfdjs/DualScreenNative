# Roadmap

## Scope and current milestone (0.5.4-dev)

Official project targets: Linux x86-64, Windows x64 and Android ARM64.
macOS is out of scope and is not part of the CI matrix or enabled adapters.

- [x] Portable C++17 core, CLI, synthetic header checks and desktop/Android core CI.
- [x] Preliminary NDS/NCSD/NCCH header identification.
- [x] Desktop 3DS launcher prototype with local selection, inspection, configuration, build/run and streaming logs.
- [x] CIA envelope/TMD inspection and plaintext-only routing to Linux backend.
- [x] Read-only local encryption flag inspection, program ID and early plaintext-only preflight gate.
- [x] Bounded ExHeader SHA-256 comparison in the launcher and inspection logs.
- [x] Opt-in comparison of local files and CIA metadata with cancellable scans and a path-free text report.
- [x] Review and pin external 3DS command-line interfaces; local subprocess adapters for Windows and Linux.
- [x] Build pinned multi-jeux translator and generate native libraries from synthetic ARM.
- [x] Implement guarded guest memory and ABI 6 dispatcher.
- [x] Validate native dispatch, guest memory and stop reasons ([run 52663233082](https://github.com/lfdjs/DualScreenNative/actions/runs/52663233082)).

- [x] One-click DSN Probe with verified download, offline copy and Linux doctor/build/run.

## Nintendo 3DS: five remaining milestones towards a first native game

1. [ ] **Loader and process setup:** plaintext uncompressed NCCH/NCSD loader, code/data/BSS, stack and TLS implemented; other formats, compressed code and real-input validation pending.
2. [ ] **Kernel and services:** initial ExitProcess, ExitThread, bounded SleepThread, GetSystemTick and OutputDebugString HLE implemented; scheduler, IPC, synchronization and filesystem pending.
3. [ ] **Presentation and peripherals:** PICA200 translation, dual screens, audio, input/touch, timing. External Windows CTRNative/PicaNative bundle preflight, candidate pinned source build script, and real offscreen renderer probe added; actual library build/renderer integration and validation pending. Assess reusable upstream dependencies and licenses.
4. [ ] **Playable original homebrew:** original synthetic process validated; original text-mode game scoring uses native ARM with a custom host test ABI ([CI run 52665374245](https://github.com/lfdjs/DualScreenNative/actions/runs/52665374245)); standard graphical DSN Probe 3DSX compiled in CI ([artifact](https://github.com/lfdjs/DualScreenNative/actions/runs/52670444907)); actual native GPU run and exact AOT instrumentation pending.
5. [ ] **First local commercial compatibility candidate:** local external-backend compatibility trial/report added; support required formats, services and modules in own runtime; validate a lawfully provided input on the user's machine, resolve title-specific unsupported behavior, measure AOT coverage and stability. Keep guest-derived content local; no commercial images, assets or generated code in CI or the repository.

## Nintendo DS: six remaining milestones towards a first native game

1. [ ] **Backend integration:** review and pin NDSRecomp/interface, verify synthetic AOT build.
2. [ ] **Dual CPU execution:** ARM9 and ARM7 native code, Thumb/ARM state and a synthetic dual-CPU fixture.
3. [ ] **System hardware:** memory map, MMIO, IPC, DMA, interrupts, timers and deterministic dual-CPU scheduling.
4. [ ] **Presentation and peripherals:** DS 2D/3D graphics, VRAM, dual screens, audio, input and touchscreen.
5. [ ] **Playable original homebrew:** end-to-end native game and instrumented coverage/performance.
6. [ ] **First local commercial compatibility candidate:** validate a lawfully provided local input, close compatibility gaps and measure stability/coverage without distributing guest content.

## Cross-platform delivery (parallel or subsequent work)

- [ ] Complete transitive license review and validate upstream binaries and dependencies before distribution.
- [ ] Port and validate native runtimes on Windows x64 and Android ARM64; Linux is the initial reference host.
- [ ] Android APK and advanced desktop frontend: 3DS desktop launcher prototype implemented; integrated screen layout, game library, richer diagnostics and NDS routing pending.
- [ ] Benchmark compatibility, memory, latency, power and frame rate on actual hardware; optimize based on measurements.

Milestones are engineering estimates, not guaranteed completion dates or percentages.
The first playable original homebrew is an earlier target than commercial compatibility.
Native execution means guest CPU code translated ahead of time into host machine
code, with separately implemented or translated hardware/system services; it does not
imply compatibility with every title or elimination of all future fallback paths.
An inspected file is not a playable file. No commercial compatibility claim
until reproducible testing establishes it.
