# 第 52 轮：新构建 Chrome 键盘与分页焦点验收

> 日期：2026-10-20
> 状态：本目录覆盖的 7 项浏览器检查通过；非跨浏览器或屏幕阅读器认证
> 基线提交：`52cc21f`；运行的是本任务重新 build/sync 的未提交构建

## 环境与结果

HPC20D509；本机 Chrome 154.0.8037.92、Python 3.14.8；真实 B73 chr1:137250000，50 kb 显示范围 chr1:137225001–137275000。数据指纹沿用同日[长序列环境记录](../2026-10-20-round52-inp-50windows/raw/dataset.json)。服务仅监听 127.0.0.1:8836。

[最终 JSON](result.json)的 `ok=true`，7 项检查通过：

1. searchable End 到最后项。
2. searchable Home 到第一项。
3. Escape 关闭并归还触发器焦点。
4. 非 searchable End 到最后项（既有行为不变）。
5. 非 searchable Home 到第一项（既有行为不变）。
6. repeat 最后一页 Next disabled 后，焦点落在 Previous。
7. repeat 第一页 Previous disabled 后，焦点落在 Next。

真实 repeat 总数 305，100 条/页，4 页；最终页 5 条。先 trusted pointer 翻一次，再用 **5 次 Enter** 连续往返，分别到第 4/4 和第 1/4 页。捕获 11 个 trusted click、11 个 trusted keydown（另有 12 个 focusin）；所有验收 click/keydown 的 isTrusted 均为 true。

准备阶段使用合成事件加载模板/坐标；事件断言只覆盖准备完成后的验收阶段。此记录不采集或宣称 INP。

静态入口 SHA256 `8cb780507386f0019b1332fa5ac711876d4bbf7b49b4f18f088e729094c9e4a3`，浏览器加载 `/assets/index-5JqhZ74_.js`；检查时与当前打包入口 SHA 一致。该绑定避免将前一轮旧构建测量当作本轮修复验收。

[截图](acceptance.png)显示回到第 1/4 页时 Next 有焦点环、Previous disabled；截图只作辅助，DOM activeElement 与 trusted 事件断言才是判据。

## 运行及失败留痕

根目录执行 `bash docs/optimization/evidence/2026-10-20-round52-ui-browser/run_browser.sh`。最终 exit **0**，退出 trap 关闭 owned 浏览器会话并停止后端。脚本使用本机路径及已有数据，仅是本机回放 harness；重跑应另建证据目录，不覆盖历史结果。

[成功运行日志](run-acceptance.txt)。失败尝试也保留：

- [第一次](result-attempt1.json)：5 项键盘检查已过，错误的“每页条数”aria-label selector 导致脚本失败。
- [第二次](result-attempt2.json)：改用 testid，但未等待窗口 refetch 完成；元素尚不存在。
- [纯 pointer 通过](result-pointer-pass.json)：修正等待后 7/7，通过后再追加 Enter 验收。
- [raw Enter 尝试](result-raw-enter-failure.json)：仅 rawKeyDown 不包含完整 Enter char 序列，没有触发连续按钮激活，不是产品缺陷。
- [摘要竞态](result-summary-race.json)：refetch 时摘要暂时移除，脚本误把 undefined 与旧文本不等视为完成。改为等待摘要存在且变化，最终键盘验收通过。

没有因这些脚本问题更改产品逻辑。异步响应期间用户聚焦其他控件/再 blur 到 BODY 的不抢焦点行为由真实 [GenomeLibraryPanel 消费端测试](../../../../frontend/src/features/genome/GenomeLibraryPanel.test.jsx)覆盖；本目录没有人为延迟网络来重复该测试。Safari/Firefox、屏幕阅读器仍未验证。
