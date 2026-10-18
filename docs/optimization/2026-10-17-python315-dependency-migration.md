# Python 3.15：升级依赖后恢复迁移

> 日期：2026-10-17
> 状态：依赖升级、正式 Python 3.15 全量和 Linux 打包/HTTP 验证已完成；3.14 兼容保留；跨平台/远端 CI 未验证
> 基线提交：`0d7c117`，保留全部继承工作树修改

用户明确授权升级依赖，撤销此前挂起安排。本轮没有修改系统默认解释器或覆盖原 `.venv`；3.15 运行、构建和数据均隔离在 `/tmp/primer315-20261017`。不改变科学判据、评分、坐标或默认设计参数。

## 依赖及文件

| 依赖 | 原版本 → 新版本 | 理由 |
| --- | --- | --- |
| pandas | 2.3.3 → 3.0.6 | 新版提供 CPython 3.15 wheel，避开旧版 Cython 构建阻塞 |
| NumPy | 2.5.3 → 2.5.4 | 使用已确认有 3.15 wheel 的组合 |
| Pydantic | 2.13.4 → 2.14.1 | core 2.46.4 → 2.50.1，使用 3.15 wheel；旧组合触发源码构建，主动停止后替换，没有冒称旧构建成功 |
| PyInstaller | 6.22.1 → 6.22.3 | 正式解释器下验证冻结打包 |

其余运行依赖钉版保留。更新 `requirements.txt`、`pyproject.toml` 的依赖下限，以及三平台便携脚本、README/打包文档中的 PyInstaller 版本。应用业务代码和科学参数没有兼容补丁。

新增 `.github/workflows/python315-compatibility.yml`：单独检验 3.15 依赖、原生构建、真实 Bowtie 基准、全量和 wheel/sdist；原 `backend` 的 3.14 门禁名称及发布基线保留。YAML 已解析，**尚未推送，远端 CI 未运行**。Docker 和各平台正式发布默认仍为 3.14，不能把本机通过解释成全平台切换完成。

## 正式解释器

