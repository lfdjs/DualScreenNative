import json
from pathlib import Path
import queue
import sys
import tempfile
import time
import unittest

from tools import launcher_support as launcher


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="DSN paths ")
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)

    def test_inspect_has_no_checkout_or_provider(self):
        image = self.path / "original fixture.3dsx"
        cmd = launcher.command_for("inspect", str(image), {})
        self.assertEqual(cmd[-2:], ["inspect", str(image.resolve())])
        self.assertNotIn("--provider",cmd)

    def test_linux_build_command_preserves_space_and_metacharacters(self):
        image = self.path / "probe ; original.3dsx"
        settings = launcher.defaults("Linux")
        settings["checkout"] = str(self.path/"checkout with spaces")
        cmd = launcher.command_for("build",str(image),settings,"Linux")
        self.assertEqual(cmd[4],str(image.resolve()))
        self.assertEqual(cmd[-1],settings["checkout"])
        self.assertEqual(cmd[-3],"nathsou")
        self.assertNotIn("--cache",cmd)

    def test_windows_fields_and_host_gate(self):
        settings = launcher.defaults("Windows")
        for key in launcher.CTR_FIELDS:
            settings[key] = str(self.path/key)
        cmd = launcher.command_for("run",str(self.path/"input.cxi"),settings,"Windows")
        self.assertIn("--recompiler-checkout",cmd)
        self.assertIn("--host-exe",cmd)
        with self.assertRaises(ValueError):
            launcher.command_for("run",str(self.path/"input.cxi"),settings,"Linux")

    def test_doctor_works_without_image(self):
        cmd=launcher.command_for("doctor","",launcher.defaults("Linux"),"Linux")
        self.assertEqual(cmd[3],"doctor")

    def test_distinguish_outer_and_inner_cia_encryption(self):
        data = dict(input_format="CIA", encryption="encrypted", ready_for_attempt=False,
                    ncch_flags="0x00", cia_content_encrypted=False)
        self.assertIn("NCCH indica criptografia", launcher.inspection_message(data))
        self.assertIn("0x00", launcher.inspection_message(data))
        data.update(cia_content_encrypted=True, ncch_flags=None)
        self.assertIn("Não foi possível ler o NCCH", launcher.inspection_message(data))

    def test_exheader_diagnosis_is_separate_from_encryption(self):
        data = dict(input_format="CIA", encryption="encrypted", ready_for_attempt=False,
                    ncch_flags="0x00", cia_content_encrypted=False, exheader_status="mismatch")
        message = launcher.inspection_message(data)
        self.assertIn("NCCH indica criptografia", message)
        self.assertIn("causa é indeterminada", message)
        self.assertEqual(launcher.EXHEADER_LABELS["mismatch"], "DIVERGE")
        data["exheader_status"] = "match"
        self.assertIn("apenas o ExHeader", launcher.inspection_message(data))
        self.assertFalse(launcher.can_attempt(data, "nathsou", "Linux"))
        data.update(ready_for_attempt=True, encryption="plaintext_flag_set", exheader_status="missing_hash")
        self.assertIn("inconclusiva", launcher.inspection_message(data))

    def test_attempt_gate(self):
        for fmt in ("CIA","3DSX"):
            data={"ready_for_attempt":True,"input_format":fmt}
            self.assertTrue(launcher.can_attempt(data,"nathsou","Linux"))
            self.assertFalse(launcher.can_attempt(data,"ctrnative","Windows"))
        self.assertFalse(launcher.can_attempt({"ready_for_attempt":False},"nathsou","Linux"))
        self.assertFalse(launcher.can_attempt({"ready_for_attempt":True,"input_format":"NCCH"},"nathsou","Windows"))

    def test_settings_only_save_backend_paths(self):
        settings=launcher.defaults("Linux")
        settings["image"]="private.3ds"
        path=self.path/"config.json"
        launcher.save_settings(settings,path)
        self.assertNotIn("private.3ds",path.read_text())
        self.assertEqual(launcher.load_settings(path,"Linux")["checkout"],settings["checkout"])
        path.write_text("invalid JSON")
        self.assertEqual(launcher.load_settings(path,"Windows")["provider"],"ctrnative")

    def wait_for_job(self, job, timeout=10):
        lines=[]
        stop=time.monotonic()+timeout
        while time.monotonic()<stop:
            try: kind,value=job.events.get(timeout=0.3)
            except queue.Empty: continue
            if kind=="done":
                return value,lines
            lines.append(value)
        job.cancel()
        self.fail("job did not finish")

    def test_job_collects_real_subprocess_output_and_log(self):
        job=launcher.Job([sys.executable,"-u","-c",
                          "print('DSN_PROBE FPS10=599 frames=60 input=1 touch=0 audio=0'); "
                          "print('[lazy] recompiling missing code at 00100000'); raise SystemExit(7)"],
                         "run",self.path,cwd=self.path).start()
        result,lines=self.wait_for_job(job)
        self.assertEqual(result.returncode,7)
        self.assertEqual(result.fps,59.9)
        self.assertEqual(result.lazy_attempts,1)
        self.assertTrue(any("FPS10" in line for line in lines))
        self.assertIn("exit=7",result.log.read_text())

    def test_real_inspect_job(self):
        p=self.path/"fixture.3dsx"
        p.write_bytes(b"3DSX"+b"\x20\x00"+bytes(26))
        cmd=launcher.command_for("inspect",str(p),{})
        result,_=self.wait_for_job(launcher.Job(cmd,"inspect",self.path).start())
        self.assertEqual(result.returncode,0)
        self.assertEqual(result.json_output()["input_format"],"3DSX")

    def test_cancel_running_job(self):
        job=launcher.Job([sys.executable,"-u","-c","import time; print('ready'); time.sleep(30)"],
                         "run",self.path,cwd=self.path).start()
        kind,line=job.events.get(timeout=10)
        self.assertEqual(kind,"line")
        self.assertIn("ready",line)
        job.cancel()
        result,_=self.wait_for_job(job,12)
        self.assertTrue(result.cancelled)
        self.assertNotEqual(result.returncode,0)


if __name__=="__main__":
    unittest.main()
