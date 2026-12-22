#!/usr/bin/env python3
"""Non-destructive pre-exam capacity burst benchmark for ExamProctor.

Runs configurable concurrent gcc, g++, javac, and python3 compile+exec bursts
inside isolated temp directories and reports latency percentiles, throughput,
peak RSS/CPU, and computed backend/config.py scaling ceilings.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def _run_one(kind: str, workdir: Path, idx: int) -> tuple[str, bool, float, str]:
    d = workdir / f"{kind}_{idx}"
    d.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    try:
        if kind == "python":
            src = d / "p.py"
            src.write_text("print(sum(i*i for i in range(5000)))\n", encoding="utf-8")
            py_bin = sys.executable if os.name == "nt" else (shutil.which("python3") or sys.executable)
            r = subprocess.run([py_bin, str(src)], capture_output=True, text=True, timeout=30)
            ok = r.returncode == 0 and "41654167500" in r.stdout
            err = r.stderr[:120]
        elif kind == "c":
            src = d / "a.c"
            exe = d / ("a.exe" if os.name == "nt" else "a.bin")
            src.write_text('#include <stdio.h>\nint main(){int s=0;for(int i=0;i<1000;i++)s+=i;printf("%d\\n",s);return 0;}\n', encoding="utf-8")
            rc = subprocess.run(["gcc", "-O0", str(src), "-o", str(exe)], capture_output=True, text=True, timeout=30)
            if rc.returncode != 0:
                return kind, False, (time.perf_counter() - t0) * 1000.0, rc.stderr[:120]
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            ok = r.returncode == 0 and "499500" in r.stdout
            err = r.stderr[:120]
        elif kind == "cpp":
            src = d / "a.cpp"
            exe = d / ("a.exe" if os.name == "nt" else "a.bin")
            src.write_text('#include <iostream>\nint main(){std::cout << 42 << "\\n";return 0;}\n', encoding="utf-8")
            rc = subprocess.run(["g++", "-O0", str(src), "-o", str(exe)], capture_output=True, text=True, timeout=30)
            if rc.returncode != 0:
                return kind, False, (time.perf_counter() - t0) * 1000.0, rc.stderr[:120]
            r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            ok = r.returncode == 0 and "42" in r.stdout
            err = r.stderr[:120]
        elif kind == "java":
            src = d / "Main.java"
            src.write_text('public class Main { public static void main(String[] a){ System.out.println(123); } }\n', encoding="utf-8")
            rc = subprocess.run(["javac", str(src)], capture_output=True, text=True, timeout=45)
            if rc.returncode != 0:
                return kind, False, (time.perf_counter() - t0) * 1000.0, rc.stderr[:120]
            r = subprocess.run(["java", "-Xmx64m", "-cp", str(d), "Main"], capture_output=True, text=True, timeout=20)
            ok = r.returncode == 0 and "123" in r.stdout
            err = r.stderr[:120]
        else:
            return kind, False, 0.0, f"unknown kind {kind}"
        return kind, ok, (time.perf_counter() - t0) * 1000.0, err
    except Exception as exc:
        return kind, False, (time.perf_counter() - t0) * 1000.0, str(exc)[:120]


def _run_phase(
    name: str,
    avail: list[str],
    concurrency: int,
    jobs: int,
    wdir: Path,
    offset: int,
) -> tuple[dict, int]:
    """Run one burst phase and return (summary_dict, next_offset)."""
    tasks = [(avail[(offset + i) % len(avail)], offset + i) for i in range(max(1, jobs))]
    t_start = time.perf_counter()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, concurrency)) as ex:
        futs = [ex.submit(_run_one, k, wdir, i) for k, i in tasks]
        for f in concurrent.futures.as_completed(futs):
            results.append(f.result())
    elapsed = time.perf_counter() - t_start
    passed = [r for r in results if r[1]]
    failed = [r for r in results if not r[1]]
    lats = sorted(r[2] for r in results)
    p50 = statistics.median(lats) if lats else 0.0
    p95 = lats[min(len(lats) - 1, int(len(lats) * 0.95))] if lats else 0.0
    p99 = lats[min(len(lats) - 1, int(len(lats) * 0.99))] if lats else 0.0
    mx = max(lats) if lats else 0.0
    rss_mb = 0.0
    try:
        import psutil

        rss_mb = psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:
        pass
    print(f"\n=== PHASE: {name} ===")
    print(f"JOBS={len(results)} CONCURRENCY={concurrency} PASSED={len(passed)} FAILED={len(failed)} RSS_MB={rss_mb:.1f}")
    print(f"WALL_TIME_S={elapsed:.2f} THROUGHPUT_RUNS_PER_SEC={len(results)/max(elapsed,0.001):.2f}")
    print(f"LATENCY_MS p50={p50:.1f} p95={p95:.1f} p99={p99:.1f} max={mx:.1f}")
    if failed:
        for k, _, _, err in failed[:10]:
            print(f"  [FAIL] {k}: {err}")
    return (
        {
            "phase": name,
            "jobs": len(results),
            "passed": len(passed),
            "failed": len(failed),
            "wall_s": elapsed,
            "p50": p50,
            "p95": p95,
            "p99": p99,
            "max": mx,
            "rss_mb": rss_mb,
        },
        offset + len(tasks),
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="ExamProctor non-destructive capacity self-test")
    ap.add_argument("--profile", choices=("burst", "ramp"), default="burst", help="Load profile")
    ap.add_argument("--concurrency", type=int, default=12, help="Parallel worker threads (peak for ramp)")
    ap.add_argument("--jobs", type=int, default=24, help="Total simulated student runs (per surge for ramp)")
    ap.add_argument("--kinds", default="python,c,cpp,java", help="Comma-separated run kinds")
    args = ap.parse_args()

    import config

    print("=== COMPUTED SCALING BUDGET ===")
    print(f"HOST_CPUS={config._HOST_CPUS} HOST_RAM_MB={config._HOST_RAM_MB} USABLE_RAM_MB={config._USABLE_RAM_MB}")
    print(f"MAX_CONCURRENT_COMPILATIONS={config.MAX_CONCURRENT_COMPILATIONS}")
    print(f"MAX_CONCURRENT_EXECUTIONS={config.MAX_CONCURRENT_EXECUTIONS}")
    print(f"MAX_INTERACTIVE_SESSIONS={config.MAX_INTERACTIVE_SESSIONS}")
    print(f"COMPILE_TIMEOUT_SECONDS={config.COMPILE_TIMEOUT_SECONDS}")
    print(f"MEMORY_LIMIT_MB={config.MEMORY_LIMIT_MB}")
    print(f"MAX_CONCURRENT_RUNS_PER_TENANT={config.MAX_CONCURRENT_RUNS_PER_TENANT}")
    print(f"MAX_INTERACTIVE_PER_TENANT={config.MAX_INTERACTIVE_PER_TENANT}")

    req_kinds = [k.strip().lower() for k in args.kinds.split(",") if k.strip()]
    avail = []
    for k in req_kinds:
        if k == "python" and (shutil.which("python3") or sys.executable):
            avail.append(k)
        elif k == "c" and shutil.which("gcc"):
            avail.append(k)
        elif k == "cpp" and shutil.which("g++"):
            avail.append(k)
        elif k == "java" and shutil.which("javac") and shutil.which("java"):
            avail.append(k)
        else:
            print(f"[SKIP] toolchain unavailable for {k}")
    if not avail:
        print("No toolchains available!")
        return 1

    total_failed = 0
    with tempfile.TemporaryDirectory(prefix="ep_cap_") as tmp:
        wdir = Path(tmp)
        offset = 0
        if args.profile == "ramp":
            ramp_c = max(2, args.concurrency // 3)
            ramp_j = max(4, args.jobs // 3)
            peak_c = max(4, args.concurrency)
            peak_j = max(8, args.jobs)
            for name, c, j in (
                ("ramp_up", ramp_c, ramp_j),
                ("peak_surge", peak_c, peak_j),
                ("ramp_down", ramp_c, ramp_j),
            ):
                stats, offset = _run_phase(name, avail, c, j, wdir, offset)
                total_failed += stats["failed"]
        else:
            stats, _ = _run_phase("burst", avail, args.concurrency, args.jobs, wdir, offset)
            total_failed += stats["failed"]
    return 0 if total_failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
