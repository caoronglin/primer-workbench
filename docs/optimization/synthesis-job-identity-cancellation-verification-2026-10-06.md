# 合成任务身份修复与运行中取消 HTTP 补验

> 日期：2026-10-06
> 状态：完整请求身份已修复；协作式取消通过 ASGI 与真实 TCP HTTP 定向验收。最终后端门禁见下文收尾结果。
> 基线提交：`577b1c7`，开始时工作树干净。

## 请求身份缺陷与最小修复

先前长序列 500 修复将 dedupe_key 简化为 input_kind/genetic_code/seed + sequence SHA-256。这遗漏三类约束和 include_stop_codon，导致同一所有者的不同请求在任务活跃时复用同一个 job_id。

新增 `tests/test_synthesis_job_identity.py`，用事件阻塞实际执行器中的任务，在确认运行中后提交第二个 HTTP 请求。修复前结果为 **4 failed / 4 passed**（exit 1）：酶集合、用户片段、同聚物上限、终止密码子选项四项改变均错误复用了原 job_id；seed/sequence 改变、相同规范化请求去重、30,000 aa 入队检查已通过。

修复 `primer3/web/api/v1/synthesis.py:optimize`：对 Pydantic 校验后的 `model_dump(mode="json")` 作排序键、紧凑 JSON 序列化后 SHA-256，使用 `synthesis:v2:<digest>`。全部字段及默认值进入身份，列表次序原样保留，因为会进入求解器。键固定 77 ASCII 字节，摘要计算对请求长度为 O(n)；额外 JSON 内存也为 O(n)，输入仍受 30,000 上限限制。执行器的所有者隔离与队列原子预留不变。

接口测试保留 cookie，覆盖显式默认值与省略值等价、大小写/空白归一化、6 项有效输入变化、最大长度入队。阻塞服务只用于验证身份和入队，不能将其当作最大长度求解性能测试，也不证明 include_stop_codon=False 的服务求解行为。

## 确定性运行中取消

新增 `tests/test_synthesis_cancellation_http.py`，同一用例分别走 TestClient ASGI 和 uvicorn + httpx 的真实回环 TCP HTTP。

唯一运行时插桩是临时包装真实 `SynthesisService._solve`：resolve 阶段设置 entered Event 并等待 release Event，然后继续调用原求解器。使用真实请求校验、真实执行器、真实 DnaChisel 约束求解、真实 Job/取消令牌、真实 owner cookie 与保存端点；没有伪造 job.status 或 result。

可复现链路：提交 → 等待已进入求解器 → HTTP GET 确认 running → HTTP POST cancel 返回 true → 未释放屏障时仍为 running → 释放屏障 → HTTP 轮询确认 cancelled、result 为 null、无 error_code → 求解调用只有 resolve=True，未进入 optimize 阶段 → 保存模板返回 422 synthesis_not_savable。

真实 TCP 服务将 127.0.0.1:0 绑定的同一个 socket 传给 uvicorn，避免临时端口探测竞争。所有数据落入 pytest tmp_path；finally 释放屏障、等待执行器、结束并 join 服务线程。没有启动浏览器，没有改真实模板库。

**边界**：这是协作式阶段取消验收，不是阻塞求解器硬中断。求解器不返回时取消仍需等待，不承诺毫秒级终止或严格墙钟超时。此前“需构造本机跑不动任务”的验收路线被确定性屏障替代。

### 测试验证力

仅看 terminal cancelled 会漏检服务取消：执行器即便在整段服务跑完后丢弃结果，也会置 cancelled。因此本测试还断言没有进入下一求解阶段。

在独立 Python 进程把 `synthesis_service._cancelled` 临时置为恒 False，再运行取消测试：ASGI 与 TCP 两项都在“cancelled run still entered the optimization stage”处失败（exit 1）；恢复正常代码后两项通过。该消融未修改生产文件。

测试初稿调用了不存在的 `JobExecutor.get_job`，产生两项 AttributeError；这是测试自身误用接口。修正为通过 HTTP 轮询终态，未给生产执行器添加适配方法。

## 定向命令与结果

```text
.venv/bin/python -m pytest tests/test_synthesis_job_identity.py -q
  修复前：4 failed, 4 passed，exit 1
.venv/bin/python -m pytest tests/test_synthesis_job_identity.py tests/test_synthesis_cancellation_http.py -q
  修复后：10 passed，1.88 s，exit 0
.venv/bin/python -c 'import sys; import pytest; import primer3.web.services.synthesis_service as service; service._cancelled = lambda job: False; sys.exit(pytest.main(["tests/test_synthesis_cancellation_http.py", "-q"]))'
  预期消融失败：2 failed，exit 1；仅进程内临时替换
.venv/bin/python -m ruff check primer3 tests
  All checks passed，exit 0
```

环境：Python 3.14.6，DnaChisel 3.2.16，Biopython 1.88，uvicorn 0.54.0，httpx 0.28.1；样本为固定 33 aa `MKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQ`，seed 7。运行时间仅是测试总耗时，不是性能 P50/P95 声明。

## 最终门禁、修订与未完成项

- `.venv/bin/python -m pytest tests/ -q`：**1490 passed, 1 skipped, 34 deselected**，276.20 s，exit 0；1 项既有 Starlette/httpx 弃用警告。完整临时日志 `/tmp/primer-synthesis-identity-full-pytest.log`。
- `.venv/bin/python -m ruff check primer3 tests`：All checks passed，exit 0；`git diff --check`：exit 0。
- 本轮无前端或 Web 资产变更，不重跑前端门禁；上一轮 511 项仅作历史证据。
- 修正原取消文档的误述：标准密码表中苏氨酸为 ACA/ACC/ACG/ACT 四种；ATG 必然出现针对 M 起始 fixture，而不是所有蛋白。两条均由当前 Biopython 标准表实际查证。
- 未改变任何 Tm、3′、评分、坐标转换或默认参数。
- 回滚单元：本轮完整请求摘要 + 身份/取消测试 + 验证文档一个提交；执行器无需回滚。
- 仍开放：非 standard 表独立锁定与离线验收、完整浏览器保存闭环、三态浏览器呈现、键盘/200% 缩放、reader-registry 压力。引擎异常泛化为 infeasible、硬截止与派生模板索引语义仍需单独处理。
- 下一项并发检查已只读复现具体缺陷：`GenomeReferenceRegistry.begin_delete` 仅检查读者、不检查已有删除窗口。同 ID 连续进入两个删除上下文均被放行；第一个退出执行 discard 后，在第二个窗口仍打开时新 reference 也被放行。输出为 `overlapping_delete_windows_admitted=True` 和 `reader_admitted_while_second_delete_open=True`。该探针使用独立内存注册表，不触碰真实数据；本记录轮次未修此问题；后续 2026-10-07 已按失败回归 → 最小修复 → 50,000 次压力完成，见 [删除独占与压力补验](genome-registry-pressure-verification-2026-10-07.md)。
