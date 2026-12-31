import argparse
import contextlib
import io
import json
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
from tools import integrity


def fixture(path, ncsd=False, encrypted=False):
    raw = bytearray(1024 if ncsd else 512)
    raw[0x100:0x104] = b"NCSD" if ncsd else b"NCCH"
    if ncsd:
        struct.pack_into("<II", raw, 0x120, 1, 1)
        raw[0x300:0x304] = b"NCCH"
    base = 512 if ncsd else 0
    struct.pack_into("<I", raw, base+0x104, 1)
    struct.pack_into("<Q", raw, base+0x118, 0x00040000D5000001)
    raw[base+0x18F] = 0 if encrypted else 4
    path.write_bytes(raw)
    return path


def cia_fixture(path, outer_encrypted=False, inner_encrypted=False, index=0, exheader=b""):
    # Original header-only test fixture, not an installable CIA.
    header, ticket, tmd = 0x2020, 0x140 + 0x164, 0x140 + 0x9C4 + 0x30
    align = lambda n: (n + 63) & ~63
    tik_off = align(header)
    tmd_off = tik_off + align(ticket)
    content_off = tmd_off + align(tmd)
    content_size = 512 + len(exheader)
    raw = bytearray(content_off + content_size)
    struct.pack_into("<IHHIIIIQ", raw, 0, header, 0, 0, 0, ticket, tmd, 0, content_size)
    raw[0x20] = 0x80
    struct.pack_into(">I", raw, tik_off, 0x10004)
    struct.pack_into(">I", raw, tmd_off, 0x10004)
    body = tmd_off + 0x140
    struct.pack_into(">Q", raw, body+0x4C, 0x00040000D5000001)
    struct.pack_into(">H", raw, body+0x9E, 1)
    struct.pack_into(">IHHQ", raw, body+0x9C4, 1, index, int(outer_encrypted), content_size)
    if not outer_encrypted:
        raw[content_off+0x100:content_off+0x104] = b"NCCH"
        struct.pack_into("<I", raw, content_off+0x104, content_size // 512)
        if exheader:
            struct.pack_into("<I", raw, content_off+0x180, len(exheader))
            raw[content_off+0x160:content_off+0x180] = hashlib.sha256(exheader).digest()
            raw[content_off+512:] = exheader
        struct.pack_into("<Q", raw, content_off+0x118, 0x00040000D5000001)
        raw[content_off+0x18F] = 0 if inner_encrypted else 4
    path.write_bytes(raw)
    return path


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="DSN private ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cia = cia_fixture(self.root/"private.cia", inner_encrypted=True, exheader=b"x"*1024)
        self.raw = bytearray(self.cia.read_bytes())
        self.start, _, _, self.body = b.cia_layout(io.BytesIO(self.raw), len(self.raw))
        self.records = self.body + 196 + 64*36
        self.raw[-1] ^= 1
        self.seal_fixture()

    def seal_fixture(self):
        sha = lambda data: hashlib.sha256(data).digest()
        table = self.body + 196
        self.raw[self.records+16:self.records+48] = sha(self.raw[self.start:])
        struct.pack_into(">HH", self.raw, table, 0, 1)
        self.raw[table+4:table+36] = sha(self.raw[self.records:self.records+48])
        self.raw[table-32:table] = sha(self.raw[table:self.records])
        self.cia.write_bytes(self.raw)

    def rows(self, *paths):
        rows = []
        def collect(kind, index, value):
            if kind == "row":
                self.assertEqual(index, len(rows))
                rows.append(value)
        integrity.compare(paths, collect, lambda: False)
        return rows

    def test_comparison_across_containers_and_missing_input(self):
        prefix = bytearray(512)
        prefix[256:260] = b"NCSD"
        struct.pack_into("<II", prefix, 288, 1, 3)
        short = self.root/"short.3ds"
        full = self.root/"another copy.3ds"
        original = self.raw[self.start:]
        original[-1] ^= 1
        short.write_bytes(prefix+original)
        full.write_bytes(short.read_bytes()+bytes(512))
        a, missing, b1, b2 = self.rows(self.cia, self.root/"lost.cia", full, short)
        for key in ("TMD_conteudo_0", "TMD_tabela", "TMD_registros"):
            self.assertEqual(a[key], "CONFERE")
        self.assertEqual(a["ExHeader"], "DIVERGE")
        self.assertIn("Erro", missing)
        self.assertEqual(b1["ExHeader"], "CONFERE")
        self.assertEqual(b1["NCCH_declara"], "Criptografia")
        for key in ("Grupo_ExHeader", "Grupo_NCCH"):
            self.assertEqual(b1[key], b2[key])
            self.assertNotEqual(a[key], b1[key])
        self.assertNotEqual(b1["Grupo_Arquivo"], b2["Grupo_Arquivo"])
        self.assertEqual(self.rows(full)[0]["Grupo_NCCH"], 1)
        text = integrity.report([a, missing, b1, b2])
        self.assertIn("[Item 4]", text)
        self.assertNotIn("private", text)
        self.assertNotIn(str(self.root), text)
        self.assertNotIn(hashlib.sha256(self.raw).hexdigest(), text)
        self.assertEqual(self.cia.read_bytes(), self.raw)

    def test_independent_tmd_checks(self):
        for pos, key in ((-1,"TMD_conteudo_0"), (self.records,"TMD_registros"),
                         (self.records-1,"TMD_tabela")):
            with self.subTest(key=key):
                raw = self.raw.copy()
                raw[pos] ^= 1
                self.cia.write_bytes(raw)
                row = self.rows(self.cia)[0]
                self.assertEqual(row[key], "DIVERGE")
                self.assertEqual(sum(v=="DIVERGE" for k,v in row.items() if k.startswith("TMD")), 1)

    def test_tmd_content_can_include_padding(self):
        self.raw.extend(bytes(512))
        struct.pack_into("<Q", self.raw, 24, 2048)
        struct.pack_into(">Q", self.raw, self.records+8, 2048)
        self.seal_fixture()
        self.assertEqual(self.rows(self.cia)[0]["TMD_conteudo_0"], "CONFERE")

    def test_encrypted_outer_cia_and_homebrew(self):
        outer = cia_fixture(self.root/"outer.cia", outer_encrypted=True)
        probe = self.root/"test.3dsx"
        probe.write_bytes(b"3DSX"+bytes([32])+bytes(27))
        a, h = self.rows(outer, probe)
        self.assertEqual(a["TMD_conteudo_0"], "Indisponível")
        self.assertEqual(a["ExHeader"], "Indisponível")
        self.assertEqual(h["ExHeader"], "Não se aplica")
        for row in (a,h):
            self.assertNotIn("Grupo_NCCH", row)
            self.assertIn("Grupo_Arquivo", row)

    def test_invalid_file_isolated_and_tmd_bounds(self):
        self.raw[self.body+196:self.body+200] = bytes.fromhex("0000ffff")
        self.cia.write_bytes(self.raw)
        bad = self.root/"broken.cxi"
        bad.write_bytes(bytes(10))
        a, b1 = self.rows(bad, self.cia)
        self.assertIn("Erro", a)
        self.assertEqual(b1["TMD_registros"], "INCONCLUSIVO")
        self.assertEqual(b1["Grupo_Arquivo"], 1)

    def test_cancel_does_not_publish_partial_rows(self):
        events = []
        with self.assertRaises(integrity.Cancelled):
            integrity.compare([self.cia], lambda *v: events.append(v), lambda: len(events)>1)
        self.assertTrue(all(event[0]=="progress" for event in events))

    def test_path_and_descriptor_can_use_different_file_ids(self):
        original = os.fstat
        def descriptor_stat(fd):
            from types import SimpleNamespace
            s = original(fd)
            return SimpleNamespace(st_dev=0, st_ino=0, st_size=s.st_size,
                                   st_mtime_ns=s.st_mtime_ns, st_ctime_ns=s.st_ctime_ns)
        with patch.object(os, "fstat", descriptor_stat):
            self.assertEqual(self.rows(self.cia)[0]["TMD_conteudo_0"], "CONFERE")

    def test_changed_file_invalidates_hashes(self):
        def changed(pos, size):
            with self.cia.open("ab") as f:
                f.write(b"changed")
        with self.assertRaisesRegex(ValueError, "alterado"):
            integrity.inspect(self.cia, changed, lambda: False)

    def test_multiple_chunks_and_exact_regions(self):
        path = self.root/"test.cxi"
        raw = self.raw[self.start:] + bytes(1048576)
        struct.pack_into("<I", raw, 260, len(raw)//512)
        path.write_bytes(raw + b"tail")
        steps = []
        _, hashes = integrity.inspect(path, lambda n, total: steps.append(n), lambda: False)
        self.assertGreater(len(steps), 1)
        self.assertEqual(hashes["NCCH"], hashlib.sha256(raw).digest())
        self.assertEqual(hashes["Arquivo"], hashlib.sha256(raw+b"tail").digest())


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

    def test_exheader_cia_matches_without_overriding_flags(self):
        path = cia_fixture(self.root/"test.cia", inner_encrypted=True, exheader=bytes(range(256))*4)
        before = path.read_bytes()
        with patch.object(b, "digest_file") as full, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(b.main(["inspect", str(path)]), 0)
            full.assert_not_called()
        info = json.loads(out.getvalue())
        self.assertEqual(info["exheader_status"], "match")
        self.assertFalse(info["ready_for_attempt"])
        with self.assertRaises(b.BackendError):
            b.require_plaintext(info)
        self.assertEqual(path.read_bytes(), before)

    def test_exheader_cia_mismatch_is_diagnostic_only(self):
        for encrypted in (True, False):
            with self.subTest(encrypted=encrypted):
                path = cia_fixture(self.root/"test.cia", inner_encrypted=encrypted, exheader=b"A"*1024)
                data = bytearray(path.read_bytes())
                data[-1] ^= 1
                path.write_bytes(data)
                info = b.inspect_image(path)
                self.assertEqual(info["exheader_status"], "mismatch")
                self.assertEqual(info["ready_for_attempt"], not encrypted)
                self.assertEqual(path.read_bytes(), data)

    def test_exheader_standard_offsets(self):
        for ext in ("cxi", "3ds", "cci"):
            with self.subTest(ext=ext):
                ncsd = ext != "cxi"
                path = fixture(self.root/("test."+ext), ncsd=ncsd)
                raw = bytearray(path.read_bytes())
                offset = len(raw) - 512
                if ncsd:
                    struct.pack_into("<I", raw, 0x124, 4)
                struct.pack_into("<I", raw, offset+0x104, 4)
                struct.pack_into("<I", raw, offset+0x180, 1024)
                raw[offset+0x160:offset+0x180] = hashlib.sha256(b"B"*1024).digest()
                path.write_bytes(raw + b"B"*1024 + b"C"*512)
                self.assertEqual(b.inspect_image(path)["exheader_status"], "match")

    def test_exheader_bounds_and_unsupported_sizes(self):
        path = fixture(self.root/"test.cxi")
        raw = bytearray(path.read_bytes())
        raw[0x160:0x180] = hashlib.sha256(bytes(1024)).digest()
        for length, expected in ((0, "absent"), (0xffffffff, "unsupported_size"),
                                 (512, "unsupported_size"), (1024, "out_of_bounds")):
            with self.subTest(length=length):
                struct.pack_into("<I", raw, 0x180, length)
                # Bytes beyond the declared NCCH must never be read as ExHeader.
                path.write_bytes(raw + bytes(1024))
                with patch.object(b.hashlib, "sha256") as digest:
                    self.assertEqual(b.inspect_image(path)["exheader_status"], expected)
                    digest.assert_not_called()

    def test_exheader_missing_hash(self):
        path = cia_fixture(self.root/"test.cia", exheader=bytes(1024))
        raw = bytearray(path.read_bytes())
        offset = len(raw) - 1536
        raw[offset+0x160:offset+0x180] = bytes(32)
        path.write_bytes(raw)
        self.assertEqual(b.inspect_image(path)["exheader_status"], "missing_hash")

    def test_cia_plaintext(self):
        path = cia_fixture(self.root/"original fixture.cia")
        report = b.inspect_image(path)
        self.assertEqual(report["input_format"], "CIA")
        self.assertFalse(report["cia_content_encrypted"])
        self.assertEqual(report["cia_title_id"], "00040000D5000001")
        self.assertEqual(report["ncch_flags"], "0x04")
        self.assertTrue(report["ready_for_attempt"])
        self.args.image = str(path)
        self.assertEqual(self.plan()["command"][2], str(path))

    def test_cia_outer_encryption(self):
        path = cia_fixture(self.root/"fixture.cia", outer_encrypted=True)
        report = b.inspect_image(path)
        self.assertTrue(report["cia_content_encrypted"])
        self.assertEqual(report["exheader_status"], "unavailable")
        self.assertIsNone(report["ncch_flags"])
        self.assertFalse(report["ready_for_attempt"])
        self.args.image = str(path)
        self.args.operation = "build"
        with patch.object(b, "digest_file") as digest:
            with self.assertRaisesRegex(b.BackendError, "CIA program content marked encrypted"):
                self.plan()
            digest.assert_not_called()

    def test_cia_inner_encryption(self):
        path = cia_fixture(self.root/"fixture.cia", inner_encrypted=True)
        report = b.inspect_image(path)
        self.assertFalse(report["cia_content_encrypted"])
        self.assertEqual(report["encryption"], "encrypted")
        with self.assertRaisesRegex(b.BackendError, "NCCH marked encrypted"):
            b.require_plaintext(report)

    def test_cia_provider_gate(self):
        with self.assertRaisesRegex(b.BackendError, "only to nathsou"):
            b.inspect_image(cia_fixture(self.root/"fixture.cia"), "ctrnative")

    def test_cia_missing_program(self):
        path = cia_fixture(self.root/"fixture.cia", index=1)
        with self.assertRaisesRegex(b.BackendError, "not program index"):
            b.inspect_image(path)

    def test_cia_truncated(self):
        path = cia_fixture(self.root/"fixture.cia")
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(b.BackendError, "section bounds"):
            b.inspect_image(path)

    def test_cia_content_bitmap_missing(self):
        path = cia_fixture(self.root/"fixture.cia")
        raw = bytearray(path.read_bytes()); raw[0x20] = 0
        path.write_bytes(raw)
        with self.assertRaisesRegex(b.BackendError, "not present"):
            b.inspect_image(path)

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

    def test_inspect_ncch_header_metadata(self):
        path = fixture(self.root/"fake.cxi")
        report = b.inspect_image(path)
        self.assertEqual(report["program_id"], "00040000D5000001")
        self.assertEqual(report["ncch_flags"], "0x04")
        self.assertEqual(report["encryption"], "plaintext_flag_set")
        self.assertTrue(report["ready_for_attempt"])
        self.assertEqual(report["ncch_offset"], 0)

    def test_inspect_ncsd_reads_executable_partition_not_outer_flags(self):
        raw = bytearray(self.image.read_bytes())
        raw[0x18f] = 4
        raw[0x38f] = 0
        self.image.write_bytes(raw)
        report = b.inspect_image(self.image)
        self.assertEqual(report["ncch_offset"], 512)
        self.assertEqual(report["encryption"], "encrypted")
        self.assertFalse(report["ready_for_attempt"])

    def test_other_flag_bits_do_not_hide_nocrypto(self):
        raw = bytearray(self.image.read_bytes())
        raw[0x38f] = 0x24
        self.image.write_bytes(raw)
        self.assertTrue(b.inspect_image(self.image)["ready_for_attempt"])

    def test_inspect_cli_read_only_no_provider_or_checkout(self):
        before = self.image.read_bytes()
        with patch.object(b.subprocess, "run") as run, patch.object(b,"digest_file") as digest:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(b.main(["inspect", str(self.image)]),0)
            run.assert_not_called()
            digest.assert_not_called()
        report=json.loads(out.getvalue())
        self.assertEqual(report["input_format"],"NCSD")
        self.assertEqual(self.image.read_bytes(), before)

    def test_encrypted_cli_report_and_build_gate(self):
        fixture(self.image, True, encrypted=True)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(b.main(["inspect", str(self.image)]),0)
        self.assertFalse(json.loads(out.getvalue())["ready_for_attempt"])
        self.args.operation = "build"
        with patch.object(b,"digest_file") as digest, patch.object(b.subprocess,"run") as run:
            with self.assertRaisesRegex(b.BackendError,"marked encrypted"):
                self.plan()
            digest.assert_not_called()
            run.assert_not_called()

    def test_encrypted_plan_cannot_execute(self):
        fixture(self.image, True, encrypted=True)
        p = self.plan()
        self.assertFalse(p["ready_for_attempt"])
        with patch.object(b.subprocess, "run") as run:
            with self.assertRaisesRegex(b.BackendError,"marked encrypted"):
                b.execute(p)
            run.assert_not_called()

    def test_ncch_declared_content_size_is_bounded(self):
        path=fixture(self.root/"bad.cxi")
        raw=bytearray(path.read_bytes());struct.pack_into("<I",raw,0x104,2)
        path.write_bytes(raw)
        with self.assertRaisesRegex(b.BackendError,"content size"):
            b.inspect_image(path)

    def test_nonstandard_media_unit_rejected(self):
        raw=bytearray(self.image.read_bytes())
        raw[0x18e]=1
        self.image.write_bytes(raw)
        with self.assertRaisesRegex(b.BackendError,"media unit"):
            b.inspect_image(self.image)

    def test_3dsx_inspection_not_ncch_encrypted(self):
        p=self.root/"homebrew.3dsx"
        raw=bytearray(32);raw[:4]=b"3DSX";struct.pack_into("<H",raw,4,32)
        p.write_bytes(raw)
        report=b.inspect_image(p)
        self.assertEqual(report["exheader_status"], "not_applicable")
        self.assertEqual(report["encryption"],"not_applicable")

    def test_missing_backend_args_clear_error(self):
        with contextlib.redirect_stderr(io.StringIO()) as out:
            self.assertEqual(b.main(["doctor"]),2)
        self.assertIn("--provider and --checkout",out.getvalue())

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
