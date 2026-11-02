# 2026-10-17 FASTA 索引构建有界读取 — 复现与测量证据

> 基线：`main` @ `0d7c117`（工作树含既有未提交改动）；本目录只保存可复现脚本与结果，不保存 128 MiB 测试文件。

## 差分一致性（旧实现 = `git show 0d7c117:primer3/web/genome/fasta_stream.py`）

`old_fasta_stream_src.py` 是从基线提交取出的完整旧模块；`old_impl.py` 以 `__package__="primer3.web.genome"` 执行它，
因此旧 `index_fasta`（无界 `readline()` 循环）与当前实现的相对导入语义一致。

```bash
cd <repo> && PYTHONPATH=<repo> .venv/bin/python docs/optimization/evidence/2026-10-17-index/parity.py
# cases=141 checks=987 failures=0
PYTHONPATH=<repo> .venv/bin/python docs/optimization/evidence/2026-10-17-index/parity_bgzf_progress.py
# bgzf_cases=4 checks=24 failures=0；进度回调首末事件一致
PYTHONPATH=<repo> .venv/bin/python docs/optimization/evidence/2026-10-17-index/parity_cr_runs.py
# cr_run_checks 50 failures 0
PYTHONPATH=<repo> .venv/bin/python docs/optimization/evidence/2026-10-17-index/parity_dup_eof.py
# dup_eof_failures 0
```

以上四条命令 2026-10-17 在 Lead 处独立复跑，均 exit 0；逐字段比较 seqid/description/length/offset/line_width/line_bytes，
并比较重复 ID 的异常类型与消息。覆盖 7 种 chunk 大小（1/2/3/5/17/4096/1 MiB），含 CRLF、空格/tab、空行、
无尾换行、跨多个 chunk 的 CR 串及 BGZF 输入。

## 内存上限演示（单次运行，不是 P50）

机器：AMD EPYC 7763 64-Core，Linux 7.0.0-38-generic x86_64，Python 3.14.8。
文件：134,217,767 字节，128 MiB 序列放在**一条物理行**，SHA-256 `f2919359…b8e593`。
方法：`/usr/bin/time -v` + `resource.getrusage(RUSAGE_SELF)`，每个模式独立进程；代理变量清除。

| 构建 | 导入后 RSS | 峰值 RSS | 增量 | 索引耗时 |
|---|---:|---:|---:|---:|
| 旧（HEAD `readline`） | 109,128 KiB | 372,300 KiB | 263,172 KiB (~257 MiB) | 0.329 s |
| 新（分块） | 113,812 KiB | 115,860 KiB | 2,048 KiB (~2 MiB) | 0.180 s |

峰值为单次运行；两进程导入基线相差约 4.7 MiB，增量才是比较对象。此测量不代表磁盘/SMB/BGZF 压缩路径吞吐。

## 已换行文件回归（Lead 复跑，32 MiB / 60 bp 每行）

| 构建 | 两次耗时 | 索引几何 |
|---|---|---|
| 旧（HEAD） | 541.8 ms / 567.0 ms | length 33,554,432；width 60；bytes 61 |
| 新 | 368.4 ms / 362.9 ms | 同上 |

文件：`wrapped-32m.fa`（未纳入本目录，可由脚本重建）；结论仅表示当前机器此输入未出现性能回退。
