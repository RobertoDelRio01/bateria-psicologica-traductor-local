"""Transcriptor Local con faster-whisper y captura de microfono."""

from __future__ import annotations

import base64
import math
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk


APP_NAME = "Transcriptor Local"
SUPPORTED = {".mp3", ".wav", ".m4a", ".mp4", ".aac", ".flac", ".ogg"}


def asset_path(filename: str) -> Path:
    """Devuelve la ruta correcta tanto en Python como dentro de PyInstaller."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / filename


def load_photo(path: Path) -> tk.PhotoImage:
    """Carga PNG sin depender de que Tcl pueda abrir directamente la ruta."""
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return tk.PhotoImage(data=encoded)

COLORS = {
    "bg": "#E9EDEE",
    "surface": "#F7F9F9",
    "ink": "#15191B",
    "muted": "#66757C",
    "teal": "#8BCDE5",
    "teal_dark": "#4F7483",
    "teal_soft": "#D9EEF5",
    "coral": "#A9DFF1",
    "line": "#AAB8BE",
    "danger": "#B64B5A",
}


class TranscriptorApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1180x760")
        self.minsize(980, 680)
        self.configure(bg=COLORS["bg"])

        icon_png = asset_path("BP30i30.png")
        icon_ico = asset_path("transcriptor_icono.ico")
        self._window_icon: tk.PhotoImage | None = None
        try:
            if icon_png.exists():
                self._window_icon = load_photo(icon_png)
                self.iconphoto(True, self._window_icon)
            if os.name == "nt" and icon_ico.exists():
                self.iconbitmap(default=str(icon_ico))
        except tk.TclError:
            pass

        self.audio_path: Path | None = None
        self.output_dir = tk.StringVar(value=str(Path.home() / "Documents"))
        self.mode = "file"
        self.live_state = "idle"
        self.file_state = "idle"
        self.progress = tk.DoubleVar(value=0)
        self.status_text = tk.StringVar(value="Listo para comenzar")
        self.elapsed_text = tk.StringVar(value="00:00:00")
        self.mic_var = tk.StringVar(value="Microfono predeterminado")
        self._elapsed_seconds = 0
        self._animation_phase = 0.0
        self._model = None
        self._model_lock = threading.Lock()
        self._ui_queue: queue.Queue[tuple] = queue.Queue()
        self._live_audio_queue: queue.Queue = queue.Queue()
        self._live_stop = threading.Event()
        self._live_stream = None
        self._live_worker_thread: threading.Thread | None = None
        self._mic_devices: dict[str, int | None] = {"Microfono predeterminado": None}

        self._configure_styles()
        self._build_shell()
        self._show_mode("file")
        self._animate_avatar()
        self.after(100, self._drain_ui_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TProgressbar", troughcolor=COLORS["teal_soft"], background=COLORS["teal"], borderwidth=0)
        style.configure("TCombobox", padding=8, fieldbackground=COLORS["surface"], background=COLORS["surface"])

    def _build_shell(self) -> None:
        header = tk.Frame(self, bg=COLORS["surface"], height=88, highlightthickness=1, highlightbackground=COLORS["line"])
        header.pack(fill="x")
        header.pack_propagate(False)

        brand = tk.Frame(header, bg=COLORS["surface"])
        brand.pack(side="left", padx=34, pady=16)
        self._header_logo: tk.PhotoImage | None = None
        logo_file = asset_path("BP30i30.png")
        if logo_file.exists():
            try:
                source = load_photo(logo_file)
                self._header_logo = source.subsample(10, 10)
                tk.Label(brand, image=self._header_logo, bg=COLORS["surface"], bd=0).pack(side="left", padx=(0, 13))
            except tk.TclError:
                self._header_logo = None
        if self._header_logo is None:
            logo = tk.Canvas(brand, width=48, height=48, bg=COLORS["surface"], highlightthickness=0)
            logo.pack(side="left", padx=(0, 13))
            logo.create_oval(4, 4, 44, 44, fill=COLORS["teal"], outline="")
            logo.create_text(24, 24, text="♪", fill="white", font=("Segoe UI", 20))
        title_box = tk.Frame(brand, bg=COLORS["surface"])
        title_box.pack(side="left")
        tk.Label(title_box, text="Traductor|Funcion local", font=("Segoe UI Semibold", 19), fg=COLORS["ink"], bg=COLORS["surface"]).pack(anchor="w")

        content = tk.Frame(self, bg=COLORS["bg"])
        content.pack(fill="both", expand=True, padx=34, pady=(22, 26))

        tabs = tk.Frame(content, bg=COLORS["bg"])
        tabs.pack(fill="x")
        self.file_tab = self._tab_button(tabs, "▣  ARCHIVO", lambda: self._show_mode("file"))
        self.file_tab.pack(side="left")
        self.live_tab = self._tab_button(tabs, "●  EN VIVO", lambda: self._show_mode("live"))
        self.live_tab.pack(side="left", padx=(8, 0))

        self.stage = tk.Frame(content, bg=COLORS["bg"])
        self.stage.pack(fill="both", expand=True, pady=(14, 0))

    def _tab_button(self, parent: tk.Widget, text: str, command) -> tk.Button:
        return tk.Button(parent, text=text, command=command, font=("Segoe UI Semibold", 10), padx=22, pady=10,
                         relief="flat", cursor="hand2", bd=0)

    def _show_mode(self, mode: str) -> None:
        if hasattr(self, "stage") and mode != self.mode:
            if self.file_state == "running" or self.live_state in {"recording", "paused", "finishing"}:
                messagebox.showinfo("Proceso activo", "Finaliza el proceso actual antes de cambiar de modo.")
                return
        self.mode = mode
        for child in self.stage.winfo_children():
            child.destroy()
        selected = dict(bg=COLORS["teal"], fg="white", activebackground=COLORS["teal_dark"], activeforeground="white")
        normal = dict(bg=COLORS["surface"], fg=COLORS["muted"], activebackground=COLORS["teal_soft"], activeforeground=COLORS["ink"])
        self.file_tab.configure(**(selected if mode == "file" else normal))
        self.live_tab.configure(**(selected if mode == "live" else normal))
        if mode == "file":
            self._build_file_mode()
        else:
            self._build_live_mode()

    def _card(self, parent: tk.Widget) -> tk.Frame:
        return tk.Frame(parent, bg=COLORS["surface"], highlightthickness=1, highlightbackground=COLORS["line"])

    def _build_file_mode(self) -> None:
        left = self._card(self.stage)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        right = self._card(self.stage)
        right.configure(width=390)
        right.pack(side="right", fill="both", padx=(10, 0))
        right.pack_propagate(False)

        intro = tk.Frame(left, bg=COLORS["surface"])
        intro.pack(fill="x", padx=28, pady=(25, 13))
        tk.Label(intro, text="Transcribir un archivo", font=("Segoe UI Semibold", 19), fg=COLORS["ink"], bg=COLORS["surface"]).pack(anchor="w")
        tk.Label(intro, text="Selecciona o arrastra un audio. El resultado se guardara como TXT.", font=("Segoe UI", 10), fg=COLORS["muted"], bg=COLORS["surface"]).pack(anchor="w", pady=(5, 0))

        self.drop_zone = tk.Frame(left, bg="#EEF5F7", highlightthickness=2, highlightbackground=COLORS["teal"], height=170)
        self.drop_zone.pack(fill="x", padx=28, pady=8)
        self.drop_zone.pack_propagate(False)
        tk.Label(self.drop_zone, text="♪", font=("Segoe UI", 35), fg=COLORS["teal_dark"], bg="#EEF5F7").pack(pady=(18, 1))
        self.file_label = tk.Label(self.drop_zone, text="Arrastra aqui tu audio\no elige un archivo", justify="center", font=("Segoe UI Semibold", 12), fg=COLORS["ink"], bg="#EEF5F7")
        self.file_label.pack()
        self._button(self.drop_zone, "Seleccionar archivo", self._choose_audio, compact=True).pack(pady=9)
        tk.Label(self.drop_zone, text="MP3, WAV, M4A, MP4, AAC, FLAC u OGG", font=("Segoe UI", 8), fg=COLORS["muted"], bg="#EEF5F7").pack()

        settings = tk.Frame(left, bg=COLORS["surface"])
        settings.pack(fill="x", padx=28, pady=(16, 8))
        tk.Label(settings, text="CARPETA DE SALIDA", font=("Segoe UI Semibold", 9), fg=COLORS["muted"], bg=COLORS["surface"]).pack(anchor="w")
        folder_row = tk.Frame(settings, bg=COLORS["surface"])
        folder_row.pack(fill="x", pady=(7, 0))
        entry = tk.Entry(folder_row, textvariable=self.output_dir, font=("Segoe UI", 10), fg=COLORS["ink"], bg="#F0F4F5", relief="flat", bd=0)
        entry.pack(side="left", fill="x", expand=True, ipady=10)
        self._button(folder_row, "Cambiar", self._choose_output, secondary=True, compact=True).pack(side="left", padx=(8, 0))

        self._build_progress(left)
        self.file_action = self._button(left, "Iniciar transcripcion", self._start_file)
        self.file_action.pack(anchor="e", padx=28, pady=(5, 24))

        self._build_preview(right)

    def _build_live_mode(self) -> None:
        left = self._card(self.stage)
        left.pack(side="left", fill="both", expand=True, padx=(0, 10))
        right = self._card(self.stage)
        right.configure(width=390)
        right.pack(side="right", fill="both", padx=(10, 0))
        right.pack_propagate(False)

        top = tk.Frame(left, bg=COLORS["surface"])
        top.pack(fill="x", padx=28, pady=(25, 15))
        tk.Label(top, text="Transcripcion en vivo", font=("Segoe UI Semibold", 19), fg=COLORS["ink"], bg=COLORS["surface"]).pack(anchor="w")
        tk.Label(top, text="Escucha el microfono y construye el texto mientras hablas.", font=("Segoe UI", 10), fg=COLORS["muted"], bg=COLORS["surface"]).pack(anchor="w", pady=(5, 15))
        tk.Label(top, text="MICROFONO", font=("Segoe UI Semibold", 9), fg=COLORS["muted"], bg=COLORS["surface"]).pack(anchor="w")
        self._load_microphones()
        combo = ttk.Combobox(top, textvariable=self.mic_var, values=list(self._mic_devices), state="readonly", font=("Segoe UI", 10))
        combo.pack(fill="x", pady=(7, 0))

        avatar_area = tk.Frame(left, bg="#EEF5F7", highlightthickness=1, highlightbackground=COLORS["line"])
        avatar_area.pack(fill="both", expand=True, padx=28, pady=6)
        self.avatar = tk.Canvas(avatar_area, width=260, height=205, bg="#EEF5F7", highlightthickness=0)
        self.avatar.pack(pady=(5, 0))
        self._avatar_image: tk.PhotoImage | None = None
        for filename in ("pareja_recorte_2.png", "pareja_recorte_1.png"):
            candidate = asset_path(filename)
            if not candidate.exists():
                continue
            try:
                source = load_photo(candidate)
                factor = max(1, math.ceil(max(source.width() / 230, source.height() / 175)))
                self._avatar_image = source.subsample(factor, factor)
                break
            except tk.TclError:
                continue
        self.live_status_label = tk.Label(avatar_area, text=self._live_status(), font=("Segoe UI Semibold", 11), fg=COLORS["teal_dark"], bg="#EEF5F7")
        self.live_status_label.pack(pady=(0, 2))
        tk.Label(avatar_area, textvariable=self.elapsed_text, font=("Segoe UI", 10), fg=COLORS["muted"], bg="#EEF5F7").pack(pady=(0, 10))

        controls = tk.Frame(left, bg=COLORS["surface"])
        controls.pack(fill="x", padx=28, pady=(14, 8))
        self.live_primary = self._button(controls, "Iniciar", self._start_live)
        self.live_primary.pack(side="left")
        self.live_pause = self._button(controls, "Pausar", self._pause_live, secondary=True)
        self.live_pause.pack(side="left", padx=8)
        self.live_pause.configure(state="disabled")
        self.live_finish = self._button(controls, "Finalizar y guardar", self._finish_live, danger=True)
        self.live_finish.pack(side="right")
        self.live_finish.configure(state="disabled")

        output = tk.Frame(left, bg=COLORS["surface"])
        output.pack(fill="x", padx=28, pady=(4, 24))
        tk.Label(output, text="Guardar en", font=("Segoe UI", 9), fg=COLORS["muted"], bg=COLORS["surface"]).pack(side="left")
        tk.Label(output, textvariable=self.output_dir, font=("Segoe UI", 9), fg=COLORS["ink"], bg=COLORS["surface"], anchor="w").pack(side="left", fill="x", expand=True, padx=8)
        self._button(output, "Cambiar", self._choose_output, secondary=True, compact=True).pack(side="right")

        self._build_preview(right)

    def _build_progress(self, parent: tk.Widget) -> None:
        box = tk.Frame(parent, bg=COLORS["surface"])
        box.pack(fill="x", padx=28, pady=(13, 8))
        row = tk.Frame(box, bg=COLORS["surface"])
        row.pack(fill="x")
        tk.Label(row, textvariable=self.status_text, font=("Segoe UI Semibold", 9), fg=COLORS["ink"], bg=COLORS["surface"]).pack(side="left")
        self.percent_label = tk.Label(row, text=f"{int(self.progress.get())}%", font=("Segoe UI Semibold", 9), fg=COLORS["teal"], bg=COLORS["surface"])
        self.percent_label.pack(side="right")
        ttk.Progressbar(box, variable=self.progress, maximum=100).pack(fill="x", pady=(8, 5), ipady=3)
        tk.Label(box, text="Whisper Medium  •  Espanol  •  TXT UTF-8", font=("Segoe UI", 8), fg=COLORS["muted"], bg=COLORS["surface"]).pack(anchor="w")

    def _build_preview(self, parent: tk.Widget) -> None:
        head = tk.Frame(parent, bg=COLORS["surface"])
        head.pack(fill="x", padx=22, pady=(23, 10))
        tk.Label(head, text="Vista previa", font=("Segoe UI Semibold", 15), fg=COLORS["ink"], bg=COLORS["surface"]).pack(side="left")
        tk.Label(head, text="TXT", font=("Segoe UI Semibold", 8), fg=COLORS["teal_dark"], bg=COLORS["teal_soft"], padx=8, pady=4).pack(side="right")
        self.preview = tk.Text(parent, wrap="word", font=("Segoe UI", 10), fg=COLORS["ink"], bg="#F2F5F6", relief="flat", padx=15, pady=15, undo=True)
        self.preview.pack(fill="both", expand=True, padx=22, pady=(0, 10))
        self.preview.insert("1.0", "La transcripcion aparecera aqui.\n\nLos fragmentos que no puedan identificarse se marcaran como [Ilegible].")
        self.preview.configure(fg=COLORS["muted"])
        if self.mode == "live":
            self.preview.configure(state="disabled")
        actions = tk.Frame(parent, bg=COLORS["surface"])
        actions.pack(fill="x", padx=22, pady=(0, 20))
        self.save_button = self._button(actions, "Guardar TXT", self._save_txt, secondary=True, compact=True)
        self.save_button.pack(side="right")
        self.clear_button = self._button(actions, "Limpiar", self._clear_preview, secondary=True, compact=True)
        self.clear_button.pack(side="right", padx=7)
        if self.mode == "live":
            self.clear_button.configure(state="disabled")

    def _button(self, parent: tk.Widget, text: str, command, secondary: bool = False, danger: bool = False, compact: bool = False) -> tk.Button:
        bg = COLORS["danger"] if danger else (COLORS["surface"] if secondary else COLORS["teal"])
        fg = COLORS["ink"] if secondary else "white"
        active = "#E1F0F5" if secondary else ("#913A48" if danger else COLORS["teal_dark"])
        return tk.Button(parent, text=text, command=command, font=("Segoe UI Semibold", 9 if compact else 10),
                         bg=bg, fg=fg, activebackground=active, activeforeground=fg, relief="flat",
                         bd=0, cursor="hand2", padx=13 if compact else 20, pady=7 if compact else 10,
                         highlightthickness=1 if secondary else 0, highlightbackground=COLORS["line"])

    def _choose_audio(self) -> None:
        path = filedialog.askopenfilename(title="Seleccionar audio", filetypes=[("Audio y video", "*.mp3 *.wav *.m4a *.mp4 *.aac *.flac *.ogg"), ("Todos los archivos", "*.*")])
        if path:
            self._set_audio(Path(path))

    def _set_audio(self, path: Path) -> None:
        if path.suffix.lower() not in SUPPORTED:
            messagebox.showwarning("Formato no compatible", "Elige un archivo MP3, WAV, M4A, MP4, AAC, FLAC u OGG.")
            return
        self.audio_path = path
        self.file_label.configure(text=f"{path.name}\n{self._human_size(path.stat().st_size)}", fg=COLORS["teal_dark"])
        self.status_text.set("Archivo preparado")

    def _choose_output(self) -> None:
        folder = filedialog.askdirectory(title="Elegir carpeta de salida", initialdir=self.output_dir.get())
        if folder:
            self.output_dir.set(folder)

    def _start_file(self) -> None:
        if not self.audio_path:
            messagebox.showinfo("Falta el audio", "Selecciona primero el archivo que deseas transcribir.")
            return
        if self.file_state == "running":
            return
        self.file_state = "running"
        self.file_action.configure(text="Procesando...", state="disabled")
        self.progress.set(0)
        self.percent_label.configure(text="0%")
        self._set_preview_text("")
        self.status_text.set("Cargando Whisper Medium")
        self._file_audio_path = self.audio_path
        self._file_output_dir = Path(self.output_dir.get())
        threading.Thread(target=self._transcribe_file_worker, daemon=True).start()

    def _start_live(self) -> None:
        try:
            import sounddevice as sd
        except ImportError:
            self._dependency_error("sounddevice")
            return
        self.live_state = "recording"
        self._set_preview_text("")
        self._live_output_dir = Path(self.output_dir.get())
        self._elapsed_seconds = 0
        self.elapsed_text.set("00:00:00")
        self.live_primary.configure(text="Escuchando...", state="disabled")
        self.live_pause.configure(state="normal", text="Pausar")
        self.live_finish.configure(state="normal")
        self.preview.configure(state="disabled")
        self.clear_button.configure(state="disabled")
        self._refresh_live_status()
        self._tick_live()
        self._live_stop.clear()
        self._live_audio_queue = queue.Queue()
        try:
            device = self._mic_devices.get(self.mic_var.get())
            self._live_stream = sd.InputStream(samplerate=16000, channels=1, dtype="float32", device=device,
                                               blocksize=1600, callback=self._audio_callback)
            self._live_stream.start()
        except Exception as exc:
            self.live_state = "idle"
            self._reset_live_controls()
            messagebox.showerror("No se pudo abrir el microfono", str(exc))
            return
        self._live_worker_thread = threading.Thread(target=self._live_transcription_worker, daemon=True)
        self._live_worker_thread.start()

    def _pause_live(self) -> None:
        if self.live_state == "recording":
            self.live_state = "paused"
            self.live_pause.configure(text="Continuar")
        elif self.live_state == "paused":
            self.live_state = "recording"
            self.live_pause.configure(text="Pausar")
            self._tick_live()
        self._refresh_live_status()

    def _finish_live(self) -> None:
        self.live_state = "finishing"
        self.live_primary.configure(text="Procesando...", state="disabled")
        self.live_pause.configure(text="Pausar", state="disabled")
        self.live_finish.configure(state="disabled")
        self.live_status_label.configure(text="FINALIZANDO TRANSCRIPCION", fg=COLORS["teal"])
        if self._live_stream is not None:
            try:
                self._live_stream.stop()
                self._live_stream.close()
            except Exception:
                pass
            self._live_stream = None
        self._live_stop.set()

    def _reset_live_controls(self) -> None:
        self.live_primary.configure(text="Iniciar", state="normal")
        self.live_pause.configure(text="Pausar", state="disabled")
        self.live_finish.configure(state="disabled")
        self.preview.configure(state="normal")
        self.clear_button.configure(state="normal")
        self._refresh_live_status()

    def _tick_live(self) -> None:
        if self.live_state != "recording":
            return
        self._elapsed_seconds += 1
        h, rem = divmod(self._elapsed_seconds, 3600)
        m, s = divmod(rem, 60)
        self.elapsed_text.set(f"{h:02d}:{m:02d}:{s:02d}")
        self.after(1000, self._tick_live)

    def _live_status(self) -> str:
        return {"idle": "LISTO PARA ESCUCHAR", "recording": "ESCUCHANDO", "paused": "EN PAUSA",
                "finishing": "FINALIZANDO TRANSCRIPCION"}[self.live_state]

    def _refresh_live_status(self) -> None:
        if hasattr(self, "live_status_label"):
            color = COLORS["coral"] if self.live_state == "recording" else COLORS["teal"]
            self.live_status_label.configure(text=self._live_status(), fg=color)

    def _load_microphones(self) -> None:
        self._mic_devices = {"Microfono predeterminado": None}
        try:
            import sounddevice as sd
            for index, device in enumerate(sd.query_devices()):
                if int(device.get("max_input_channels", 0)) > 0:
                    label = f"{device['name']} ({index})"
                    self._mic_devices[label] = index
        except Exception:
            pass
        if self.mic_var.get() not in self._mic_devices:
            self.mic_var.set("Microfono predeterminado")

    def _get_model(self):
        if self._model is not None:
            return self._model
        with self._model_lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:
                    raise RuntimeError("Falta instalar faster-whisper. Ejecuta INSTALAR_DEPENDENCIAS.bat.") from exc
                self._ui_queue.put(("model_status", "Descargando o cargando Whisper Medium"))
                self._model = WhisperModel("medium", device="cpu", compute_type="int8")
        return self._model

    @staticmethod
    def _segment_text(segment) -> str:
        text = (segment.text or "").strip()
        low_confidence = segment.avg_logprob < -1.15 or (
            segment.no_speech_prob > 0.60 and segment.avg_logprob < -0.75
        )
        if low_confidence or not text:
            return "[Ilegible]"
        return text

    def _transcribe_file_worker(self) -> None:
        try:
            model = self._get_model()
            self._ui_queue.put(("model_status", "Transcribiendo con Whisper Medium"))
            segments, info = model.transcribe(
                str(self._file_audio_path), language="es", beam_size=5,
                vad_filter=True, condition_on_previous_text=True,
            )
            duration = max(float(info.duration or 0), 1.0)
            result: list[str] = []
            for segment in segments:
                text = self._segment_text(segment)
                result.append(text)
                self._ui_queue.put(("preview_append", text + " "))
                percent = min(99, int((float(segment.end) / duration) * 100))
                self._ui_queue.put(("file_progress", percent))
            final_text = " ".join(result).strip()
            if not final_text:
                final_text = "[Ilegible]"
                self._ui_queue.put(("preview_append", final_text))
            self._file_output_dir.mkdir(parents=True, exist_ok=True)
            output = self._file_output_dir / f"{self._file_audio_path.stem}_transcripcion.txt"
            output.write_text(final_text, encoding="utf-8")
            self._ui_queue.put(("file_done", str(output)))
        except Exception as exc:
            self._ui_queue.put(("process_error", "No se pudo transcribir el archivo", str(exc), "file"))

    def _audio_callback(self, indata, frames, callback_time, status) -> None:
        if self.live_state == "recording":
            self._live_audio_queue.put(indata[:, 0].copy())

    def _live_transcription_worker(self) -> None:
        try:
            import numpy as np
            model = self._get_model()
            chunks: list = []
            samples = 0
            full_text: list[str] = []
            while not self._live_stop.is_set() or not self._live_audio_queue.empty():
                try:
                    chunk = self._live_audio_queue.get(timeout=0.25)
                    chunks.append(chunk)
                    samples += len(chunk)
                except queue.Empty:
                    pass
                should_process = samples >= 16000 * 8
                final_piece = self._live_stop.is_set() and self._live_audio_queue.empty() and samples > 0
                if not should_process and not final_piece:
                    continue
                audio = np.concatenate(chunks).astype(np.float32)
                chunks, samples = [], 0
                segments, _ = model.transcribe(
                    audio, language="es", beam_size=3, vad_filter=True,
                    condition_on_previous_text=False,
                )
                piece = [self._segment_text(segment) for segment in segments]
                if piece:
                    joined = " ".join(piece).strip()
                    full_text.append(joined)
                    self._ui_queue.put(("preview_append", joined + " "))
            final_text = " ".join(full_text).strip()
            output = None
            if final_text:
                self._live_output_dir.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                output = self._live_output_dir / f"transcripcion_en_vivo_{stamp}.txt"
                output.write_text(final_text, encoding="utf-8")
            self._ui_queue.put(("live_done", str(output) if output else ""))
        except Exception as exc:
            self._ui_queue.put(("process_error", "No se pudo transcribir en vivo", str(exc), "live"))

    def _drain_ui_queue(self) -> None:
        try:
            while True:
                event = self._ui_queue.get_nowait()
                kind = event[0]
                if kind == "model_status":
                    if self.mode == "file":
                        self.status_text.set(event[1])
                    elif hasattr(self, "live_status_label"):
                        self.live_status_label.configure(text=event[1].upper(), fg=COLORS["teal"])
                elif kind == "preview_append":
                    self._append_preview(event[1])
                elif kind == "file_progress":
                    self.progress.set(event[1])
                    self.percent_label.configure(text=f"{event[1]}%")
                elif kind == "file_done":
                    self.file_state = "idle"
                    self.progress.set(100)
                    self.percent_label.configure(text="100%")
                    self.status_text.set("Transcripcion terminada")
                    self.file_action.configure(text="Iniciar transcripcion", state="normal")
                    messagebox.showinfo("Transcripcion terminada", f"TXT guardado en:\n{event[1]}")
                elif kind == "live_done":
                    self.live_state = "idle"
                    self._reset_live_controls()
                    if event[1]:
                        messagebox.showinfo("Sesion terminada", f"TXT guardado en:\n{event[1]}")
                    else:
                        messagebox.showinfo("Sesion terminada", "No se detecto voz para transcribir.")
                elif kind == "process_error":
                    if event[3] == "file":
                        self.file_state = "idle"
                        self.file_action.configure(text="Iniciar transcripcion", state="normal")
                        self.status_text.set("Error de transcripcion")
                    else:
                        self.live_state = "idle"
                        if self._live_stream is not None:
                            try:
                                self._live_stream.stop()
                                self._live_stream.close()
                            except Exception:
                                pass
                            self._live_stream = None
                        self._reset_live_controls()
                    messagebox.showerror(event[1], event[2])
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._drain_ui_queue)

    def _set_preview_text(self, text: str) -> None:
        previous_state = self.preview.cget("state")
        self.preview.configure(state="normal", fg=COLORS["ink"])
        self.preview.delete("1.0", "end")
        if text:
            self.preview.insert("1.0", text)
        if previous_state == "disabled" or self.mode == "live":
            self.preview.configure(state="disabled")

    def _append_preview(self, text: str) -> None:
        previous_state = self.preview.cget("state")
        self.preview.configure(state="normal", fg=COLORS["ink"])
        self.preview.insert("end", text)
        self.preview.see("end")
        if previous_state == "disabled" or self.mode == "live":
            self.preview.configure(state="disabled")

    @staticmethod
    def _dependency_error(package: str) -> None:
        messagebox.showerror("Falta una dependencia", f"No esta instalado {package}. Ejecuta INSTALAR_DEPENDENCIAS.bat.")

    def _animate_avatar(self) -> None:
        self._animation_phase += 0.16
        if hasattr(self, "avatar") and self.avatar.winfo_exists():
            c = self.avatar
            c.delete("all")
            pulse = (math.sin(self._animation_phase) + 1) / 2
            active = self.live_state == "recording"
            ring = 70 + (9 * pulse if active else 2 * pulse)
            c.create_oval(130-ring, 100-ring, 130+ring, 100+ring, fill=COLORS["teal_soft"], outline="")
            if self._avatar_image is not None:
                bob = math.sin(self._animation_phase) * (3 if active else 1)
                c.create_image(130, 98 + bob, image=self._avatar_image, anchor="center")
            else:
                c.create_oval(91, 34, 169, 112, fill="#EAB89F", outline="")
                c.create_arc(89, 27, 171, 108, start=0, extent=180, fill="#37474B", outline="")
                c.create_oval(109, 68, 114, 73, fill=COLORS["ink"], outline="")
                c.create_oval(146, 68, 151, 73, fill=COLORS["ink"], outline="")
                c.create_arc(119, 75, 141, 94, start=200, extent=140, style="arc", width=2, outline="#9B5C50")
                c.create_arc(94, 65, 166, 132, start=185, extent=170, style="arc", width=5, outline=COLORS["teal"])
                c.create_line(96, 91, 96, 118, fill=COLORS["teal"], width=5)
                c.create_line(164, 91, 164, 118, fill=COLORS["teal"], width=5)
                c.create_oval(88, 108, 103, 124, fill=COLORS["coral"], outline="")
                c.create_oval(157, 108, 172, 124, fill=COLORS["coral"], outline="")
                c.create_arc(63, 110, 197, 230, start=0, extent=180, fill=COLORS["teal"], outline="")
            if active:
                for i, height in enumerate((12, 24, 38, 24, 12)):
                    scale = .55 + .45 * math.sin(self._animation_phase + i)
                    x = 104 + i * 13
                    c.create_line(x, 183-height*scale/2, x, 183+height*scale/2, fill="white", width=4, capstyle="round")
        self.after(60, self._animate_avatar)

    def _save_txt(self) -> None:
        text = self.preview.get("1.0", "end").strip()
        if not text or "aparecera aqui" in text:
            messagebox.showinfo("Sin transcripcion", "Todavia no hay texto para guardar.")
            return
        base = self.audio_path.stem if self.audio_path else "transcripcion_en_vivo"
        initial = str(Path(self.output_dir.get()) / f"{base}.txt")
        path = filedialog.asksaveasfilename(title="Guardar transcripcion", initialfile=Path(initial).name,
                                            initialdir=str(Path(initial).parent), defaultextension=".txt", filetypes=[("Texto UTF-8", "*.txt")])
        if path:
            Path(path).write_text(text, encoding="utf-8")
            messagebox.showinfo("Guardado", f"Transcripcion guardada en:\n{path}")

    def _clear_preview(self) -> None:
        self.preview.delete("1.0", "end")
        self.preview.configure(fg=COLORS["ink"])

    @staticmethod
    def _human_size(size: int) -> str:
        value = float(size)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}"
            value /= 1024
        return f"{value:.1f} GB"

    def _on_close(self) -> None:
        if self.live_state in {"recording", "paused", "finishing"} and not messagebox.askyesno("Cerrar el transcriptor", "Hay una sesion en vivo activa. ¿Deseas cerrarla?"):
            return
        self._live_stop.set()
        if self._live_stream is not None:
            try:
                self._live_stream.stop()
                self._live_stream.close()
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    app = TranscriptorApp()
    app.mainloop()
