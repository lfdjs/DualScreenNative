import contextlib
import io
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import probe_runner as probe


class ProbeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="DSN homebrew ")
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.data = probe.read_verified(probe.BUNDLED)
        self.log = io.StringIO()
        redirect = contextlib.redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)

    def test_download_verify_and_cache(self):
        with patch.object(probe.urllib.request, "urlopen", return_value=io.BytesIO(self.data)) as fetch:
            path = probe.acquire(self.state)
            self.assertEqual(path, probe.destination(self.state))
            self.assertEqual(probe.read_verified(path), self.data)
            self.assertEqual(probe.acquire(self.state), path)
            fetch.assert_called_once()
            self.assertEqual(fetch.call_args.args[0].full_url, probe.URL)
            self.assertNotIn("/actions/", probe.URL)

    def test_offline_and_restore_corrupt_cache(self):
        with patch.object(probe.urllib.request, "urlopen", side_effect=OSError("offline")) as fetch:
            path = probe.acquire(self.state, offline=True)
            fetch.assert_not_called()
            path.write_bytes(b"3DSX")
            self.assertEqual(probe.read_verified(probe.acquire(self.state)), self.data)
            fetch.assert_called_once()

    def test_invalid_remote_and_invalid_bundle_never_installed(self):
        bad = self.state / "corrupt.3dsx"
        bad.write_bytes(self.data[:-1] + bytes([self.data[-1] ^ 1]))
        for data in (b"<html>404</html>", self.data+b"X", bad.read_bytes()):
            with self.subTest(length=len(data)), patch.object(probe, "BUNDLED", bad), \
                    patch.object(probe.urllib.request, "urlopen", return_value=io.BytesIO(data)):
                with self.assertRaises(ValueError):
                    probe.acquire(self.state)
                self.assertFalse(probe.destination(self.state).exists())

    def test_bad_response_falls_back_to_verified_copy(self):
        with patch.object(probe.urllib.request, "urlopen", return_value=io.BytesIO(b"not found")):
            self.assertEqual(probe.read_verified(probe.acquire(self.state)), self.data)

    def test_windows_is_inspection_only(self):
        with patch.object(platform, "system", return_value="Windows"), \
                patch.object(probe.backend, "make_plan") as plan:
            self.assertEqual(probe.run_probe(self.state, "ctrnative", "", True), 0)
            self.assertIn("[probe/inspect_only]", self.log.getvalue())
            plan.assert_not_called()

    def test_missing_backend_preserves_verified_file(self):
        with patch.object(platform, "system", return_value="Linux"), patch.object(probe.backend, "execute") as exe:
            with self.assertRaisesRegex(ValueError, "tools/port.py"):
                probe.run_probe(self.state, "nathsou", str(self.state / "missing"), True)
            self.assertEqual(probe.read_verified(probe.destination(self.state)), self.data)
            exe.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "POSIX synthetic backend")
    def test_real_cli_with_synthetic_build_and_run(self):
        checkout = self.state / "backend with spaces"
        (checkout / "tools").mkdir(parents=True)
        (checkout / "tools/port.py").write_text(
            "from pathlib import Path\nimport sys\n"
            "name=sys.argv[2]\n"
            "assert Path(sys.argv[1]).name == 'dsn_probe.3dsx'\n"
            "(Path('data')/name).mkdir(parents=True)\n"
            "out=Path('build-'+name)/name\nout.parent.mkdir()\n"
            "out.write_text('#!/bin/sh\\necho REACHED_TEST_RUNTIME\\n')\nout.chmod(0o700)\n")
        import subprocess
        with patch.object(probe.backend, "checkout_revision", side_effect=lambda p, rev: rev), \
                patch.object(probe.backend.shutil, "which", return_value="/test/tool"):
            # Use the real backend planner and both actual child processes.
            self.assertEqual(probe.run_probe(self.state, "nathsou", str(checkout), True), 0)
        self.assertIn("[probe/build]", self.log.getvalue())
        self.assertIn("[probe/run]", self.log.getvalue())

    def test_no_run_after_failed_doctor_or_build_or_hash_mismatch(self):
        (self.state / "tools").mkdir()
        (self.state / "tools/port.py").touch()
        doctor = {"ready_for_attempt":True}
        build = {"input_format":"3DSX","image_sha256":probe.SHA256,"executable":"test"}
        with patch.object(platform, "system", return_value="Linux"), \
                patch.object(probe.backend, "make_plan") as plan, \
                patch.object(probe.backend, "execute", return_value=9) as execute:
            plan.side_effect = [{"ready_for_attempt":False,"missing_tools":["cmake"]}]
            with self.assertRaisesRegex(ValueError, "cmake"):
                probe.run_probe(self.state, "nathsou", str(self.state), True)
            plan.side_effect = [doctor, dict(build, image_sha256="mismatch")]
            with self.assertRaisesRegex(ValueError, "mudou"):
                probe.run_probe(self.state, "nathsou", str(self.state), True)
            execute.assert_not_called()
            plan.side_effect = [doctor, build]
            self.assertEqual(probe.run_probe(self.state, "nathsou", str(self.state), True), 9)
            execute.assert_called_once_with(build)
            self.assertNotIn("[probe/run]", self.log.getvalue())
