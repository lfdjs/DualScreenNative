# Local validation (2026-12-29)

Executed with GCC 14.2 on Linux x86-64:
- C++17 compile with -Wall -Wextra -Wpedantic -Werror: passed.
- Nine synthetic header cases: passed.
- AddressSanitizer and UndefinedBehaviorSanitizer regression run: passed with leak detection disabled (the execution environment does not support LeakSanitizer).
- CLI inspection of dynamically generated synthetic NDS header: passed.
- Unknown file format rejection, version and backend status: passed.

CMake was not installed locally; CMake configuration and the GitHub Actions desktop / Android compilation matrix have not executed. No Android APK, game runtime, commercial game test or performance result is included.
