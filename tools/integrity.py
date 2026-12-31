"""Opt-in local consistency checks. Reports omit paths, hashes and image bytes."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import struct

from tools import backend3ds as backend
from tools.launcher_support import EXHEADER_LABELS


class Cancelled(Exception):
    pass


def _compare(actual, expected):
    if not any(expected):
        return "SEM HASH"
    return "CONFERE" if actual == expected else "DIVERGE"


def _tmd(f, size, row):
    # cia_layout has checked the TMD boundaries, record count and content index.
    start, length, info, body = backend.cia_layout(f, size)
    meta = backend.read_exact(f, body, 196, size)
    count = struct.unpack_from(">H", meta, 158)[0]
    table = backend.read_exact(f, body + 196, 64 * 36, size)
    row["TMD_tabela"] = _compare(hashlib.sha256(table).digest(), meta[164:196])
    entries = body + 196 + len(table)
    row["TMD_registros"] = "INCONCLUSIVO"
    # Compare the group covering record zero, as in the standalone diagnostic.
    for first, num, expected in struct.iter_unpack(">HH32s", table):
        if first == 0 and num:
            if num <= count:
                data = backend.read_exact(f, entries, num * 48, size)
                row["TMD_registros"] = _compare(hashlib.sha256(data).digest(), expected)
            break
    if info["cia_content_encrypted"]:
        row["TMD_conteudo_0"] = "Indisponível"
        return None
    return start, length, backend.read_exact(f, entries + 16, 32, size)


def _stamp(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def inspect(path, progress, stop):
    """Stream once across the file, hashing overlapping regions in bounded chunks."""
    before = path.stat()
    info = backend.inspect_image(path)
    size = info["size_bytes"]
    offset = info.get("ncch_offset")
    length = info.get("ncch_size_bytes")
    ex = info["exheader_status"]
    row = {"Formato": info["input_format"], "ID": info.get("program_id") or info.get("cia_title_id"),
           "ExHeader": EXHEADER_LABELS[ex], "NCCH_declara": "—"}
    regions = {"Arquivo": (0, size)}
    if length:
        row["NCCH_declara"] = "Criptografia" if info["encryption"] == "encrypted" else "Aberto"
        regions["NCCH"] = (offset, offset + length)
        if ex in ("match", "mismatch", "missing_hash"):
            regions["ExHeader"] = (offset + 512, offset + 1536)
    elif info.get("cia_content_encrypted"):
        row["NCCH_declara"] = "Indisponível"
        row["CIA"] = "Criptografia externa declarada"
    with path.open("rb") as f:
        # On Windows the path and descriptor APIs can report different file
        # identifiers. Compare each API to its own initial snapshot.
        opened = os.fstat(f.fileno())
        if size != before.st_size or size != opened.st_size or _stamp(path.stat()) != _stamp(before):
            raise ValueError("Arquivo alterado durante a leitura")
        tmd = _tmd(f, size, row) if row["Formato"] == "CIA" else None
        if tmd:
            start, count, expected = tmd
            if (start, count) != (offset, length):
                regions["Conteudo"] = (start, start + count)
        digests = {key: hashlib.sha256() for key in regions}
        f.seek(0)
        pos = 0
        while pos < size:
            if stop():
                raise Cancelled
            chunk = memoryview(f.read(min(1024 * 1024, size - pos)))
            if not chunk:
                raise ValueError("Leitura incompleta")
            end = pos + len(chunk)
            for key, (lo, hi) in regions.items():
                if pos < hi and end > lo:
                    digests[key].update(chunk[max(lo - pos, 0):min(end, hi) - pos])
            pos = end
            progress(pos, size)
        if stop():
            raise Cancelled
        if _stamp(opened) != _stamp(os.fstat(f.fileno())) or _stamp(before) != _stamp(path.stat()):
            raise ValueError("Arquivo alterado durante a leitura")
    if tmd:
        content = digests.pop("Conteudo", None) or digests["NCCH"]
        row["TMD_conteudo_0"] = _compare(content.digest(), expected)
    return row, {key: digest.digest() for key, digest in digests.items()}


def compare(paths, emit, stop):
    """Emit indexed progress and complete rows only. Each call starts new groups."""
    groups = {}
    for index, path in enumerate(paths):
        if stop():
            raise Cancelled
        emit("progress", index, 0)
        last = 0

        def progress(pos, size):
            nonlocal last
            percent = pos * 100 // size
            if percent != last:
                emit("progress", index, percent)
                last = percent

        try:
            row, hashes = inspect(Path(path), progress, stop)
        except FileNotFoundError:
            row = {"Erro": "Arquivo ausente"}
        except backend.BackendError:
            row = {"Erro": "Formato não aceito ou cabeçalho inválido"}
        except OSError:
            row = {"Erro": "Falha de leitura ou permissão"}
        except ValueError as exc:
            row = {"Erro": str(exc)}
        else:
            for key, digest in hashes.items():
                group = groups.setdefault(key, {})
                row["Grupo_" + key] = group.setdefault(digest, len(group) + 1)
        emit("row", index, row)


def report(rows):
    lines = ["DualScreen Native • Diagnóstico aprofundado",
             "Mesma coluna e mesmo grupo indicam SHA-256 igual nesta análise.",
             "O TMD é uma referência interna. As assinaturas não foram validadas.",
             "DIVERGE não determina a causa. CONFERE não comprova que o jogo esteja aberto."]
    for index, row in enumerate(rows, 1):
        lines.extend(("", f"[Item {index}]"))
        lines.extend(f"{key} = {value}" for key, value in row.items() if value is not None)
    return "\n".join(lines) + "\n"
