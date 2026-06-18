import json
import os
import shutil
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from tkinter import filedialog, messagebox, ttk

import mysql_backup


APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"
SYSTEM_DATABASES = {"information_schema", "mysql", "performance_schema", "sys"}


class DarkTheme:
    bg = "#0f172a"
    panel = "#111827"
    panel_2 = "#1f2937"
    input_bg = "#020617"
    text = "#e5e7eb"
    muted = "#94a3b8"
    accent = "#38bdf8"
    accent_2 = "#0ea5e9"
    danger = "#ef4444"
    success = "#22c55e"
    border = "#334155"


def apply_dark_theme(root: tk.Tk) -> None:
    style = ttk.Style(root)
    style.theme_use("clam")

    root.configure(bg=DarkTheme.bg)
    root.option_add("*Font", ("Segoe UI", 10))

    style.configure(".", background=DarkTheme.bg, foreground=DarkTheme.text, fieldbackground=DarkTheme.input_bg)
    style.configure("TFrame", background=DarkTheme.bg)
    style.configure("Panel.TFrame", background=DarkTheme.panel, relief="flat")
    style.configure("TLabel", background=DarkTheme.bg, foreground=DarkTheme.text)
    style.configure("Muted.TLabel", background=DarkTheme.bg, foreground=DarkTheme.muted)
    style.configure("Panel.TLabel", background=DarkTheme.panel, foreground=DarkTheme.text)
    style.configure("Header.TLabel", background=DarkTheme.bg, foreground=DarkTheme.text, font=("Segoe UI", 16, "bold"))
    style.configure("Status.TLabel", background=DarkTheme.panel, foreground=DarkTheme.muted)
    style.configure(
        "TEntry",
        fieldbackground=DarkTheme.input_bg,
        foreground=DarkTheme.text,
        insertcolor=DarkTheme.text,
        bordercolor=DarkTheme.border,
        lightcolor=DarkTheme.border,
        darkcolor=DarkTheme.border,
        padding=6,
    )
    style.configure(
        "TButton",
        background=DarkTheme.panel_2,
        foreground=DarkTheme.text,
        bordercolor=DarkTheme.border,
        focusthickness=0,
        padding=(12, 7),
    )
    style.map(
        "TButton",
        background=[("active", DarkTheme.border), ("pressed", DarkTheme.accent_2)],
        foreground=[("disabled", DarkTheme.muted)],
    )
    style.configure("Accent.TButton", background=DarkTheme.accent_2, foreground="#ffffff")
    style.map("Accent.TButton", background=[("active", DarkTheme.accent), ("pressed", DarkTheme.accent_2)])
    style.configure("Danger.TButton", background="#7f1d1d", foreground="#fecaca")
    style.map("Danger.TButton", background=[("active", "#991b1b"), ("pressed", "#7f1d1d")])
    style.configure("TNotebook", background=DarkTheme.bg, borderwidth=0)
    style.configure("TNotebook.Tab", background=DarkTheme.panel, foreground=DarkTheme.muted, padding=(14, 8))
    style.map("TNotebook.Tab", background=[("selected", DarkTheme.panel_2)], foreground=[("selected", DarkTheme.text)])
    style.configure("TCheckbutton", background=DarkTheme.bg, foreground=DarkTheme.text)
    style.map("TCheckbutton", background=[("active", DarkTheme.bg)])
    style.configure("Treeview", background=DarkTheme.input_bg, foreground=DarkTheme.text, fieldbackground=DarkTheme.input_bg)
    style.configure("Treeview.Heading", background=DarkTheme.panel_2, foreground=DarkTheme.text)
    style.configure(
        "Horizontal.TProgressbar",
        troughcolor=DarkTheme.input_bg,
        background=DarkTheme.accent_2,
        bordercolor=DarkTheme.border,
        lightcolor=DarkTheme.accent,
        darkcolor=DarkTheme.accent_2,
    )


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MySQL Yedekleme Paneli")
        self.geometry("980x680")
        self.minsize(860, 560)
        apply_dark_theme(self)

        self.queue: Queue[tuple[str, str]] = Queue()
        self.current_process: subprocess.Popen | None = None
        self.config_data = mysql_backup.load_json(CONFIG_PATH)

        self.host_var = tk.StringVar()
        self.port_var = tk.StringVar()
        self.user_var = tk.StringVar()
        self.password_var = tk.StringVar()
        self.output_dir_var = tk.StringVar()
        self.file_prefix_var = tk.StringVar()
        self.mysql_path_var = tk.StringVar()
        self.mysqldump_path_var = tk.StringVar()
        self.order_by_primary_var = tk.BooleanVar(value=True)
        self.progress_var = tk.DoubleVar(value=0)
        self.progress_text_var = tk.StringVar(value="Hazir")

        self.recovery_source_var = tk.StringVar(value="C:\\xampp\\mysql\\backupData")
        self.recovery_output_var = tk.StringVar(
            value=str(APP_DIR / "recovered_sql" / f"backupData_recovered_{datetime.now():%Y%m%d_%H%M%S}.sql")
        )
        self.recovery_port_var = tk.StringVar(value="3307")
        self.recovery_force_var = tk.StringVar(value="1")

        self.status_var = tk.StringVar(value="Hazir")
        self.database_list_var = tk.StringVar(value="Henuz listelenmedi.")

        self._build_ui()
        self._load_config_to_form()
        self._poll_queue()

    def _build_ui(self) -> None:
        header = ttk.Frame(self)
        header.pack(fill="x", padx=18, pady=(16, 10))
        ttk.Label(header, text="MySQL Yedekleme Paneli", style="Header.TLabel").pack(side="left")
        ttk.Label(header, textvariable=self.status_var, style="Muted.TLabel").pack(side="right")

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=18, pady=(0, 12))

        self.backup_tab = ttk.Frame(notebook, style="Panel.TFrame")
        self.recovery_tab = ttk.Frame(notebook, style="Panel.TFrame")
        self.settings_tab = ttk.Frame(notebook, style="Panel.TFrame")
        self.log_tab = ttk.Frame(notebook, style="Panel.TFrame")

        notebook.add(self.backup_tab, text="Yedek")
        notebook.add(self.recovery_tab, text="Eski Data -> SQL")
        notebook.add(self.settings_tab, text="Ayarlar")
        notebook.add(self.log_tab, text="Log")

        self._build_backup_tab()
        self._build_recovery_tab()
        self._build_settings_tab()
        self._build_log_tab()

        status = ttk.Label(self, textvariable=self.status_var, style="Status.TLabel", anchor="w")
        status.pack(fill="x", padx=18, pady=(0, 12))

    def _build_backup_tab(self) -> None:
        container = ttk.Frame(self.backup_tab, style="Panel.TFrame")
        container.pack(fill="both", expand=True, padx=18, pady=18)

        ttk.Label(container, text="Normal Yedek", style="Panel.TLabel", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        ttk.Label(
            container,
            text="Sistem veritabanlari haric tum kullanici veritabanlarini kontrol eder. Degisiklik varsa yeni SQL yedegi alir.",
            style="Panel.TLabel",
        ).pack(anchor="w", pady=(4, 14))

        button_row = ttk.Frame(container, style="Panel.TFrame")
        button_row.pack(fill="x")
        ttk.Button(button_row, text="Veritabanlarini Listele", command=self.list_databases).pack(side="left", padx=(0, 8))
        ttk.Button(button_row, text="Yedek Al", style="Accent.TButton", command=self.run_backup).pack(side="left", padx=(0, 8))
        ttk.Button(button_row, text="Yedek Klasorunu Ac", command=lambda: self.open_path(APP_DIR / "backups")).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(button_row, text="Startup'a Ekle", command=self.install_startup).pack(side="left", padx=(0, 8))

        progress_row = ttk.Frame(container, style="Panel.TFrame")
        progress_row.pack(fill="x", pady=(18, 0))
        ttk.Progressbar(progress_row, variable=self.progress_var, maximum=100).pack(side="left", fill="x", expand=True)
        ttk.Label(progress_row, textvariable=self.progress_text_var, style="Panel.TLabel", width=22, anchor="e").pack(
            side="left", padx=(12, 0)
        )

        ttk.Label(container, text="Bulunan veritabanlari:", style="Panel.TLabel").pack(anchor="w", pady=(20, 6))
        self.db_text = tk.Text(
            container,
            height=8,
            bg=DarkTheme.input_bg,
            fg=DarkTheme.text,
            insertbackground=DarkTheme.text,
            relief="flat",
            padx=10,
            pady=10,
            wrap="word",
        )
        self.db_text.pack(fill="x")
        self._replace_text(self.db_text, self.database_list_var.get())

        ttk.Label(container, text="Islem ciktisi:", style="Panel.TLabel").pack(anchor="w", pady=(20, 6))
        self.output_text = self._create_console(container, height=13)

    def _build_recovery_tab(self) -> None:
        container = ttk.Frame(self.recovery_tab, style="Panel.TFrame")
        container.pack(fill="both", expand=True, padx=18, pady=18)

        ttk.Label(container, text="Eski MySQL Data Klasorunden SQL Cikar", style="Panel.TLabel", font=("Segoe UI", 13, "bold")).pack(
            anchor="w"
        )
        ttk.Label(
            container,
            text="backupData gibi eski data klasorunu kopyalar, gecici MariaDB'yi ayri portta acar ve SQL dump uretir.",
            style="Panel.TLabel",
        ).pack(anchor="w", pady=(4, 14))

        self._path_row(container, "Eski data klasoru", self.recovery_source_var, self.choose_recovery_source)
        self._path_row(container, "SQL cikti dosyasi", self.recovery_output_var, self.choose_recovery_output)

        row = ttk.Frame(container, style="Panel.TFrame")
        row.pack(fill="x", pady=6)
        ttk.Label(row, text="Gecici port", style="Panel.TLabel", width=18).pack(side="left")
        ttk.Entry(row, textvariable=self.recovery_port_var, width=10).pack(side="left", padx=(0, 12))
        ttk.Label(row, text="Force recovery", style="Panel.TLabel").pack(side="left")
        ttk.Entry(row, textvariable=self.recovery_force_var, width=8).pack(side="left", padx=(8, 12))
        ttk.Label(row, text="Takilirsa 1-6 arasi denenebilir.", style="Panel.TLabel", foreground=DarkTheme.muted).pack(side="left")

        button_row = ttk.Frame(container, style="Panel.TFrame")
        button_row.pack(fill="x", pady=(12, 12))
        ttk.Button(button_row, text="SQL'e Kurtar", style="Accent.TButton", command=self.recover_old_data).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(button_row, text="Kurtarilan SQL Klasorunu Ac", command=lambda: self.open_path(APP_DIR / "recovered_sql")).pack(
            side="left", padx=(0, 8)
        )
        ttk.Button(button_row, text="Calisan Kurtarmayi Durdur", style="Danger.TButton", command=self.stop_current_process).pack(
            side="left", padx=(0, 8)
        )

        self.recovery_text = self._create_console(container, height=18)

    def _build_settings_tab(self) -> None:
        container = ttk.Frame(self.settings_tab, style="Panel.TFrame")
        container.pack(fill="both", expand=True, padx=18, pady=18)

        ttk.Label(container, text="Baglanti ve Yedek Ayarlari", style="Panel.TLabel", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        form = ttk.Frame(container, style="Panel.TFrame")
        form.pack(fill="x", pady=(14, 8))

        self._entry_row(form, "Host", self.host_var)
        self._entry_row(form, "Port", self.port_var)
        self._entry_row(form, "Kullanici", self.user_var)
        self._entry_row(form, "Sifre", self.password_var, show="*")
        self._entry_row(form, "Yedek klasoru", self.output_dir_var)
        self._entry_row(form, "Dosya on eki", self.file_prefix_var)
        self._path_row(form, "mysql.exe", self.mysql_path_var, lambda: self.choose_file(self.mysql_path_var, "mysql.exe"))
        self._path_row(
            form,
            "mysqldump.exe",
            self.mysqldump_path_var,
            lambda: self.choose_file(self.mysqldump_path_var, "mysqldump.exe"),
        )

        ttk.Checkbutton(
            form,
            text="Primary key'e gore sirala (--order-by-primary)",
            variable=self.order_by_primary_var,
        ).pack(anchor="w", pady=(10, 4))

        button_row = ttk.Frame(container, style="Panel.TFrame")
        button_row.pack(fill="x", pady=(12, 0))
        ttk.Button(button_row, text="Ayarlari Kaydet", style="Accent.TButton", command=self.save_config).pack(side="left", padx=(0, 8))
        ttk.Button(button_row, text="Araçlari Otomatik Bul", command=self.auto_detect_tools).pack(side="left", padx=(0, 8))
        ttk.Button(button_row, text="Config Dosyasini Ac", command=lambda: self.open_path(CONFIG_PATH)).pack(side="left", padx=(0, 8))

    def _build_log_tab(self) -> None:
        container = ttk.Frame(self.log_tab, style="Panel.TFrame")
        container.pack(fill="both", expand=True, padx=18, pady=18)

        button_row = ttk.Frame(container, style="Panel.TFrame")
        button_row.pack(fill="x", pady=(0, 10))
        ttk.Button(button_row, text="Logu Yenile", command=self.refresh_log).pack(side="left", padx=(0, 8))
        ttk.Button(button_row, text="Log Klasorunu Ac", command=lambda: self.open_path(APP_DIR / "logs")).pack(side="left", padx=(0, 8))

        self.log_text = self._create_console(container, height=28)
        self.refresh_log()

    def _entry_row(self, parent: ttk.Frame, label: str, variable: tk.StringVar, show: str | None = None) -> None:
        row = ttk.Frame(parent, style="Panel.TFrame")
        row.pack(fill="x", pady=6)
        ttk.Label(row, text=label, style="Panel.TLabel", width=18).pack(side="left")
        ttk.Entry(row, textvariable=variable, show=show).pack(side="left", fill="x", expand=True)

    def _path_row(self, parent: ttk.Frame, label: str, variable: tk.StringVar, command) -> None:
        row = ttk.Frame(parent, style="Panel.TFrame")
        row.pack(fill="x", pady=6)
        ttk.Label(row, text=label, style="Panel.TLabel", width=18).pack(side="left")
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(row, text="Sec", command=command).pack(side="left")

    def _create_console(self, parent: ttk.Frame, height: int) -> tk.Text:
        text = tk.Text(
            parent,
            height=height,
            bg=DarkTheme.input_bg,
            fg=DarkTheme.text,
            insertbackground=DarkTheme.text,
            relief="flat",
            padx=10,
            pady=10,
            wrap="word",
        )
        text.pack(fill="both", expand=True)
        return text

    def _load_config_to_form(self) -> None:
        config = self.config_data
        self.host_var.set(str(config.get("host", "127.0.0.1")))
        self.port_var.set(str(config.get("port", 3306)))
        self.user_var.set(str(config.get("user", "root")))
        self.password_var.set(str(config.get("password", "")))
        self.output_dir_var.set(str(config.get("output_dir", "backups")))
        self.file_prefix_var.set(str(config.get("file_prefix", "mysql_user_databases")))
        self.mysql_path_var.set(str(config.get("mysql_path", "")))
        self.mysqldump_path_var.set(str(config.get("mysqldump_path", "")))
        self.order_by_primary_var.set(bool(config.get("order_by_primary", True)))

    def _form_to_config(self) -> dict:
        config = dict(self.config_data)
        config.update(
            {
                "host": self.host_var.get().strip() or "127.0.0.1",
                "port": int(self.port_var.get().strip() or "3306"),
                "user": self.user_var.get().strip() or "root",
                "password": self.password_var.get(),
                "backup_scope": "all_non_system",
                "backup_format": "split_by_table",
                "database": "",
                "databases": [],
                "excluded_databases": sorted(SYSTEM_DATABASES),
                "output_dir": self.output_dir_var.get().strip() or "backups",
                "file_prefix": self.file_prefix_var.get().strip() or "mysql_user_databases",
                "mysql_path": self.mysql_path_var.get().strip(),
                "mysqldump_path": self.mysqldump_path_var.get().strip(),
                "use_databases_option": True,
                "order_by_primary": self.order_by_primary_var.get(),
                "extra_mysqldump_args": config.get("extra_mysqldump_args", []),
            }
        )
        return config

    def save_config(self) -> None:
        try:
            self.config_data = self._form_to_config()
            mysql_backup.write_json(CONFIG_PATH, self.config_data)
            self.status_var.set("Ayarlar kaydedildi.")
            messagebox.showinfo("Kaydedildi", "config.json guncellendi.")
        except Exception as exc:
            messagebox.showerror("Hata", str(exc))

    def choose_file(self, variable: tk.StringVar, title: str) -> None:
        path = filedialog.askopenfilename(title=title, filetypes=[("EXE", "*.exe"), ("Tum dosyalar", "*.*")])
        if path:
            variable.set(path)

    def choose_recovery_source(self) -> None:
        path = filedialog.askdirectory(title="Eski MySQL data klasorunu sec")
        if path:
            self.recovery_source_var.set(path)

    def choose_recovery_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="SQL cikti dosyasi",
            defaultextension=".sql",
            filetypes=[("SQL dosyasi", "*.sql"), ("Tum dosyalar", "*.*")],
        )
        if path:
            self.recovery_output_var.set(path)

    def auto_detect_tools(self) -> None:
        try:
            config = self._form_to_config()
            self.mysql_path_var.set(mysql_backup.resolve_tool(config, "mysql_path", "mysql.exe"))
            self.mysqldump_path_var.set(mysql_backup.resolve_tool(config, "mysqldump_path", "mysqldump.exe"))
            self.status_var.set("MySQL araclari bulundu.")
        except Exception as exc:
            messagebox.showerror("Bulunamadi", str(exc))

    def list_databases(self) -> None:
        self.save_config_silent()

        def job() -> None:
            self._emit("status", "Veritabanlari listeleniyor...")
            config = mysql_backup.load_json(CONFIG_PATH)
            databases = mysql_backup.list_non_system_databases(config)
            self._emit("databases", "\n".join(databases) if databases else "Kullanici veritabani bulunamadi.")
            self._emit("status", f"{len(databases)} veritabani bulundu.")

        self._run_thread(job)

    def run_backup(self) -> None:
        self.save_config_silent()

        def job() -> None:
            self._emit("progress", json.dumps({"completed": 0, "total": 1, "message": "Yedek basliyor..."}))
            self._emit("output", "Yedek islemi basladi...\n")
            config = mysql_backup.load_json(CONFIG_PATH)
            databases = mysql_backup.selected_databases(config)
            self._emit("output", f"Yedeklenecek veritabanlari: {', '.join(databases)}\n")
            exit_code = mysql_backup.backup_if_changed(CONFIG_PATH, self._backup_progress)
            self._emit("output", f"Yedek islemi bitti. Kod: {exit_code}\n")
            self._emit("status", "Yedek islemi tamamlandi.")

        self._run_thread(job)

    def recover_old_data(self) -> None:
        self.save_config_silent()

        def job() -> None:
            source = Path(self.recovery_source_var.get()).expanduser()
            output = Path(self.recovery_output_var.get()).expanduser()
            port = int(self.recovery_port_var.get().strip() or "3307")
            force_recovery = int(self.recovery_force_var.get().strip() or "1")

            self._emit("recovery", "Kurtarma basladi...\n")
            dump_path = recover_data_folder_to_sql(
                source,
                output,
                port,
                force_recovery,
                self._recovery_log,
                self._set_current_process,
            )
            self._emit("recovery", f"\nSQL dosyasi hazir: {dump_path}\n")
            self._emit("status", "Eski data SQL'e cevrildi.")

        self._run_thread(job)

    def install_startup(self) -> None:
        def job() -> None:
            command = [
                "powershell",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(APP_DIR / "install_startup.ps1"),
            ]
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
            self._emit("output", result.stdout)
            self._emit("status", "Startup islemi tamamlandi.")

        self._run_thread(job)

    def refresh_log(self) -> None:
        log_path = APP_DIR / "logs" / "backup.log"
        if log_path.exists():
            self._replace_text(self.log_text, log_path.read_text(encoding="utf-8", errors="replace"))
        else:
            self._replace_text(self.log_text, "Log dosyasi henuz yok.")

    def save_config_silent(self) -> None:
        self.config_data = self._form_to_config()
        mysql_backup.write_json(CONFIG_PATH, self.config_data)

    def stop_current_process(self) -> None:
        if self.current_process and self.current_process.poll() is None:
            self.current_process.terminate()
            self.status_var.set("Calisan surec durduruldu.")

    def _set_current_process(self, process: subprocess.Popen | None) -> None:
        self.current_process = process

    def open_path(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True) if path.suffix == "" else None
        os.startfile(path)

    def _run_thread(self, target) -> None:
        thread = threading.Thread(target=self._safe_job, args=(target,), daemon=True)
        thread.start()

    def _safe_job(self, target) -> None:
        try:
            target()
        except Exception as exc:
            self._emit("error", str(exc))

    def _emit(self, channel: str, message: str) -> None:
        self.queue.put((channel, message))

    def _backup_progress(self, completed: int, total: int, message: str) -> None:
        self._emit("progress", json.dumps({"completed": completed, "total": total, "message": message}))

    def _recovery_log(self, message: str) -> None:
        self._emit("recovery", message + "\n")

    def _poll_queue(self) -> None:
        try:
            while True:
                channel, message = self.queue.get_nowait()
                if channel == "status":
                    self.status_var.set(message)
                elif channel == "databases":
                    self._replace_text(self.db_text, message)
                elif channel == "output":
                    self._append_text(self.output_text, message)
                elif channel == "recovery":
                    self._append_text(self.recovery_text, message)
                elif channel == "progress":
                    payload = json.loads(message)
                    total = max(int(payload.get("total", 1)), 1)
                    completed = int(payload.get("completed", 0))
                    percent = max(0, min(100, int((completed / total) * 100)))
                    self.progress_var.set(percent)
                    self.progress_text_var.set(f"%{percent} - {payload.get('message', '')}")
                elif channel == "error":
                    self.status_var.set("Hata olustu.")
                    messagebox.showerror("Hata", message)
        except Empty:
            pass
        self.after(150, self._poll_queue)

    def _append_text(self, widget: tk.Text, text: str) -> None:
        widget.insert("end", text)
        widget.see("end")

    def _replace_text(self, widget: tk.Text, text: str) -> None:
        widget.delete("1.0", "end")
        widget.insert("1.0", text)


def find_mysqld(config: dict) -> str:
    configured = str(config.get("mysqld_path", "")).strip()
    if configured:
        return configured

    for key in ("mysql_path", "mysqldump_path"):
        tool_path = str(config.get(key, "")).strip()
        if tool_path:
            sibling = Path(tool_path).with_name("mysqld.exe")
            if sibling.exists():
                return str(sibling)

    path_match = shutil.which("mysqld.exe")
    if path_match:
        return path_match

    xampp_path = Path("C:/xampp/mysql/bin/mysqld.exe")
    if xampp_path.exists():
        return str(xampp_path)

    raise FileNotFoundError("mysqld.exe bulunamadi.")


def copy_data_folder(source: Path, target: Path, log) -> None:
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)

    if os.name == "nt":
        command = ["robocopy", str(source), str(target), "/E", "/COPY:DAT", "/R:1", "/W:1"]
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        if result.returncode > 7:
            raise RuntimeError(result.stdout)
    else:
        shutil.copytree(source, target)

    log(f"Kopya hazir: {target}")


