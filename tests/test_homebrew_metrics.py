import unittest
from tools.homebrew_metrics import summarize


class HomebrewMetricsTests(unittest.TestCase):
    def test_observed_logs(self):
        report = summarize(
            "DSN_PROBE START audio=1\n"
            "[lazy] no code at 00100000 (lr=00100004)\n"
            "[lazy] recompiling missing code at 00100000\n"
            "DSN_PROBE FPS10=598 frames=60 input=2 touch=1 audio=1\n"
            "DSN_PROBE EXIT frames=120 elapsed_ms=2000 input=3 touch=1 audio=2\n",
            "123456;;instructions;100000;100.00;;\n")
        self.assertEqual(report["fps_latest"], 59.8)
        self.assertEqual(report["lazy_recompilation_attempt_log_events"], 1)
        self.assertEqual(report["host_retired_instructions"], 123456)
        self.assertEqual(report["frames"], 120)
        self.assertIsNone(report["guest_aot_instruction_count"])

    def test_no_invented_counters(self):
        report = summarize("", "<not supported>;;instructions;0;0;;")
        self.assertIsNone(report["fps_latest"])
        self.assertIsNone(report["host_retired_instructions"])
        self.assertFalse(report["probe_exit_observed"])
        self.assertEqual(report["lazy_recompilation_attempt_log_events"], 0)


if __name__ == "__main__":
    unittest.main()
