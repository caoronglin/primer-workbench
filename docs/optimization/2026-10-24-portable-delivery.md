# CNB / GitHub 同步与 Windows、Linux 便携版交付

> 日期：2026-10-24
> 状态：Linux 本地便携版与双远端推送已完成；Windows 原生包受 GitHub 账户计费限制阻塞
> 基线提交：`d4979ad`，开始时 main 工作树干净

## 授权与范围

用户确认：普通推送本仓库 main 到 CNB `crl-code/primer` 和 GitHub `caoronglin/primer-workbench`，不强推、不删除远端；交付 Windows x64 + Linux x64。当前两个远端 main 都为 `d58197f`，是本地 main 的祖先。现有 v3.9.0 tag 已存在，不新建/改写该 tag，不擅自发布新的正式版本。

TaskStartSnapshot：源代码基线 `d4979ad`，本地无 8000 监听；宿主工具已变为 Python 3.14.9 / Node 26.12.1 / pnpm 12.4.1，仓库固定 pnpm 12.14.0。pnpm 版本管理缓存受沙箱限制，原命令获用户批准后使用固定版本，不替换全局工具。构建使用仓库 .venv，不修改其他项目。

中等风险、owner-local 打包修复，ArchitectureReviewRequired=false：保持功能/科学规则，修补冻结资源收集和实际产物冒烟，不引入新引擎、存储或默认判据。

## 首轮打包反证

`PYTHON_BIN="$PWD/.venv/bin/python" PIP_CACHE_DIR="$PWD/.pip-cache" bash scripts/build-portable.sh` 在获准工具缓存访问后 exit 0，但真实 frozen `/api/v1/synthesis/optimize`（protein=MKT, seed=7）**HTTP 500**：`_internal/dnachisel/biotools/data/complements.csv` 缺失，健康检查仍为 ok。证明现有 ready/design smoke 不足以声明依赖完整。

修复计划：PyInstaller 显式收集 dnachisel 与 python_codon_tables 非代码资源；从便携载体独立启动并测关键功能，再更新打包门禁。保持 scipy/matplotlib 既有排除：当前 DnaChisel 核心无 scipy 依赖，不用无依据地扩大包体。

## 构建边界

Linux 本机 glibc 2.43 构建仅能证明本机运行，不能冒称兼容 Ubuntu 22.04；以原生 CI 的 Ubuntu 22.04 包提供较低基线，Windows .exe 用 Windows runner 构建。GitHub main 推送不保留候选下载产物，另 dispatch main 才上传 7 天候选 artifact。CNB main 上传 Linux commit 附件；上传成功不等于质量门禁成功，需要分别核对。

BLAST+ 与 Primer3 原生程序应随包验证；Bowtie/samtools/seqkit 是既有可选路径，未打包/未验证就明确不可用，不宣称离线齐全。

## 本地已验证（2026-10-24）

