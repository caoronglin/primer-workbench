# 证据：2026-10-20 最新稳定依赖迁移

> 记录对象：[最新稳定依赖与环境一致性迁移](../../2026-10-20-latest-dependencies-migration.md)
> 机器：Linux x86_64 / Python 3.14.8 / Node 26.10.0 / pnpm 12.14.0
> 基线提交：`dfad650b7f84efa1f1f0871ee5b6d75f566c9f22`

## primer3-py 2.3.0 → 2.3.1 A/B 对拍

| 文件 | 说明 |
|---|---|
| [primer3py_ab.py](primer3py_ab.py) | 确定性探针：design pcr / generic / check / forced_pair、thermo、短寡核苷酸、非 ASCII、空 `seq_args`、线程安全 |
| [primer3py-before-2.3.0.json](primer3py-before-2.3.0.json) | 升级前基线（primer3 2.3.0） |
| [primer3py-after-2.3.1.json](primer3py-after-2.3.1.json) | 升级后结果（primer3 2.3.1） |

复现命令：

```bash
make -C primer3/src/libprimer3 clean all
.venv/bin/python setup.py build_ext --inplace
.venv/bin/python docs/optimization/evidence/2026-10-20-latest-dependencies/primer3py_ab.py \
  docs/optimization/evidence/2026-10-20-latest-dependencies/primer3py-after-2.3.1.json
```

逐键 diff 结果：**4 处差异**（`primer3_version`、空 `seq_args` 的 ValueError 文案、非 ASCII 由哨兵值 `-999999.9999` 改为显式 `ValueError`）。设计/热力学输出逐键相同，`thread_safety.matches_serial = true`。

## 前端包体预算增量归因

| 文件 | 说明 |
|---|---|
| [bundle-budget-attribution.md](bundle-budget-attribution.md) | 升级后相对旧基线 `0d7c117` 超出上限 +30,346 B 的完整归因（既有漂移 +10,099 B / 升级净增 +20,247 B / react-dom 运行时 +21,338 B） |
| [bundle-chunk-delta.txt](bundle-chunk-delta.txt) | 逐块 gzip 差值 |
| [bundle-baseline-before-upgrade.json](bundle-baseline-before-upgrade.json) | 更新前的基线文件原样副本 |
| [bundle-baseline-before-rebaseline.json](bundle-baseline-before-rebaseline.json) | 同一份副本（重基线前） |
| [build-old-toolchain-vite5.txt](build-old-toolchain-vite5.txt) | 同一份源码 + 旧工具链（Vite 5.4.21 / React 18.3.1）构建日志 |
| [build-new-toolchain-vite8.txt](build-new-toolchain-vite8.txt) | 同一份源码 + 新工具链（Vite 8.3.4 / React 19.3.1）构建日志 |

## 前端门禁日志

[frontend-gate.txt](frontend-gate.txt)：本次前端门禁链的完整输出（`pnpm install --frozen-lockfile` → lint → `pnpm run test:run --pool=threads --maxWorkers=1` → build → 预算 → 资源同步 → 资源对账），整链退出码 0。

## 浏览器关键流程

| 文件 | 说明 |
|---|---|
| [browser/verify_flows.py](browser/verify_flows.py) | CDP 验收脚本（真实后端 + 真实 Chromium） |
| [browser/run_browser.sh](browser/run_browser.sh) | 单进程生命周期运行器：起后端 → 开浏览器 → 验收 → 清理 |
| [browser/result.json](browser/result.json) | 验收结果（6/6 pass） |
| [browser/acceptance.png](browser/acceptance.png) | 截图 |
| [browser/backend.txt](browser/backend.txt) | 后端日志 |
| [browser/open.txt](browser/open.txt) | 浏览器打开日志 |

复现命令：

```bash
bash docs/optimization/evidence/2026-10-20-latest-dependencies/browser/run_browser.sh
```

检查项：`bundle_identity`（被验证的 bundle = 已提交产物）、`app_boot`、`design_flow`（pair_count=100）、`selection_flow`（3 个模板选项）、`pagination_flow`（1/10 → 2/10 → 1/10）、`cloning_entry`。
