# DualScreen Native

**Experimental cross-platform research toolkit for Nintendo DS and Nintendo 3DS static recompilation.** Independent and unofficial; not affiliated with Nintendo.

## Current state: 0.2.0-dev

The portable C++17 core identifies NDS, NCSD and NCCH images and reads selected metadata from local files. The NDS parser validates the ARM7/ARM9 image ranges; the 3DS parser currently identifies container signatures only. The C++ core does not implement extraction, decryption, CPU translation, graphics or execution. A separate Python adapter now connects trusted, externally installed 3DS recompilation toolchains (CTRNative on Windows, and Nathan Soufflet's 3dsrecomp on Linux/macOS). It supports local planning, build and run commands; upstream execution is not yet verified on real homebrew or games. The workflow is designed for Linux, Windows and macOS; an Android ARM64 core cross-build is configured, but there is no APK yet.

## Build and test

Requires CMake 3.20+ and a C++17 toolchain.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

Linux/macOS (single-config build):
```sh
./build/dsn --version
./build/dsn backends
./build/dsn inspect /path/to/your/homebrew.nds
```

Windows (default Visual Studio generator):
```powershell
.\build\Release\dsn.exe --version
.\build\Release\dsn.exe backends
```

Android NDK: configure CMake with the NDK toolchain, `ANDROID_ABI=arm64-v8a` and `ANDROID_PLATFORM=android-26`. This produces the portable static library, not an Android application.

## Nintendo 3DS backend adapter

Requires Python 3.10+ and a separately installed, trusted upstream checkout and native toolchain. The adapter validates input headers, checks a pinned upstream revision, calculates local file fingerprints, prepares an argument vector and calls the selected upstream without a shell. No downloads occur automatically.

```sh
python tools/backend3ds.py --help
python -m unittest discover -s tests -p 'test_backend3ds.py' -v
```

See [3DS backend setup and commands](docs/BACKEND_3DS.md) for exact prerequisites and platform limitations.

## Goals

- Shared portable core and independent DS/3DS backend adapters.
- Ahead-of-time recompilation with explicitly measured fallback paths.
- Host-native graphics, audio, input and dual-screen presentation.
- Build/cache on the target device where feasible; desktop preparation as an alternative.
- Reproducible and deterministic synthetic/homebrew test suite.
- Android launcher, Windows/Linux/macOS interfaces after runtime bring-up.

See [architecture](docs/ARCHITECTURE.md) and [roadmap](docs/ROADMAP.md).

## External research

External research and dependencies (not vendored; CTRNative and Nathan's 3dsrecomp are invoked as separate processes):
- [CTRNative](https://github.com/zeranemesis/ctrnative)
- [3dsrecomp (Nathan Soufflet)](https://github.com/nathsou/3dsrecomp)
- [3dsrecomp (Fearkov)](https://github.com/fearkov/3dsrecomp)
- [NDSRecomp](https://github.com/RetroPortingToolKit/ndsrecomp)

Before integration, assess each upstream revision, license, attribution and transitive dependencies. This repository's original code is MIT-licensed; future upstream modules retain their own licenses. No compatibility claim is made.

Only local material the user is authorized to use is intended as input. Never submit or upload game images, game assets, keys, firmware, generated game code or compiled game modules to this repository or its CI. Tests use synthetic, original fixtures only.
