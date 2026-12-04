import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

BASE = (Path(sys.executable).parent if getattr(sys, "frozen", False)
        else Path(__file__).parent)
REAL_DIR = BASE / "realesrgan"
EXE = REAL_DIR / ("realesrgan-ncnn-vulkan.exe" if sys.platform == "win32"
                  else "realesrgan-ncnn-vulkan")
MODEL_DIR = REAL_DIR / "models"
TEMP_DIR = BASE / "temp"          # hasil sementara, dihapus saat dibuang
DEFAULT_OUT = BASE / "output"     # lokasi awal sebelum gambar dipilih
TEMP_DIR.mkdir(exist_ok=True)

# Palet gelap: foto lebih mudah dinilai di latar gelap
BG = "#0f1117"
PANEL = "#161922"
CARD = "#1e222d"
CARD_HI = "#262b38"
LINE = "#2a2f3c"
STAGE = "#0a0c10"
TEXT = "#e7e9ef"
MUTED = "#8a93a6"
FAINT = "#5b6376"
ACCENT = "#6366f1"
SUCCESS = "#22c55e"
DANGER = "#ef4444"
DISABLED = "#252a36"

# Hanya dua model yang dipakai aplikasi ini
LABELS = {
    "realesrgan-x4plus": "Foto (realesrgan-x4plus)",
    "realesr-animevideov3": "Anime / ilustrasi",
}
TAB_NAMES = {
    "realesrgan-x4plus": "Foto",
    "realesr-animevideov3": "Anime",
}