def wait_for_mysql(mysql_path: str, port: int, log, timeout: int = 25) -> list[str]:
    deadline = time.time() + timeout
    command = [
        mysql_path,
        "--host=127.0.0.1",
        f"--port={port}",
        "--user=root",
        "--batch",
        "--skip-column-names",
        "--execute=SHOW DATABASES",
    ]

    last_error = ""
    while time.time() < deadline:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False)
        if result.returncode == 0:
            databases = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            return databases
        last_error = result.stderr.strip()
        time.sleep(0.5)

    raise RuntimeError(f"Gecici MariaDB acilamadi: {last_error}")


def recover_data_folder_to_sql(source: Path, output: Path, port: int, force_recovery: int, log, set_process=None) -> Path:
    if not source.exists():
        raise FileNotFoundError(f"Eski data klasoru bulunamadi: {source}")

    config = mysql_backup.load_json(CONFIG_PATH)
    mysql_path = mysql_backup.resolve_tool(config, "mysql_path", "mysql.exe")
    mysqldump_path = mysql_backup.resolve_tool(config, "mysqldump_path", "mysqldump.exe")
    mysqld_path = find_mysqld(config)
    basedir = str(Path(mysqld_path).parents[1])

    work_root = APP_DIR / "recovery_work"
    data_copy = work_root / f"data_{datetime.now():%Y%m%d_%H%M%S}"
    tmp_dir = work_root / "tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)

    process: subprocess.Popen | None = None
    try:
        log(f"Eski data klasoru kopyalaniyor: {source}")
        copy_data_folder(source, data_copy, log)

        log(f"Gecici MariaDB baslatiliyor. Port: {port}, force recovery: {force_recovery}")
        command = [
            mysqld_path,
            "--no-defaults",
            f"--basedir={basedir}",
            f"--datadir={data_copy}",
            f"--tmpdir={tmp_dir}",
            f"--port={port}",
            "--bind-address=127.0.0.1",
            "--skip-grant-tables",
            f"--innodb-force-recovery={force_recovery}",
            "--console",
        ]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, text=True)
        if set_process:
            set_process(process)

        databases = wait_for_mysql(mysql_path, port, log)
        selected = sorted(database for database in databases if database not in SYSTEM_DATABASES)
        if not selected:
            raise RuntimeError("Dump alinacak kullanici veritabani bulunamadi.")

        log("Bulunan veritabanlari: " + ", ".join(selected))
        dump_command = [
            mysqldump_path,
            "--host=127.0.0.1",
            f"--port={port}",
            "--user=root",
            "--single-transaction",
            "--quick",
            "--routines",
            "--triggers",
            "--events",
            "--default-character-set=utf8mb4",
            "--skip-comments",
            "--databases",
            *selected,
            f"--result-file={output}",
        ]
        result = subprocess.run(dump_command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(result.stdout)

        log(f"SQL olusturuldu: {output}")
        return output
    finally:
        if process and process.poll() is None:
            subprocess.run(
                [mysql_path, "--host=127.0.0.1", f"--port={port}", "--user=root", "--execute=SHUTDOWN"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            process.terminate()
        if set_process:
            set_process(None)


if __name__ == "__main__":
    App().mainloop()