- 原始构建 `scripts/build-portable.sh` exit 0 后复现 synthesis HTTP 500（缺 complements.csv）。修复后 `.venv/bin/python -m PyInstaller packaging/primer-backend.spec --noconfirm --distpath .tool-tmp/release-2026-10-24/patched-dist --workpath .tool-tmp/release-2026-10-24/patched-build` exit 0。保留首轮载体的 launcher/icons/README，替换完整 backend 为该修复构建、重新归档（不把首轮失败包当交付物）。
- `.venv/bin/python -m pytest tests/ -q`：**1955 passed / 1 skipped / 34 deselected**，361.58s，exit 0。收集后新增的 smoke harness 回归另运行：`.venv/bin/python -m pytest tests/test_packaging.py tests/test_portable_smoke.py -q` **27 passed**，exit 0；不能把 1955+7 表述成另一次全量实跑。
- `.venv/bin/python -m ruff check primer3 tests scripts/smoke-portable.py`、`.venv/bin/python scripts/check-version-sync.py`、`git diff --check` 均 exit 0。前端本轮无源代码更改，首轮使用固定 pnpm 构建同步，无 web_assets diff；前端完整测试仍引用 10-20 的 638 项，不冒称本轮重跑。
- `.venv/bin/python scripts/smoke-portable.py --archive dist/portable/primer-workbench-linux-x86_64-20261024.tar.gz --output .tool-tmp/release-2026-10-24/smoke-extracted-final.json` exit 0：真实解压载体、无 checkout cwd/PYTHONPATH/venv PATH、独立数据目录；10 项通过：help、ready/health/原生绑定、全部 index 引用 JS/CSS、设计 **2 对**及热力学、EcoRI **1 cut/5+9 bp**、合成 MKT*（默认终止密码子不变）/12 nt 与独立简表翻译/锁定表摘要、XLSX ZIP/工作表结构、multipart FASTA 上传/索引/区域序列、6 原生 companion 实际合法调用 exit 0、内置 BLAST+ 离线解压/建库/命中。XLSX 未做 Office GUI 打开，BLAST 测的是随包二进制而非全部特异性 HTTP 工作流，不等同全面科学验证。
- 包：`primer-workbench-linux-x86_64-20261024.tar.gz`，**408304823 B**，SHA256 `dd4025548c69477092920550b7e0f9f13b7678d68800cc8798f4225a34d003ae`，侧车摘要重算匹配。宿主 Linux 7.0.0-38 / x86_64 / glibc **2.43** / Python **3.14.9**，只声明当前主机兼容；不包含真实用户上传数据。
- 独立只读审查找出 Windows C `exit(-1)` 不能当 POSIX 255 的 smoke 问题；已改为 6 个合法实际调用、严格 exit 0 + 非空输出，并锁定 ntdpal 分值 20.00。Linux 复验通过，Windows 原生执行尚未完成。
- 优化版重新运行于 `0.0.0.0:8000`，`/api/v1/health` status=ok，访问 `http://10.133.20.92:8000/`。服务进程独立于 smoke，由本次会话保留。

## 外部限制（不改变账户计费设置）

GitHub 最近一次 run `38023519525` 的 release-gate check `114129393787` 注解为：`The job was not started because recent account payments have failed or your spending limit needs to be increased.` 在本次新提交尝试后继续核实；旧失败只能说明风险，不代替本次结果。需要账户所有者恢复 Actions runner 额度，或提供真实 Windows x64 构建环境，才能产出并验证本轮 .exe。不能用旧版本 release 文件替代本轮优化包。

## 双远端结果与尚未交付的 Windows 包

- 打包修复提交 **`e5cb9d4be4d441455aaa108f90e1c5e253aefd1e`** 已以 `git push cnb main:main`、`git push origin main:main` 普通推送，均 exit 0；随后两个 `git ls-remote ... refs/heads/main` 都返回同一完整 SHA。较早布局/CDS/依赖升级提交均包含在该祖先链内。未强推、未新建/改写 tag。
- `gh workflow run build-desktop.yml --ref main --repo caoronglin/primer-workbench` exit 0 只表示成功提交请求。[main push run 40095318370](https://github.com/caoronglin/primer-workbench/actions/runs/40095318370) 与 [手工候选 run 40095321027](https://github.com/caoronglin/primer-workbench/actions/runs/40095321027) 均 **failure，runner 未启动**；当前两个 release gate check `120876198574`、`120876209042` 的原始注解同为 `The job was not started because recent account payments have failed or your spending limit needs to be increased. Please check the 'Billing & plans' section in your settings`。
- 本次 dispatch artifacts API `total_count=0`，没有本轮 Windows .exe 或 Ubuntu 22.04 官方基线包；不是编译成功，也不是静态测试通过。CNB 仅确认推送与远端 SHA，**尚未查询 CNB 远端流水线/附件状态**，不能宣称其远端质量门禁通过。
- Windows 后续动作：账户所有者恢复 GitHub Actions 计费/额度后 dispatch 当前 main；或者提供真实 Windows x64 runner。修复账户前不反复提交相同失败任务，不修改花费上限、不冒用旧版二进制、不把 Linux 包标作 Windows .exe。GitHub 候选产物仅保留 7 天，生成后应下载并重算摘要。

## 回退与交付边界

代码回退单位：`git revert e5cb9d4`（普通新提交，保留历史）；会撤销本轮打包资源与 gate 修复，不撤销先前 CDS/UI 优化。不删除应用数据；本地失败的首轮标准名称 tar 不是交付物，**只交付带 20261024 后缀且摘要为 dd4025…03ae 的修复包**。冻结包验证不代表全浏览器、冷盘或所有外部工具已验收；Windows 未交付，任务整体不能标记全完成。
