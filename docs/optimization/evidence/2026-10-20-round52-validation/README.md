# 第 52 轮前端验证日志

> 日期：2026-10-20
> 状态：收口回归通过；默认 Node 26 环境失败与修复前焦点失败同时保留
> 基线提交：`52cc21f`

- [收口全量](closeout-tests.txt)：637 passed / 87 files，36.21 s；`NODE_OPTIONS=--no-experimental-webstorage npm run test:run -- --pool=threads --poolOptions.threads.singleThread=true`，exit 0。
- [收口 lint](closeout-lint.txt)：`npm run lint`，exit 0。
- [构建](final-build.txt)、[资产同步](final-sync.txt)、[体积预算](budget.txt)：均 exit 0，精确命令见[总验证记录](../../2026-10-20-round52-accessibility-inp-progress.md)。
- [焦点修复前](focus-before.txt)：新增消费端用例复现 3 failed / 13 passed，exit 1；[修复后](focus-after.txt)：3 files / 26 passed，exit 0。
- [Node 26 默认环境失败](node26-default-failure.txt)：未关闭实验性 Web Storage 时失败，未登记为通过。

本目录 `.txt` 是**仅移除行末空白和多余 EOF 空行的可读副本**，避免原始测试 DOM diff 中的空白令源码 whitespace gate 失败；没有修改断言、计数或退出结果。每个副本旁的同名 `.txt.gz` 保存逐字节原始日志，生成时校验解压与原字节一致。例：[全量原始日志](closeout-tests.txt.gz)、[焦点负向原始日志](focus-before.txt.gz)。不要把可读副本当作原始字节文件做 SHA 对比。

初次 `git diff --cached --check` 因未经规范化的日志尾部空白返回 2；完成无损归档及可读副本规范化后重新执行检查，不更改 `.gitattributes` 或跳过门禁。
