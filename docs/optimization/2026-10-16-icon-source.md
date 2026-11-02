# 应用图标来源

> 日期：2026-10-16
> 状态：已生成并替换；资源格式检查完成，平台运行验收另列
> 基线提交：`0d7c117`

研究主题依据[西北农林科技大学曹帅教师介绍](https://life.nwafu.edu.cn/szdw/js2/2db4ae803ce3409e92a539868af300a1.htm)：作物遗传与表观遗传调控。采用幼苗与 DNA 主干，青绿底、米白轮廓和一处琥珀色修饰，不作为课题组已有官方标志。

生成探索使用 imagegen，提示核心：original minimal crop genetics and epigenetics app icon, sprout merging into DNA, teal #0f766e, ivory #f5f7f3, amber #d3a34b, no text, legible at 16/32 px。生成预览的背景透明区域有瑕疵，因此生产母版使用简洁 SVG 重新绘制，确保各尺寸一致。

母版：`packaging/icons/primer-workbench.svg`。执行 `python3 scripts/build-icons.py`（依赖 CairoSVG、Pillow）生成 1024 PNG、Linux hicolor 16–512 PNG、Windows ICO、macOS ICNS 和网页 static 资源。网页与桌面来源一致；PNG/ICO/ICNS 为矢量母版的确定性栅格导出。

回滚单元：该 SVG、衍生图标、生成脚本、网页 favicon 链接和导航图标引用。不得回滚其它 CDS 或界面修复。
