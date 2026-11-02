# Node 26 LTS 与远端构建交付

> 日期：2026-11-02
> 状态：已实施；远端回归与产物构建待执行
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
