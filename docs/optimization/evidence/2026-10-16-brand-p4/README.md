# 本轮验证证据

当前门禁：backend-full-final.log（1602 passed / 8 skipped）、frontend-full-final.log（589 passed）。无 final 后缀的全量日志是修复前快照，不作为当前结果。

backend-focused-final.log：81 项相关回归。outward-template-red.log：保存模板修复前 3 项失败。live-template.json：修复后真实 HTTP 多条目选择闭环。

assets-manifest.json：41 个最终网页文件摘要。package-manifest.json：wheel/sdist 各 45 文件与当前源码/构建一致及产物摘要。wheel-runtime.json：独立包内运行。

native315-probe.py315.txt 为仅在 Python 3.15 执行的探针源代码记录，不属于 3.14 运行模块。运行/性能观测的夹具与局限见上级验证文档。
