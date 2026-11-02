# 仓库脚本入口

优先从下列入口使用工具，不把临时诊断脚本或测试数据混入生产代码。

| 用途 | 入口 |
|---|---|
| 本地运行 | `serve.sh`；systemd 配置 `primer-web.service` |
| 云端开发环境 | `cloud-dev-setup.sh` → `cloud-dev-start.sh`；诊断 `cloud-dev-diagnose.sh` |
| 发布完整门禁 | `release-gate.sh`（会构建与同步资源，执行前检查工作树） |
| 前端资源 | `check-frontend-budget.mjs`、`sync-web-assets.mjs` |
| 构件 | `build-portable.sh`、`build-portable-macos.sh`、`build-portable-win.bat` |
| 产物/版本/发布身份验证 | `verify-wheel.py`、`verify-sdist.py`、`check-version-sync.py`、`verify-release-ref.py` |
| 真实容器验收 | `ci-docker-smoke.sh` |
| 外部工具准备 | `prepare_tools.py`、`prepare_bowtie.sh`；校验和 `tool_checksums.json` |
| 有界性能与消融 | `benchmark-core-pagination-ablation.py`、`benchmark-region-ablation.py`、`benchmark-structure-anchors.mjs`、`benchmark_genome_registry.py` |
| 后端参考文档 | `docgen_backend_reference.py` |

生产层次：HTTP 放 `primer3/web/api/v1/`，业务编排放 `services/`，序列与坐标算法放 `genome/`，持久化放 `repositories/`、`storage/`。前端按 `features/` 划分；公共请求与控件放 `shared/`，不在页面里堆复制的网络请求。

SMB 挂载可能把被 Git 跟踪的 755 文件呈现为 664，且 `chmod` 无效。请在本地可执行文件系统验证原生工具与打包；不要把这类模式噪声当成内容修改提交。不要删除 `.hc-run.sh` 等继承的未跟踪脚本来制造干净工作树。
