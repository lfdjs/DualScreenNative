"""Desktop comparison dialog. Only the UI thread touches Tk."""
from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from tools import integrity


COLUMNS = (
    ("name", "Arquivo", 212), ("NCCH_declara", "NCCH declara", 126),
    ("ExHeader", "ExHeader", 123), ("TMD_conteudo_0", "TMD · 0", 121),
    ("TMD_tabela", "Tabela", 105), ("TMD_registros", "Registros", 128),
    ("Grupo_ExHeader", "G. ExH", 68), ("Grupo_NCCH", "G. NCCH", 80),
    ("Grupo_Arquivo", "G. arq.", 66),
)


class IntegrityWindow(tk.Toplevel):
    def __init__(self, app, theme):
        super().__init__(app.root)
        self.title("DualScreen Native • Diagnóstico aprofundado")
        self.transient(app.root)
        self.configure(bg=theme.bg, padx=18, pady=16)
        self.geometry(f"{min(1160, self.winfo_screenwidth()-48)}x{min(580, self.winfo_screenheight()-85)}")
        self.minsize(760, 430)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.paths = []
        self.rows = []
        self.running = False
        self.stop = threading.Event()
        self.events = queue.Queue()
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        def label(parent, text, **opts):
            return app.label(parent, text, bg=theme.bg, **opts)

        def button(parent, title, command, primary=False):
            return tk.Button(parent, text=title, command=command, relief="flat", bd=0,
                             bg=theme.accent if primary else "#263849",
                             fg=theme.bg if primary else theme.text, cursor="hand2",
                             disabledforeground="#8296a8", padx=12, pady=8,
                             font=(theme.font, 10, "bold"))

        label(self, "Diagnóstico aprofundado", size=17, bold=True).grid(row=0, column=0, sticky="w")
        label(self, "Compare arquivos locais sem modificá-los. O diagnóstico não altera a liberação para recompilar.",
              color=theme.muted, size=9).grid(row=1, column=0, sticky="w", pady=(3, 12))
        bar = tk.Frame(self, bg=theme.bg)
        bar.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        self.add_btn = button(bar, "Adicionar arquivos", self.choose)
        self.remove_btn = button(bar, "Remover da lista", self.remove)
        self.start_btn = button(bar, "Analisar", self.start, True)
        self.cancel_btn = button(bar, "Parar", self.cancel)
        for widget in (self.add_btn, self.remove_btn, self.start_btn, self.cancel_btn):
            widget.pack(side="left", padx=(0, 8))
        self.export_btn = button(bar, "Exportar relatório", self.export)
        self.export_btn.pack(side="right")

        table = tk.Frame(self, bg=theme.bg)
        table.grid(row=3, column=0, sticky="nsew")
        table.rowconfigure(0, weight=1)
        table.columnconfigure(0, weight=1)
        style = ttk.Style(self)
        style.configure("Compare.Treeview", background=theme.panel, fieldbackground=theme.panel,
                        foreground=theme.text, rowheight=34, font=(theme.font, 9), borderwidth=0)
        style.configure("Compare.Treeview.Heading", background="#263849", foreground=theme.text,
                        font=(theme.font, 9, "bold"), padding=(2, 7))
        style.map("Compare.Treeview", background=[("selected", "#28536a")],
                  foreground=[("selected", "#ffffff")])
        self.tree = ttk.Treeview(table, columns=[c[0] for c in COLUMNS], show="headings",
                                 height=5, style="Compare.Treeview")
        for key, name, width in COLUMNS:
            self.tree.heading(key, text=name)
            self.tree.column(key, width=width, minwidth=width, stretch=key=="name",
                             anchor="w" if key=="name" else "center")
        self.tree.tag_configure("warning", foreground=theme.amber)
        self.tree.tag_configure("error", foreground=theme.red)
        self.tree.grid(row=0, column=0, sticky="nsew")
        xs = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        ys = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        xs.grid(row=1, column=0, sticky="ew")
        ys.grid(row=0, column=1, sticky="ns")
        self.tree.configure(xscrollcommand=xs.set, yscrollcommand=ys.set)
        self.tree.bind("<<TreeviewSelect>>", self.selection)
        self.detail = tk.StringVar()
        detail = app.label(self, var=self.detail, bg=theme.bg, color=theme.text, size=9)
        detail.grid(row=4, column=0, sticky="ew", pady=(10, 6))
        label(self, "TMD · 0 verifica o conteúdo principal do CIA. Tabela e Registros verificam os metadados.",
              color=theme.muted, size=9).grid(row=5, column=0, sticky="w")
        label(self, "G. indica grupo por SHA-256. Compare só na mesma coluna e análise. ExH = ExHeader. Arq. = arquivo inteiro.",
              color=theme.muted, size=9, wraplength=700, justify="left").grid(row=6, column=0, sticky="w", pady=(3,8))
        self.progress = ttk.Progressbar(self, mode="determinate")
        self.progress.grid(row=7, column=0, sticky="ew", pady=(2, 8))
        foot = tk.Frame(self, bg=theme.bg)
        foot.grid(row=8, column=0, sticky="ew")
        self.status = tk.StringVar()
        button(foot, "Fechar", self.close).pack(side="right")
        app.label(foot, var=self.status, bg=theme.bg, color=theme.accent, size=9,
                  wraplength=600, justify="left").pack(side="left", fill="x", expand=True)
        self.add([app.image.get()] if app.image.get() else [])
        self.grab_set()

    def choose(self):
        paths = filedialog.askopenfilenames(parent=self, title="Adicionar arquivos para comparar",
            filetypes=[("Nintendo 3DS", "*.3ds *.cci *.cxi *.cia *.3dsx"), ("Todos", "*")])
        if paths:
            self.add(paths)

    def add(self, paths):
        if self.running:
            return
        previous = len(self.paths)
        self.paths = list(dict.fromkeys([*self.paths, *(Path(p) for p in paths)]))
        if len(self.paths) != previous or not self.paths:
            self.reset()

    def remove(self):
        if self.running:
            return
        selected = set(self.tree.selection())
        self.paths = [p for i,p in enumerate(self.paths) if str(i) not in selected]
        self.reset()

    def reset(self):
        self.rows = [None] * len(self.paths)
        self.progress["value"] = 0
        self.tree.delete(*self.tree.get_children())
        for i, path in enumerate(self.paths):
            self.tree.insert("", "end", iid=str(i), values=(f"{i+1}. {path.name}",))
        if self.paths:
            self.tree.selection_set("0")
        self.status.set("Adicione arquivos de outras pastas ou clique em Analisar." if self.paths
                        else "Adicione um ou mais arquivos para começar.")
        self.selection()

    def selection(self, event=None):
        selected = self.tree.selection()
        if selected:
            i = int(selected[0])
            row = self.rows[i] or {}
            note = row.get("Erro") or row.get("CIA") or row.get("ID") or row.get("Formato", "")
            self.detail.set(f"Item {i+1}  •  {note}   {self.paths[i]}")
        else:
            self.detail.set("")
        for btn, enabled in ((self.add_btn, True), (self.remove_btn, bool(selected)),
                             (self.start_btn, bool(self.paths)), (self.export_btn, any(self.rows))):
            btn.configure(state="normal" if enabled and not self.running else "disabled")
        self.cancel_btn.configure(state="normal" if self.running and not self.stop.is_set() else "disabled")

    def start(self):
        if self.running or not self.paths:
            return
        self.running = True
        self.stop.clear()
        self.reset()
        self.status.set("Lendo arquivos…")
        threading.Thread(target=self.work, args=(tuple(self.paths),), daemon=True).start()
        self.after(50, self.poll)

    def work(self, paths):
        def emit(*event):
            self.events.put(event)
        try:
            integrity.compare(paths, emit, self.stop.is_set)
        except integrity.Cancelled:
            emit("end", "Análise interrompida. Apenas os itens concluídos têm resultados.", None)
        except Exception as exc:
            emit("end", f"Análise interrompida por erro interno ({type(exc).__name__}).", None)
        else:
            emit("end", "", None)

    def poll(self):
        for _ in range(250):
            try:
                kind, index, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "end":
                self.running = False
                errors = sum(1 for r in self.rows if r and "Erro" in r)
                self.status.set(index or f"Análise concluída • {len(self.rows)-errors} lidos • {errors} com erro. "
                                "A comparação não valida assinaturas nem determina a causa de divergências.")
                self.selection()
                return
            if kind == "progress":
                self.progress["value"] = (index*100 + value) / len(self.paths)
                self.status.set(f"Item {index+1} de {len(self.paths)} • {value}%")
            elif kind == "row":
                self.rows[index] = value
                tags = ()
                if "Erro" in value:
                    tags = ("error",)
                elif "DIVERGE" in value.values():
                    tags = ("warning",)
                cells = [value.get(key, "—") for key, _, _ in COLUMNS[1:]]
                if "Erro" in value:
                    cells[0] = "Erro de leitura"
                self.tree.item(str(index), values=[f"{index+1}. {self.paths[index].name}", *cells], tags=tags)
                self.progress["value"] = (index+1)*100 / len(self.paths)
                self.selection()
        self.after(50, self.poll)

    def cancel(self):
        self.stop.set()
        self.cancel_btn.configure(state="disabled")

    def export(self):
        name = filedialog.asksaveasfilename(parent=self, title="Salvar relatório sem nomes e caminhos",
            initialfile="diagnostico-dsn.txt", defaultextension=".txt", filetypes=[("Texto", "*.txt")])
        if name:
            try:
                with Path(name).open("x", encoding="utf-8") as f:
                    f.write(integrity.report([r or {"Estado": "Não concluído"} for r in self.rows]))
            except FileExistsError:
                messagebox.showerror("Relatório", "Escolha um nome novo para preservar o arquivo existente.", parent=self)
            except OSError as exc:
                messagebox.showerror("Relatório", str(exc), parent=self)
            else:
                self.status.set("Relatório salvo sem nomes, caminhos ou hashes completos.")

    def close(self):
        self.stop.set()
        self.destroy()
