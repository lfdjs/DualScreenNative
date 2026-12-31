# Nintendo 3DS backend (0.2.0-dev)

This is an external-process integration, not a port of either runtime into
the DualScreen Native executable. Only use a trusted locally obtained image
you are authorized to process. This project does not provide games, keys,
firmware, extracted assets, generated game code or compiled game modules.

## Reviewed upstream interfaces

| Upstream | Interface revision | Role | Declared license |
|---|---|---|---|
| [CTRNative](https://github.com/zeranemesis/ctrnative/tree/d6b0851c7017493b4139fcfd7fa0f98da4c9349e) | d6b0851c7017493b4139fcfd7fa0f98da4c9349e | Windows host, launcher, PICA200 translation via PicaNative | MIT |
| [zeranemesis/3dsrecomp (multi-jeux)](https://github.com/zeranemesis/3dsrecomp/tree/f12caa7361279225a78737e27f88e6dc3e505d1e) | f12caa7361279225a78737e27f88e6dc3e505d1e | Fork of Fearkov with generate/--hints/--modules/--code/--romfs-dir interface used by CTRNative | MIT (Cargo.toml) |
| [Nathan Soufflet/3dsrecomp](https://github.com/nathsou/3dsrecomp/tree/1649de2175fb5a83994917f8a9d78e44d27edbd9) | 1649de2175fb5a83994917f8a9d78e44d27edbd9 | Independent upstream pipeline and runtime (Linux targeted here) | EUPL-1.2 |

CTRNative identifies Fearkov's recompiler as its dependency, but the reviewed
main-branch revision b06b83319bc8431c2256c5d5ec1176d2c467f12f lacks its required
`generate` operation. The zeranemesis multi-jeux fork has that operation and the
extra flags used by CTRNative. Nathan's similarly named project is a separate
alternative, not a drop-in replacement for the executable. Only the CLI interfaces and license
declarations were reviewed. Compatibility between actual builds, PicaNative,
Dawn and transitive dependencies still requires an upstream build audit.
No upstream source is copied here; MIT applies to our original files only.

## Windows: CTRNative

In a dedicated directory outside DualScreen Native, obtain the official upstream
sources and check out the listed commits. Build the pinned multi-jeux Rust recompiler and
CTRNative/PicaNative according to their upstream instructions. Supply the actual
locally compiled executables plus LLVM clang. The adapter does not install or
download them.

PowerShell (replace paths with those on your machine):
```powershell
python tools/backend3ds.py doctor --provider ctrnative --checkout C:\dev\ctrnative --recompiler-checkout C:\dev\3dsrecomp --recompiler C:\dev\3dsrecomp\target\release\3dsrecomp.exe --compiler "C:\Program Files\LLVM\bin\clang.exe" --host-exe C:\dev\ctrnative\build\ctrnative.exe
python tools/backend3ds.py plan C:\local\homebrew.cxi --provider ctrnative --checkout C:\dev\ctrnative --recompiler-checkout C:\dev\3dsrecomp --recompiler C:\dev\3dsrecomp\target\release\3dsrecomp.exe --compiler "C:\Program Files\LLVM\bin\clang.exe" --host-exe C:\dev\ctrnative\build\ctrnative.exe
```
Change `plan` to `build` to invoke the upstream launcher with `--build-only`,
or `run` to invoke its normal build-and-launch pipeline. CTRNative may do
GPU pipeline warm-up during build and may rebuild missing code during runtime.
A successful exit is not proof of complete AOT coverage or gameplay.

## Linux: Nathan's 3dsrecomp

Install the dependencies described in the upstream README (C/C++ compiler,
CMake, Ninja, SDL3, host GPU dependencies, etc.). Use a dedicated clean checkout
outside this source tree, at the interface revision in the table.

```sh
python3 tools/backend3ds.py doctor --provider nathsou --checkout ~/dev/3dsrecomp
python3 tools/backend3ds.py plan ~/local/homebrew.3dsx --provider nathsou --checkout ~/dev/3dsrecomp
python3 tools/backend3ds.py build ~/local/homebrew.3dsx --provider nathsou --checkout ~/dev/3dsrecomp
python3 tools/backend3ds.py run ~/local/homebrew.3dsx --provider nathsou --checkout ~/dev/3dsrecomp
```

The upstream `port.py` builds into its own checkout. Each adapter build name
includes the checkout revision and input SHA-256, preventing accidental
reuse for a different input/revision. Do not commit that checkout's generated
data, code or executables. The adapter accepts `.3dsx` for homebrew but does
not validate its code. Linux support is gated by OS, not a verified
architecture/GPU compatibility list.

### Linux lazy compilation and checkout paths

The reviewed nathsou runtime embeds the CMake source path in its executable.
It builds extra functions at runtime using an unquoted output path. When the
Linux checkout path contains spaces, shell-sensitive characters or is too
long for that runtime, DSN builds from a short private workspace under
`~/.dualscreen-native/cache/nathsou/linux-<id>`. CLI users can set `--cache`
to another short, space-free path. Use the same value for every operation.
The workspace is keyed by source location and revision. Doctor and plan report
the location without creating it. The first build fetches the exact local Git
commit from the verified checkout into an empty directory, with no external
remote configured. Untracked images, generated files and old CMake caches
are not copied. Extracted data and build outputs in the new workspace require
additional storage. Existing builds stay untouched. The new workspace links
to the original save directory and any system_archives directory present at
creation. Both source revisions are checked before use.

After upgrading, rebuild once before running. A stale executable still contains
the old path. Lazy compilation needs clang, even when a different C compiler
can finish the initial build.

## Standalone image inspection (0.5.4-dev)

```sh
python3 tools/backend3ds.py inspect /path/to/local-image.3ds
```

No provider, upstream checkout, keys or compiler are required. The command reads
only the container and first executable NCCH headers (or the 3DSX header).
For CIA, it also reads the TMD and distinguishes outer content encryption
from the inner NCCH NoCrypto flag.
For NCCH/NCSD, it validates standard 512-byte media units and bounded content
sizes, then reports the program ID, NCCH offset, flags and NoCrypto status.
`plaintext_flag_set` only means the header declares plaintext; it does not
authenticate the image or validate the payload. `encrypted` means that bit is
clear; `not_applicable` is used for 3DSX. A valid encrypted header produces a
successful diagnostic command with `ready_for_attempt: false`, not a successful
build. Unsupported formats or malformed headers produce an error.

The `exheader_status` field compares SHA-256 over the standard 1,024 bytes
as stored immediately after the NCCH header against the declared digest.
It reports `match` or `mismatch` only when that region fits within the NCCH
and the digest is present. Other values are `absent`, `missing_hash`,
`unsupported_size`, `out_of_bounds`, `unavailable` (encrypted outer CIA)
and `not_applicable` (3DSX). A mismatch cannot establish its cause. The
comparison leaves encryption flags and build eligibility unchanged.

The optional [desktop comparison](LAUNCHER.md#diagnóstico-aprofundado) runs
separately from quick inspection. It reads the selected files in bounded
chunks, calculates whole-file and region groups, and checks CIA metadata
and content index zero against internal TMD digests. Outer encryption
makes the content comparison unavailable. Groups are local to each run.
Changing an input during reading invalidates its results. No signature
verification, key handling or dispatch changes are involved.

The `plan` output includes `input_inspection` and `ready_for_attempt`.
For encrypted CIA or NCCH inputs, `build` and `run` stop before hashing the entire
file or executing an upstream process. This deliberate plaintext-only adapter
policy does not pass key material or enable upstream automatic decryption.
Use an authorized local plaintext backup. No files are modified or uploaded.
See the [NCCH format](https://3dbrew.org/wiki/NCCH) for the NoCrypto bit and
[NCSD format](https://3dbrew.org/wiki/NCSD) for partition metadata.

## CIA support (Linux, experimental)

```sh
python3 tools/backend3ds.py inspect ~/local/authorized-backup.cia
python3 tools/backend3ds.py build ~/local/authorized-backup.cia --provider nathsou --checkout ~/dev/3dsrecomp
python3 tools/backend3ds.py run ~/local/authorized-backup.cia --provider nathsou --checkout ~/dev/3dsrecomp
```

Only the pinned Linux backend currently routes CIA. Both encryption layers
must indicate plaintext and the first TMD content must be program index 0.
For encrypted outer content, `ncch_flags` is null because the inner header
cannot be read directly. No keys, installation, DLC/update merging, ticket
authentication, or signature/content hash verification are implemented.
Header inspection and dispatch are tested with original synthetic packages;
commercial CIA execution has not been verified. See
[CIA](https://3dbrew.org/wiki/CIA) and [TMD](https://3dbrew.org/wiki/Title_metadata).

## Common behavior and limitations

- `doctor` checks selected prerequisites, not all system libraries.
- `inspect` checks headers and the ExHeader digest without modifying, extracting or hashing the entire image.
- `plan` performs basic bounded header checks and SHA-256 fingerprinting and
  prints an argument vector; it does not execute the backend or create cache data.
- `build` / `run` execute trusted local upstream programs without a shell.
- CTRNative cache is external, namespaced by input, launcher revision and hashes
  of the supplied executable files (not their dependent libraries).
- CTRNative also checks the recompiler checkout pin and probes executable usage
  for generate/--hints before execution; this is a capability check, not proof
  the source tree produced the executable.
- Use a clean dedicated checkout at the default pin or opt into an explicitly
  specified full SHA with `--revision`. The pin checks HEAD and tracked changes,
  not a signature, binary provenance, or a full audit. Review tools before use.
- The Python wrapper is not a security sandbox. Upstream executes with the
  local user's permissions. No automatic download, installs or updates.
- No automatic decryption/key handling. Use prepared local authorized input.
- macOS is outside the project target platforms; adapter execution is disabled on Darwin.
- Android ARM64 is **not yet enabled** for these adapter execution modes.
  The portable C++ core cross-build is independent of a working 3DS runtime.
- No physical device, real game, homebrew execution, or graphics benchmark has
  been validated. Tests use synthetic container headers and a mock process.
