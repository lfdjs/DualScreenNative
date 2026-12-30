# Local compatibility trial (experimental)

Two routes are deliberately separate:

- **Own runtime** (`dsn_run3ds`, Linux x86-64): limited process loader and HLE;
  not yet a commercial-grade game host.
- **External backend** (Windows CTRNative + PicaNative; Linux Nathan's toolchain):
  use separately installed trusted upstream components for wider system services,
  graphics, audio and input. Their features are upstream work, not implemented
  by this repository. This route enables an experimental local trial sooner,
  not a verified compatibility claim for DualScreen Native.

## Windows x64: recommended first external trial

1. Obtain a lawful local, already prepared plaintext game image (.3ds/.cci/.cxi).
   Do not put it in this repository or upload it to CI. Run
   `python -m tools.backend3ds inspect /path/to/local-image.3ds` first.
   The adapter rejects an encrypted executable NCCH before starting a build.
2. Follow [pinned backend setup](BACKEND_3DS.md). Build the pinned multi-jeux
   3dsrecomp with Rust, and CTRNative and PicaNative according to their respective
   upstream build instructions. The host needs clang and its runtime bundle
   (PicaNative engine, Dawn, DX compiler, SDL3 and shader translator). Verify
   all dependencies and licenses locally. The wrapper **does not download them**.
   For Windows x64, `tools/build_windows_3ds.ps1` prepares the three pinned source
   checkouts and builds them against **locally installed trusted Dawn and SDL3
   development packages**. It requires a Visual Studio 2022 x64 Developer
   PowerShell with LLVM, Git, Rust, Ninja, CMake and Python. Example:

   ```powershell
   .\tools\build_windows_3ds.ps1 -Workspace C:\dev\dsn-upstream -DawnPrefix C:\dev\dawn -SDL3Dir C:\dev\SDL3\cmake
   ```

   This build script is experimental; the matched external GPU bundle has not yet
   been built in our CI, and the exact PicaNative commit is a candidate pin rather
   than a confirmed compatible release pair. The script then actually calls
   `tools.probe_pica3ds` with the trusted PicaNative engine to produce an original
   offscreen dual-screen PPM. This tests only the renderer's screen presentation,
   not PICA command lists, HID, audio, or a real game.

3. Run the doctor command from the backend guide. Then use the following,
   adjusting paths to your actual local installations:

```powershell
python -m tools.trial_3ds build "C:\local\game.3ds" --provider ctrnative --checkout C:\dev\ctrnative --recompiler-checkout C:\dev\3dsrecomp --recompiler C:\dev\3dsrecomp\target\release\3dsrecomp.exe --compiler "C:\Program Files\LLVM\bin\clang.exe" --host-exe C:\dev\ctrnative\build\ctrnative.exe --cache C:\local\dsn-cache --confirm-local --report C:\local\dsn-build.json
```

After the build succeeds, repeat with `run` instead of `build` and a fresh
report name (for example `C:\local\dsn-run.json`). Do not share the game, DLLs,
generated sources, caches, assets or saves. The upstream host is a separate
trusted process, not sandboxed by this project.

4. Record observed boot/menu/gameplay, both screens, audio, controls, frames per
second, graphical errors, and any fallback/unsupported-instruction diagnostics.
A process exit code or artifact alone proves none of these. Share only
non-game-derived diagnostics, for example the small local JSON result, error
messages with sensitive paths removed and your own observations.

The trial checks that expected DLLs and shader tool exist; it cannot guarantee
their ABI compatibility or that upstream services are complete. It does not
disable upstream fallback paths, so any native-coverage claim requires actual
runtime measurements. No game has been tested by this project as of 0.4.0-dev.
