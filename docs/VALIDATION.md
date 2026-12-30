# Local validation (2026-12-29)

Executed with GCC 14.2 on Linux x86-64:
- C++17 compile with -Wall -Wextra -Wpedantic -Werror: passed.
- Nine synthetic header cases: passed.
- AddressSanitizer and UndefinedBehaviorSanitizer regression run: passed with leak detection disabled (the execution environment does not support LeakSanitizer).
- CLI inspection of dynamically generated synthetic NDS header: passed.
- Unknown file format rejection, version and backend status: passed.

CMake was not installed locally at that milestone; desktop and Android builds are configured in GitHub Actions. No Android APK, game runtime, commercial game test or performance result is included.

## 0.2.0-dev: 3DS interface integration

- Reviewed and pinned CLI interfaces from upstream source; discovered CTRNative requires the multi-jeux fork, not Fearkov main, which lacks generate/--hints.
- Python standard-library regression suite: 20 passed (synthetic preflight,
  revision checks, command construction, cache isolation, error propagation,
  unsupported-platform gate, real subprocess invocation against a mock).
- Original C++ header tests retained.
- The real upstream toolchains, native GPU runtime and Android were not built or
  executed here; the machine lacks Rust, Clang, CMake, Ninja and Android NDK.
  The mock test is not an upstream or gameplay test.
- A CI job is configured to compile the real pinned multi-jeux translator on Linux
  and probe its usage. Run 52661716686 completed the real upstream translator smoke step.
- A real translator smoke test is configured in CI to generate C and compile a
  shared library from a temporary, original, arithmetic-only ARM fixture.
  No guest game or guest runtime is executed by the test.

## 0.3.0-dev: experimental native execution

- GCC 14.2 Linux x86-64: the guest-memory tests and runtime probe compile with
  strict C++17 warnings; 13 guarded guest-memory checks passed locally.
- The ABI header is taken from the pinned upstream checkout at build time;
  no upstream header or generated code is vendored.
- CI builds the real translator and probe, then executes original ARM code in
  three generated native libraries across six scenarios (arithmetic, guest
  memory, SVC stop, budget stop, missing entry, mismatched fingerprint).
- [GitHub Actions run 52663233082](https://github.com/lfdjs/DualScreenNative/actions/runs/52663233082)
  at commit `38444e10fad00f8d167ce2f7b6a35be086ec1b4c` passed the real
  upstream runtime job on Linux x86-64: arithmetic returned r0=12 (3 guest
  instructions); memory returned r0=12, r2=12 and stored 12 (5 instructions);
  SVC 0x42 was intercepted after 2 instructions; the budget and missing-entry
  stops and origin fingerprint mismatch rejection all passed. No interpreter
  requests occurred in the executed fixtures.
- Linux desktop tests and Android ARM64 static core cross-compilation passed in
  that run. Consult the run for the remaining desktop jobs.
- No commercial games, full kernel services or graphics are tested.

## 0.4.0-dev: process loader and local trial

- GCC 14.2 strict C++17: new loader, kernel and native runner compile; 15 loader/kernel checks passed locally.
- Existing 9 header and 13 memory checks retained.
- 27 Python tests passed locally (adapter and local trial including confirmation,
  missing Windows host dependencies and no gameplay claim from exit status).
- [Run 52664761423](https://github.com/lfdjs/DualScreenNative/actions/runs/52664761423)
  passed all four jobs: Windows/Linux desktop core, Android ARM64 static core,
  and real Linux translator/native dispatcher. The loaded original process
  exited cleanly after 3 handled SVCs, with zero interpreter requests. Stack,
  TLS, initialized data, BSS, debug output, ticks and exit were checked.
- The external Windows graphics/audio host is checked for required bundle files
  only. The GPU itself, actual commercial games, standard graphical homebrew gameplay and commercial
  compatibility remain unvalidated.

- [Run 52665374245](https://github.com/lfdjs/DualScreenNative/actions/runs/52665374245)
  at commit `286a54555dda18ddd6f721a7b53d504eb620161e` also passed all four jobs.
  The real translator emitted and built the original scoring demo, which
  completed four guest dispatches, produced expected score 2 and made zero
  interpreter requests. Loaded process and six prior probe scenarios also passed.
- 29 Python tests passed, including the PicaNative guarded memory callback and
  synthetic PPM validation. These are not real GPU execution; the local GPU
  probe requires a trusted host bundle. No commercial input was tested.

## 0.4.1-dev: local ROM inspection and early encryption gate

- 39 Python unit tests passed locally (including ten new metadata, encryption,
  malformed header, no-subprocess, no-hash, 3DSX and CLI argument tests).
- The standalone inspector reads bounded headers only. Tests use synthetic
  fixtures, including an NCSD executable partition with NoCrypto clear while
  the outer NCSD flags differ.
- Encrypted NCCH inputs are rejected for build/run before hashing or upstream
  subprocesses. Header success is not payload integrity or game compatibility.
- No actual commercial ROM, decryption keys or extracted game data used.
