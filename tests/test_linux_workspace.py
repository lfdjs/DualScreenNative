import contextlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from tools import backend3ds as b


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux lazy backend")
class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="dsn-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "Projects with spaces" / "backend"
        self.cache = self.root / "cache"
        (self.source / "tools").mkdir(parents=True)
        (self.source / "runtime").mkdir()
        (self.source / "runtime/core.cpp").write_text("// synthetic runtime\n")
        (self.source / "tools/port.py").write_text(
            "import sys\nfrom pathlib import Path\n"
            "assert ' ' not in str(Path.cwd())\n"
            "assert Path(sys.argv[1]).is_file()\n"
            "name=sys.argv[2]\n(Path('data')/name).mkdir(parents=True,exist_ok=True)\n"
            "p=Path('build-'+name)/name\np.parent.mkdir(exist_ok=True)\n"
            "p.write_text('#!/bin/sh\\ntest -d \"$1\" && echo ok > save/test-output\\n')\n"
            "p.chmod(0o700)\n")
        self.git("init", "--quiet")
        self.git("add", "tools", "runtime")
        self.git("-c", "user.email=ci@example.invalid", "-c", "user.name=DSN Test",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "synthetic fixture")
        self.sha = self.git("rev-parse", "HEAD")
        self.image = self.root / "probe test.3dsx"
        self.image.write_bytes(b"3DSX"+b"\x20\x00"+bytes(26))
        (self.source/"untracked.3ds").write_bytes(b"do not copy")
        out = contextlib.redirect_stdout(io.StringIO())
        out.__enter__()
        self.addCleanup(out.__exit__, None, None, None)

    def git(self,*args):
        return subprocess.check_output(["git","-C",str(self.source),*args],text=True).strip()

    def plan(self, op):
        args=b.parser().parse_args([op,str(self.image),"--provider","nathsou",
                                    "--checkout",str(self.source),"--revision",self.sha,
                                    "--cache",str(self.cache)])
        return b.make_plan(args)

    def test_plan_is_read_only_and_no_reuse_of_bad_binary(self):
        plan=self.plan("plan")
        self.assertNotEqual(plan["cwd"],str(self.source))
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.plan("doctor")["build_workspace"],plan["cwd"])
        with self.assertRaisesRegex(b.BackendError,"Recompilar"):
            b.execute(self.plan("run"))
        self.assertFalse(self.cache.exists())

    def test_real_local_git_build_and_run(self):
        plan=self.plan("build")
        self.assertEqual(b.execute(plan),0)
        root=Path(plan["cwd"])
        self.assertTrue(b.lazy_path_ok(root))
        self.assertFalse((root/"untracked.3ds").exists())
        self.assertEqual(b.checkout_revision(root,self.sha),self.sha)
        run=self.plan("run")
        self.assertEqual(run["cwd"],plan["cwd"])
        self.assertEqual(b.execute(run),0)
        self.assertEqual((self.source/"save/test-output").read_text().strip(),"ok")
        self.assertEqual(self.git("status","--porcelain","--untracked-files=no"),"")
        self.assertEqual(b.execute(self.plan("build")),0)
        (root/"tools/port.py").write_text("unexpected local modification")
        with self.assertRaisesRegex(b.BackendError,"tracked changes"):
            b.execute(run)

    def test_unsafe_cache_and_long_paths(self):
        self.assertFalse(b.lazy_path_ok(Path("/tmp/"+"x"*230)))
        self.assertFalse(b.lazy_path_ok(Path("/tmp/a'b")))
        self.assertEqual(b.linux_workspace(self.root,self.sha,self.cache),self.root)
        with self.assertRaisesRegex(b.BackendError,"short cache"):
            b.linux_workspace(self.source,self.sha,self.root/"bad cache")

    def test_encrypted_input_never_creates_workspace(self):
        self.image=self.image.with_suffix(".cxi")
        data=bytearray(512)
        data[0x100:0x104]=b"NCCH"
        data[0x104]=1
        self.image.write_bytes(data)
        with self.assertRaisesRegex(b.BackendError,"encrypted"):
            self.plan("build")
        self.assertFalse(self.cache.exists())
