# Local validation (2026-12-29)

Executed with GCC 14.2 on Linux x86-64:
- C++17 compile with -Wall -Wextra -Wpedantic -Werror: passed.
- Nine synthetic header cases: passed.
- AddressSanitizer and UndefinedBehaviorSanitizer regression run: passed with leak detection disabled (the execution environment does not support LeakSanitizer).
- CLI inspection of dynamically generated synthetic NDS header: passed.
- Unknown file format rejection, version and backend status: passed.

CMake was not installed locally; CMake configuration and the GitHub Actions desktop / Android compilation matrix have not executed. No Android APK, game runtime, commercial game test or performance result is included.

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
  and probe its usage. Its result is pending until GitHub Actions executes it.
- A real translator smoke test is configured in CI to generate C and compile a
  shared library from a temporary, original, arithmetic-only ARM fixture.
  No guest game or guest runtime is executed by the test.
