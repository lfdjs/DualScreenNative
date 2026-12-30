#!/usr/bin/env python3
"""Run the original DSN probe locally and summarize observed backend metrics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

# Exact markers emitted by nathsou/3dsrecomp at the pinned revision.
MISS = re.compile(r"\[lazy\] no code at ([0-9a-fA-F]{8})\b")
LAZY = re.compile(r"\[lazy\] recompiling missing code at ([0-9a-fA-F]{8})\b")
PROBE = re.compile(r"DSN_PROBE FPS10=(\d+) frames=(\d+) input=(\d+) touch=(\d+) audio=(\d+)")
EXIT = re.compile(r"DSN_PROBE EXIT frames=(\d+) elapsed_ms=(\d+) input=(\d+) touch=(\d+) audio=(\d+)")


def summarize(log: str, perf: str = "") -> dict:
    misses = MISS.findall(log)
    attempts = LAZY.findall(log)
    samples = PROBE.findall(log)
    endings = EXIT.findall(log)
    instructions = None
    for line in perf.splitlines():
        columns = line.split(";")
        if len(columns) >= 3 and columns[2].strip() == "instructions":
            try:
                instructions = int(columns[0].strip())
            except ValueError:
                pass  # perf denied/unsupported/not counted
    report = {
        "probe_start_observed": "DSN_PROBE START" in log,
        "probe_exit_observed": bool(endings),
        "fps_samples": len(samples),
        "fps_latest": int(samples[-1][0])/10 if samples else None,
        "lazy_missing_code_log_events": len(misses),
        "lazy_recompilation_attempt_log_events": len(attempts),
        "lazy_recompilation_unique_addresses": len(set(x.lower() for x in attempts)),
        "host_retired_instructions": instructions,
        "guest_aot_instruction_count": None,
        "note": ("Lazy counts cover observed log lines only, not total dispatches or a proof of "
                 "zero fallback. perf measures the whole native process/runtime, not only guest "
                 "AOT code. Guest AOT instruction counting is not exposed by this backend."),
    }
    if endings:
        frames, elapsed, buttons, touches, beeps = map(int, endings[-1])
        report.update(frames=frames, elapsed_ms=elapsed, input_events=buttons,
                      touch_events=touches, queued_audio_pulses=beeps)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path, help="captured runtime stdout/stderr")
    p.add_argument("--perf", type=Path, help="optional perf stat --no-big-num -x ';' result")
    args = p.parse_args(argv)
    try:
        print(json.dumps(summarize(args.log.read_text(errors="replace"),
                                   args.perf.read_text(errors="replace") if args.perf else ""), indent=2))
        return 0
    except OSError as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
