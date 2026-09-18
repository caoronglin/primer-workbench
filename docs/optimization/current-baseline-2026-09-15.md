# 当前基线记录（2026-09-15）

> 本文只记录事实，不包含优化结论。用于后续施工批次区分“既有失败”和“新增回归”。
> 审计基线：`main` @ `43d4958ce2e86c62cd5bf0192c394375c0eea2b3`，工作树仅新增 `plan.md`。

## 环境

| 项 | 值 |
|---|---|
| OS | Linux 7.0.0-31-generic x86_64 |
| CPU | AMD Ryzen 7 8845HS（16 线程） |
| 内存 | 30.2 GiB |
| 磁盘 | ext4，137G 已用 / 73G 可用 |
| Python | 3.14.6（`.venv`，由 uv 创建） |
| Node / npm | v26.8.1 / 11.19.0 |
| Vite / Vitest | 5.4.21 / 2.1.9 |
| Ruff | 0.16.7（`.venv` 安装，与 `pyproject.toml` 的 `ruff>=0.16.3` 一致） |
| pytest | 9.1.1 |
| primer3_core | libprimer3 release 2.6.1（本地源码构建） |
| Bowtie 1 | 未安装（`not found`） |
| BLAST+ | 未安装（`not found`） |
| samtools | 未安装（`not found`） |

## 安装与构建

```bash
uv venv .venv --python 3.14
uv pip install -e ".[dev]" --python .venv/bin/python
make -C primer3/src/libprimer3 clean all
.venv/bin/python -c "import primer3.p3helpers, primer3.thermoanalysis"
```

原生扩展随 editable 安装编译完成：`primer3/p3helpers.cpython-314-x86_64-linux-gnu.so`、`primer3/thermoanalysis.cpython-314-x86_64-linux-gnu.so`。

## 基线结果

| 门禁 | 命令 | 结果 |
|---|---|---|
| 后端全量测试 | `.venv/bin/python -m pytest tests/ -q` | **486 passed, 3 skipped**，46.9 s |
| B1 基准（无 Bowtie） | `.venv/bin/python -m pytest tests/benchmark/test_b1_offtarget.py -q -o addopts=''` | 2 passed, 2 skipped（`engine=unavailable`） |
| 前端 lint | `npm run lint` | exit 0 |
| 前端测试 | `npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true` | 23 文件 / **151 passed**，2.8 s |
| 前端构建 | `npm run build` | 成功，1.6 s |
| Bundle gzip 总量 | JS + CSS + index.html，`gzip -9` | **238,056 B / 232.476 KiB**，与 `phase-3-verification.md` 记录的 v3.7.2 一致 |
| 资源同步 | `node scripts/sync-web-assets.mjs` + `git diff --quiet -- primer3/web_assets` | 同步，无 diff |

Bundle 中占比较高的产物：`react-vendor` 49,914 B、`PrimerDesignPage` 48,948 B、`index` 37,038 B、`index.css` 13,422 B、`tanstack` 12,269 B。

## 静态扫描基线

| 范围 | 命令 | 结果 |
|---|---|---|
| 项目自有后端 | `.venv/bin/python -m ruff check primer3/web` | 27 项错误（24 可自动修） |
| 后端测试 | `.venv/bin/python -m ruff check tests` | 176 项错误（118 可自动修） |
| vendored 顶层 | `.venv/bin/python -m ruff check primer3/analysis.py primer3/bindings.py primer3/argdefaults.py primer3/core.py primer3/__init__.py` | 315 项错误（294 可自动修） |

## 依赖漂移（实测）

按文档推荐执行 `pip install -e ".[dev]"` 时，`pyproject.toml` 的范围依赖解析出的版本与 `requirements.txt` 精确 pin 不一致：

| 包 | requirements.txt | 本次安装 |
|---|---|---|
| pandas | 2.3.3 | **3.0.5** |
| pydantic | 2.13.4 | **2.13.5** |
| uvicorn | 0.52.3 | **0.53.0** |

其余依赖一致。上述漂移版本下后端 486 项测试仍通过。开发流程与容器/发布流程是否应使用同一套版本，留待依赖管理批次决定。

## 与历史记录的差异

- `phase-3-verification.md` 记录前端为 21 文件 / 137 用例（该轮工作树），当前 HEAD 为 23 文件 / 151 用例，属于后续提交带来的增量。
- `w8-verification.md` 的 bundle 余量 129 B 是历史工作树数据；当前 HEAD 总量 238,056 B 与 `phase-3-verification.md` 的 v3.7.2 口径一致，但尚无 CI 自动门禁，也没有相对 v3.6.0 的当前增量测量（本记录不重算历史基线）。

## 未覆盖

- 浏览器交互、a11y、响应式与主题截图（本机未运行浏览器/DevTools MCP）。
- 真实 Bowtie/BLAST 行为（工具未安装）。
- hg38 等全基因组内存与耗时。
- 依赖安装后的 wheel/sdist 构建与 `release-gate.sh` 全流程（本记录只覆盖开发路径）。
