"""Tkinter interface. Downloads run in a subprocess; widgets stay on the UI thread."""
from __future__ import annotations

import ctypes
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

from .core import friendly_error, make_command, normalize_url, parse_json_event, parse_progress
from .setup_tools import SetupCancelled, install_tools

BG = "#111827"
CARD = "#1c2638"
FIELD = "#101928"
INK = "#f3f6fb"
MUTED = "#9aaac0"
ACCENT = "#7ce4bc"
RED = "#fda4af"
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
        self.title("LinkDrop — видео и аудио")
        resource_root = Path(getattr(sys, "_MEIPASS", app_directory()))
        icon = resource_root / "assets" / "linkdrop.ico"
        if icon.is_file():
            try:
                self.iconbitmap(str(icon))
            except tk.TclError:
                pass
        self.geometry("800x790")
        self.minsize(720, 790)
        self.configure(bg=BG)
        self.option_add("*Font", "{Segoe UI} 10")
        self.option_add("*tearOff", False)
        self.events: queue.Queue = queue.Queue()
        self.process: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.cancelled = threading.Event()
        self.busy = False
        self.setting_up = False
        self.worker_thread: threading.Thread | None = None
        self.last_file: Path | None = None
        self.log: deque[str] = deque(maxlen=150)
        self.tools = app_directory() / "tools"
        self.url = tk.StringVar()
        self.mode = tk.StringVar(value="video")
        self.quality = tk.StringVar(value="1080p")
        self.folder = tk.StringVar(value=os.environ.get("LINKDROP_DOWNLOAD_DIR") or str(Path.home() / "Downloads" / "LinkDrop"))
        self.load_settings()
        self.build_ui()
        self.protocol("WM_DELETE_WINDOW", self.close_app)
        self.bind("<Return>", lambda _: self.start_download() if not self.busy else None)
        self.after(100, self.poll_events)
        self.after(200, self.check_components)

    def label(self, parent, text, size=10, color=INK, bold=False, bg=CARD, **kwargs):
        return tk.Label(parent, text=text, bg=bg, fg=color,
                        font=("Segoe UI", size, "bold" if bold else "normal"), **kwargs)

    def button(self, parent, text, command, primary=False, **kwargs):
        return tk.Button(parent, text=text, command=command, bg=ACCENT if primary else "#2c3a50",
                         fg=BG if primary else INK, activebackground="#a3f1d2" if primary else "#3a4b63",
                         activeforeground=BG if primary else INK, disabledforeground="#7a8a9e",
                         relief="flat", bd=0, cursor="hand2", padx=16, pady=10,
                         font=("Segoe UI", 10, "bold"), **kwargs)

    def build_ui(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Link.Horizontal.TProgressbar", troughcolor=FIELD, background=ACCENT,
                        bordercolor=FIELD, lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)
        style.configure("Link.TCombobox", fieldbackground=FIELD, foreground=INK, background="#2c3a50",
                        arrowcolor=INK, padding=8)
        style.map("Link.TCombobox", fieldbackground=[("readonly", FIELD), ("disabled", CARD)],
                  foreground=[("readonly", INK), ("disabled", MUTED)])
        outer = tk.Frame(self, bg=BG, padx=32, pady=24)
        outer.pack(fill="both", expand=True)
        header = tk.Frame(outer, bg=BG)
        header.pack(fill="x", pady=(0, 5))
        self.label(header, "↧", size=31, color=ACCENT, bold=True, bg=BG).pack(side="left", padx=(0, 12))
        self.label(header, "LinkDrop", size=25, bold=True, bg=BG).pack(side="left")
        self.label(header, "WINDOWS  /  v0.1", size=9, color=MUTED, bg=BG).pack(side="right", pady=(12, 0))
        self.label(outer, "Одна ссылка. Видео или музыка — в твоей папке.", size=11, color=MUTED, bg=BG).pack(anchor="w", pady=(0, 22))

        card = tk.Frame(outer, bg=CARD, padx=24, pady=22)
        card.pack(fill="x")
        self.label(card, "01  ССЫЛКА НА YOUTUBE", size=9, color=MUTED, bold=True).pack(anchor="w", pady=(0, 10))
        entryrow = tk.Frame(card, bg=CARD)
        entryrow.pack(fill="x")
        self.entry = tk.Entry(entryrow, textvariable=self.url, bg=FIELD, fg=INK, insertbackground=ACCENT,
                              relief="flat", font=("Segoe UI", 11), bd=10, highlightthickness=1,
                              highlightbackground="#37465c", highlightcolor=ACCENT,
                              disabledbackground=FIELD, disabledforeground=MUTED)
        self.entry.pack(side="left", fill="x", expand=True, ipady=3)
        self.paste = self.button(entryrow, "Вставить", self.paste_url)
        self.paste.pack(side="left", padx=(10, 0))
        self.label(card, "youtube.com/watch…  ·  youtu.be/…  ·  Shorts", size=9, color=MUTED).pack(anchor="w", pady=(8, 20))

        self.label(card, "02  ЧТО СОХРАНИТЬ", size=9, color=MUTED, bold=True).pack(anchor="w", pady=(0, 10))
        formatrow = tk.Frame(card, bg=CARD)
        formatrow.pack(fill="x", pady=(0, 18))
        self.radios = []
        for text, value in (("  Видео · MP4  ", "video"), ("  Аудио · MP3  ", "audio")):
            radio = tk.Radiobutton(formatrow, text=text, variable=self.mode, value=value,
                                   command=self.mode_changed, indicatoron=False, bg=FIELD, fg=INK,
                                   selectcolor="#315348", activebackground="#315348", activeforeground=INK,
                                   relief="flat", bd=0, padx=8, pady=11, cursor="hand2",
                                   font=("Segoe UI", 11, "bold"), disabledforeground=MUTED)
            radio.pack(side="left", padx=(0, 10))
            self.radios.append(radio)
        self.combo = ttk.Combobox(formatrow, values=["720p", "1080p", "1440p", "2160p"],
                                  textvariable=self.quality, state="readonly", width=9, style="Link.TCombobox")
        self.combo.pack(side="right", ipady=2)
        self.hint = self.label(card, "Качество — не выше выбранного и доступного в оригинале.", size=9, color=MUTED)
        self.hint.pack(anchor="w", pady=(0, 20))

        self.label(card, "03  КУДА СОХРАНИТЬ", size=9, color=MUTED, bold=True).pack(anchor="w", pady=(0, 8))
        folderrow = tk.Frame(card, bg=CARD)
        folderrow.pack(fill="x")
        self.folder_label = self.label(folderrow, self.folder.get(), size=9, color=MUTED, anchor="w", wraplength=420, justify="left")
        self.folder_label.pack(side="left", fill="x", expand=True)
        self.choose = self.button(folderrow, "Изменить", self.choose_folder)
        self.choose.pack(side="right", padx=(12, 0))
        tk.Frame(card, bg="#334056", height=1).pack(fill="x", pady=18)
        actions = tk.Frame(card, bg=CARD)
        actions.pack(fill="x")
        self.download_button = self.button(actions, "↓  Скачать", self.start_download, primary=True)
        self.download_button.pack(side="left", fill="x", expand=True)
        self.cancel_button = self.button(actions, "Отмена", self.cancel_download, state="disabled")
        self.cancel_button.pack(side="left", padx=(10, 0))

        statusrow = tk.Frame(outer, bg=BG)
        statusrow.pack(fill="x", pady=(20, 8))
        self.status = self.label(statusrow, "●  Готов к загрузке", size=10, color=ACCENT, bg=BG, anchor="w")
        self.status.pack(side="left")
        self.percent = self.label(statusrow, "", size=9, color=MUTED, bg=BG)
        self.percent.pack(side="right")
        self.progress = ttk.Progressbar(outer, mode="determinate", maximum=100, style="Link.Horizontal.TProgressbar")
        self.progress.pack(fill="x")
        self.detail = self.label(outer, "Вставь ссылку, выбери формат и нажми «Скачать».", size=9,
                                 color=MUTED, bg=BG, anchor="w", justify="left", wraplength=690)
        self.detail.pack(fill="x", pady=(8, 0))
        footer = tk.Frame(outer, bg=BG)
        footer.pack(side="bottom", fill="x", pady=(14, 0))
        self.button(footer, "Открыть папку", self.open_folder).pack(side="left")
        self.button(footer, "Журнал", self.show_log).pack(side="right")
        self.update_button = self.button(footer, "Обновить", self.start_setup)
        self.update_button.pack(side="right", padx=(0, 8))
        self.label(outer, "Для контента, который ты вправе скачивать. Доступность зависит от YouTube.",
                   size=8, color=MUTED, bg=BG, wraplength=690, justify="left").pack(anchor="w", pady=(14, 0))
        self.entry.focus_set()

    def load_settings(self):
        try:
            saved = json.loads(settings_file().read_text(encoding="utf-8"))
            if isinstance(saved.get("folder"), str):
                self.folder.set(saved["folder"])
        except (OSError, ValueError, AttributeError):
            pass

    def save_settings(self):
        try:
            file = settings_file()
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps({"folder": self.folder.get()}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def check_components(self):
        missing = [name for name in REQUIRED if not (self.tools / name).is_file()]
        if missing:
            self.status.configure(text="●  Первый запуск", fg=ACCENT)
            self.detail.configure(text="Нажми «Подготовить»: загрузим компоненты с GitHub. Нужен интернет.")
            self.download_button.configure(text="Подготовить приложение", command=self.start_setup)
            self.log.append("Missing tools: " + ", ".join(missing))
            return False
        self.download_button.configure(text="↓  Скачать", command=self.start_download)
        return True

    def start_setup(self):
        if self.busy:
            return
        self.setting_up = True
        self.cancelled.clear()
        self.set_busy(True)
        self.status.configure(text="●  Подготавливаем приложение…", fg=ACCENT)
        self.detail.configure(text="Скачиваем yt-dlp, Deno и FFmpeg с официальных страниц проектов.")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)
        self.worker_thread = threading.Thread(target=self.setup_worker, daemon=True)
        self.worker_thread.start()

    def setup_worker(self):
        try:
            install_tools(self.tools, self.cancelled, lambda text: self.events.put(("setup_progress", text)))
            self.events.put(("setup_done", None))
        except SetupCancelled:
            self.events.put(("setup_cancelled", None))
        except Exception as exc:
            self.events.put(("setup_error", str(exc)))

    def paste_url(self):
        try:
            self.url.set(self.clipboard_get().strip())
        except tk.TclError:
            self.status.configure(text="●  Буфер обмена пуст", fg=MUTED)
        self.entry.focus_set()

    def choose_folder(self):
        initial = Path(self.folder.get())
        chosen = filedialog.askdirectory(parent=self, initialdir=str(initial if initial.is_dir() else Path.home()),
                                         title="Папка для скачивания")
        if chosen:
            self.folder.set(chosen)
            self.folder_label.configure(text=chosen)
            self.save_settings()

    def mode_changed(self):
        self.combo.configure(state="disabled" if self.mode.get() == "audio" else "readonly")
        self.hint.configure(text="MP3 · 192 кбит/с. Качество зависит от исходного аудио." if self.mode.get() == "audio"
                            else "Качество — не выше выбранного и доступного в оригинале.")

    def set_busy(self, busy: bool):
        self.busy = busy
        for widget in [self.entry, self.paste, self.choose, self.download_button, self.update_button, *self.radios]:
            widget.configure(state="disabled" if busy else "normal")
        self.combo.configure(state="disabled" if busy or self.mode.get() == "audio" else "readonly")
        self.cancel_button.configure(state="normal" if busy else "disabled")

    def start_download(self):
        if self.busy:
            return
        try:
            url = normalize_url(self.url.get())
        except ValueError as exc:
            self.status.configure(text="●  Проверь ссылку", fg=RED)
            self.detail.configure(text=str(exc))
            self.entry.focus_set()
            return
        if not self.check_components():
            return
        folder = Path(self.folder.get()).expanduser().resolve()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            # Test the destination without truncating or overwriting existing files.
            import tempfile
            with tempfile.TemporaryFile(dir=folder):
                pass
        except OSError as exc:
            self.status.configure(text="●  Папка недоступна", fg=RED)
            self.detail.configure(text="Выбери другую папку для сохранения.")
            self.log.append(str(exc))
            return
        command = make_command(self.tools, url, folder, self.mode.get(), self.quality.get())
        self.cancelled.clear()
        self.last_file = None
        self.log.clear()
        self.set_busy(True)
        self.status.configure(text="●  Получаем информацию…", fg=ACCENT)
        self.detail.configure(text="Подключаемся к YouTube. Это может занять несколько секунд.")
        self.percent.configure(text="")
        self.progress.configure(mode="indeterminate", value=0)
        self.progress.start(12)
        self.save_settings()
        self.worker_thread = threading.Thread(target=self.worker, args=(command, folder), daemon=True)
        self.worker_thread.start()

    def worker(self, command: list[str], folder: Path):
        try:
            with self.lock:
                if self.cancelled.is_set():
                    self.events.put(("cancelled", None))
                    return
                self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                                stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                                                creationflags=NO_WINDOW, cwd=folder,
                                                env={**os.environ, "PYTHONIOENCODING": "utf-8"})
                process = self.process
            assert process.stdout is not None
            with process.stdout:
                for line in process.stdout:
                    self.events.put(("line", line.strip()))
            code = process.wait()
            self.events.put(("cancelled" if self.cancelled.is_set() else "done", code))
        except Exception as exc:
            self.events.put(("error", str(exc)))
        finally:
            with self.lock:
                self.process = None

    def poll_events(self):
        # Bound each UI tick so a flood of output cannot starve window events.
        for _ in range(250):
            try:
                event, value = self.events.get_nowait()
            except queue.Empty:
                break
            if event == "line":
                self.handle_line(value)
            elif event == "setup_progress":
                self.detail.configure(text=value)
            elif event in {"setup_done", "setup_error", "setup_cancelled"}:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                self.setting_up = False
                self.set_busy(False)
                ready = self.check_components()
                if event == "setup_done" and ready:
                    self.status.configure(text="●  Готов к загрузке", fg=ACCENT)
                    self.detail.configure(text="Компоненты готовы. Вставь ссылку и нажми «Скачать».")
                elif event == "setup_error":
                    self.log.append(str(value))
                    self.status.configure(text="●  Подготовка не завершена", fg=RED)
                    self.detail.configure(text="Проверь интернет и доступ к папке приложения. Подробности — в журнале.")
                else:
                    self.status.configure(text="●  Подготовка отменена", fg=MUTED)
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
                self.percent.configure(text="")
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=progress["percent"])
                self.percent.configure(text=f"{progress['percent']:.0f}% потока")
            self.status.configure(text="●  Загружаем…", fg=ACCENT)
            speed = progress["speed"] / (1024 * 1024)
            eta = int(progress["eta"])
            self.detail.configure(text=f"{speed:.1f} МБ/с  ·  осталось примерно {eta // 60}:{eta % 60:02d}")
            return
        title = parse_json_event(line, "LINKDROP_TITLE:")
        if title is not None:
            self.log.append("Видео: " + title)
            self.detail.configure(text=title[:160])
            return
        filename = parse_json_event(line, "LINKDROP_FILE:")
        if filename is not None:
            self.last_file = Path(filename)
            return
        if line:
            self.log.append(line)
        if any(s in line for s in ("[Merger]", "[ExtractAudio]", "[VideoConvertor]", "[Fixup")):
            self.status.configure(text="●  Обрабатываем файл…", fg=ACCENT)
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)
            self.percent.configure(text="")
            self.detail.configure(text="Объединяем дорожки или преобразуем аудио. Дождись завершения.")

    def finish(self, event: str, value):
        self.progress.stop()
        self.progress.configure(mode="determinate", value=0)
        self.percent.configure(text="")
        self.set_busy(False)
        if event == "cancelled":
            self.status.configure(text="●  Загрузка отменена", fg=MUTED)
            self.detail.configure(text="Можно начать снова. Незавершённые файлы могут остаться в папке.")
        elif event == "done" and value == 0 and self.last_file and self.last_file.is_file():
            self.progress.configure(value=100)
            self.status.configure(text="●  Готово! Файл сохранён", fg=ACCENT)
            self.percent.configure(text="100%")
            self.detail.configure(text=self.last_file.name)
        else:
            if event == "error":
                self.log.append(str(value))
            self.status.configure(text="●  Не удалось скачать", fg=RED)
            self.detail.configure(text=friendly_error("\n".join(self.log)))

    def stop_process(self):
        with self.lock:
            process = self.process
        if process and process.poll() is None:
            # Kill this download's process tree, including its FFmpeg/Deno children.
            try:
                result = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=NO_WINDOW, timeout=10, check=False)
                if result.returncode != 0 and process.poll() is None:
                    process.kill()
            except (OSError, subprocess.TimeoutExpired):
                try:
                    process.kill()
                except OSError:
                    pass

    def cancel_download(self):
        self.cancelled.set()
        self.cancel_button.configure(state="disabled")
        self.status.configure(text="●  Отменяем…", fg=MUTED)
        threading.Thread(target=self.stop_process, daemon=True).start()

    def open_folder(self):
        folder = Path(self.folder.get()).expanduser().resolve()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            os.startfile(str(folder))
        except OSError:
            messagebox.showerror("LinkDrop", "Не удалось открыть выбранную папку.", parent=self)

    def show_log(self):
        window = tk.Toplevel(self)
        window.title("LinkDrop — журнал")
        window.geometry("760x440")
        window.configure(bg=BG)
        text = tk.Text(window, wrap="word", bg=FIELD, fg=INK, relief="flat", padx=16, pady=16,
                       font=("Consolas", 10))
        text.pack(fill="both", expand=True, padx=14, pady=14)
        text.insert("1.0", "\n".join(self.log) or "Пока нет записей. Журнал хранится только до закрытия приложения.")
        text.configure(state="disabled")

    def close_app(self):
        if self.busy:
            if not messagebox.askyesno("LinkDrop", "Отменить загрузку и закрыть приложение?", parent=self):
                return
            self.cancelled.set()
            self.withdraw()
            # Reap the download before exiting; do not orphan FFmpeg.
            threading.Thread(target=lambda: (self.stop_process(), self.events.put(("exit", None))), daemon=True).start()
            self.wait_for_exit()
        else:
            self.destroy()

    def wait_for_exit(self):
        with self.lock:
            alive = (self.process is not None and self.process.poll() is None) or (self.worker_thread is not None and self.worker_thread.is_alive())
        if alive:
            self.after(150, self.wait_for_exit)
        else:
            self.destroy()

    def destroy(self):
        self.progress.stop()
        # Cancel Tk callbacks before disposing their registered Python commands.
        for callback in self.tk.call("after", "info"):
            self.after_cancel(callback)
        super().destroy()


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass
    app = LinkDrop()
    app.mainloop()
