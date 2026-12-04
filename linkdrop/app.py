"""Tkinter UI with live English/Russian localization and background downloads."""
from __future__ import annotations

import ctypes
import math
import json
import os
import queue
import subprocess
import sys
import threading
from collections import deque
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .core import (ValidationError, friendly_error_key, make_command, make_probe_command,
                   normalize_url, parse_json_event, parse_progress, platform_name, quality_options, single_video_info)
from .jobs import JobCancelled, ProcessRunner, phone_convert
from .i18n import LANGUAGES, normalize_language, translate
from .setup_tools import SetupCancelled, install_tools

BG, CARD, FIELD = "#171025", "#271a3b", "#1c122e"
INK, MUTED, ACCENT, RED = "#fff4fb", "#b8a7cb", "#ff8ac2", "#ff809f"
BORDER, CYAN = "#543866", "#76ede0"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
REQUIRED = ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe", "deno.exe")


def app_directory() -> Path:
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]


def settings_file() -> Path:
    root = os.environ.get("LINKDROP_DATA_DIR") or str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LinkDrop")
    return Path(root) / "settings.json"


class LinkDrop(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.language = "en"
        self.translated: dict[tk.Widget, tuple[str, dict]] = {}
        self.log_window: tk.Toplevel | None = None
        self.geometry("1120x850")
        self.minsize(1040, 820)
        self.configure(bg=BG)
        self.option_add("*Font", "{Segoe UI} 10")
        self.option_add("*tearOff", False)
        icon = Path(getattr(sys, "_MEIPASS", app_directory())) / "assets" / "linkdrop.ico"
        if icon.is_file():
            try:
                self.iconbitmap(str(icon))
            except tk.TclError:
                pass
        self.events: queue.Queue = queue.Queue()
        self.cancelled = threading.Event()
        self.runner = ProcessRunner(self.cancelled)
        self.lock = self.runner.lock
        self.phase = ""
        self.page = "download"
        self.inspected_url = None
        self.quality_values = ["best"]
        self.folder_labels = []
        self.busy = False
        self.setting_up = False
        self.worker_thread: threading.Thread | None = None
        self.last_file: Path | None = None
        self.log: deque[str] = deque(maxlen=150)
        self.tools = app_directory() / "tools"
        self.url = tk.StringVar()
        self.mode = tk.StringVar(value="video")
        self.quality = tk.StringVar(value="best")
        self.quality_display = tk.StringVar()
        self.phone = tk.BooleanVar(value=True)
        self.selected_file = tk.StringVar()
        self.folder = tk.StringVar(value=os.environ.get("LINKDROP_DOWNLOAD_DIR") or str(Path.home() / "Downloads" / "LinkDrop"))
        self.load_settings()
        self.title(self.t("window_title"))
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.url.trace_add("write", self.url_changed)
        self.after(100, self.poll_events)
        self.after(200, self.check_components)

    def t(self, key: str, **values) -> str:
        return translate(self.language, key, **values)

    def message(self, widget: tk.Widget, key: str, **values):
        self.translated[widget] = (key, values)
        widget.configure(text=self.t(key, **values))

    def raw(self, widget: tk.Widget, text: str):
        self.translated.pop(widget, None)
        widget.configure(text=text)

    def label(self, parent, key=None, *, text="", size=10, color=INK, bold=False, bg=CARD, **kwargs):
        widget = tk.Label(parent, text=text, bg=bg, fg=color,
                          font=("Segoe UI", size, "bold" if bold else "normal"), **kwargs)
        if key:
            self.message(widget, key)
        return widget

    def button(self, parent, key, command, primary=False, **kwargs):
        widget = tk.Button(parent, command=command, bg=ACCENT if primary else "#3b284f",
                           fg=BG if primary else INK, activebackground="#ffacd4" if primary else "#4b315e",
                           activeforeground=BG if primary else INK, disabledforeground="#7a8a9e",
                           relief="flat", bd=0, cursor="hand2", padx=16, pady=10,
                           font=("Segoe UI", 10, "bold"), **kwargs)
        self.message(widget, key)
        return widget

    @property
    def process(self):
        return self.runner.process

    def card(self, parent):
        frame = tk.Frame(parent, bg=CARD, padx=22, pady=18, highlightthickness=1,
                         highlightbackground=BORDER)
        frame.pack(fill="x", pady=(0, 14))
        return frame

    def build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Link.Horizontal.TProgressbar", troughcolor=FIELD, background=CYAN,
                        bordercolor=FIELD, lightcolor=CYAN, darkcolor=CYAN, thickness=6)
        style.configure("Link.TCombobox", fieldbackground=FIELD, foreground=INK,
                        background="#402752", arrowcolor=ACCENT, padding=7)
        style.map("Link.TCombobox", fieldbackground=[("readonly", FIELD), ("disabled", CARD)],
                  foreground=[("readonly", INK), ("disabled", MUTED)])
        sidebar = tk.Frame(self, bg="#21112f", width=220)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        self.sky = tk.Canvas(sidebar, bg="#21112f", highlightthickness=0, width=220)
        self.sky.pack(fill="both", expand=True)
        self.sky.bind("<Configure>", self.draw_city)
        self.nav_download = self.button(sidebar, "page_download", lambda: self.show_page("download"))
        self.nav_download.place(x=20, y=172, width=180, height=43)
        self.nav_convert = self.button(sidebar, "page_convert", lambda: self.show_page("convert"))
        self.nav_convert.place(x=20, y=226, width=180, height=43)
        self.update_button = self.button(sidebar, "update", self.start_setup)
        self.update_button.configure(padx=4, font=("Segoe UI", 8, "bold"))
        self.update_button.place(x=20, rely=1, y=-144, width=86, height=38)
        self.log_button = self.button(sidebar, "log", self.show_log)
        self.log_button.configure(padx=6, font=("Segoe UI", 9, "bold"))
        self.log_button.place(x=114, rely=1, y=-144, width=86, height=38)
        self.language_var = tk.StringVar(value=LANGUAGES[self.language])
        self.language_control = ttk.Combobox(sidebar, textvariable=self.language_var, values=list(LANGUAGES.values()),
                                             state="readonly", width=16, style="Link.TCombobox")
        self.language_control.place(x=20, rely=1, y=-86, width=180, height=36)
        self.language_control.bind("<<ComboboxSelected>>", self.change_language)
        main = tk.Frame(self, bg=BG, padx=30, pady=26)
        main.pack(side="left", fill="both", expand=True)
        topline = tk.Frame(main, bg=BG)
        topline.pack(fill="x", pady=(0, 5))
        self.page_heading = self.label(topline, "page_title_download", size=24, bold=True, bg=BG)
        self.page_heading.pack(side="left")
        self.label(topline, text="WINDOWS  /  " + __version__, size=8, color=MUTED, bg=BG).pack(side="right", pady=(8, 0))
        self.page_subtitle = self.label(main, "page_subtitle_download", size=10, color=MUTED, bg=BG,
                                        wraplength=700, justify="left")
        self.page_subtitle.pack(anchor="w", pady=(0, 22))
        self.pages = tk.Frame(main, bg=BG)
        self.pages.pack(fill="x")
        self.download_page = tk.Frame(self.pages, bg=BG)
        self.download_page.pack(fill="x")
        linkcard = self.card(self.download_page)
        row = tk.Frame(linkcard, bg=CARD)
        row.pack(fill="x", pady=(0, 10))
        self.label(row, "section_link", size=9, bold=True, color=ACCENT).pack(side="left")
        self.platform_badge = self.label(row, text="YouTube / Instagram / TikTok", size=9, color=CYAN)
        self.platform_badge.pack(side="right")
        row = tk.Frame(linkcard, bg=CARD)
        row.pack(fill="x")
        self.entry = tk.Entry(row, textvariable=self.url, bg=FIELD, fg=INK, insertbackground=ACCENT,
                              relief="flat", font=("Segoe UI", 11), bd=10, highlightthickness=1,
                              highlightbackground=BORDER, highlightcolor=ACCENT,
                              disabledbackground=FIELD, disabledforeground=MUTED)
        self.entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.entry.bind("<Return>", lambda _: self.inspect_link())
        self.paste = self.button(row, "paste", self.paste_url)
        self.paste.pack(side="left", padx=(10, 0))
        row = tk.Frame(linkcard, bg=CARD)
        row.pack(fill="x", pady=(10, 0))
        self.media_title = self.label(row, "quality_help", size=9, color=MUTED,
                                      wraplength=480, anchor="w", justify="left")
        self.media_title.pack(side="left", fill="x", expand=True)
        self.inspect_button = self.button(row, "inspect", self.inspect_link)
        self.inspect_button.pack(side="right", padx=(12, 0))
        options = self.card(self.download_page)
        self.label(options, "section_format", size=9, color=ACCENT, bold=True).pack(anchor="w", pady=(0, 12))
        row = tk.Frame(options, bg=CARD)
        row.pack(fill="x")
        self.radios = []
        for key, value in (("video", "video"), ("audio", "audio")):
            radio = tk.Radiobutton(row, variable=self.mode, value=value,
                                   command=self.mode_changed, indicatoron=False, bg=FIELD, fg=INK,
                                   selectcolor="#693d68", activebackground="#693d68", activeforeground=INK,
                                   relief="flat", bd=0, padx=10, pady=11, cursor="hand2",
                                   font=("Segoe UI", 10, "bold"), disabledforeground=MUTED)
            self.message(radio, key)
            radio.pack(side="left", padx=(0, 8))
            self.radios.append(radio)
        self.combo = ttk.Combobox(row, textvariable=self.quality_display, state="readonly",
                                  width=20, style="Link.TCombobox")
        self.combo.pack(side="right", ipady=2)
        self.combo.bind("<<ComboboxSelected>>", self.quality_selected)
        self.phone_check = tk.Checkbutton(options, variable=self.phone, bg=CARD, fg=INK,
                                          activebackground=CARD, activeforeground=INK, selectcolor=FIELD,
                                          relief="flat", command=self.save_settings, cursor="hand2",
                                          font=("Segoe UI", 10))
        self.message(self.phone_check, "phone")
        self.phone_check.pack(anchor="w", pady=(15, 2))
        self.hint = self.label(options, "phone_hint", size=9, color=MUTED, wraplength=650)
        self.hint.pack(anchor="w", pady=(0, 16))
        tk.Frame(options, bg=BORDER, height=1).pack(fill="x", pady=(0, 12))
        self.folder_label = self.folder_row(options)
        self.convert_page = tk.Frame(self.pages, bg=BG)
        conversion = self.card(self.convert_page)
        self.label(conversion, "page_convert", size=13, bold=True, color=ACCENT).pack(anchor="w", pady=(0, 12))
        self.label(conversion, "conversion_help", size=10, color=MUTED, wraplength=650, justify="left").pack(anchor="w", pady=(0, 20))
        self.file_pick = self.button(conversion, "pick_file", self.choose_video)
        self.file_pick.pack(anchor="w")
        self.file_label = self.label(conversion, "file_hint", size=9, color=MUTED, wraplength=650, justify="left")
        self.file_label.pack(anchor="w", pady=(12, 28))
        tk.Frame(conversion, bg=BORDER, height=1).pack(fill="x", pady=(0, 18))
        self.folder_row(conversion)
        actions = tk.Frame(main, bg=BG)
        actions.pack(fill="x", pady=(2, 16))
        self.download_button = self.button(actions, "download", self.start_download, primary=True)
        self.download_button.pack(side="left", fill="x", expand=True)
        self.cancel_button = self.button(actions, "cancel", self.cancel_download, state="disabled")
        self.cancel_button.pack(side="left", padx=(12, 0))
        statuscard = tk.Frame(main, bg=CARD, padx=18, pady=16, highlightthickness=1, highlightbackground=BORDER)
        statuscard.pack(fill="x")
        row = tk.Frame(statuscard, bg=CARD)
        row.pack(fill="x", pady=(0, 10))
        self.status = self.label(row, "ready", size=10, color=CYAN, anchor="w")
        self.status.pack(side="left")
        self.percent = self.label(row, size=9, color=MUTED)
        self.percent.pack(side="right")
        self.progress = ttk.Progressbar(statuscard, mode="determinate", maximum=100, style="Link.Horizontal.TProgressbar")
        self.progress.pack(fill="x")
        self.detail = self.label(statuscard, "ready_help", size=9, color=MUTED, wraplength=690, justify="left", anchor="w")
        self.detail.pack(fill="x", pady=(9, 0))
        footer = tk.Frame(main, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(14, 0))
        self.button(footer, "open_folder", self.open_folder).pack(side="left")
        self.label(footer, text="LINKDROP  //  NEON EDITION", size=8, color=MUTED, bg=BG).pack(side="right")
        self.refresh_quality_control()
        self.show_page("download")
        self.entry.focus_set()

    def folder_row(self, parent):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x")
        text = tk.Frame(row, bg=CARD)
        text.pack(side="left", fill="x", expand=True)
        self.label(text, "section_folder", size=8, bold=True, color=MUTED).pack(anchor="w")
        label = self.label(text, text=self.folder.get(), size=9, color=INK, wraplength=480, anchor="w", justify="left")
        label.pack(fill="x", pady=(4, 0))
        self.folder_labels.append(label)
        button = self.button(row, "change", self.choose_folder)
        button.pack(side="right", padx=(10, 0))
        if not hasattr(self, "choose"):
            self.choose = button
            self.folder_buttons = []
        self.folder_buttons.append(button)
        return label

    def draw_city(self, _event=None):
        canvas = self.sky
        canvas.delete("art")
        height = max(820, canvas.winfo_height())
        colors = ((35, 18, 60), (119, 43, 107), (253, 122, 160))
        for y in range(0, 390, 3):
            part, amount = (0, y / 230) if y < 230 else (1, (y - 230) / 160)
            a, b = colors[part], colors[part + 1]
            color = "#" + "".join(f"{int(a[i] + (b[i] - a[i]) * amount):02x}" for i in range(3))
            canvas.create_rectangle(0, y, 220, y + 3, fill=color, outline="", tags="art")
        canvas.create_oval(65, 305, 155, 395, fill="#ffb5a2", outline="", tags="art")
        for y in range(353, 397, 9):
            canvas.create_rectangle(50, y, 170, y + 4, fill="#773b69", outline="", tags="art")
        canvas.create_polygon(0, 395, 45, 382, 100, 397, 160, 381, 220, 389, 220, height, 0, height,
                              fill="#1d142c", outline="", tags="art")
        for x, y, scale in ((36, 475, 0.9), (185, 515, 0.7)):
            canvas.create_line(x - 15 * scale, y + 130 * scale, x - 5 * scale, y + 65 * scale, x, y,
                               fill="#100e20", width=8 * scale, smooth=True, tags="art")
            for dx, dy in ((-48, -5), (-35, -32), (0, -38), (36, -28), (48, 1), (35, 25), (-35, 20)):
                canvas.create_polygon(x, y, x + dx * scale * 0.55, y + dy * scale - 9 * scale,
                                      x + dx * scale, y + dy * scale + 13 * scale,
                                      x + dx * scale * 0.45, y + dy * scale * 0.55,
                                      fill="#100e20", outline="", smooth=True, tags="art")
        canvas.create_text(23, 45, text="LINK", fill=INK, font=("Segoe UI Black", 30), anchor="nw", tags="art")
        canvas.create_text(23, 83, text="DROP", fill=CYAN, font=("Segoe UI Black", 30), anchor="nw", tags="art")
        canvas.create_text(25, 143, text=self.t("side_caption"), fill="#e5c4e5",
                           font=("Segoe UI", 7, "bold"), anchor="nw", tags="art")
        canvas.create_text(25, height - 177, text="YT  /  IG  /  TT", fill=CYAN,
                           font=("Segoe UI", 10, "bold"), anchor="nw", tags="art")

    def show_page(self, page):
        if self.busy:
            return
        self.page = page
        self.download_page.pack_forget()
        self.convert_page.pack_forget()
        (self.download_page if page == "download" else self.convert_page).pack(fill="x")
        self.message(self.page_heading, "page_title_" + page)
        self.message(self.page_subtitle, "page_subtitle_" + page)
        for button, selected in ((self.nav_download, page == "download"), (self.nav_convert, page == "convert")):
            button.configure(bg=ACCENT if selected else "#3b284f", fg=BG if selected else INK)
        self.refresh_primary_action()

    def refresh_primary_action(self):
        ready = all((self.tools / name).is_file() for name in REQUIRED)
        key = "prepare" if not ready else "convert" if self.page == "convert" else "download"
        command = self.start_setup if not ready else self.start_conversion if self.page == "convert" else self.start_download
        self.message(self.download_button, key)
        self.download_button.configure(command=command)

    def refresh_quality_control(self):
        values = [self.t("quality_best") if value == "best" else value for value in self.quality_values]
        self.combo.configure(values=values)
        self.quality_display.set(self.t("quality_best") if self.quality.get() == "best" else self.quality.get())

    def quality_selected(self, _event=None):
        self.quality.set("best" if self.quality_display.get() == self.t("quality_best") else self.quality_display.get())

    def url_changed(self, *_):
        self.inspected_url = None
        self.quality_values = ["best"]
        self.quality.set("best")
        self.refresh_quality_control()
        self.raw(self.platform_badge, platform_name(self.url.get()) or "YouTube / Instagram / TikTok")
        self.message(self.media_title, "quality_help")

    def choose_video(self):
        chosen = filedialog.askopenfilename(parent=self, title=self.t("choose_video"),
                                            filetypes=[("Video", "*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.ts"), ("All files", "*.*")])
        if chosen:
            self.selected_file.set(chosen)
            self.raw(self.file_label, chosen)

    def change_language(self, _event=None):
        language = next((code for code, name in LANGUAGES.items() if name == self.language_var.get()), "en")
        self.language = language
        self.title(self.t("window_title"))
        for widget, (key, values) in list(self.translated.items()):
            if widget.winfo_exists():
                widget.configure(text=self.t(key, **values))
            else:
                self.translated.pop(widget, None)
        self.refresh_quality_control()
        self.draw_city()
        self.refresh_log()
        self.save_settings()

    def load_settings(self):
        try:
            saved = json.loads(settings_file().read_text(encoding="utf-8"))
            if isinstance(saved.get("folder"), str):
                self.folder.set(saved["folder"])
            self.language = normalize_language(saved.get("language"))
            if isinstance(saved.get("phone"), bool):
                self.phone.set(saved["phone"])
        except (OSError, ValueError, AttributeError):
            pass

    def save_settings(self):
        try:
            file = settings_file()
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps({"folder": self.folder.get(), "language": self.language, "phone": self.phone.get()}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def check_components(self):
        missing = [name for name in REQUIRED if not (self.tools / name).is_file()]
        if self.busy:
            return not missing
        self.refresh_primary_action()
        if missing:
            self.message(self.status, "first_run")
            self.status.configure(fg=ACCENT)
            self.message(self.detail, "first_run_help")
            self.log.append("Missing tools: " + ", ".join(missing))
        return not missing

    def start_setup(self):
        if self.busy:
            return
        self.setting_up = True
        self.cancelled.clear()
        self.set_busy(True)
        self.message(self.status, "setup_start")
        self.status.configure(fg=ACCENT)
        self.message(self.detail, "setup_help")
        self.raw(self.percent, "")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)
        self.worker_thread = threading.Thread(target=self.setup_worker, daemon=True)
        self.worker_thread.start()

    def setup_worker(self):
        try:
            install_tools(self.tools, self.cancelled,
                          lambda key, **values: self.events.put(("setup_progress", (key, values))))
            self.events.put(("setup_done", None))
        except SetupCancelled:
            self.events.put(("setup_cancelled", None))
        except Exception as exc:
            self.events.put(("setup_error", str(exc)))

    def paste_url(self):
        try:
            self.url.set(self.clipboard_get().strip())
        except tk.TclError:
            self.message(self.status, "clipboard_empty")
            self.status.configure(fg=MUTED)
        self.entry.focus_set()

    def choose_folder(self):
        initial = Path(self.folder.get())
        chosen = filedialog.askdirectory(parent=self, initialdir=str(initial if initial.is_dir() else Path.home()),
                                         title=self.t("choose_folder"))
        if chosen:
            self.folder.set(chosen)
            for label in self.folder_labels:
                self.raw(label, chosen)
            self.save_settings()

    def mode_changed(self):
        self.combo.configure(state="disabled" if self.mode.get() == "audio" else "readonly")
        self.message(self.hint, "audio_hint" if self.mode.get() == "audio" else "phone_hint")
        self.phone_check.configure(state="disabled" if self.mode.get() == "audio" or self.busy else "normal")

    def set_busy(self, busy: bool):
        self.busy = busy
        for widget in [self.entry, self.paste, self.download_button, self.update_button, self.inspect_button,
                       self.file_pick, self.nav_download, self.nav_convert, *self.folder_buttons, *self.radios]:
            widget.configure(state="disabled" if busy else "normal")
        self.combo.configure(state="disabled" if busy or self.mode.get() == "audio" else "readonly")
        self.cancel_button.configure(state="normal" if busy else "disabled")
        self.phone_check.configure(state="disabled" if busy or self.mode.get() == "audio" else "normal")
        # Language remains available during an operation.

    def begin_operation(self, phase, status_key, detail_key):
        self.phase = phase
        self.cancelled.clear()
        self.set_busy(True)
        self.message(self.status, status_key)
        self.status.configure(fg=CYAN)
        self.message(self.detail, detail_key)
        self.raw(self.percent, "")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)

    def destination(self):
        folder = Path(self.folder.get()).expanduser().resolve()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            import tempfile
            with tempfile.TemporaryFile(dir=folder):
                pass
            return folder
        except OSError as exc:
            self.message(self.status, "folder_unavailable")
            self.status.configure(fg=RED)
            self.message(self.detail, "folder_help")
            self.log.append(str(exc))
            return None

    def inspect_link(self):
        if self.busy:
            return
        try:
            url = normalize_url(self.url.get())
        except ValidationError as exc:
            self.message(self.status, "invalid_link")
            self.message(self.detail, exc.message_key)
            self.status.configure(fg=RED)
            return
        if not self.check_components():
            return
        self.begin_operation("inspect", "inspecting", "inspect_help")
        self.worker_thread = threading.Thread(target=self.inspect_worker, args=(url,), daemon=True)
        self.worker_thread.start()

    def inspect_worker(self, url):
        try:
            output = self.runner.capture(make_probe_command(self.tools, url), self.tools.parent)
            line = next(line for line in reversed(output.splitlines()) if line.startswith("{"))
            info = single_video_info(json.loads(line))
            self.events.put(("metadata", (url, info)))
        except JobCancelled:
            self.events.put(("cancelled", None))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def start_download(self):
        if self.busy:
            return
        try:
            url = normalize_url(self.url.get())
        except ValidationError as exc:
            self.message(self.status, "invalid_link")
            self.status.configure(fg=RED)
            self.message(self.detail, exc.message_key)
            self.entry.focus_set()
            return
        if not self.check_components():
            return
        folder = self.destination()
        if folder is None:
            return
        command = make_command(self.tools, url, folder, self.mode.get(), self.quality.get())
        self.last_file = None
        self.log.clear()
        self.begin_operation("download", "connecting", "connecting_help")
        self.save_settings()
        compatible = self.phone.get() and self.mode.get() == "video"
        self.worker_thread = threading.Thread(target=self.worker, args=(command, folder, compatible), daemon=True)
        self.worker_thread.start()

    def start_conversion(self):
        if self.busy:
            return
        source = Path(self.selected_file.get())
        if not self.selected_file.get() or not source.is_file():
            self.message(self.status, "file_required")
            self.message(self.detail, "unsupported_file")
            self.status.configure(fg=RED)
            return
        if not self.check_components():
            return
        folder = self.destination()
        if folder is None:
            return
        self.last_file = None
        self.log.clear()
        self.begin_operation("convert", "conversion_start", "conversion_help")
        self.save_settings()
        self.worker_thread = threading.Thread(target=self.conversion_worker, args=(source, folder), daemon=True)
        self.worker_thread.start()

    def notify(self, event, value):
        self.events.put((event, value))

    def conversion_worker(self, source, folder):
        try:
            result = phone_convert(self.runner, self.tools, source, folder, self.notify)
            self.events.put(("saved", result))
        except JobCancelled:
            self.events.put(("cancelled", None))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def worker(self, command: list[str], folder: Path, compatible=False):
        result = None
        def line_received(line):
            nonlocal result
            filename = parse_json_event(line, "LINKDROP_FILE:")
            if filename:
                result = Path(filename)
            self.events.put(("line", line))
        try:
            code = self.runner.run(command, folder, line_received)
            if code:
                self.events.put(("done", code))
            elif compatible:
                if result is None or not result.is_file():
                    raise RuntimeError("The downloader did not return a saved file")
                self.events.put(("conversion_start", result.name))
                result = phone_convert(self.runner, self.tools, result, folder, self.notify)
                self.events.put(("saved", result))
            else:
                self.events.put(("done", 0))
        except JobCancelled:
            self.events.put(("cancelled", None))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def poll_events(self):
        for _ in range(250):
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "line":
                self.handle_line(value)
            elif event == "metadata":
                url, info = value
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                self.set_busy(False)
                if self.cancelled.is_set():
                    self.finish("cancelled", None)
                    continue
                self.inspected_url = url
                self.quality_values = quality_options(info)
                self.quality.set("best")
                self.refresh_quality_control()
                self.raw(self.media_title, str(info.get("title") or url)[:200])
                self.message(self.status, "inspected")
                self.status.configure(fg=CYAN)
                seconds = int(info.get("duration") or 0)
                self.message(self.detail, "metadata_summary", source=platform_name(url),
                             duration=f"{seconds // 60}:{seconds % 60:02d}", count=len(self.quality_values) - 1)
            elif event == "conversion_start":
                self.phase = "convert"
                self.message(self.status, "conversion_start")
                self.message(self.detail, "conversion_help")
                self.raw(self.percent, "")
                self.progress.configure(mode="indeterminate")
                self.progress.start(12)
            elif event == "conversion_progress":
                self.progress.stop()
                self.progress.configure(mode="determinate", value=value)
                self.message(self.percent, "conversion_percent", percent=value)
            elif event == "saved":
                self.last_file = Path(value)
                self.finish("done", 0)
            elif event == "setup_progress":
                key, values = value
                self.message(self.detail, key, **values)
            elif event in {"setup_done", "setup_error", "setup_cancelled"}:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                self.setting_up = False
                self.set_busy(False)
                ready = self.check_components()
                if event == "setup_done" and ready:
                    self.message(self.status, "ready")
                    self.status.configure(fg=ACCENT)
                    self.message(self.detail, "setup_ready_help")
                elif event == "setup_error":
                    self.log.append(str(value))
                    self.message(self.status, "setup_failed")
                    self.status.configure(fg=RED)
                    self.message(self.detail, "setup_failed_help")
                else:
                    self.message(self.status, "setup_cancelled")
                    self.status.configure(fg=MUTED)
            elif event in {"done", "error", "cancelled"}:
                self.finish(event, value)
        self.after(100, self.poll_events)

    def handle_line(self, line: str):
        progress = parse_progress(line)
        if progress:
            if self.cancelled.is_set():
                return
            if progress["percent"] is None:
                self.progress.configure(mode="indeterminate")
                self.progress.start(12)
                self.raw(self.percent, "")
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=progress["percent"])
                self.message(self.percent, "stream_percent", percent=progress["percent"])
            self.message(self.status, "downloading")
            self.status.configure(fg=ACCENT)
            eta = int(progress["eta"])
            self.message(self.detail, "speed_eta", speed=progress["speed"] / 1048576,
                         minutes=eta // 60, seconds=eta % 60)
            return
        title = parse_json_event(line, "LINKDROP_TITLE:")
        if title is not None:
            self.log.append("Video: " + title)
            self.raw(self.detail, title[:160])
            return
        filename = parse_json_event(line, "LINKDROP_FILE:")
        if filename is not None:
            self.last_file = Path(filename)
            return
        if line:
            self.log.append(line)
        if any(s in line for s in ("[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[Fixup")):
            self.message(self.status, "processing")
            self.status.configure(fg=ACCENT)
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
            self.raw(self.percent, "")
            self.message(self.detail, "processing_help")

    def finish(self, event: str, value):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.raw(self.percent, "")
        self.set_busy(False)
        if event == "cancelled":
            self.message(self.status, "download_cancelled")
            self.status.configure(fg=MUTED)
            self.message(self.detail, "cancelled_help")
        elif event == "done" and value == 0 and self.last_file and self.last_file.is_file():
            self.progress.configure(value=100)
            self.message(self.status, "success")
            self.status.configure(fg=ACCENT)
            self.raw(self.percent, "100%")
            self.raw(self.detail, self.last_file.name)
        else:
            if event == "error":
                self.log.append(str(value))
            self.message(self.status, "inspect_failed" if self.phase == "inspect" else "download_failed")
            self.status.configure(fg=RED)
            self.message(self.detail, "conversion_failed" if self.phase == "convert" else friendly_error_key("\n".join(self.log)))

    def stop_process(self):
        self.runner.stop()

    def cancel_download(self):
        self.cancelled.set()
        self.cancel_button.configure(state="disabled")
        self.message(self.status, "cancelling")
        self.status.configure(fg=MUTED)
        threading.Thread(target=self.stop_process, daemon=True).start()

    def open_folder(self):
        folder = Path(self.folder.get()).expanduser().resolve()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))
        except OSError:
            messagebox.showerror("LinkDrop", self.t("open_folder_error"), parent=self)

    def refresh_log(self):
        if self.log_window is not None and self.log_window.winfo_exists():
            self.log_window.title(self.t("log_title"))
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.insert("1.0", "\n".join(self.log) or self.t("log_empty"))
            self.log_text.configure(state="disabled")

    def show_log(self):
        if self.log_window is not None and self.log_window.winfo_exists():
            self.refresh_log()
            self.log_window.lift()
            return
        self.log_window = tk.Toplevel(self)
        self.log_window.geometry("760x440")
        self.log_window.configure(bg=BG)
        self.log_text = tk.Text(self.log_window, wrap="word", bg=FIELD, fg=INK, relief="flat",
                                padx=16, pady=16, font=("Consolas", 10))
        self.log_text.pack(fill="both", expand=True, padx=14, pady=14)
        self.refresh_log()

    def close_app(self):
        if self.busy:
            if not messagebox.askyesno("LinkDrop", self.t("close_confirm"), parent=self):
                return
            self.cancelled.set()
            self.withdraw()
            threading.Thread(target=self.stop_process, daemon=True).start()
            self.wait_for_exit()
        else:
            self.destroy()

    def wait_for_exit(self):
        with self.lock:
            alive = (self.process is not None and self.process.poll() is None) or (
                self.worker_thread is not None and self.worker_thread.is_alive())
        if alive:
            self.after(150, self.wait_for_exit)
        else:
            self.destroy()

    def destroy(self):
        self.progress.stop()
        for callback in self.tk.call("after", "info"):
            self.after_cancel(callback)
        super().destroy()


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass
    LinkDrop().mainloop()
