# 合成表的真实锁定与非默认表离线验收

> 日期：2026-10-07
> 状态：默认 e_coli 使用频率表漂移阻断已实施；酵母使用表与 NCBI 2 号遗传表已分别冻结并离线验证。生产仍只允许 standard / e_coli，不将实验通过等同于生产准入。完整后端门禁 1503 passed。
> 基线提交：`b33ec36`，开始时工作树干净。

## 两种表与规格边界

父方案 §E 分别提到 genetic_code 与“其他物种表”。两者不同：遗传表规定密码子对应哪个氨基酸/stop；使用频率表为同义密码子提供物种目标权重。酵母使用表仍是标准遗传码，不是“非标准遗传码”。

本轮分开冻结两个非默认候选：DnaChisel 3.2.16 内置 s_cerevisiae 使用频率；Biopython 1.88 内置 NCBI table 2（Vertebrate Mitochondrial）64 项普通密码子映射。没有增加 SynthesisRequest 字段、前端选项或生产白名单，没有改变 standard/e_coli 既有默认值。table 2 只验普通翻译，不宣称完整 CDS 起始规则、终止上下文、线粒体使用频率或生产优化链路已验收。

来源是本机已安装库，不在运行时下载。DnaChisel 的遗传映射也依赖 Biopython，因此两个运行检查并非独立生物数据来源；冻结映射可检出后续漂移，但不是另一个实测生物学金标准。不同物种表达提升与 CAI 未验证，也未作这类声明。

## 默认“锁定”缺陷：先失败后修复

旧 codon_table_snapshot 对当下引擎表计算 SHA-256 并上报，未比对固定值。改变一个频率仍被接受，“有摘要”不是“已锁定”。

新增测试先将 L/CTA 权重增加 0.01，期望阻止提交：旧实现 DID NOT RAISE SynthesisEngineUnavailableError。最初四项测试均失败，其中一项是真实漂移缺陷，另外三项是冻结文件尚未存在，不能将后者说成生物学测试失败。

最小修复：`primer3/web/services/synthesis_service.py:codon_table_snapshot` 增加 LOCKED_CODON_TABLE_SHA256 固定值比对；默认数值、序列化与原报告摘要保持不变。漂移沿已有 unavailable 提交流程返回 422 validation_error，测试确保尚未调用路由的 get_executor，不产生 job_id；没有新增降级或自动重新锁定。

固定默认摘要：`5086d4fdfd4ec441d9e0ce0cb08e313a8d0396b6c767c6af97ebd62a0f373e86`。

## 冻结样本与离线检验

`tests/fixtures/synthesis_tables.json` 存两种使用表和一张遗传表；`tests/test_synthesis_table_locks.py` 另外硬编码三个预期摘要，更新快照自身的 sha256 字段不能绕过锁定。候选导出器 `scripts/export-synthesis-table-candidates.py` 使用独占创建模式 x：已有文件不覆盖；它只导出候选，库升级不得自动运行它替换已审核快照。

| 样本 | 固定摘要 |
|---|---|
| e_coli 使用频率 | 5086d4fdfd4ec441d9e0ce0cb08e313a8d0396b6c767c6af97ebd62a0f373e86 |
| s_cerevisiae 使用频率 | 44f938e5e10b9b22b9689cf55972ee15f4e99c3ef81e85ecbc25b1c99bd1f47d |
| NCBI 2 普通密码子映射 | ca5cfad233a7ffffb284eafa93b11a75300eb19fb283f059a4cd0c8826c84716 |

整个 JSON 文件 SHA-256：`9b3a4060ff787a9cbe11fd4a21d8cb832e171f0e8549ebb68f52c341a3b78c20`。使用表摘要延续生产 sorted dict repr；遗传映射采用排序键紧凑 JSON。不是表达指标。

检查项：

