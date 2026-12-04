from pathlib import Path
from gui import draw_logo

out = Path(__file__).parent / "assets"
out.mkdir(exist_ok=True)
logo = draw_logo(256)
logo.save(out / "logo.ico",
          sizes=[(256, 256), (64, 64), (48, 48), (32, 32), (16, 16)])
logo.save(out / "logo.png")
print("Logo dibuat di folder assets/")