uv 0.12.10 的 `python install 3.15` 实际提供 3.15.0rc2，显式请求 3.15.0 无下载。预发布解释器只用于依赖探测与早期定向回归。随后获取 [官方 Python 3.15.0 源码](https://www.python.org/downloads/release/python-3150/)，核对 SHA256 `ba4bed1ba346b916890b76d9e320451420aa69f6408997d33c66482eeae3d575`，使用 GCC 15.2.0 构建正式 **3.15.0**。

补齐 sqlite、bz2、ctypes、SSL 的头文件/库；LZMA 与 mpdecimal 开发包仅下载解包到 `/tmp`，未安装系统软件包。mpdecimal 头文件位于架构子目录，首次配置没有找到，修正路径后重配；最终 `_decimal` 实际导入通过。采用 `--enable-shared` 以支持冻结打包，没有开启 PGO，不作解释器性能对比结论。

实际导入通过：`sqlite3`、`ssl`、`_decimal`、`lzma`、`bz2`、`ctypes`。此构建缺少可选 `_dbm`、`_gdbm`、`_tkinter`，不是完整标准库全模块构建；本工作台验收路径不使用它们。详见 [运行环境/全部 51 个依赖](evidence/2026-10-17-python315/runtime315.json)。

## 命令与证据

以下 `P=/tmp/primer315-20261017`；执行源目录为 `$P/snapshot`，打包另用 `$P/package-snapshot`，避免元数据污染测试。依赖装入各自隔离环境；完整源码、编译/安装日志及产物留在 `/tmp`，仓库仅保存证据摘要。

| 命令 | 结果 / 退出码 |
| --- | --- |
| `uv pip install --python $P/probe-env/bin/python -r $P/requirements-candidate.txt pytest pytest-asyncio ruff build setuptools wheel pyinstaller==6.22.3` | 候选依赖安装成功，0；仅预发布探测 |
| `make -j8`、`make -j8 altinstall`（官方源码，配置见下方） | 正式 3.15.0 构建和本地安装成功，均 0 |
| `uv venv $P/env315 --python $P/python315/bin/python3.15`；同一候选清单安装到 `env315` | 均 0；正式版后续验证只使用 `env315` |
| `CC=/usr/bin/gcc $P/env315/bin/python setup.py build_ext --inplace --force --build-temp $P/native315-objects` | 两个扩展重编译成功，0；不复用 rc2 扩展 |
| 预发布定向：`python -m pytest tests/test_p1_batch_validation.py tests/test_synthesis_optimize.py tests/test_synthesis_table_locks.py tests/test_upload_storage_batch_persistence.py tests/test_packaging.py -q -rs` | 164 passed，5.04 s，0；[日志](evidence/2026-10-17-python315/focused-rc.log) |
| 同一升级依赖 + 3.14：`timeout 900 python3 -m pytest tests/ -q -rs -o faulthandler_timeout=120` | **1622 passed / 4 skipped**，360.62 s，0；[日志](evidence/2026-10-17-python315/full314.log) |
| 正式 3.15：`timeout 900 $P/env315/bin/python -m pytest tests/ -q -rs -o faulthandler_timeout=120` | **1622 passed / 4 skipped**，371.96 s，0；[日志](evidence/2026-10-17-python315/full315.log) |
| `uv pip check --python $P/env315/bin/python` | 51 包兼容，0；[记录](evidence/2026-10-17-python315/dependency-check.log) |
| `python -m ruff check primer3 tests` | All checks passed，0；[日志](evidence/2026-10-17-python315/ruff.log) |
| `CC=/usr/bin/gcc $P/env315/bin/python -m build --no-isolation --outdir $P/packages` | wheel/sdist 成功，0；[构建尾部](evidence/2026-10-17-python315/package-tail.log) |
| `python3 scripts/verify-wheel.py $P/packages/primer_web-3.9.0-cp315-cp315-linux_x86_64.whl`；`python3 scripts/verify-sdist.py $P/packages/primer_web-3.9.0.tar.gz` | 均 0，两个 CPython 3.15 扩展、34 个哈希 JS/CSS 资源；完整 41 个静态文件加 5 个核心模块在包内逐字节相同；[摘要](evidence/2026-10-17-python315/package-content.json) |
| `PYTHONPATH=$P/wheel-smoke timeout 60 $P/env315/bin/python $P/wheel-smoke.py` | 从独立解包 wheel 导入扩展，Tm、健康页、首页通过，0；[日志](evidence/2026-10-17-python315/wheel-smoke.log) |
| `$P/env315/bin/python -m PyInstaller packaging/primer-backend.spec --clean --noconfirm --distpath $P/frozen --workpath $P/freeze-build` | Linux 冻结构建成功，0；[日志](evidence/2026-10-17-python315/freeze.log) |
| `$P/frozen/primer-backend/primer-backend --help` | 0；[日志](evidence/2026-10-17-python315/frozen-help.log) |
| `timeout 90 python3 $P/frozen-http.py`；`timeout 90 python3 $P/frozen-cds.py` | 真实 HTTP 设计/Excel/最长 CDS 均通过，均 0；下节详述 |

编译使用系统 GCC、现有 conda include/lib，并为临时 libmpdec 设置运行库路径。关键配置：

```bash
CC=/usr/bin/gcc \
CPPFLAGS=-I/media/rlcao/Data/software/include \
LDFLAGS='-L/media/rlcao/Data/software/lib -Wl,-rpath,/media/rlcao/Data/software/lib -Wl,-rpath,/tmp/primer315-20261017/python315/lib' \
LIBLZMA_CFLAGS=-I/tmp/primer315-20261017/headers/extracted/usr/include \
LIBLZMA_LIBS=/usr/lib/x86_64-linux-gnu/liblzma.so.5 \
LIBMPDEC_CFLAGS=-I/tmp/primer315-20261017/headers/extracted/usr/include/x86_64-linux-gnu \
LIBMPDEC_LIBS='-L/tmp/primer315-20261017/headers/extracted/usr/lib/x86_64-linux-gnu -Wl,-rpath,/tmp/primer315-20261017/headers/extracted/usr/lib/x86_64-linux-gnu -lmpdec' \
./configure --prefix=/tmp/primer315-20261017/python315 --enable-shared \
  --with-openssl=/media/rlcao/Data/software --with-ensurepip=install
```

全量命令均清除代理变量，设 `OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1`，数据目录分别为 `$P/data314` / `$P/data315`；3.14 的 `PYTHONPATH=$P/deps314`。使用此前本地可执行的 BLAST+ 2.17.0+/Bowtie 1.3.1，记录没有把工具缺失当成通过。

## 设计结果与冻结程序

固定 seed 7/42/315，各生成 2000 bp DNA，同一 vendored Primer3、相同显式参数，3.14 与正式 3.15 各返回 5 对引物。237 个离散字段完全相同，540 个浮点字段相对/绝对容差 1e-12 内一致。不是湿实验准确性证明，也不是性能基准。[脚本](evidence/2026-10-17-python315/scientific-parity.py)、[比较结果](evidence/2026-10-17-python315/parity-result.json)、[3.14](evidence/2026-10-17-python315/parity314.json)、[3.15](evidence/2026-10-17-python315/parity315.json)。

最终冻结程序监听 `127.0.0.1:8769`，使用独立数据目录，完成后已关闭：

- 健康页、首页、设计均 HTTP 200；固定合成模板返回 3 对引物。Excel HTTP 200、8133 字节、表头+3 行；重新用 openpyxl 读取，左右引物序列逐项相同。没有请求特异性，不称全基因组通过。[脚本](evidence/2026-10-17-python315/frozen-http.py)、[结果](evidence/2026-10-17-python315/frozen-http.json)。
- 上传 12 bp FASTA 和双转录本 GFF3，基因 `G1` 默认选择 `longest_cds` / `T1`，序列 `ATGAAATTTTAA` 正确。[脚本](evidence/2026-10-17-python315/frozen-cds.py)、[结果](evidence/2026-10-17-python315/frozen-cds.json)。

本机冻结目录约 221 MiB，只代表当前 Linux 主机启动/功能验证，不等于通用 Linux ABI、Docker、macOS/Windows 完整便携包验收。当前无 docker/podman。没有提交、推送、改写远端发布或替换用户正在使用的环境。

## 使用与回滚

使用已有完整的正式 3.15 解释器时，可单独建立环境，避免混用原生扩展：

```bash
python3.15 -m venv .venv315
.venv315/bin/python -m pip install -r requirements.txt
.venv315/bin/python -m pip install -e '.[dev]'
make -C primer3/src/libprimer3 all
.venv315/bin/python setup.py build_ext --inplace --force
.venv315/bin/python -m primer3.web --no-browser
```

本机验证解释器和产物在 `/tmp`，不是持久系统安装。3.14 发布基线继续保留；3.15 的远端 CI、容器与跨平台门禁通过后，再单独推进默认发布目标切换。前端本轮未变，未将历史前端结果作为本轮重跑。

回滚：本轮依赖声明、PyInstaller 三平台版本同步、独立 3.15 CI、`.venv315/` 忽略规则和迁移文档为一组；无需回滚已完成的 CDS/P4/IO/上传竞态修复。若只回退 3.15 运行验证，可直接继续原 3.14 环境。

版本来源：[pandas PyPI](https://pypi.org/project/pandas/3.0.6/)、[NumPy PyPI](https://pypi.org/project/numpy/2.5.4/)、[Pydantic PyPI](https://pypi.org/project/pydantic/2.14.1/)、[PyInstaller PyPI](https://pypi.org/project/pyinstaller/6.22.3/)。实际安装与包文件摘要见 [verification.json](evidence/2026-10-17-python315/verification.json)。

最终两版各跳过 4 项：samtools 缺少 2 项、bgzip 缺少 1 项、未准备 4.09 GiB 烟草参考 1 项。现有 Starlette/httpx 弃用警告未影响结果；没有用跳过代替通过。`git diff --check`、脚本语法及版本源核对结果见证据记录。
