# Extreme Performance & Security Audit Report

## 1. Extreme Performance Benchmarks

Test environment: Linux `amd64`, Go `1.27.4`, official Primer3 `2.6.1` C binaries.

| Benchmark / Stress Test | Workload | Measured Result | Notes |
| :--- | :--- | :--- | :--- |
| **5 Mbp Synthetic Genome Specificity (`BenchmarkScreen5MbpGenome`)** | 5 chromosomes × 1 Mbp, bidirectional F/R + F-F/R-R self-priming, max 2 MM | **`4.40 ms/op`** (`337 KB/op`, `172 allocs/op`) | **>1.13 Gbp/sec** via Pigeonhole SIMD (`bytes.Index`), 100% mathematical recall |
| **5 Mbp Streaming FASTA Disk Scan (`-race`)** | 5 Mbp multi-contig `.fasta` streamed from disk | `242.09 ms` (with `-race`) | Constant per-contig memory; detects target, 5'-MM paralog (`high`), 3'-blocked pseudogene (`low`), & `F-F` self-priming |
| **Primer3 C Worker Pool (`BenchmarkPrimer3DesignPool`)** | Persistent Boulder-IO `primer3_core` pipe | `8.57 ms/op` (`40.4 KB/op`, `157 allocs/op`) | Zero process-spawn overhead |
| **200-Concurrent Primer3 C Stress (`-race`)** | 200 goroutines across 4 templates + timeout recovery | **`1.07 s`** (**187.0 req/sec**) | 0 errors, 0 races, 0 pool poisoning |
| **100-Concurrent Mixed API Workload (`-race`)** | Concurrent design, thermo, specificity, digest, codon synthesis | **`1.24 s`** | 0 errors, 0 data races |
| **100,000 bp FASTA `.fai` Streaming Index & Seek** | Single-pass `.fai` + 500 O(1) 250 bp random slices | `1.78 ms` index / `32.6 ms` 500 slices (`65.2 µs/slice`) | Constant memory |

## 2. Organic Extreme Biological Scenarios Verified
- **Extreme High-GC (~72% GC promoter-like)**: 5% DMSO correction (`PRIMER_DMSO_CONC=5.0`) recovers valid pairs (`F=62.00°C, R=62.06°C, GC=65.0%`), verified by exact coordinate & reverse-complement matching.
- **Extreme AT-Rich (~27% GC *Plasmodium*-like)**: Relaxed length/Tm bounds recover valid 25 bp pairs (`Tm=55.97/56.01°C`) strictly obeying `PRIMER_MAX_POLY_X=5`.
- **IUPAC Degenerate Primers & Adversarial All-`N` Template**: Full 15-code IUPAC bitmask matching succeeds on degenerate universal primers while 100% `N` templates return `no_binding` (0 false hits).

## 3. Security Hardening & Verification
1. **Loopback Default**: `primer-server` binds strictly to `127.0.0.1` unless `--allow-remote` is explicitly passed.
2. **CORS Allowlist**: Disallowed origins rejected with `403 Forbidden`.
3. **Boulder-IO Injection Prevention**: Control characters (`\r`, `\n`, `\x00`) rejected in `buildDesignRecord` with exact **`400 Bad Request`**.
4. **Path Traversal Protection**: `security.SafeJoin` blocks `../` escapes.
5. **CSV Formula Injection Defense**: Leading `=`, `+`, `-`, `@`, `\t`, `\r` escaped with `'`.
6. **HTTP Security Headers & Body Limit**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, 64 MB `http.MaxBytesReader`.
7. **Frontend Quality Gates**: Vitest 94 test files / 696 tests passed, ESLint 0 errors / 0 warnings, and the Vite production build succeeds.
