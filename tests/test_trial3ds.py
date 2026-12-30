from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import tempfile
import unittest

from tools import backend3ds as b, trial_3ds as trial

class TrialTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.args=SimpleNamespace(confirm_local=True, operation="build", report=str(self.root/"report.json"), provider="nathsou")
        self.plan={"provider":"nathsou","host":"Linux","revision":"a"*40,"input_format":"NCCH","action":"build","supported_host":True}

    def test_explicit_confirmation(self):
        self.args.confirm_local=False
        with patch.object(b,"make_plan") as plan:
            with self.assertRaises(b.BackendError): trial.run_trial(self.args)
            plan.assert_not_called()

    def test_windows_bundle(self):
        host=self.root/"ctrnative.exe"
        host.write_bytes(b"fixture")
        with self.assertRaises(b.BackendError): trial.check_windows_bundle(host)
        for name in trial.WINDOWS_HOST_FILES:
            (self.root/name).write_bytes(b"mock")
        trial.check_windows_bundle(host)

    def test_exit_does_not_claim_gameplay(self):
        with patch.object(b,"make_plan",return_value=self.plan),patch.object(b,"execute",return_value=0):
            self.assertEqual(trial.run_trial(self.args),0)
        r=json.loads(Path(self.args.report).read_text())
        self.assertEqual(r["gameplay"],"not_verified")
        self.assertEqual(r["native_execution"],"unverified")
        self.assertEqual(r["exit_code"],0)

    def test_nonzero_exit(self):
        with patch.object(b,"make_plan",return_value=self.plan),patch.object(b,"execute",return_value=7):
            self.assertEqual(trial.run_trial(self.args),7)
        self.assertEqual(json.loads(Path(self.args.report).read_text())["exit_code"],7)

    def test_existing_report_not_overwritten(self):
        path=Path(self.args.report)
        path.write_text("existing")
        with patch.object(b,"make_plan") as plan:
            with self.assertRaises(b.BackendError): trial.run_trial(self.args)
            plan.assert_not_called()
        self.assertEqual(path.read_text(),"existing")

    def test_unsupported_host(self):
        self.plan["supported_host"]=False
        with patch.object(b,"make_plan",return_value=self.plan),patch.object(b,"execute") as call:
            with self.assertRaises(b.BackendError): trial.run_trial(self.args)
            call.assert_not_called()

if __name__ == "__main__":
    unittest.main()
