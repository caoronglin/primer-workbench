# Primer3 Workbench 图标

仓库已提供可用于构建的二进制图标资源：

- `icon.png`  — 1024×1024 PNG 源图
- `icon.ico`  — Windows 多尺寸 ICO
- `icon.icns` — macOS ICNS 图标集（由 `scripts/generate-icns.py` 生成）

`./scripts/build-tauri.sh` 会在构建前重新生成 ICNS，避免发布包遗漏 macOS
图标。`icon.svg` 仅保留作开发参考，不是发布构建的输入。若替换品牌源图，
请同步更新 PNG/ICO，并重新运行生成脚本。
