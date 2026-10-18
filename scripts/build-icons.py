"""从项目矢量母版生成网页和桌面图标。依赖 CairoSVG、Pillow。"""
import shutil
from io import BytesIO
from pathlib import Path

import cairosvg
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / "packaging/icons"
svg = ICONS / "primer-workbench.svg"
image = Image.open(BytesIO(cairosvg.svg2png(url=str(svg), output_width=1024, output_height=1024)))
image.save(ICONS / "primer-workbench-1024.png")
for size in (16, 32, 48, 64, 128, 256, 512):
    target = ICONS / f"hicolor/{size}x{size}/apps/primer-workbench.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    image.resize((size, size), Image.Resampling.LANCZOS).save(target)
image.save(ICONS / "primer-workbench.ico", sizes=[(n, n) for n in (16, 32, 48, 64, 128, 256)])
image.save(ICONS / "primer-workbench.icns")
for ext in ("ico", "icns"):
    shutil.copyfile(ICONS / f"primer-workbench.{ext}", ICONS / f"icon.{ext}")
(ROOT / "frontend/public/static").mkdir(parents=True, exist_ok=True)
shutil.copyfile(svg, ROOT / "frontend/public/static/brand-icon.svg")
shutil.copyfile(ICONS / "hicolor/32x32/apps/primer-workbench.png", ROOT / "frontend/public/static/favicon.png")