- 两张使用表都恰含 64 个不重复密码子；每项归组与 Biopython 标准表一致，权重有限范围 0–1，实时内置表与冻结值逐字相同。
- 原始频率只有两位小数，组和存在 0.99/1.01：e_coli G 为 1.01，酵母 I/L/T 为 0.99/1.01/1.01。初稿把组和容差设成 0.002，实测失败；改为逐项两位小数检查及组内 len(codons)×0.005 的舍入误差界。没有重归一化或改原权重。
- NCBI 2 的 64 个密码子逐项通过 Biopython 翻译与 DnaChisel EnforceTranslation 检查。实测与 table 1 不同的四项恰为 ATA、TGA、AGA、AGG；不是凭记忆生成映射。
- 禁止 socket.connect 后跑 table 2 和使用表优化；未触发联网。离线限制覆盖这些实验，不声称整个应用所有第三方调用都已审计。
- 61 个残基/stop 组成的固定样本，使用酵母表优化后各位点均落在其氨基酸最大频率集合；Biopython 复译与原蛋白相同。换用 e_coli 表仍保蛋白，但产物不同且至少一位不再满足酵母最佳频率，错表消融有实际辨别力。
- SynthesisRequest 对 genetic_code=2/Vertebrate Mitochondrial 仍报校验错误，说明离线通过没有暗中开放生产。

## 重复样本与测量

环境：AMD EPYC 7763，Linux 7.0.0-34-generic x86_64，Python 3.14.6，DnaChisel 3.2.16，Biopython 1.88。样本蛋白为 `ACDEFGHIKLMNPQRSTVWY` 重复三次加末尾 `*`；基线取酵母表各残基词典序最小密码子。蛋白 SHA-256：`466d15a9860c44de0539364fce38881a0ff8e34163386285397ecc7686bf6368`；基线 DNA：`3994092a45f030d99275341c647e0503c90722c8702772fb779a1202752cab17`。

断开 socket.connect，各目标从同一基线重复 25 次，无预热：e_coli 构建+resolve+optimize P50/P95 **3.971/4.733 ms**，酵母 **4.040/4.283 ms**。P95 nearest-rank 第 24 项；不含读取/导入/复译时间，与后端门禁并行运行，非隔离性能基准，不作速度提升声明。两组各观察到一个产物指纹：e_coli `bb5520aba815b48ebabed07da0a37f02c7ece26e99da6497168663b3409080a4`，酵母 `609ed55ab58017c6fe5940ff07b22199921d67526f7012bce47aa40c36cc15a3`。50 次蛋白复译相同，不外推为有其他约束时总会成功或相同。

## 精确命令与门禁

```text
.venv/bin/python -m pytest tests/test_synthesis_table_locks.py -q
修复前：4 failed（1 漂移缺陷 + 3 缺失样本），exit 1
mkdir -p tests/fixtures
.venv/bin/python scripts/export-synthesis-table-candidates.py tests/fixtures/synthesis_tables.json
首次生成候选，exit 0；初次因父目录缺失失败后建立目录重跑
相同导出命令再次运行：FileExistsError，预期 exit 1，已有锁文件未覆盖
.venv/bin/python -m pytest tests/test_synthesis_table_locks.py tests/test_synthesis_optimize.py -q
65 passed，4.53 s，exit 0
.venv/bin/python -m ruff check primer3 tests scripts/export-synthesis-table-candidates.py
All checks passed，exit 0
sha256sum tests/fixtures/synthesis_tables.json
9b3a4060ff787a9cbe11fd4a21d8cb832e171f0e8549ebb68f52c341a3b78c20，exit 0
```

完整后端门禁 `.venv/bin/python -m pytest tests/ -q`：**1503 passed, 1 skipped, 34 deselected**，279.60 s，exit 0；1 项既有 Starlette/httpx 弃用警告。日志 `/tmp/primer-table-lock-full-pytest.log`。`git diff --check`：exit 0。本轮无前端资产变更，不重复前端门禁。默认表摘要新增的是准入校验，不改 Tm、3′、评分常数或默认使用表。

## 准入与下一步

本轮收口的是表的固定快照、漂移防护与分表离线验收，不是全物种或全遗传码支持。若未来开放酵母，需要显式请求/报告字段与去重身份、引擎参数传递、产品目标选项和带会话 HTTP/浏览器闭环；开放 table 2 还需要对应权重、基线/目标/复核全部使用同一遗传码及起始/终止规则设计。当前没有自动放行路径。

回滚单元：固定默认摘要守卫 + 离线样本/测试/候选导出器 + 验证文档一个提交。总目标继续开放：合成三态与派生模板完整浏览器闭环、窄屏结果布局、键盘与真正 200% 缩放。P2-d 注册表压力已由前轮收口。
