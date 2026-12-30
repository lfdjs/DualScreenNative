import argparse
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import backend3ds as b


def fixture(path, ncsd=False):
    raw = bytearray(1024 if ncsd else 512)
    raw[0x100:0x104] = b"NCSD" if ncsd else b"NCCH"
    if ncsd:
        struct.pack_into("<II", raw, 0x120, 1, 1)
        raw[0x300:0x304] = b"NCCH"
    path.write_bytes(raw)
    return path


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="dsn test ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.checkout = self.root / "upstream checkout"
        self.checkout.mkdir()
        (self.checkout / "tools").mkdir()
        for name in ("ctrn.py", "port.py"):
            (self.checkout / "tools" / name).write_text("# synthetic mock\n")
        self.image = fixture(self.root / "synthetic file.3ds", True)
        self.args = argparse.Namespace(provider="nathsou", operation="plan", action="build",
                    checkout=str(self.checkout), revision=None, image=str(self.image),
                    recompiler=sys.executable, compiler=sys.executable, host_exe=sys.executable,
                    recompiler_checkout=str(self.root/"recompiler"), recompiler_revision=None,
                    cache=str(self.root / "cache"))

    def plan(self, host="Linux"):
        with patch.object(b, "checkout_revision", side_effect=lambda checkout, expected: expected):
            return b.make_plan(self.args, host)

    def test_ncch(self):
        self.assertEqual(b.inspect_input(fixture(self.root/"fake.cxi"), "ctrnative"), "NCCH")

    def test_ncsd(self):
        self.assertEqual(b.inspect_input(self.image, "ctrnative"), "NCSD")

    def test_truncated_partition(self):
        self.image.write_bytes(self.image.read_bytes()[:700])
        with self.assertRaises(b.BackendError):
            b.inspect_input(self.image, "ctrnative")

    def test_wrong_signature(self):
        self.image.write_bytes(bytes(512))
        with self.assertRaises(b.BackendError):
            b.inspect_input(self.image, "ctrnative")

    def test_ds_rejection(self):
        with self.assertRaises(b.BackendError):
            b.inspect_input(fixture(self.root/"fake.nds"), "ctrnative")

    def test_3dsx_preflight(self):
        p = self.root / "homebrew.3dsx"
        data = bytearray(32)
        data[:4] = b"3DSX"
        struct.pack_into("<H", data, 4, 32)
        p.write_bytes(data)
        self.assertEqual(b.inspect_input(p, "nathsou"), "3DSX")
        with self.assertRaises(b.BackendError):
            b.inspect_input(p, "ctrnative")

    def test_nathsou_build_vector(self):
        p = self.plan()
        name = "dsn" + b.PINS["nathsou"]["revision"][:12] + hashlib.sha256(self.image.read_bytes()).hexdigest()
        self.assertEqual(p["command"], [sys.executable, str(self.checkout/"tools/port.py"),
                                         str(self.image), name])
        self.assertTrue(p["supported_host"])
        self.assertFalse((self.checkout/"data").exists())

    def test_nathsou_run_vector(self):
        self.args.action = "run"
        p = self.plan()
        self.assertEqual(p["command"], [p["executable"], p["data"]])

    def test_ctrnative_build_vector(self):
        self.args.provider = "ctrnative"
        p = self.plan("Windows")
        self.assertEqual(p["command"][:3], [sys.executable, str(self.checkout/"tools/ctrn.py"), str(self.image)])
        self.assertEqual(p["command"][-1], "--build-only")
        self.assertEqual(p["command"][p["command"].index("--cache")+1], p["cache"])
        self.assertFalse(Path(p["cache"]).exists())
        self.assertEqual(p["recompiler_revision"], b.CTRN_RECOMP_REV)

    def test_ctrnative_run_vector_and_change_namespace(self):
        self.args.provider = "ctrnative"
        self.args.action = "run"
        p = self.plan("Windows")
        self.assertNotIn("--build-only", p["command"])
        raw = bytearray(self.image.read_bytes()); raw[-1] = 1; self.image.write_bytes(raw)
        self.assertNotEqual(p["cache"], self.plan("Windows")["cache"])

    def test_unsupported_android_rejected_before_execution(self):
        self.args.provider = "ctrnative"
        p = self.plan("Android")
        with self.assertRaises(b.BackendError):
            b.execute(p)

    def test_macos_rejected_before_execution(self):
        for provider in ("ctrnative", "nathsou"):
            with self.subTest(provider=provider):
                self.args.provider = provider
                plan = self.plan("Darwin")
                self.assertFalse(plan["supported_host"])
                with patch.object(b.subprocess, "run") as run:
                    with self.assertRaisesRegex(b.BackendError, "Darwin"):
                        b.execute(plan)
                    run.assert_not_called()

    def test_incompatible_recompiler_rejected(self):
        with patch.object(b.subprocess, "run", return_value=subprocess.CompletedProcess([],2,"","usage: analyze build port")):
            with self.assertRaises(b.BackendError):
                b.probe_recompiler(Path(sys.executable))

    def test_compatible_recompiler_usage(self):
        with patch.object(b.subprocess, "run", return_value=subprocess.CompletedProcess([],2,"","usage: 3dsrecomp generate <rom> <dir> [--hints <file>]")):
            b.probe_recompiler(Path(sys.executable))

    def test_invalid_checkout_revision(self):
        with self.assertRaises(b.BackendError):
            b.checkout_revision(self.checkout, "not-a-sha")

    def test_revision_mismatch(self):
        with patch.object(b, "git_output", return_value="b"*40):
            with self.assertRaises(b.BackendError):
                b.checkout_revision(self.checkout, "a"*40)

    def test_tracked_modification_rejected(self):
        with patch.object(b, "git_output", side_effect=["a"*40, " M tools/port.py"]):
            with self.assertRaises(b.BackendError):
                b.checkout_revision(self.checkout, "a"*40)

    def test_real_git_revision_and_dirty_checkout(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.checkout), *args],
                                  capture_output=True, text=True, check=True).stdout.strip()
        git("init")
        git("add", "tools")
        git("-c", "user.name=DSN Tests", "-c", "user.email=dsn@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-m", "Synthetic fixture")
        sha = git("rev-parse", "HEAD")
        self.assertEqual(b.checkout_revision(self.checkout, sha), sha)
        (self.checkout / "tools" / "port.py").write_text("# changed fixture")
        with self.assertRaises(b.BackendError):
            b.checkout_revision(self.checkout, sha)

    def test_missing_build_artifact_is_failure(self):
        p = self.plan()
        with patch.object(b.subprocess, "run", return_value=subprocess.CompletedProcess([],0)):
            with self.assertRaises(b.BackendError):
                b.execute(p)

    def test_subprocess_exit_propagated(self):
        p = self.plan()
        with patch.object(b.subprocess, "run", return_value=subprocess.CompletedProcess([],7)) as run:
            self.assertEqual(b.execute(p), 7)
            self.assertFalse(run.call_args.kwargs["shell"])

    def test_mock_pipeline_end_to_end(self):
        # Original fixture script, not upstream code; verifies real process
        # invocation, argument handling with spaces and artifact recognition.
        p = self.plan()
        script = self.checkout / "tools/port.py"
        script.write_text(
            "from pathlib import Path\nimport sys\n"
            "name=sys.argv[2]\nroot=Path.cwd()\n"
            "(root/'data'/name).mkdir(parents=True)\n"
            "dest=root/('build-'+name)/name\ndest.parent.mkdir()\n"
            "dest.write_text('mock artifact, not game code')\n"
        )
        self.assertEqual(b.execute(p), 0)
        self.assertTrue(Path(p["executable"]).is_file())
        self.assertEqual(Path(p["executable"]).read_text(), "mock artifact, not game code")


if __name__ == "__main__":
    unittest.main()
