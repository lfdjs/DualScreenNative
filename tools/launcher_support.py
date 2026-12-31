"""Display-independent launcher commands, process lifecycle and local settings."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import queue
import signal
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime

from tools import backend3ds as backend
from tools import homebrew_metrics as metrics

ROOT = backend.ROOT
STATE_DIR = Path.home() / ".dualscreen-native"
FIELDS = ("checkout", "recompiler_checkout", "recompiler", "compiler", "host_exe", "cache")
CTR_FIELDS = ("recompiler_checkout", "recompiler", "compiler", "host_exe")
OPERATIONS = ("inspect", "doctor", "plan", "build", "run")


def defaults(host=None):
    host = host or platform.system()
    provider = "ctrnative" if host == "Windows" else "nathsou"
    return {
        "provider": provider,
        "checkout": str(ROOT.parent / ("ctrnative" if provider == "ctrnative" else "3dsrecomp-linux")),
        "recompiler_checkout": str(ROOT.parent / "3dsrecomp"),
        "recompiler": "", "compiler": "", "host_exe": "",
        "cache": str(STATE_DIR / "cache"),
    }


def load_settings(path=None, host=None):
    path = path or STATE_DIR / "launcher.json"
    result = defaults(host)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            for key in result:
                val = data.get(key)
                if isinstance(val, str) and (key != "provider" or val in backend.PINS):
                    result[key] = val
    except (OSError, UnicodeError, ValueError):
        pass
    return result


def save_settings(settings, path=None):
    path = path or STATE_DIR / "launcher.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    # Only backend settings, not selected game paths or keys.
    data = {key: str(settings.get(key, "")) for key in ("provider", *FIELDS)}
    temp = path.with_name("." + path.name + "." + uuid.uuid4().hex)
    try:
        with temp.open("x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def command_for(operation, image, settings, host=None):
    if operation not in OPERATIONS:
        raise ValueError("Operação desconhecida.")
    cmd = [sys.executable, "-u", str(ROOT / "tools" / "backend3ds.py"), operation]
    if operation != "doctor":
        if not image.strip():
            raise ValueError("Selecione um arquivo local.")
        cmd.append(str(Path(image.strip()).expanduser().resolve()))
    # Standalone inspection deliberately works without a configured backend.
    if operation == "inspect":
        return cmd
    provider = settings.get("provider")
    if provider not in backend.PINS:
        raise ValueError("Selecione um backend.")
    host = host or platform.system()
    if not settings.get("checkout", "").strip():
        raise ValueError("Informe a pasta do backend.")
    if operation in ("plan", "build", "run") and host not in backend.PINS[provider]["hosts"]:
        raise ValueError("Backend indisponível neste sistema operacional.")
    cmd.extend(["--provider", provider, "--checkout", settings["checkout"].strip()])
    if provider == "ctrnative":
        # Doctor can report missing tools; plan/build/run need all of them.
        for key in (*CTR_FIELDS, "cache"):
            value = settings.get(key, "").strip()
            if value:
                cmd.extend(["--" + key.replace("_", "-"), value])
            elif operation != "doctor" and key != "cache":
                raise ValueError("Informe todos os caminhos do backend Windows.")
    return cmd


EXHEADER_LABELS = {
    "match": "CONFERE",
    "mismatch": "DIVERGE",
    "absent": "Ausente",
    "unsupported_size": "Tamanho atípico",
    "out_of_bounds": "Fora dos limites",
    "missing_hash": "Sem hash",
    "unavailable": "Indisponível",
    "not_applicable": "Não se aplica",
}
EXHEADER_WARNINGS = {"mismatch", "out_of_bounds", "unsupported_size", "missing_hash"}


def inspection_message(info):
    message = _header_message(info)
    status = info.get("exheader_status")
    if status == "mismatch":
        return message + " O hash do ExHeader diverge. A causa é indeterminada."
    if status == "match":
        return message + " A conferência cobre apenas o ExHeader."
    if status in EXHEADER_WARNINGS:
        return message + " Verificação do ExHeader inconclusiva."
    return message


def _header_message(info):
    if info.get("ready_for_attempt"):
        return "Cabeçalho permite tentativa. Compatibilidade ainda não verificada."
    if info.get("cia_content_encrypted"):
        return "O conteúdo principal do CIA indica criptografia. Não foi possível ler o NCCH."
    if info.get("encryption") == "encrypted":
        prefix = "CIA externo aberto. " if info.get("input_format") == "CIA" else ""
        return (prefix + f"NCCH indica criptografia (flags {info.get('ncch_flags')}). "
                "Recompilação bloqueada.")
    return "Inspeção não aprovada. Confira os detalhes no console."


def can_attempt(inspection, provider, host=None):
    if not inspection or not inspection.get("ready_for_attempt"):
        return False
    host = host or platform.system()
    if provider not in backend.PINS or host not in backend.PINS[provider]["hosts"]:
        return False
    return provider == "nathsou" or inspection.get("input_format") in ("NCSD", "NCCH")


@dataclass
class JobResult:
    returncode: int
    cancelled: bool
    log: Path
    output: str
    elapsed: float
    fps: float | None = None
    lazy_attempts: int = 0
    missing_events: int = 0
    build_probe: bool = False

    def json_output(self):
        try:
            data = json.loads(self.output)
            return data if isinstance(data, dict) else None
        except ValueError:
            return None


class Job:
    """Stream combined output to a queue and a complete local log; no shell."""
    def __init__(self, command, operation, log_dir=None, cwd=ROOT):
        self.command = list(command)
        self.operation = operation
        folder = Path(log_dir or STATE_DIR / "logs")
        self.log = folder / (datetime.now().strftime("%Y%m%d-%H%M%S") +
                             "-" + operation + "-" + uuid.uuid4().hex[:8] + ".log")
        self.cwd = Path(cwd)
        self.events = queue.Queue()
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._proc = None
        self._terminating = False
        self._thread = threading.Thread(target=self._work, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def cancel(self):
        self._cancel.set()
        self._schedule_termination()

    def _schedule_termination(self):
        with self._lock:
            proc = self._proc
            if proc is None or self._terminating or proc.poll() is not None:
                return
            self._terminating = True
        threading.Thread(target=self._terminate, args=(proc,), daemon=True).start()

    @staticmethod
    def _terminate(proc):
        try:
            if os.name == "nt":
                # Terminate this launched process tree, not unrelated processes.
                killer = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
                subprocess.run([str(killer), "/PID", str(proc.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               check=False, timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if proc.poll() is None:
                    proc.kill()
            else:
                os.killpg(proc.pid, signal.SIGTERM)
                time.sleep(0.7)
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        except (OSError, subprocess.TimeoutExpired):
            try:
                if proc.poll() is None:
                    proc.kill()
            except OSError:
                pass

    def _work(self):
        start = time.monotonic()
        rc = 2
        capture = []
        capture_size = 0
        fps = None
        lazy_attempts = missing_events = 0
        build_probe = False
        try:
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("x", encoding="utf-8") as log:
                log.write("Command: " + json.dumps(self.command, ensure_ascii=False) + "\n\n")
                log.flush()
                if not self._cancel.is_set():
                    env = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
                    kwargs = {"start_new_session": True} if os.name != "nt" else {
                        "creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
                    proc = subprocess.Popen(self.command, cwd=self.cwd, env=env, stdin=subprocess.DEVNULL,
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace",
                                            bufsize=1, shell=False, **kwargs)
                    with self._lock:
                        self._proc = proc
                    if self._cancel.is_set():
                        self._schedule_termination()
                    assert proc.stdout is not None
                    with proc.stdout:
                        for line in proc.stdout:
                            log.write(line)
                            log.flush()
                            self.events.put(("line", line))
                            if capture_size < 1024 * 1024:
                                capture.append(line[:1024*1024-capture_size])
                                capture_size += len(capture[-1])
                            for match in metrics.PROBE.finditer(line):
                                fps = int(match.group(1)) / 10
                            lazy_attempts += len(metrics.LAZY.findall(line))
                            missing_events += len(metrics.MISS.findall(line))
                            build_probe |= "DSN_PROBE START" in line
                    rc = proc.wait()
                log.write(f"\n[launcher] exit={rc} cancelled={self._cancel.is_set()}\n")
        except (OSError, ValueError) as exc:
            message = f"[launcher] {type(exc).__name__}: {exc}\n"
            self.events.put(("line", message))
            try:
                with self.log.open("a", encoding="utf-8") as log:
                    log.write(message)
            except OSError:
                pass
            self._schedule_termination()
        finally:
            result = JobResult(rc, self._cancel.is_set(), self.log, "".join(capture),
                               time.monotonic()-start, fps, lazy_attempts, missing_events, build_probe)
            self.events.put(("done", result))
