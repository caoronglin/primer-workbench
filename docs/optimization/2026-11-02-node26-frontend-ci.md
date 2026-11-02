# Node 26 LTS 与远端构建交付

> 日期：2026-11-02
> 状态：功能与CI修复已推送；全量回归已通过，最新7e40119最终候选包验证/下载进行中
> 基线提交：0b07858（TaskStartSnapshot：工作树干净）

Change Necessity：开发环境、GitHub Actions 与 CNB 的 Node 固定版本不同；手机端缺少序列导入入口。
ArchitectureReviewRequired：否；运行时配置与现有上传入口复用，不改变科学判据。

- `.nvmrc`、GitHub quality/portable、CNB 与云开发默认版本统一为 Node 26.13.0 LTS；pnpm 保持 12.14.0。
- 云开发同时校验 Node 与 pnpm，避免已有 pnpm 时跳过 Node 升级；Linux 官方归档安装补充 libatomic1。
- Header 手机端增加序列导入/替换图标，复用已有输入、加载和错误处理。
- quality 前端任务在 lint/test/build/预算通过后保留 SHA 命名的前端产物 7 天，支持远端构建后本地下载。原有资源对账门禁保留；新源码首次构建如资源有差异，先下载、同步并提交产物，再重跑。

验证：`git diff --check`、`bash -n scripts/cloud-dev-setup.sh` exit 0。
本地 Node 26.12.1；lint exit 2、Vitest exit 1、build exit 1，原因是缺少 @eslint/js/jsdom/clsx。安装在 /run/user/1001 锁目录只读，改 XDG_RUNTIME_DIR 后网络下载超时，离线缓存不完整。用户指定回归与构建转远端，本地不宣称门禁通过或性能收益；尚未进行浏览器视觉验收。

回滚单元：本轮 Node/CI 配置和 Header 修改及后续对应编译资源。

## 第一轮远端证据

已推送 `2cf1204`。Quality run [41406121116](https://github.com/caoronglin/primer-workbench/actions/runs/41406121116)：Ubuntu runner Node 26.13.0，lint、87 files / 638 tests、build、bundle budget 均通过（gzip 增量 +1594 B，限额15360 B）。wheel/docker 任务通过。前端最终因已跟踪资源未同步而失败；本地下载 SHA 命名产物并将43文件逐一SHA256对齐后同步至 `primer3/web_assets`。

后端 1948 passed / 5 failed / 10 skipped：3压缩用例依赖未创建的库数据；TTL测试依赖快速同长度写入后的文件版本变化；editable安装生成根egg-info触发元数据保护。修复后将重新远端验证，不能将本轮称为全绿。

Portable手动run [41406123828](https://github.com/caoronglin/primer-workbench/actions/runs/41406123828) 的发布门禁失败，包矩阵未运行，无新便携产物；未创建tag或发布。

## 回归失败修复

压缩测试改为隔离的5条真实metadata fixture，避免依赖开发机残留数据；TTL用例从首请求前固定单调时钟，并显式递增等长重写的mtime（缓存契约仍是mtime_ns+size）；GitHub三个工作流的editable安装后仅删除生成的 `primer_web.egg-info` 中间产物，保持严格元数据测试。定向 `pytest tests/test_api_response_compression.py tests/test_genome_list_pagination.py tests/test_version_sync.py -q`：35 passed（exit 0）；定向Ruff和diff检查exit 0。首轮3压缩失败在空数据目录可复现，修后5项通过。全量仍以远端后续结果为准。

新增client HTTP-date解析含服务端Date校时、过期归零和非法值处理；本地独立8边界断言通过（Node26.12.1），9个变动JS/JSX Babel语法解析通过。与任务退避一并送远端全量。


2026-11-02 第二轮远端：提交3cc9a9d，Quality run [41412693608](https://github.com/caoronglin/primer-workbench/actions/runs/41412693608) 的backend/wheel/docker通过；Node26.13.0前端88files/663tests、lint/build/预算通过，仅编译资源对账失败。远端新产物已下载并逐文件对齐同步，本次资源提交后重跑最终门禁。真实浏览器视觉与其它任务入口退避仍未验收。

## 后续功能与流水线收口

- `f4a1d66` 的Quality [41419794638](https://github.com/caoronglin/primer-workbench/actions/runs/41419794638) 与Python3.15 [41419794449](https://github.com/caoronglin/primer-workbench/actions/runs/41419794449)通过。核心后端1953passed/10skipped，B1真实引擎4passed；前端663tests/88files，预算增量2386B。
- Windows cache输出步骤显式使用Bash，修复PowerShell没有写入GITHUB_OUTPUT导致cache path缺失；普通main只执行发布门禁，手动/tag/release intent才构建三平台包；手动与push独立并发组避免显式构建被新推送替换。
- 目录版本fixture显式推进mtime；保留mtime的FASTA篡改测试分隔ctime时钟刻度并断言ctime变化，不放宽内容指纹检测。
- 元数据发布在同一锁内清空分页快照/冲突计数及其版本，修复重命名后全量列表重建同ID顺序可能重新使用旧分页快照。新增先失败后通过的纯metadata回归，修后1passed（0.69s）、Ruff通过。该路径验证了缓存缺口；不宣称捕获了所有远端偶发失败的具体线程时序。
- 先前时间戳碰撞属于源码契约和测试前提风险，远端无stat证据，不能表述为已捕获实际碰撞。浏览器视觉/INP与其它任务入口退避仍开放。
