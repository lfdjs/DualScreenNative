# DSN Probe 3DS (original homebrew)

This test application is independent of Nintendo's commercial games and runs
via the separate pinned nathsou Linux backend. It has no RomFS, system font,
game assets, copyrighted music or downloadable firmware. All geometry, UI,
PICA shader and diagnostic sound are original. This is not yet a test of
the standalone DSN ABI 6 runtime or a commercial compatibility claim.

## One-click test

Run `python3 -m tools.launcher` and click **Baixar e testar homebrew** on
Linux/nathsou. The [launcher](LAUNCHER.md) fetches the original pinned
3DSX without a GitHub login, verifies the bytes and falls back to the
[versioned local copy](../homebrew/releases/probe-0.4.2/) if offline.
The automatic test uses only that reviewed build. Select locally rebuilt
variants manually via the normal file picker.

## Build the 3DSX

Get the `dsn-probe-3dsx` artifact from the successful **Portable core** GitHub
Actions run on main, or use official [devkitPro](https://devkitpro.org/wiki/Getting_Started)
with its 3DS development packages (devkitARM, libctru, Citro2D, Citro3D, picasso
and 3dsxtool):

```sh
make -C homebrew/probe3ds
```

If Docker is available, this separate toolchain does not require installing
compiler packages into Ubuntu:

```sh
docker run --rm -v "$PWD:/src" -w /src devkitpro/devkitarm:latest \
  make -C homebrew/probe3ds
```

The output is `homebrew/probe3ds/dsn_probe.3dsx`. Local build outputs are ignored by Git. The versioned release copy is tracked separately. An optional local build needs
no proprietary input. CI uses the same toolchain image; its tag is not pinned.

## Linux native trial

Use the previously checked, clean upstream checkout as a sibling directory.
If you downloaded the artifact rather than building, replace PROBE with the
path to the extracted file.

```bash
PROBE="$PWD/homebrew/probe3ds/dsn_probe.3dsx"
BACKEND="../3dsrecomp-linux"
mkdir -p "$HOME/dsn-logs"
python3 tools/backend3ds.py inspect "$PROBE"
set -o pipefail
python3 tools/backend3ds.py build "$PROBE" --provider nathsou --checkout "$BACKEND" \
  2>&1 | tee "$HOME/dsn-logs/probe-build.log"
# Run only after a successful build.
python3 tools/backend3ds.py run "$PROBE" --provider nathsou --checkout "$BACKEND" \
  2>&1 | tee "$HOME/dsn-logs/probe-run.log"
python3 tools/homebrew_metrics.py "$HOME/dsn-logs/probe-run.log"
```

Expected visual behavior (verify manually; not a claim of runtime success):
- Top screen: colored rotating 3D cube.
- Bottom: original pixel UI, measured frames/FPS, input/touch and queued audio counts.
- Arrow keys or pad rotate; X key on PC (3DS A) produces a short diagnostic pulse.
- Z key (3DS B) resets; S key (3DS X) toggles spinning; Q/W (L/R) adjust zoom.
- Mouse on lower screen tests touch; Enter (Start) exits. F2 changes screen layout.
- Audio initialization may fail or queued pulses may not be audible; test by listening.

## Host counters and fallback

The guest emits FPS samples and exit summaries through `svcOutputDebugString`.
If the backend does not print them, FPS is visible in the lower screen and
the log summary leaves the unavailable metrics null. Lazy recompilation
attempts are counted only from upstream `[lazy]` log lines. A zero observed
event count does not prove every instruction was AOT compiled.

For an optional **whole native process** retired-instruction count, use Linux
`perf` if installed and permitted by the user's current system configuration.
This does not measure guest-instruction counts or the percentage of generated
code; runtime, driver-facing work and other native activity are included.
It may be unsupported, inaccessible or multiplexed on some systems.

```bash
python3 tools/backend3ds.py plan "$PROBE" --action run --provider nathsou \
  --checkout "$BACKEND" > "$HOME/dsn-logs/probe-plan.json"
# Execute only the already-built executable under perf, not the Python adapter.
python3 - "$HOME/dsn-logs/probe-plan.json" "$HOME/dsn-logs/probe-perf.csv" <<'PY'
import json, subprocess, sys
from pathlib import Path
p = json.loads(Path(sys.argv[1]).read_text())
assert p["ready_for_attempt"] and p["action"] == "run"
raise SystemExit(subprocess.call(
    ["perf", "stat", "--no-big-num", "-x", ";", "-e", "instructions",
     "-o", sys.argv[2], "--", *p["command"]], cwd=p["cwd"]))
PY
python3 tools/homebrew_metrics.py "$HOME/dsn-logs/probe-run.log" \
  --perf "$HOME/dsn-logs/probe-perf.csv"
```

The optional perf run is a separate session from the captured log above.
Do not interpret their numbers as synchronized unless you capture that same
run. For exact AOT guest counters, explicit instrumentation of the external
backend is still needed. No logs or binaries are automatically uploaded.
