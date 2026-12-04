import subprocess
from pathlib import Path

BASE = Path(__file__).parent
EXE = BASE / "realesrgan" / "realesrgan-ncnn-vulkan.exe"  # Mac/Linux: tanpa .exe
INPUT_DIR = BASE / "input"
OUTPUT_DIR = BASE / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

MODEL = "realesrgan-x4plus"  # untuk foto/gambar nyata
SCALE = 4                    # 2 atau 4

def upscale(src: Path, dst: Path):
    cmd = [
        str(EXE),
        "-i", str(src),
        "-o", str(dst),
        "-n", MODEL,
        "-s", str(SCALE),
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode == 0:
        print(f"Selesai: {dst.name}")
    else:
        print(f"Gagal: {src.name}\n{result.stderr}")

if __name__ == "__main__":
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    files = [f for f in INPUT_DIR.iterdir() if f.suffix.lower() in exts]
    if not files:
        print("Tidak ada gambar di folder input/")
    for img in files:
        upscale(img, OUTPUT_DIR / f"{img.stem}_upscaled.png")