def rgb_of(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def hex_of(c):
    return "#%02x%02x%02x" % tuple(int(round(v)) for v in c)


def mix(a, b, t):
    ra, rb = rgb_of(a), rgb_of(b)
    return hex_of(tuple(ra[i] + (rb[i] - ra[i]) * t for i in range(3)))

def draw_logo(size=256):
    """Logo: persegi gradasi, sisi redup (asli) dan terang (hasil)."""
    S = size * 4  # digambar 4x lalu diperkecil agar tepinya halus
    top, bottom = (79, 70, 229), (37, 99, 235)
    grad = Image.new("RGB", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        t = y / S
        gd.line([(0, y), (S, y)], fill=tuple(
            int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, S - 1, S - 1), radius=int(S * 0.22), fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    m = int(S * 0.22)
    y0, y1 = int(S * 0.3), S - int(S * 0.3)
    mid = S // 2
    d.rectangle((m, y0, mid, y1), fill=(255, 255, 255, 90))    # sisi asli
    d.rectangle((mid, y0, S - m, y1), fill=(255, 255, 255, 255))  # sisi hasil
    lw = max(2, S // 64)
    d.rectangle((mid - lw // 2, y0 - int(S * 0.05),
                 mid + lw // 2, y1 + int(S * 0.05)), fill=(255, 255, 255, 255))
    r = int(S * 0.08)
    cy = (y0 + y1) // 2
    d.ellipse((mid - r, cy - r, mid + r, cy + r), fill=(255, 255, 255, 255),
              outline=(37, 99, 235, 255), width=max(2, S // 40))
    img = Image.alpha_composite(img, overlay)
    return img.resize((size, size), Image.LANCZOS)

def find_models():
    """Ambil hanya model yang dikenal (Foto dan Anime) dari folder models."""
    found = set()
    if MODEL_DIR.exists():
        for p in MODEL_DIR.glob("*.param"):
            if p.with_suffix(".bin").exists():
                base = re.sub(r"-x\d+$", "", p.stem)
                if base in LABELS:
                    found.add(base)
    return sorted(found)


def unique_path(path):
    """Tambahkan _2, _3, dst jika nama file sudah ada."""
    if not path.exists():
        return path
    i = 2
    while True:
        cand = path.with_name(f"{path.stem}_{i}{path.suffix}")
        if not cand.exists():
            return cand
        i += 1


def clean_temp():
    for f in TEMP_DIR.iterdir():
        if f.is_file():
            f.unlink(missing_ok=True)


def open_path(path):
    path = str(path)
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def run_jobs(src, items, scale, jobs):
    """Jalankan beberapa model berurutan di thread terpisah."""
    flags = 0x08000000 if sys.platform == "win32" else 0  # tanpa jendela CMD
    for model, out in items:
        cmd = [str(EXE), "-i", str(src), "-o", str(out),
               "-n", model, "-s", str(scale)]
        try:
            r = subprocess.run(cmd, cwd=str(REAL_DIR), capture_output=True,
                               text=True, creationflags=flags)
        except OSError as e:
            jobs.put(("err", str(e)))
            return
        if r.returncode != 0 or not out.exists():
            name = TAB_NAMES.get(model, model)
            msg = r.stderr or r.stdout or "Proses gagal"
            jobs.put(("err", f"[{name}] {msg}"))
            return
        jobs.put(("ok", (model, out)))
    jobs.put(("done", None))


def _btn(parent, text, cmd, color, fg="white", font_size=10):
    b = tk.Button(parent, text=text, command=cmd, bg=color, fg=fg,
                  activebackground=mix(color, "#ffffff", 0.12),
                  activeforeground=fg, disabledforeground=FAINT,
                  relief="flat", bd=0, highlightthickness=0,
                  padx=14, pady=9, font=("Segoe UI", font_size, "bold"),
                  cursor="hand2")
    b._base = color
    b._fg = fg
    b._hover = mix(color, "#ffffff", 0.12)
    b.bind("<Enter>", lambda e: b.config(bg=b._hover)
           if b["state"] != "disabled" else None)
    b.bind("<Leave>", lambda e: b.config(bg=b._base)
           if b["state"] != "disabled" else None)
    return b


def set_enabled(btn, on):
    if on:
        btn.config(state="normal", bg=btn._base, fg=btn._fg)
    else:
        btn.config(state="disabled", bg=DISABLED, fg=FAINT)


class App:
    def __init__(self, root):
        self.root = root
        root.title("Upscaler AI")
        root.geometry("1240x820")
        root.minsize(1060, 720)
        root.configure(bg=BG)
        self._icon = ImageTk.PhotoImage(draw_logo(64))
        root.iconphoto(True, self._icon)
        root.protocol("WM_DELETE_WINDOW", self.on_close)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Accent.Horizontal.TProgressbar", troughcolor=LINE,
                        background=ACCENT, bordercolor=LINE,
                        lightcolor=ACCENT, darkcolor=ACCENT)
        style.configure("TCombobox", fieldbackground=CARD_HI,
                        background=CARD_HI, foreground=TEXT,
                        bordercolor=LINE, arrowcolor=MUTED,
                        selectbackground=CARD_HI, selectforeground=TEXT)
        style.map("TCombobox", fieldbackground=[("readonly", CARD_HI)],
                  foreground=[("readonly", TEXT)])

        self.models = find_models()
        self.model_map = {LABELS[m]: m for m in self.models}
        self.jobs = queue.Queue()
        self.processing = False
        self.src_path = None
        self.src_img = None
        self.out_dir = DEFAULT_OUT
        self.pending = None
        self.results = {}        # model -> {"path": Path, "img": Image}
        self.active = None       # model yang sedang ditampilkan
        self.result_scale = None
        self.total = 0
        self.count = 0
        self.skipped = []
        self.disp_before = self.disp_after = None
        self.disp_w = self.disp_h = 0
        self.ox = self.oy = 0
        self.split = 0.5
        self.photo = None
        self._resize_job = None
        self.scale_var = tk.StringVar(value="4")

        clean_temp()
        self._build_ui()
        self._refresh_tabs()
        self._update_buttons()
        self._update_info()
        self.root.after(100, self._poll)

    # ---------- UI ----------
    def _step(self, parent, num, title, first=False):
        row = tk.Frame(parent, bg=CARD_HI if False else CARD)
        row.pack(fill="x", pady=(0 if first else 16, 8))
        badge = tk.Canvas(row, width=24, height=24, bg=CARD,
                          highlightthickness=0)
        badge.pack(side="left")
        badge.create_oval(2, 2, 22, 22, fill=ACCENT, outline="")
        badge.create_text(12, 12, text=str(num), fill="white",
                          font=("Segoe UI", 9, "bold"))
        tk.Label(row, text=title, bg=CARD, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).pack(side="left", padx=10)

    def _build_ui(self):
        # Top bar
        top = tk.Frame(self.root, bg=PANEL)
        top.pack(fill="x")
        self._logo_small = ImageTk.PhotoImage(draw_logo(40))
        tk.Label(top, image=self._logo_small, bg=PANEL).pack(
        side="left", padx=(22, 0), pady=14)
        left = tk.Frame(top, bg=PANEL)
        left.pack(side="left", padx=(10, 22), pady=14)
        tk.Label(left, text="Upscaler AI", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(left, text="Perjelas gambar dengan Real-ESRGAN", bg=PANEL,
                 fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w")
        self.model_chip = tk.Label(
            top, text=f"{len(self.models)} model siap", bg=CARD_HI,
            fg=MUTED, font=("Segoe UI", 9), padx=12, pady=5)
        self.model_chip.pack(side="right", padx=22)
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)

        # Sidebar
        side = tk.Frame(body, bg=PANEL, width=340)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        inner = tk.Frame(side, bg=PANEL)
        inner.pack(fill="both", expand=True, padx=18, pady=18)

        card1 = tk.Frame(inner, bg=CARD)
        card1.pack(fill="x")
        pad1 = tk.Frame(card1, bg=CARD)
        pad1.pack(fill="x", padx=16, pady=14)
        self._step(pad1, 1, "Gambar", first=True)
        _btn(pad1, "Pilih Gambar", self.pick_file, ACCENT).pack(fill="x")
        self.file_label = tk.Label(pad1, text="Belum ada gambar dipilih",
                                   bg=CARD, fg=MUTED, font=("Segoe UI", 9),
                                   wraplength=270, justify="left")
        self.file_label.pack(anchor="w", pady=(8, 0))

        card2 = tk.Frame(inner, bg=CARD)
        card2.pack(fill="x", pady=(12, 0))
        pad2 = tk.Frame(card2, bg=CARD)
        pad2.pack(fill="x", padx=16, pady=14)
        self._step(pad2, 2, "Pengaturan", first=True)
        labels = list(self.model_map.keys()) or ["(model tidak ditemukan)"]
        self.model_box = ttk.Combobox(pad2, values=labels, state="readonly",
                                      font=("Segoe UI", 10))
        self.model_box.current(0)
        self.model_box.pack(fill="x")
        row = tk.Frame(pad2, bg=CARD)
        row.pack(anchor="w", pady=(10, 0))
        for s in ("2", "4"):
            tk.Radiobutton(row, text=f"{s}x", variable=self.scale_var, value=s,
                           indicatoron=0, width=8, bd=0, relief="flat",
                           bg=CARD_HI, fg=MUTED, selectcolor=ACCENT,
                           activebackground=CARD_HI, activeforeground=TEXT,
                           font=("Segoe UI", 10, "bold"), cursor="hand2"
                           ).pack(side="left", padx=(0, 8), ipady=5)

        card3 = tk.Frame(inner, bg=CARD)
        card3.pack(fill="x", pady=(12, 0))
        pad3 = tk.Frame(card3, bg=CARD)
        pad3.pack(fill="x", padx=16, pady=14)
        self._step(pad3, 3, "Lokasi simpan", first=True)
        loc = tk.Frame(pad3, bg=CARD)
        loc.pack(fill="x")
        self.out_label = tk.Label(loc, text=str(self.out_dir), bg=CARD,
                                  fg=MUTED, font=("Segoe UI", 8),
                                  wraplength=200, justify="left")
        self.out_label.pack(side="left", anchor="w", fill="x", expand=True)
        _btn(loc, "Ganti", self.change_out_dir, CARD_HI, TEXT,
             font_size=9).pack(side="right")

        card4 = tk.Frame(inner, bg=CARD)
        card4.pack(fill="x", pady=(12, 0))
        pad4 = tk.Frame(card4, bg=CARD)
        pad4.pack(fill="x", padx=16, pady=14)
        self._step(pad4, 4, "Proses", first=True)
        self.run_btn = _btn(pad4, "Upscale", self.upscale, ACCENT)
        self.run_btn.pack(fill="x")
        self.compare_btn = _btn(pad4, "Bandingkan Foto dan Anime",
                                self.compare, CARD_HI, TEXT)
        self.compare_btn.pack(fill="x", pady=(8, 0))
        self.progress = ttk.Progressbar(pad4, mode="indeterminate",
                                        style="Accent.Horizontal.TProgressbar")
        self.progress.pack(fill="x", pady=(12, 0))
        self.status = tk.Label(pad4, text="Siap", bg=CARD, fg=MUTED,
                               font=("Segoe UI", 9))
        self.status.pack(anchor="w", pady=(6, 0))

        card5 = tk.Frame(inner, bg=CARD)
        card5.pack(fill="x", pady=(12, 0))
        pad5 = tk.Frame(card5, bg=CARD)
        pad5.pack(fill="x", padx=16, pady=14)
        self._step(pad5, 5, "Hasil", first=True)
        self.save_btn = _btn(pad5, "Simpan Hasil Ini", self.save_result,
                             SUCCESS)
        self.save_btn.pack(fill="x")
        self.discard_btn = _btn(pad5, "Buang Hasil Ini", self.discard_active,
                                CARD_HI, TEXT)
        self.discard_btn.pack(fill="x", pady=(8, 0))

        _btn(inner, "Buka Folder Lokasi", self.open_folder, PANEL, MUTED,
             font_size=9).pack(fill="x", side="bottom")

        # Area preview
        main = tk.Frame(body, bg=BG)
        main.pack(side="left", fill="both", expand=True, padx=22, pady=20)
        self.title_label = tk.Label(main, text="", bg=BG, fg=TEXT,
                                    font=("Segoe UI", 15, "bold"))
        self.title_label.pack(anchor="w")
        self.tab_row = tk.Frame(main, bg=BG)
        self.tab_row.pack(anchor="w", pady=(10, 0))
        self.canvas = tk.Canvas(main, bg=STAGE, highlightthickness=0,
                                cursor="sb_h_double_arrow")
        self.canvas.pack(fill="both", expand=True, pady=14)
        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Button-1>", self.on_drag)
        self.canvas.bind("<B1-Motion>", self.on_drag)
        self.info_label = tk.Label(main, text="", bg=BG, fg=MUTED,
                                   font=("Segoe UI", 9))
        self.info_label.pack(anchor="w")

        self.render()

    def _update_buttons(self):
        can_run = (self.src_img is not None and not self.processing
                   and bool(self.models))
        set_enabled(self.run_btn, can_run)
        set_enabled(self.compare_btn, can_run and len(self.models) >= 2)
        has_active = self.active is not None and not self.processing
        set_enabled(self.save_btn, has_active)
        set_enabled(self.discard_btn, has_active)

    def _update_info(self):
        if self.src_img is None:
            self.title_label.config(text="Belum ada gambar")
            self.info_label.config(
                text="Pilih gambar di panel kiri, lalu klik Upscale.")
            return
        bw, bh = self.src_img.size
        self.title_label.config(text=self.src_path.name)
        if self.active is not None:
            rw, rh = self.results[self.active]["img"].size
            name = TAB_NAMES.get(self.active, self.active)
            self.info_label.config(
                text=f"Asli {bw}x{bh}   →   {name} {rw}x{rh}   •   "
                     "geser garis untuk membandingkan")
        else:
            self.info_label.config(
                text=f"Asli {bw}x{bh}   •   klik Upscale untuk memproses")

    def _refresh_tabs(self):
        for w in self.tab_row.winfo_children():
            w.destroy()
        if not self.results:
            return
        tk.Label(self.tab_row, text="Hasil", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left", padx=(0, 10))
        for m in self.results:
            on = m == self.active
            _btn(self.tab_row, TAB_NAMES.get(m, m),
                 lambda mm=m: self.set_active(mm),
                 ACCENT if on else CARD_HI, "white" if on else MUTED,
                 font_size=9).pack(side="left", padx=(0, 6))

    def set_active(self, model):
        if model not in self.results:
            return
        self.active = model
        self._refresh_tabs()
        self._prepare()
        self._update_buttons()

    # ---------- File & lokasi ----------
    def pick_file(self):
        if self.processing:
            return
        path = filedialog.askopenfilename(
            filetypes=[("Gambar", "*.png *.jpg *.jpeg *.webp")])
        if not path:
            return
        if self.results and not messagebox.askyesno(
                "Hasil belum disimpan",
                "Ada hasil upscale yang belum disimpan.\nBuang dan ganti gambar?"):
            return
        try:
            with Image.open(path) as im:
                img = im.convert("RGB")
        except OSError as e:
            messagebox.showerror("Error", f"Gagal membuka gambar:\n{e}")
            return
        self.discard_all(quiet=True)
        self.src_path = Path(path)
        self.src_img = img
        self.out_dir = self.src_path.parent
        self.out_label.config(text=str(self.out_dir))
        self.file_label.config(text=self.src_path.name, fg=TEXT)
        self.status.config(text="Siap, klik Upscale", fg=MUTED)
        self._prepare()
        self._update_buttons()

    def change_out_dir(self):
        path = filedialog.askdirectory(initialdir=str(self.out_dir))
        if path:
            self.out_dir = Path(path)
            self.out_label.config(text=str(self.out_dir))

    def open_folder(self):
        if self.out_dir.exists():
            open_path(self.out_dir)
        else:
            messagebox.showinfo("Info", "Folder lokasi belum ada. Simpan hasil dulu.")

    # ---------- Proses ----------
    def _check_ready(self):
        if self.processing:
            return False
        if self.src_img is None:
            messagebox.showwarning("Peringatan", "Pilih gambar dulu.")
            return False
        if not self.models:
            messagebox.showerror("Error", f"Model tidak ditemukan di:\n{MODEL_DIR}")
            return False
        return True

    def upscale(self):
        if not self._check_ready():
            return
        self.discard_all(quiet=True)
        model = self.model_map[self.model_box.get()]
        self._start([model])

    def compare(self):
        if not self._check_ready():
            return
        if len(self.models) < 2:
            messagebox.showinfo("Info", "Perlu minimal dua model untuk dibandingkan.")
            return
        self.discard_all(quiet=True)
        self._start(sorted(self.models))

    def _start(self, models):
        scale = int(self.scale_var.get())
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_src = TEMP_DIR / f"src_{ts}{self.src_path.suffix.lower()}"
        try:
            shutil.copy2(self.src_path, temp_src)
        except OSError as e:
            messagebox.showerror("Error", f"Gagal menyiapkan file:\n{e}")
            return
        items = [(m, TEMP_DIR / f"res_{ts}_{m}.png") for m in models]
        self.pending = {"src": temp_src, "outs": [o for _, o in items]}
        self.result_scale = scale
        self.total = len(items)
        self.count = 0
        self.skipped = []
        self.processing = True
        self.progress.start(12)
        self.status.config(text=f"Memproses 0/{self.total}...", fg=ACCENT)
        self._update_buttons()
        threading.Thread(target=run_jobs,
                         args=(temp_src, items, scale, self.jobs),
                         daemon=True).start()

    def _poll(self):
        try:
            while True:
                kind, payload = self.jobs.get_nowait()
                if kind == "ok":
                    self._add_result(*payload)
                elif kind == "done":
                    self._finish(None)
                elif kind == "err":
                    self._finish(payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _add_result(self, model, out):
        name = TAB_NAMES.get(model, model)
        try:
            with Image.open(out) as im:
                img = im.convert("RGB")
        except OSError:
            self.skipped.append(f"{name} (file tidak terbaca)")
            return
        if img.getextrema() == ((0, 0), (0, 0), (0, 0)):
            out.unlink(missing_ok=True)
            self.skipped.append(f"{name} (hasil hitam)")
            return
        self.results[model] = {"path": out, "img": img}
        self.count += 1
        if self.active is None:
            self.active = model
        self.status.config(text=f"Memproses {self.count}/{self.total}...", fg=ACCENT)
        self._refresh_tabs()
        self._prepare()

    def _finish(self, error):
        self.processing = False
        self.progress.stop()
        pend, self.pending = self.pending, None
        if pend:
            pend["src"].unlink(missing_ok=True)
            for o in pend["outs"]:
                if not any(v["path"] == o for v in self.results.values()):
                    o.unlink(missing_ok=True)
        if error:
            self.status.config(text="Gagal", fg=DANGER)
            messagebox.showerror("Error", error[-800:])
        elif self.results:
            self.status.config(text="Selesai. Cek hasilnya, lalu simpan atau buang.",
                               fg=SUCCESS)
        else:
            self.status.config(text="Tidak ada hasil yang valid", fg=DANGER)
        if self.skipped and not error:
            messagebox.showwarning(
                "Sebagian hasil dilewati",
                "Hasil berikut dilewati:\n- " + "\n- ".join(self.skipped))
        if self.active not in self.results:
            self.active = next(iter(self.results), None)
        self._refresh_tabs()
        self._prepare()
        self._update_buttons()

    # ---------- Simpan & buang ----------
    def save_result(self):
        if self.active is None or self.processing:
            return
        item = self.results[self.active]
        tag = ""
        if len(self.results) > 1:
            tag = "_" + TAB_NAMES.get(self.active, self.active).lower()
        target = unique_path(
            self.out_dir / f"{self.src_path.stem}_upscaled{self.result_scale}x{tag}.png")
        try:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(item["path"]), str(target))
        except OSError as e:
            messagebox.showerror("Error", f"Gagal menyimpan:\n{e}")
            return
        del self.results[self.active]
        self.active = next(iter(self.results), None)
        self.status.config(text=f"Tersimpan: {target.name}", fg=SUCCESS)
        self._refresh_tabs()
        self._prepare()
        self._update_buttons()

    def discard_active(self):
        if self.active is None or self.processing:
            return
        item = self.results.pop(self.active)
        item["path"].unlink(missing_ok=True)
        self.active = next(iter(self.results), None)
        self.status.config(text="Hasil dibuang", fg=MUTED)
        self._refresh_tabs()
        self._prepare()
        self._update_buttons()

    def discard_all(self, quiet=False):
        for item in self.results.values():
            item["path"].unlink(missing_ok=True)
        self.results.clear()
        self.active = None
        if not quiet:
            self.status.config(text="Hasil dibuang", fg=MUTED)
        self._refresh_tabs()
        self._prepare()
        self._update_buttons()

    # ---------- Preview before/after ----------
    def _on_canvas_resize(self, _event):
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(120, self._prepare)

    def _prepare(self):
        self._resize_job = None
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if self.src_img is None or cw < 120 or ch < 120:
            self.disp_before = self.disp_after = None
            self._update_info()
            self.render()
            return
        bw, bh = self.src_img.size
        k = min((cw - 80) / bw, (ch - 80) / bh)
        w, h = max(1, int(bw * k)), max(1, int(bh * k))
        self.disp_before = self.src_img.resize((w, h), Image.LANCZOS)
        after = self.results[self.active]["img"] if self.active is not None else None
        self.disp_after = after.resize((w, h), Image.LANCZOS) if after else None
        self.disp_w, self.disp_h = w, h
        self.ox, self.oy = (cw - w) // 2, (ch - h) // 2
        self._update_info()
        self.render()

    def on_drag(self, event):
        if self.disp_after is None or self.disp_w == 0:
            return
        self.split = min(1.0, max(0.0, (event.x - self.ox) / self.disp_w))
        self.render()

    def _badge(self, x, y, text, anchor):
        c = self.canvas
        tid = c.create_text(x, y, text=text, anchor=anchor, fill="white",
                            font=("Segoe UI", 8, "bold"))
        x1, y1, x2, y2 = c.bbox(tid)
        rect = c.create_rectangle(x1 - 9, y1 - 6, x2 + 9, y2 + 6,
                                  fill="#000000", outline="")
        c.tag_lower(rect, tid)

    def render(self):
        c = self.canvas
        c.delete("all")
        if self.disp_before is None:
            cw, ch = c.winfo_width(), c.winfo_height()
            c.create_text(cw // 2, ch // 2, fill=FAINT, justify="center",
                          font=("Segoe UI", 12),
                          text="Pilih gambar lalu klik Upscale.\n"
                               "Hasil akan muncul di sini untuk dicek sebelum disimpan.")
            return

        ox, oy, w, h = self.ox, self.oy, self.disp_w, self.disp_h
        # Bayangan halus di bawah gambar
        for i in range(8, 0, -1):
            col = mix(STAGE, "#000000", 0.25 + 0.06 * (9 - i))
            c.create_rectangle(ox + i, oy + i + 6, ox + w + i, oy + h + i + 6,
                               fill=col, outline="")

        if self.disp_after is None:
            self.photo = ImageTk.PhotoImage(self.disp_before)
            c.create_image(ox, oy, anchor="nw", image=self.photo)
            self._badge(ox + 14, oy + 14, "ASLI", "nw")
            return

        x = int(self.split * w)
        comp = self.disp_before.copy()
        if x < w:
            comp.paste(self.disp_after.crop((x, 0, w, h)), (x, 0))
        self.photo = ImageTk.PhotoImage(comp)
        c.create_image(ox, oy, anchor="nw", image=self.photo)

        lx = ox + x
        c.create_line(lx, oy, lx, oy + h, fill="white", width=2)
        r = 17
        cy = oy + h // 2
        c.create_oval(lx - r, cy - r, lx + r, cy + r, fill="white",
                      outline=ACCENT, width=2)
        c.create_text(lx, cy, text="◀ ▶", fill=ACCENT,
                      font=("Segoe UI", 8, "bold"))
        self._badge(ox + 14, oy + 14, "ASLI", "nw")
        name = TAB_NAMES.get(self.active, "HASIL") if self.active else "HASIL"
        self._badge(ox + w - 14, oy + 14, name.upper(), "ne")

    def on_close(self):
        self.discard_all(quiet=True)
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()