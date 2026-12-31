"""Fetch the pinned, original DSN Probe and exercise the existing Linux backend."""
from __future__ import annotations

import argparse
import hashlib
import http.client
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import urllib.request

from tools import backend3ds as backend

REVISION = "74f741eba3bac6db6595baf6c639e368e84c847d"
ASSET = "homebrew/releases/probe-0.4.2/dsn_probe.3dsx"
URL = f"https://raw.githubusercontent.com/lfdjs/DualScreenNative/{REVISION}/{ASSET}"
BUNDLED = backend.ROOT / ASSET
SIZE = 147560
SHA256 = "a9485e0e73522b8fa0a41baca0e6bdd7c5252a93ad11a6ec2ecbde61461fbaf6"
STAGES = {
    "fetch": "Preparando DSN Probe",
    "inspect": "Inspecionando DSN Probe",
    "doctor": "Verificando ambiente",
    "build": "Recompilando DSN Probe",
    "run": "Executando DSN Probe",
    "inspect_only": "Inspeção concluída",
}


def stage(name):
    print(f"[probe/{name}] {STAGES[name]}", flush=True)


def destination(state_dir):
    return Path(state_dir) / "homebrew" / SHA256[:12] / "dsn_probe.3dsx"


def verify(data):
    if len(data) != SIZE or data[:4] != b"3DSX" or hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("DSN Probe inválido ou incompleto. O tamanho, o formato ou o SHA-256 diverge.")
    return data


def read_verified(path):
    with path.open("rb") as f:
        return verify(f.read(SIZE + 1))


def download():
    request = urllib.request.Request(URL, headers={"User-Agent": "DualScreenNative-Probe/0.5.1"})
    with urllib.request.urlopen(request, timeout=10) as response:
        return verify(response.read(SIZE + 1))


def acquire(state_dir, offline=False):
    path = destination(state_dir)
    if path.is_symlink():
        raise ValueError("Remova o link simbólico na pasta de cache do DSN Probe.")
    if path.exists():
        try:
            read_verified(path)
            print("Cópia em cache verificada.", flush=True)
            return path
        except ValueError:
            print("O cache está incompleto ou alterado. Restaurando o DSN Probe.", flush=True)
    data = None
    if not offline:
        print("Baixando o DSN Probe do repositório público do projeto…", flush=True)
        try:
            data = download()
        except (OSError, ValueError, http.client.HTTPException) as exc:
            print(f"Download indisponível ou inválido ({exc}). Tentando a cópia do projeto.", flush=True)
    if data is None:
        try:
            data = read_verified(BUNDLED)
        except (OSError, ValueError) as exc:
            raise ValueError("Não foi possível validar a cópia do projeto. Atualize o DualScreenNative "
                             "com git pull --ff-only e tente novamente.") from exc
        print("Usando o DSN Probe incluído no projeto.", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".probe-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        read_verified(temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return path


def run_probe(state_dir, provider, checkout, offline=False):
    stage("fetch")
    image = acquire(state_dir, offline)
    stage("inspect")
    read_verified(image)
    report = backend.inspect_image(image)
    if report["input_format"] != "3DSX" or not report["ready_for_attempt"]:
        raise ValueError("A inspeção do DSN Probe falhou.")
    print(f"DSN Probe • 3DSX • {SIZE} bytes • SHA-256 conferido\n{image}", flush=True)
    if platform.system() != "Linux" or provider != "nathsou":
        stage("inspect_only")
        print("Arquivo pronto para inspeção. A execução do 3DSX requer Linux e o provedor nathsou.")
        return 0

    def plan(action):
        args = backend.parser().parse_args([action] + ([] if action == "doctor" else [str(image)]) +
                                            ["--provider", "nathsou", "--checkout", checkout])
        return backend.make_plan(args)

    stage("doctor")
    if not checkout.strip() or not (Path(checkout).expanduser() / "tools/port.py").is_file():
        raise ValueError("Confira a pasta do backend nathsou. Ela precisa conter tools/port.py.")
    check = plan("doctor")
    if not check["ready_for_attempt"]:
        raise ValueError("Pré-requisitos ausentes ou sistema incompatível. " + ", ".join(check["missing_tools"]))
    for action in ("build", "run"):
        stage(action)
        current = plan(action)
        if current["input_format"] != "3DSX" or current["image_sha256"] != SHA256:
            raise ValueError("O arquivo mudou durante o teste. Operação interrompida.")
        print(f"Executável Linux previsto em {current['executable']}", flush=True)
        rc = backend.execute(current)
        if rc:
            print(f"A etapa {action} falhou com código {rc}. Consulte as mensagens anteriores.")
            return rc
    print("Processo encerrado. Confira o cubo, as duas telas e o áudio no teste visual.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".dualscreen-native")
    parser.add_argument("--provider", choices=backend.PINS, required=True)
    parser.add_argument("--checkout", required=True)
    parser.add_argument("--offline", action="store_true", help="Use the bundled or cached Probe only")
    args = parser.parse_args(argv)
    try:
        return run_probe(args.state_dir, args.provider, args.checkout, args.offline)
    except (OSError, ValueError, backend.BackendError, subprocess.TimeoutExpired) as exc:
        print(f"[probe] {exc}", file=sys.stderr, flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
