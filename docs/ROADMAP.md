# Roadmap

- [x] Portable C++17 core and CLI.
- [x] Preliminary NDS/NCSD/NCCH header identification.
- [x] Synthetic header regression tests.
- [x] CI configuration for desktop and Android ARM64 core.
- [x] Review 3DS command-line interfaces and license declarations; pin interface revisions.
- [x] Implement and test local subprocess adapter for CTRNative (Windows) and 3dsrecomp (Linux/macOS).
- [x] Build a real pinned multi-jeux translator in CI and generate a native library from synthetic ARM.
- [ ] Complete transitive license review for distribution and validate the other upstream toolchains.
- [x] Implement guarded guest memory and experimental ABI 6 native dispatcher.
- [x] Validate native dispatch, memory operations and stop reasons in real upstream CI ([run 52663233082](https://github.com/lfdjs/DualScreenNative/actions/runs/52663233082)).
- [ ] Add ELF/homebrew loader, stack, TLS, service boundary and original homebrew test program.
- [ ] Implement and test kernel HLE, graphics, audio and input.
- [ ] Port 3DS backend to Android ARM64; assess local toolchain packaging and cache.
- [ ] Implement frontend with file picker, capability reporting, build logs and dual screen controls.
- [ ] DS AOT proof of concept with original dual-CPU fixture.
- [ ] Desktop frontend and runtime portability.
- [ ] Benchmark compatibility, memory, latency and power on representative hardware.

An inspected file is not a playable file. No claim of commercial game support until reproducible testing establishes it.
