#!/usr/bin/env python3
"""DualScreen Native desktop launcher. Start with python -m tools.launcher."""
from __future__ import annotations

import argparse
import platform
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

from tools import launcher_support as core
from tools import probe_runner as probe
from tools.integrity_window import IntegrityWindow


BG = "#101720"
PANEL = "#182330"
FIELD = "#101a26"
EDGE = "#304151"
TEXT = "#edf4fa"
MUTED = "#a6b8c8"
ACCENT = "#62ded6"
GREEN = "#7de4ad"
AMBER = "#f4c57e"
RED = "#ff9499"
FONT = "Segoe UI" if platform.system() == "Windows" else "DejaVu Sans"
MONO = "Consolas" if platform.system() == "Windows" else "DejaVu Sans Mono"
FILE_TYPES = [("Nintendo 3DS / Homebrew", "*.3ds *.cci *.cxi *.cia *.3dsx"),
              ("Todos os arquivos", "*")]


class Launcher:
    def __init__(self, root, state_dir=None, test=False):
        self.root = root
        self.state_dir = Path(state_dir or core.STATE_DIR)
        self.test = test
        self.host = platform.system()
        self.job = None
        self.operation = None
        self.probe_stage = None
        self.inspection = None
        self.inspected_path = None
        self.latest_log = None
        self.closing = False
        self.started = 0.0
        self.last_result = None
        self.settings = core.load_settings(self.state_dir / "launcher.json")
        self.fields = {key: tk.StringVar(value=val) for key, val in self.settings.items()}
        self.image = tk.StringVar()
        self.filename = tk.StringVar(value="Nenhum arquivo selecionado")
        self.format_value = tk.StringVar(value="—")
        self.crypto_value = tk.StringVar(value="—")
        self.exheader_value = tk.StringVar(value="—")
        self.size_value = tk.StringVar(value="—")
        self.program_value = tk.StringVar(value="—")
        self.inspect_hint = tk.StringVar(value="Selecione um arquivo local para verificar o cabeçalho.")
        self.host_hint = tk.StringVar(value="")
        self.doctor_value = tk.StringVar(value="Não verificado")
        self.job_status = tk.StringVar(value="Aguardando")
        self.job_detail = tk.StringVar(value="Nenhuma operação iniciada.")
        self.fps_value = tk.StringVar(value="—")
        self.lazy_value = tk.StringVar(value="—")
        self.log_info = tk.StringVar(value="Os logs permanecem no computador.")
        self.buttons = {}
        self.inputs = []
        self.ctr_rows = []
        self._build()
        self.image.trace_add("write", self._image_changed)
        self.fields["provider"].trace_add("write", self._provider_changed)
        for key in core.FIELDS:
            self.fields[key].trace_add("write", self._config_changed)
        self._provider_changed()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(60, self._poll)

    def label(self, parent, text=None, var=None, color=TEXT, size=10, bold=False, bg=PANEL, **opts):
        return tk.Label(parent, text=text, textvariable=var, fg=color, bg=bg,
                        font=(FONT, size, "bold" if bold else "normal"), anchor="w", **opts)

    def button(self, parent, name, text, command, primary=False):
        b = tk.Button(parent, text=text, command=command,
                      bg=ACCENT if primary else "#263849",
                      fg="#10272c" if primary else TEXT, activebackground="#a2ede5" if primary else "#395366",
                      activeforeground="#101a26" if primary else TEXT,
                      disabledforeground="#8091a1", relief="flat", borderwidth=0,
                      font=(FONT, 10, "bold"), padx=12, pady=8, cursor="hand2")
        self.buttons[name] = b
        return b

    def card(self, parent):
        return tk.Frame(parent, bg=PANEL, highlightthickness=1, highlightbackground=EDGE)

    def section(self, parent, heading):
        return self.label(parent, heading, bold=True, size=12)

    def _path_row(self, parent, key, label, is_dir=False):
        row = tk.Frame(parent, bg=PANEL)
        self.label(row, label, color=MUTED, size=9).pack(anchor="w", pady=(0, 4))
        inner = tk.Frame(row, bg=PANEL)
        inner.pack(fill="x")
        ent = tk.Entry(inner, textvariable=self.fields[key], bg=FIELD, fg=TEXT,
                       insertbackground=TEXT, disabledbackground=FIELD, disabledforeground=MUTED,
                       relief="flat", highlightthickness=1, highlightbackground=EDGE, highlightcolor=ACCENT,
                       font=(FONT, 10))
        ent.pack(side="left", fill="x", expand=True, ipady=6)
        b = self.button(inner, "browse_" + key, "…", lambda: self._choose_path(key, is_dir))
        b.pack(side="right", padx=(6, 0))
        self.inputs.extend((ent, b))
        return row

    def _build(self):
        root = self.root
        root.title("DualScreen Native — Launcher 0.5.4-dev")
        root.configure(bg=BG)
        root.geometry("1160x780")
        root.minsize(1000, 700)
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TCombobox", foreground=TEXT, fieldbackground=FIELD, background=PANEL, arrowcolor=ACCENT, bordercolor=EDGE)
        style.map("TCombobox", fieldbackground=[("readonly", FIELD)], foreground=[("readonly", TEXT)])
        style.configure("TProgressbar", troughcolor=FIELD, background=ACCENT, bordercolor=EDGE, lightcolor=ACCENT, darkcolor=ACCENT)
        style.configure("Vertical.TScrollbar", background="#263849", troughcolor=FIELD, arrowcolor=MUTED, bordercolor=EDGE)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        head = tk.Frame(root, bg=BG, padx=24, pady=15)
        head.grid(row=0, column=0, sticky="ew")
        mark = tk.Canvas(head, width=44, height=44, bg=BG, highlightthickness=0)
        mark.create_rectangle(3, 3, 41, 22, outline=ACCENT, width=2)
        mark.create_rectangle(8, 27, 36, 42, outline=ACCENT, width=2)
        mark.create_line(11, 12, 29, 12, fill=ACCENT, width=2)
        mark.pack(side="left", padx=(0,12))
        brand = tk.Frame(head, bg=BG)
        brand.pack(side="left")
        self.label(brand, "DualScreen Native", size=20, bold=True, bg=BG).pack(anchor="w")
        self.label(brand, "Launcher experimental • Nintendo 3DS", color=MUTED, bg=BG, size=10).pack(anchor="w")
        tag = tk.Frame(head, bg=BG)
        tag.pack(side="right")
        self.label(tag, self.host + "  /  0.5.4-dev", bg=BG, color=ACCENT, bold=True).pack(anchor="e")
        self.label(tag, "Execução local", color=MUTED, bg=BG, size=9).pack(anchor="e")

        main = tk.Frame(root, bg=BG, padx=24)
        main.grid(row=1, column=0, sticky="nsew")
        main.columnconfigure(0, weight=0, minsize=340)
        main.columnconfigure(1, weight=1)
        main.rowconfigure(0, weight=1)

        # Scrollable configuration column, also fits Windows' extra tool paths.
        side = self.card(main)
        side.grid(row=0, column=0, sticky="nsew", padx=(0,12))
        side.configure(width=350)
        side.grid_propagate(False)
        side.rowconfigure(0, weight=1)
        side.columnconfigure(0, weight=1)
        self.config_canvas = tk.Canvas(side, bg=PANEL, highlightthickness=0)
        self.config_canvas.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(side, orient="vertical", command=self.config_canvas.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.config_canvas.configure(yscrollcommand=sb.set)
        body = tk.Frame(self.config_canvas, bg=PANEL, padx=15, pady=15)
        canvas_window = self.config_canvas.create_window((0,0), window=body, anchor="nw")
        body.bind("<Configure>", lambda _: self.config_canvas.configure(scrollregion=self.config_canvas.bbox("all")))
        self.config_canvas.bind("<Configure>", lambda e: self.config_canvas.itemconfigure(canvas_window, width=e.width))
        # Wheel events bubble from nested fields via the root binding.
        root.bind_all("<MouseWheel>", self._wheel, add="+")
        root.bind_all("<Button-4>", self._wheel, add="+")
        root.bind_all("<Button-5>", self._wheel, add="+")
        self.section(body, "Arquivo de origem").pack(anchor="w")
        self.label(body, var=self.filename, color=TEXT, size=11, bold=True,
                   wraplength=290, justify="left").pack(fill="x", pady=(12,4))
        self.label(body, ".3ds  .cci  .cxi  .cia  .3dsx", color=MUTED, size=9).pack(anchor="w")
        self.button(body, "file", "Selecionar arquivo", self.choose_image, True).pack(fill="x", pady=(9, 7))
        self.button(body, "inspect", "Inspecionar cabeçalho", lambda: self.action("inspect")).pack(fill="x")
        self.button(body, "integrity", "Diagnóstico aprofundado",
                    self.diagnose).pack(fill="x", pady=(7,0))
        self.button(body, "probe", "Baixar e testar homebrew",
                    lambda: self.action("probe")).pack(fill="x", pady=(7,0))
        tk.Frame(body, height=1, bg=EDGE).pack(fill="x", pady=13)
        self.section(body, "Backend e ferramentas").pack(anchor="w")
        self.label(body, "Provedor", color=MUTED, size=9).pack(anchor="w", pady=(10,4))
        self.provider = ttk.Combobox(body, textvariable=self.fields["provider"],
                                     values=("nathsou", "ctrnative"), state="readonly")
        self.provider.pack(fill="x", ipady=3)
        self.inputs.append(self.provider)
        self.label(body, var=self.host_hint, color=MUTED, size=9, wraplength=290,
                   justify="left").pack(fill="x", pady=(6,4))
        self._path_row(body, "checkout", "Pasta do backend", True).pack(fill="x", pady=7)
        for key, title, is_dir in (("recompiler_checkout","Checkout do recompilador",True),
                                   ("recompiler","Executável do recompilador",False),
                                   ("compiler","Compilador C/C++",False),
                                   ("host_exe","Executável CTRNative",False),
                                   ("cache","Pasta de cache",True)):
            row = self._path_row(body,key,title,is_dir)
            self.ctr_rows.append(row)
        self.button(body,"doctor","Verificar ambiente",lambda: self.action("doctor")).pack(fill="x", pady=(12,7))
        self.label(body,var=self.doctor_value,color=ACCENT,size=9,wraplength=286,
                   justify="left").pack(fill="x", pady=(0,9))
        self.button(body,"save","Salvar configuração",self.save).pack(fill="x")
        self.label(body,"Somente os caminhos do backend são gravados.",color=MUTED,
                   wraplength=286,justify="left",size=9).pack(fill="x",pady=(8,0))

        right = tk.Frame(main, bg=BG)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(2, weight=1)
        inspect = self.card(right)
        inspect.grid(row=0,column=0,sticky="ew",pady=(0,12))
        inspect.columnconfigure(0,weight=1)
        inspect_head = tk.Frame(inspect,bg=PANEL,padx=16,pady=12)
        inspect_head.grid(row=0,column=0,sticky="ew")
        self.section(inspect_head,"Inspeção do arquivo").pack(side="left")
        self.exheader_label = self.label(inspect_head, var=self.exheader_value,
                                         color=MUTED, bg=FIELD, bold=True, size=9,
                                         padx=9, pady=4)
        self.exheader_label.pack(side="right")
        self.label(inspect_head, "ExHeader · SHA-256", color=MUTED, size=9).pack(
            side="right", padx=8)
        values=tk.Frame(inspect,bg=PANEL,padx=16)
        values.grid(row=1,column=0,sticky="ew")
        for i,(label,var) in enumerate((("Formato",self.format_value),("Criptografia declarada",self.crypto_value),
                                       ("Tamanho",self.size_value),("Program / Title ID",self.program_value))):
            values.columnconfigure(i%2,weight=1,uniform="metadata")
            tile=tk.Frame(values,bg=FIELD,padx=10,pady=8)
            tile.grid(row=i//2,column=i%2,sticky="ew",padx=(0,6) if i%2==0 else (6,0),pady=(0,7))
            self.label(tile,label,color=MUTED,bg=FIELD,size=9).pack(anchor="w")
            value=self.label(tile,var=var,bg=FIELD,size=11,bold=True)
            value.pack(anchor="w",pady=(4,0))
            if var is self.crypto_value: self.crypto_label=value
        self.inspect_label=self.label(inspect,var=self.inspect_hint,color=MUTED,wraplength=540,
                                      justify="left",padx=16,pady=9,size=9)
        self.inspect_label.grid(row=2,column=0,sticky="ew")

        run_card=self.card(right)
        run_card.grid(row=1,column=0,sticky="ew",pady=(0,12))
        run_card.columnconfigure(0,weight=1)
        bar=tk.Frame(run_card,bg=PANEL,padx=16,pady=12)
        bar.grid(row=0,column=0,sticky="ew")
        self.section(bar,"Execução e diagnóstico").pack(side="left")
        self.status_label=self.label(bar,var=self.job_status,color=ACCENT,bold=True)
        self.status_label.pack(side="right")
        actions=tk.Frame(run_card,bg=PANEL,padx=16)
        actions.grid(row=1,column=0,sticky="ew")
        for i,(key,title,fn,primary) in enumerate((
            ("plan","Planejar",lambda:self.action("plan"),False),
            ("build","Recompilar",lambda:self.action("build"),True),
            ("run","Executar",lambda:self.action("run"),False),
            ("cancel","Parar",self.cancel,False))):
            actions.columnconfigure(i,weight=1)
            self.button(actions,key,title,fn,primary).grid(row=0,column=i,sticky="ew",padx=(0,6) if i<3 else 0)
        self.progress=ttk.Progressbar(run_card,mode="indeterminate")
        self.progress.grid(row=2,column=0,sticky="ew",padx=16,pady=(12,6))
        self.label(run_card,var=self.job_detail,color=MUTED,padx=16,pady=3,size=9,
                   wraplength=540,justify="left").grid(row=3,column=0,sticky="ew")
        metrics_row=tk.Frame(run_card,bg=PANEL,padx=16,pady=10)
        metrics_row.grid(row=4,column=0,sticky="ew")
        self.label(metrics_row,"FPS do Probe",color=MUTED,size=9).pack(side="left")
        self.label(metrics_row,var=self.fps_value,color=ACCENT,bold=True).pack(side="left",padx=(8,24))
        self.label(metrics_row,"Tentativas lazy observadas",color=MUTED,size=9).pack(side="left")
        self.label(metrics_row,var=self.lazy_value,color=ACCENT,bold=True).pack(side="left",padx=8)

        log_card=self.card(right)
        log_card.grid(row=2,column=0,sticky="nsew")
        log_card.rowconfigure(1,weight=1)
        log_card.columnconfigure(0,weight=1)
        log_head=tk.Frame(log_card,bg=PANEL,padx=12,pady=8)
        log_head.grid(row=0,column=0,sticky="ew",columnspan=2)
        self.section(log_head,"Console de atividade").pack(side="left")
        self.button(log_head,"export","Exportar log",self.export_log).pack(side="right")
        self.button(log_head,"clear","Limpar tela",self.clear_log).pack(side="right",padx=6)
        self.console=tk.Text(log_card,bg="#0c131c",fg="#d3e3ef",insertbackground=TEXT,
                             font=(MONO,10),wrap="word",height=8,borderwidth=0,padx=11,pady=10,
                             state="disabled")
        self.console.grid(row=1,column=0,sticky="nsew",padx=(12,0))
        scroll=ttk.Scrollbar(log_card,orient="vertical",command=self.console.yview)
        self.console.configure(yscrollcommand=scroll.set)
        scroll.grid(row=1,column=1,sticky="ns",padx=(0,12))
        self.label(log_card,var=self.log_info,color=MUTED,size=8,padx=12,pady=8,
                   wraplength=540,justify="left").grid(row=2,column=0,sticky="ew",columnspan=2)
        self._append("DualScreen Native — pronto.\nOs arquivos são processados localmente. A inspeção não verifica jogabilidade.\n")
        footer=tk.Frame(root,bg=BG,padx=24,pady=12)
        footer.grid(row=2,column=0,sticky="ew")
        self.label(footer,"Protótipo 3DS • Nintendo DS e Android: etapas futuras",color=MUTED,bg=BG,size=9).pack(side="left")
        self.label(footer,"Recompilação via backend externo",color=MUTED,bg=BG,size=9).pack(side="right")

    def _wheel(self,event):
        widget=event.widget
        while widget is not None:
            if widget is self.config_canvas:
                direction=-1 if getattr(event,"num",0)==4 or getattr(event,"delta",0)>0 else 1
                self.config_canvas.yview_scroll(direction*3,"units")
                return "break"
            widget=getattr(widget,"master",None)

    def _choose_path(self,key,is_dir):
        old=self.fields[key].get()
        start=Path(old).expanduser() if old else Path.home()
        folder=start if start.is_dir() else start.parent
        path=(filedialog.askdirectory(initialdir=str(folder)) if is_dir else
              filedialog.askopenfilename(initialdir=str(folder)))
        if path: self.fields[key].set(path)

    def choose_image(self):
        result=filedialog.askopenfilename(title="Selecionar arquivo 3DS",filetypes=FILE_TYPES)
        if result:
            self.image.set(result)
            self.action("inspect")

    def diagnose(self):
        if self.job:
            return
        theme = SimpleNamespace(bg=BG, panel=PANEL, text=TEXT, muted=MUTED, accent=ACCENT,
                                font=FONT, amber=AMBER, red=RED)
        self.diagnostics = IntegrityWindow(self, theme)

    def _set_exheader(self, status=None):
        color = MUTED
        if status == "match":
            color = GREEN
        elif status in core.EXHEADER_WARNINGS:
            color = AMBER
        self.exheader_value.set(core.EXHEADER_LABELS.get(status, "—"))
        self.exheader_label.configure(fg=color)

    def _image_changed(self,*_):
        self.inspection=None
        self.inspected_path=None
        self.filename.set(Path(self.image.get()).name if self.image.get() else "Nenhum arquivo selecionado")
        self.format_value.set("—"); self.crypto_value.set("—")
        self._set_exheader()
        self.size_value.set("—"); self.program_value.set("—")
        self.inspect_hint.set("Inspecione o cabeçalho antes de recompilar.")
        self.inspect_label.configure(fg=MUTED); self.crypto_label.configure(fg=TEXT)
        self._refresh()

    def _config_changed(self,*_):
        self.doctor_value.set("Não verificado")
        self._refresh()

    def _provider_changed(self,*_):
        provider=self.fields["provider"].get()
        full_probe = self.host == "Linux" and provider == "nathsou"
        self.buttons["probe"].configure(text="Baixar e testar homebrew" if full_probe else
                                       "Baixar e inspecionar homebrew")
        self.host_hint.set("Linux • nathsou / 3dsrecomp" if provider=="nathsou" else "Windows • CTRNative")
        if self.host not in core.backend.PINS[provider]["hosts"]:
            self.host_hint.set(self.host_hint.get()+" — indisponível neste sistema")
        for row in self.ctr_rows: row.pack_forget()
        if provider=="ctrnative":
            for row in self.ctr_rows:
                row.pack(fill="x",pady=6,before=self.buttons["doctor"])
        self._config_changed()

    def values(self):
        return {key:var.get() for key,var in self.fields.items()}

    def _refresh(self):
        busy=self.job is not None
        for widget in self.inputs:
            widget.configure(state="disabled" if busy else ("readonly" if widget is self.provider else "normal"))
        allowed=core.can_attempt(self.inspection,self.fields["provider"].get(),self.host)
        allowed=allowed and self.inspected_path==self.image.get()
        for key in ("plan","build","run"):
            self.buttons[key].configure(state="normal" if allowed and not busy else "disabled")
        for key in ("file","integrity","probe","doctor","save"):
            self.buttons[key].configure(state="disabled" if busy else "normal")
        self.buttons["inspect"].configure(state="normal" if self.image.get() and not busy else "disabled")
        self.buttons["cancel"].configure(state="normal" if busy else "disabled")
        self.buttons["export"].configure(state="normal" if self.latest_log and not busy else "disabled")

    def save(self):
        try:
            core.save_settings(self.values(),self.state_dir/"launcher.json")
            self._append("[launcher] Configuração salva localmente.\n")
        except OSError as e:
            messagebox.showerror("Configuração",str(e))

    def action(self,operation):
        if self.job: return
        if operation in ("plan","build","run") and not core.can_attempt(
                self.inspection,self.fields["provider"].get(),self.host):
            return
        try:
            if operation=="probe":
                self.probe_stage="fetch"
                cmd=[sys.executable, "-u", "-m", "tools.probe_runner",
                     "--state-dir", str(self.state_dir), "--provider", self.fields["provider"].get(),
                     "--checkout", self.fields["checkout"].get().strip()]
                if self.test:
                    cmd.append("--offline")
            else:
                cmd=core.command_for(operation,self.image.get(),self.values(),self.host)
        except ValueError as exc:
            self.job_status.set("Configuração incompleta")
            self.job_detail.set(str(exc))
            return
        self.operation=operation
        if operation == "inspect":
            self._set_exheader()
        self.last_result=None
        self.started=time.monotonic()
        self.job_status.set({"probe":"Preparando DSN Probe","inspect":"Inspecionando","doctor":"Verificando","plan":"Planejando",
                             "build":"Recompilando","run":"Executando"}[operation])
        self.status_label.configure(fg=ACCENT)
        self.job_detail.set("Processo em andamento; acompanhe o console.")
        if operation in ("run","probe"):
            self.fps_value.set("—"); self.lazy_value.set("—")
        self._append("\n──── " + self.job_status.get() + " ────\n")
        self.job=core.Job(cmd,operation,self.state_dir/"logs").start()
        self.progress.start(14)
        self._refresh()

    def _append(self,line):
        self.console.configure(state="normal")
        at_end=self.console.yview()[1]>=0.98
        self.console.insert("end",line)
        lines=int(self.console.index("end-1c").split(".")[0])
        if lines>4000: self.console.delete("1.0",f"{lines-3500}.0")
        if at_end: self.console.see("end")
        self.console.configure(state="disabled")

    def _poll(self):
        if self.job:
            for _ in range(180):
                try: kind,value=self.job.events.get_nowait()
                except queue.Empty: break
                if kind=="line":
                    self._append(value)
                    if self.operation=="probe" and value.startswith("[probe/"):
                        self._probe_update(value)
                    if self.operation in ("run","probe"):
                        for match in core.metrics.PROBE.finditer(value):
                            self.fps_value.set(f"{int(match.group(1))/10:.1f}")
                elif kind=="done":
                    self._completed(value)
                    break
            if self.job:
                self.job_detail.set(f"Em andamento • {time.monotonic()-self.started:.1f} s")
        if not self.closing or self.job:
            self.root.after(60,self._poll)
        else:
            self.root.destroy()

    def _probe_update(self, line):
        phase=line.partition("]")[0][7:]
        if phase not in probe.STAGES:
            return
        self.probe_stage=phase
        self.job_status.set(probe.STAGES[phase])
        if phase in ("doctor","inspect_only"):
            # Bind only the known, verified DSN file, never a path printed by a subprocess.
            path=probe.destination(self.state_dir)
            try:
                probe.read_verified(path)
                info=core.backend.inspect_image(path)
            except (OSError,ValueError,core.backend.BackendError) as exc:
                self._append(f"Falha ao validar o DSN Probe • {exc}\n")
                self.cancel()
                return
            self.image.set(str(path))
            self.inspection=info
            self.inspected_path=str(path)
            self.format_value.set("3DSX")
            self._set_exheader(info.get("exheader_status"))
            self.crypto_value.set("Não se aplica")
            self.crypto_label.configure(fg=GREEN)
            self.size_value.set(f"{info['size_bytes']/1024:.1f} KiB")
            self.program_value.set("—")
            self.inspect_hint.set("DSN Probe original • SHA-256 conferido")
            self.inspect_label.configure(fg=GREEN)
            self.doctor_value.set("Verificando…" if phase=="doctor" else "Não verificado")
        elif phase=="build":
            self.doctor_value.set("Pré-requisitos básicos OK")

    def _completed(self,result):
        op=self.operation
        self.last_result=result
        self.latest_log=result.log if result.log.is_file() else None
        self.job=None
        self.progress.stop()
        self.log_info.set(str(result.log) if self.latest_log else "Log não pôde ser gravado.")
        if result.cancelled:
            status,color="Interrompido",AMBER
        elif result.returncode==0:
            status,color="Concluído",GREEN
        else:
            status,color="Falha",RED
        self.job_status.set(status); self.status_label.configure(fg=color)
        self.job_detail.set(f"Saída {result.returncode} • {result.elapsed:.1f} s. "
                            + ("Resultado do processo; jogabilidade não verificada." if op in ("build","run") else
                               "Confira o relatório no console."))
        if op=="inspect":
            self.inspection=None
            self.inspected_path=None
            data=result.json_output() if not result.cancelled and result.returncode==0 else None
            self._set_exheader(data.get("exheader_status") if data else None)
            if data:
                self.inspection=data
                self.inspected_path=self.image.get()
                self.format_value.set(str(data.get("input_format","—")))
                self.crypto_value.set({"not_applicable":"Não se aplica","plaintext_flag_set":"Indica aberto",
                                       "encrypted":"Criptografado"}.get(data.get("encryption"),"Desconhecida"))
                self.size_value.set(f"{data.get('size_bytes',0)/1024**2:.2f} MiB")
                self.program_value.set(data.get("program_id") or data.get("cia_title_id") or "—")
                ready=data.get("ready_for_attempt")
                self.crypto_label.configure(fg=GREEN if ready else AMBER)
                warning = data.get("exheader_status") in core.EXHEADER_WARNINGS
                self.inspect_label.configure(fg=GREEN if ready and not warning else AMBER)
                self.inspect_hint.set(core.inspection_message(data))
            else:
                self.inspect_hint.set("Inspeção incompleta ou inválida; consulte o console.")
                self.inspect_label.configure(fg=RED)
                self.format_value.set("—"); self.crypto_value.set("—")
                self.size_value.set("—"); self.program_value.set("—")
        if op=="doctor":
            data=result.json_output()
            self.doctor_value.set("Pré-requisitos básicos OK" if data and data.get("ready_for_attempt")
                                  else "Verificação não aprovada; consulte o console")
        if op=="probe":
            phase=self.probe_stage
            if phase=="doctor":
                self.doctor_value.set("Verificação interrompida" if result.cancelled else
                                      "Confira o backend e os pré-requisitos")
            if result.cancelled:
                detail="Teste interrompido."
            elif result.returncode:
                detail={"fetch":"Falha na obtenção do DSN Probe.",
                        "inspect":"Inspeção do DSN Probe falhou.",
                        "doctor":"Confira a pasta do backend e as dependências.",
                        "build":"A recompilação falhou. A execução foi cancelada.",
                        "run":"O processo de teste retornou um erro."}.get(phase,"Falha no teste.")
                detail+=" Consulte o console."
            elif phase=="inspect_only":
                detail="Arquivo verificado. Para executar o 3DSX, use nathsou no Linux."
            else:
                detail="Processo encerrado. Confirme se houve imagem nas duas telas e áudio."
            self.job_detail.set(f"{detail} • {result.elapsed:.1f} s")
        if op=="run" or (op=="probe" and self.probe_stage=="run"):
            self.fps_value.set(f"{result.fps:.1f}" if result.fps is not None else "—")
            self.lazy_value.set(str(result.lazy_attempts))
            self._append("[launcher] Contadores observados no log: "
                         f"{result.lazy_attempts} lazy, {result.missing_events} faltas. "
                         "Zero eventos não prova 100% AOT.\n")
        self._append(f"[launcher] {status}: exit={result.returncode}\n")
        self._refresh()

    def cancel(self):
        if self.job:
            self.job.cancel()
            self.job_status.set("Interrompendo")
            self.buttons["cancel"].configure(state="disabled")

    def clear_log(self):
        self.console.configure(state="normal"); self.console.delete("1.0","end")
        self.console.configure(state="disabled")

    def export_log(self):
        if not self.latest_log: return
        path=filedialog.asksaveasfilename(defaultextension=".log",initialfile=self.latest_log.name,
                                          filetypes=[("Log","*.log"),("Todos","*")])
        if path:
            try: shutil.copyfile(self.latest_log,path)
            except (OSError,shutil.SameFileError) as e: messagebox.showerror("Exportar log",str(e))

    def close(self):
        if self.job:
            if not self.test and not messagebox.askyesno("Encerrar","Interromper o processo em andamento?"):
                return
            self.closing=True
            self.cancel()
        else:
            self.root.destroy()


def smoke_test(root, screenshot=None):
    """Exercise real GUI and CLI inspection with original minimal headers."""
    import hashlib
    import struct
    with tempfile.TemporaryDirectory(prefix="dsn launcher ") as folder:
        p=Path(folder)/"homebrew de teste.3dsx"
        data=bytearray(32); data[:4]=b"3DSX"; struct.pack_into("<H",data,4,32)
        p.write_bytes(data)
        app=Launcher(root,Path(folder)/"state",test=True)
        app.image.set(str(p))
        # Exercise both provider layouts without executing a backend.
        app.fields["provider"].set("ctrnative")
        root.update()
        app.fields["provider"].set("nathsou")
        app.action("inspect")
        deadline=time.monotonic()+12
        while app.job and time.monotonic()<deadline:
            root.update(); time.sleep(0.02)
        assert app.last_result and app.last_result.returncode==0, "inspection failed"
        assert app.format_value.get()=="3DSX" and app.inspection["ready_for_attempt"]
        assert app.exheader_value.get()=="Não se aplica"
        assert app.buttons["build"].cget("state")==("normal" if app.host=="Linux" else "disabled")
        # Use the same button and subprocess as a user, with offline retrieval.
        # Stop at inspection here so the smoke test never starts a game.
        app.fields["provider"].set("ctrnative")
        app.buttons["probe"].invoke()
        assert app.buttons["probe"].cget("state")=="disabled"
        deadline=time.monotonic()+15
        while app.job and time.monotonic()<deadline:
            root.update(); time.sleep(0.02)
        assert app.last_result and app.last_result.returncode==0
        assert app.probe_stage=="inspect_only"
        assert app.image.get()==str(probe.destination(app.state_dir))
        probe.read_verified(Path(app.image.get()))
        assert app.format_value.get()=="3DSX"
        assert app.exheader_value.get()=="Não se aplica"
        app.fields["provider"].set("nathsou")
        root.update()
        if app.host=="Linux":
            app.fields["checkout"].set(str(Path(folder)/"absent checkout"))
            app.buttons["probe"].invoke()
            deadline=time.monotonic()+15
            while app.job and time.monotonic()<deadline:
                root.update(); time.sleep(0.02)
            assert app.last_result and app.last_result.returncode==2
            assert app.probe_stage=="doctor" and "tools/port.py" in app.last_result.output
            assert "[probe/build]" not in app.last_result.output
        # Encrypted fixture must disable build/run.
        n=Path(folder)/"encrypted.3ds"
        raw=bytearray(1024); raw[0x100:0x104]=b"NCSD"
        struct.pack_into("<II",raw,0x120,1,1)
        raw[0x300:0x304]=b"NCCH"; struct.pack_into("<I",raw,0x304,1)
        n.write_bytes(raw)
        app.image.set(str(n)); app.action("inspect")
        deadline=time.monotonic()+12
        while app.job and time.monotonic()<deadline:
            root.update(); time.sleep(0.02)
        assert app.inspection and not app.inspection["ready_for_attempt"]
        assert app.exheader_value.get()=="Ausente"
        assert app.buttons["build"].cget("state")=="disabled"
        assert app.buttons["run"].cget("state")=="disabled"
        raw.extend(bytes(1024))
        struct.pack_into("<I",raw,0x124,3)
        struct.pack_into("<I",raw,0x304,3)
        struct.pack_into("<I",raw,0x380,1024)
        raw[0x360:0x380]=hashlib.sha256(bytes(1024)).digest()
        for expected in ("CONFERE", "DIVERGE"):
            n.write_bytes(raw)
            app.buttons["inspect"].invoke()
            deadline=time.monotonic()+12
            while app.job and time.monotonic()<deadline:
                root.update(); time.sleep(0.02)
            assert app.exheader_value.get()==expected
            assert app.buttons["build"].cget("state")=="disabled"
            assert app.buttons["run"].cget("state")=="disabled"
            raw[-1] ^= 1
        # Two containers, same program, independent of the main inspection gate.
        import unittest.mock as mock
        second=Path(folder)/"Cópia curta.3ds"
        second.write_bytes(n.read_bytes() + bytes(512))
        app.buttons["integrity"].invoke()
        dialog = app.diagnostics
        dialog.add([second, second])
        dialog.start_btn.invoke()
        deadline=time.monotonic()+12
        while dialog.running and time.monotonic()<deadline:
            root.update(); time.sleep(0.02)
        assert not dialog.running and len(dialog.rows)==2
        first, other = dialog.rows
        assert "Erro" not in first and "Erro" not in other, dialog.rows
        assert first["Grupo_NCCH"] == other["Grupo_NCCH"]
        assert first["Grupo_Arquivo"] != other["Grupo_Arquivo"]
        assert first["ExHeader"] == "DIVERGE"
        assert dialog.tree.set("1", "Grupo_NCCH") == "1"
        target = Path(folder)/"report.txt"
        with mock.patch.object(filedialog, "asksaveasfilename", return_value=str(target)):
            dialog.export_btn.invoke()
        report = target.read_text(encoding="utf-8")
        assert "[Item 2]" in report and second.name not in report
        root.update()
        if screenshot:
            subprocess.run(["scrot","-o",str(screenshot)],check=True)
        dialog.tree.selection_set("1")
        dialog.remove()
        assert dialog.paths == [n] and dialog.rows == [None]
        dialog.close()
        assert app.buttons["build"].cget("state")=="disabled"
        assert app.image.get()==str(n)
        app.image.set(str(p))
        assert app.exheader_value.get()=="—"
        root.destroy()
        print("GUI smoke test passed: 3DSX, Probe, NCSD gate, ExHeader, comparison and report export.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke-test",action="store_true",help="CI: original synthetic header inspection")
    parser.add_argument("--screenshot",type=Path,help="CI: capture smoke-test screen via scrot")
    args=parser.parse_args()
    try: root=tk.Tk()
    except tk.TclError as exc:
        parser.exit(2,f"Não foi possível abrir a interface: {exc}\n")
    if args.smoke_test:
        smoke_test(root,args.screenshot)
    else:
        Launcher(root)
        root.mainloop()


if __name__=="__main__":
    main()
