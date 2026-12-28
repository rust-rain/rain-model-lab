#!/usr/bin/env python3
"""Controlled GPU VRAM and compute load generator using ctypes + CUDA runtime/cuBLAS.

Requires only the Python standard library plus libcudart.so.12, libcublasLt.so.12,
and libcublas.so.12 (already present on ai-home under llama.cpp's CUDA runtime dir).

Commands:
  gpu_load.py vram-idle   --fraction 0.50 --seconds 360
  gpu_load.py vram-active --fraction 0.50 --seconds 360
  gpu_load.py gpu-duty    --duty 0.50     --seconds 480
"""
from __future__ import annotations

import argparse
import array
import ctypes
import json
import os
import random
import signal
import sys
import time
from pathlib import Path

MIB = 1024 * 1024
DEFAULT_CUDA_LIB_DIR = (
    "/home/ray-rain/.local/opt/llama-b11429-cuda12.8/"
    "cudart-llama-b11429-bin-ubuntu-cuda-12.8-x64"
)
CUDA_MEMCPY_HOST_TO_DEVICE = 1
CUDA_MEMCPY_DEVICE_TO_DEVICE = 3
CUBLAS_OP_N = 0
GPU_TEMP_LIMIT_C = 83.0
CPU_TEMP_LIMIT_C = 90.0
WATCHDOG_HOLD_S = 15.0
WATCHDOG_INTERVAL_S = 5.0


def plan_vram_alloc_bytes(
    total_bytes: int,
    free_bytes: int,
    fraction: float,
    headroom_mb: int = 192,
) -> int:
    """Compute MiB-aligned VRAM allocation size, never exceeding free - headroom."""
    if not (0.0 < fraction <= 1.0):
        raise ValueError(f"fraction must be in (0, 1], got {fraction}")
    headroom = max(0, headroom_mb) * MIB
    target = int(total_bytes * fraction)
    max_allowed = max(0, free_bytes - headroom)
    clamped = min(target, max_allowed)
    return (clamped // MIB) * MIB


def duty_sleep_seconds(work_s: float, duty: float) -> float:
    """Return sleep duration following work_s seconds of GPU work to hit duty."""
    if not (0.0 < duty <= 1.0):
        raise ValueError(f"duty must be in (0, 1], got {duty}")
    if duty >= 1.0 or work_s <= 0.0:
        return 0.0
    return work_s * (1.0 - duty) / duty


class ThermalWatchdog:
    """Trips only when GPU or CPU temperature stays at/above limit for hold_s."""

    def __init__(
        self,
        gpu_limit_c: float = GPU_TEMP_LIMIT_C,
        cpu_limit_c: float = CPU_TEMP_LIMIT_C,
        hold_s: float = WATCHDOG_HOLD_S,
    ) -> None:
        self.gpu_limit_c = float(gpu_limit_c)
        self.cpu_limit_c = float(cpu_limit_c)
        self.hold_s = float(hold_s)
        self._gpu_over_since: float | None = None
        self._cpu_over_since: float | None = None

    def update(
        self,
        now: float,
        gpu_temp_c: float | None,
        cpu_temp_c: float | None,
    ) -> str | None:
        if gpu_temp_c is not None and gpu_temp_c >= self.gpu_limit_c:
            if self._gpu_over_since is None:
                self._gpu_over_since = now
            elif now - self._gpu_over_since >= self.hold_s:
                return f"thermal_abort:gpu_temp>={self.gpu_limit_c:.1f}C({gpu_temp_c:.1f}C)"
        else:
            self._gpu_over_since = None

        if cpu_temp_c is not None and cpu_temp_c >= self.cpu_limit_c:
            if self._cpu_over_since is None:
                self._cpu_over_since = now
            elif now - self._cpu_over_since >= self.hold_s:
                return f"thermal_abort:cpu_temp>={self.cpu_limit_c:.1f}C({cpu_temp_c:.1f}C)"
        else:
            self._cpu_over_since = None

        return None


def read_cpu_temp_c() -> float | None:
    try:
        for path in Path("/sys/class/hwmon").glob("*/name"):
            if path.read_text().strip() in ("k10temp", "coretemp"):
                raw = (path.parent / "temp1_input").read_text().strip()
                return round(int(raw) / 1000.0, 1)
    except (OSError, ValueError):
        return None
    return None


class NvmlTempReader:
    def __init__(self) -> None:
        self.lib = None
        self.handle = ctypes.c_void_p()
        try:
            lib = ctypes.CDLL("libnvidia-ml.so.1")
            if (
                lib.nvmlInit_v2() == 0
                and lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.handle)) == 0
            ):
                self.lib = lib
        except OSError:
            pass

    def gpu_temp_c(self) -> float | None:
        if not self.lib:
            return None
        val = ctypes.c_uint()
        code = self.lib.nvmlDeviceGetTemperature(self.handle, ctypes.c_int(0), ctypes.byref(val))
        return float(val.value) if code == 0 else None


class CudaRuntime:
    def __init__(self, lib_dir: str, need_cublas: bool = False) -> None:
        lib_path = Path(lib_dir)
        self.cudart = ctypes.CDLL(str(lib_path / "libcudart.so.12"), mode=ctypes.RTLD_GLOBAL)
        self.cublas = None
        if need_cublas:
            ctypes.CDLL(str(lib_path / "libcublasLt.so.12"), mode=ctypes.RTLD_GLOBAL)
            self.cublas = ctypes.CDLL(str(lib_path / "libcublas.so.12"), mode=ctypes.RTLD_GLOBAL)
        self._bind()

    def _bind(self) -> None:
        c = self.cudart
        c.cudaMemGetInfo.argtypes = [ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
        c.cudaMemGetInfo.restype = ctypes.c_int
        c.cudaMalloc.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_size_t]
        c.cudaMalloc.restype = ctypes.c_int
        c.cudaFree.argtypes = [ctypes.c_void_p]
        c.cudaFree.restype = ctypes.c_int
        c.cudaMemset.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
        c.cudaMemset.restype = ctypes.c_int
        c.cudaMemcpy.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        c.cudaMemcpy.restype = ctypes.c_int
        c.cudaMemcpyAsync.argtypes = [
            ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_void_p
        ]
        c.cudaMemcpyAsync.restype = ctypes.c_int
        c.cudaStreamCreate.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        c.cudaStreamCreate.restype = ctypes.c_int
        c.cudaStreamDestroy.argtypes = [ctypes.c_void_p]
        c.cudaStreamDestroy.restype = ctypes.c_int
        c.cudaStreamSynchronize.argtypes = [ctypes.c_void_p]
        c.cudaStreamSynchronize.restype = ctypes.c_int
        c.cudaDeviceSynchronize.argtypes = []
        c.cudaDeviceSynchronize.restype = ctypes.c_int

        if self.cublas is not None:
            b = self.cublas
            b.cublasCreate_v2.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
            b.cublasCreate_v2.restype = ctypes.c_int
            b.cublasDestroy_v2.argtypes = [ctypes.c_void_p]
            b.cublasDestroy_v2.restype = ctypes.c_int
            b.cublasSetStream_v2.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            b.cublasSetStream_v2.restype = ctypes.c_int
            b.cublasSgemm_v2.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.POINTER(ctypes.c_float),
                ctypes.c_void_p,
                ctypes.c_int,
            ]
            b.cublasSgemm_v2.restype = ctypes.c_int

    def mem_info(self) -> tuple[int, int]:
        free = ctypes.c_size_t()
        total = ctypes.c_size_t()
        rc = self.cudart.cudaMemGetInfo(ctypes.byref(free), ctypes.byref(total))
        if rc != 0:
            raise RuntimeError(f"cudaMemGetInfo failed with rc={rc}")
        return int(free.value), int(total.value)

    def alloc_with_stepdown(self, target_bytes: int, min_bytes: int = 2 * MIB) -> tuple[ctypes.c_void_p, int]:
        size = (target_bytes // MIB) * MIB
        step = 64 * MIB
        while size >= min_bytes:
            ptr = ctypes.c_void_p()
            rc = self.cudart.cudaMalloc(ctypes.byref(ptr), ctypes.c_size_t(size))
            if rc == 0 and ptr.value:
                return ptr, size
            size -= step
        raise RuntimeError(f"cudaMalloc failed down to {min_bytes // MIB} MiB")


def _install_stop_handler() -> list[bool]:
    stop: list[bool] = []

    def _handler(_signum, _frame):
        stop.append(True)

    signal.signal(signal.SIGTERM, _handler)
    signal.signal(signal.SIGINT, _handler)
    return stop


def _sample_temps(
    nvml: NvmlTempReader,
    watchdog: ThermalWatchdog,
    now: float,
    max_gpu: list[float | None],
    max_cpu: list[float | None],
) -> str | None:
    gt = nvml.gpu_temp_c()
    ct = read_cpu_temp_c()
    if gt is not None and (max_gpu[0] is None or gt > max_gpu[0]):
        max_gpu[0] = gt
    if ct is not None and (max_cpu[0] is None or ct > max_cpu[0]):
        max_cpu[0] = ct
    return watchdog.update(now, gt, ct)


def run_vram(
    mode: str,
    fraction: float,
    seconds: float,
    headroom_mb: int,
    cuda_lib_dir: str,
    gpu_limit_c: float,
    cpu_limit_c: float,
) -> dict:
    stop = _install_stop_handler()
    rt = CudaRuntime(cuda_lib_dir, need_cublas=False)
    nvml = NvmlTempReader()
    watchdog = ThermalWatchdog(gpu_limit_c=gpu_limit_c, cpu_limit_c=cpu_limit_c)

    free_b, total_b = rt.mem_info()
    target_b = plan_vram_alloc_bytes(total_b, free_b, fraction, headroom_mb)
    if target_b < 2 * MIB:
        raise RuntimeError(f"Insufficient free VRAM: free={free_b // MIB} MiB, headroom={headroom_mb} MiB")

    ptr, alloc_b = rt.alloc_with_stepdown(target_b)
    stream = ctypes.c_void_p()
    max_gpu: list[float | None] = [None]
    max_cpu: list[float | None] = [None]
    aborted: str | None = None
    iterations = 0
    t_start = time.monotonic()
    last_wd = 0.0

    try:
        rc = rt.cudart.cudaMemset(ptr, 0x5A, ctypes.c_size_t(alloc_b))
        if rc != 0:
            raise RuntimeError(f"cudaMemset failed rc={rc}")
        rc = rt.cudart.cudaDeviceSynchronize()
        if rc != 0:
            raise RuntimeError(f"cudaDeviceSynchronize failed rc={rc}")

        if mode == "vram-active":
            half = (alloc_b // (2 * MIB)) * MIB
            if half < MIB:
                raise RuntimeError("Allocated buffer too small for D2D active sweep")
            dst = ctypes.c_void_p(ptr.value + half)
            if rt.cudart.cudaStreamCreate(ctypes.byref(stream)) != 0:
                raise RuntimeError("cudaStreamCreate failed")
            while not stop and (time.monotonic() - t_start) < seconds:
                rc1 = rt.cudart.cudaMemcpyAsync(
                    dst, ptr, ctypes.c_size_t(half), CUDA_MEMCPY_DEVICE_TO_DEVICE, stream
                )
                rc2 = rt.cudart.cudaMemcpyAsync(
                    ptr, dst, ctypes.c_size_t(half), CUDA_MEMCPY_DEVICE_TO_DEVICE, stream
                )
                if rc1 != 0 or rc2 != 0:
                    raise RuntimeError(f"cudaMemcpyAsync D2D failed rc1={rc1} rc2={rc2}")
                rc3 = rt.cudart.cudaStreamSynchronize(stream)
                if rc3 != 0:
                    raise RuntimeError(f"cudaStreamSynchronize failed rc={rc3}")
                iterations += 1
                now = time.monotonic()
                if now - last_wd >= WATCHDOG_INTERVAL_S:
                    last_wd = now
                    reason = _sample_temps(nvml, watchdog, now, max_gpu, max_cpu)
                    if reason:
                        aborted = reason
                        break
        else:
            while not stop and (time.monotonic() - t_start) < seconds:
                now = time.monotonic()
                if now - last_wd >= WATCHDOG_INTERVAL_S:
                    last_wd = now
                    reason = _sample_temps(nvml, watchdog, now, max_gpu, max_cpu)
                    if reason:
                        aborted = reason
                        break
                remaining = seconds - (time.monotonic() - t_start)
                if remaining <= 0:
                    break
                time.sleep(min(1.0, remaining))
                iterations += 1
    finally:
        if stream.value:
            rt.cudart.cudaStreamDestroy(stream)
        if ptr.value:
            rt.cudart.cudaFree(ptr)

    elapsed = time.monotonic() - t_start
    if stop and not aborted:
        aborted = "stopped"
    # Report total GPU memory accounted as allocated by this process plus driver context
    # (exact buffer size in achieved_vram_mb and % of total_b).
    used_after_ctx = total_b - free_b
    return {
        "mode": mode,
        "target_fraction": fraction,
        "total_vram_mb": round(total_b / MIB, 1),
        "free_before_mb": round(free_b / MIB, 1),
        "pre_used_vram_mb": round(used_after_ctx / MIB, 1),
        "achieved_vram_mb": round(alloc_b / MIB, 1),
        "achieved_vram_pct": round(100.0 * alloc_b / total_b, 2),
        "max_gpu_temp": max_gpu[0],
        "max_cpu_temp": max_cpu[0],
        "aborted_reason": aborted,
        "iterations": iterations,
        "elapsed_s": round(elapsed, 2),
    }


def _fill_host_matrix(n: int, seed: int) -> array.array:
    rng = random.Random(seed)
    count = n * n
    # Build a small random tile and repeat it so host initialization is instant (<50 ms).
    tile_len = min(count, 4096)
    tile = [rng.uniform(-0.5, 0.5) for _ in range(tile_len)]
    full = tile * (count // tile_len) + tile[: count % tile_len]
    return array.array("f", full)


def run_gpu_duty(
    duty: float,
    seconds: float,
    size: int,
    cuda_lib_dir: str,
    gpu_limit_c: float,
    cpu_limit_c: float,
) -> dict:
    if not (0.0 < duty <= 1.0):
        raise ValueError(f"duty must be in (0, 1], got {duty}")
    stop = _install_stop_handler()
    rt = CudaRuntime(cuda_lib_dir, need_cublas=True)
    nvml = NvmlTempReader()
    watchdog = ThermalWatchdog(gpu_limit_c=gpu_limit_c, cpu_limit_c=cpu_limit_c)

    free_b, total_b = rt.mem_info()
    mat_bytes = size * size * 4
    a_ptr = ctypes.c_void_p()
    b_ptr = ctypes.c_void_p()
    c_ptr = ctypes.c_void_p()
    stream = ctypes.c_void_p()
    handle = ctypes.c_void_p()
    max_gpu: list[float | None] = [None]
    max_cpu: list[float | None] = [None]
    aborted: str | None = None
    iterations = 0
    t_start = time.monotonic()
    last_wd = 0.0
    window_s = 0.20

    try:
        for name, p in (("A", a_ptr), ("B", b_ptr), ("C", c_ptr)):
            rc = rt.cudart.cudaMalloc(ctypes.byref(p), ctypes.c_size_t(mat_bytes))
            if rc != 0:
                raise RuntimeError(f"cudaMalloc({name}) failed rc={rc}")
        host_a = _fill_host_matrix(size, 42)
        host_b = _fill_host_matrix(size, 99)
        if rt.cudart.cudaMemcpy(a_ptr, host_a.buffer_info()[0], mat_bytes, CUDA_MEMCPY_HOST_TO_DEVICE) != 0:
            raise RuntimeError("cudaMemcpy H2D A failed")
        if rt.cudart.cudaMemcpy(b_ptr, host_b.buffer_info()[0], mat_bytes, CUDA_MEMCPY_HOST_TO_DEVICE) != 0:
            raise RuntimeError("cudaMemcpy H2D B failed")
        if rt.cudart.cudaMemset(c_ptr, 0, ctypes.c_size_t(mat_bytes)) != 0:
            raise RuntimeError("cudaMemset C failed")

        if rt.cudart.cudaStreamCreate(ctypes.byref(stream)) != 0:
            raise RuntimeError("cudaStreamCreate failed")
        if rt.cublas.cublasCreate_v2(ctypes.byref(handle)) != 0:
            raise RuntimeError("cublasCreate_v2 failed")
        if rt.cublas.cublasSetStream_v2(handle, stream) != 0:
            raise RuntimeError("cublasSetStream_v2 failed")

        alpha = ctypes.c_float(1.0 / float(size))
        beta = ctypes.c_float(0.0)
        target_work_s = window_s * duty if duty < 1.0 else 0.25

        while not stop and (time.monotonic() - t_start) < seconds:
            work_t0 = time.monotonic()
            while not stop:
                rc = rt.cublas.cublasSgemm_v2(
                    handle,
                    CUBLAS_OP_N,
                    CUBLAS_OP_N,
                    size,
                    size,
                    size,
                    ctypes.byref(alpha),
                    a_ptr,
                    size,
                    b_ptr,
                    size,
                    ctypes.byref(beta),
                    c_ptr,
                    size,
                )
                if rc != 0:
                    raise RuntimeError(f"cublasSgemm_v2 failed rc={rc}")
                rc_sync = rt.cudart.cudaStreamSynchronize(stream)
                if rc_sync != 0:
                    raise RuntimeError(f"cudaStreamSynchronize failed rc={rc_sync}")
                iterations += 1
                if (time.monotonic() - work_t0) >= target_work_s:
                    break
                if (time.monotonic() - t_start) >= seconds:
                    break

            work_s = time.monotonic() - work_t0
            now = time.monotonic()
            if now - last_wd >= WATCHDOG_INTERVAL_S:
                last_wd = now
                reason = _sample_temps(nvml, watchdog, now, max_gpu, max_cpu)
                if reason:
                    aborted = reason
                    break

            if duty < 1.0 and not stop:
                sleep_s = min(duty_sleep_seconds(work_s, duty), 2.0)
                remaining = seconds - (time.monotonic() - t_start)
                if remaining > 0 and sleep_s > 0:
                    deadline = time.monotonic() + min(sleep_s, remaining)
                    while not stop and time.monotonic() < deadline:
                        time.sleep(min(0.05, max(0.0, deadline - time.monotonic())))
    finally:
        if handle.value:
            rt.cublas.cublasDestroy_v2(handle)
        if stream.value:
            rt.cudart.cudaStreamDestroy(stream)
        for p in (c_ptr, b_ptr, a_ptr):
            if p.value:
                rt.cudart.cudaFree(p)

    elapsed = time.monotonic() - t_start
    if stop and not aborted:
        aborted = "stopped"
    alloc_b = 3 * mat_bytes
    return {
        "mode": "gpu-duty",
        "target_duty": duty,
        "matrix_size": size,
        "total_vram_mb": round(total_b / MIB, 1),
        "achieved_vram_mb": round(alloc_b / MIB, 1),
        "achieved_vram_pct": round(100.0 * alloc_b / total_b, 2),
        "max_gpu_temp": max_gpu[0],
        "max_cpu_temp": max_cpu[0],
        "aborted_reason": aborted,
        "iterations": iterations,
        "elapsed_s": round(elapsed, 2),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    default_dir = os.environ.get("CUDA_LIB_DIR", DEFAULT_CUDA_LIB_DIR)

    for name in ("vram-idle", "vram-active"):
        p = sub.add_parser(name)
        p.add_argument("--fraction", type=float, required=True)
        p.add_argument("--seconds", type=float, required=True)
        p.add_argument("--headroom-mb", type=int, default=192)
        p.add_argument("--cuda-lib-dir", default=default_dir)
        p.add_argument("--gpu-limit-c", type=float, default=GPU_TEMP_LIMIT_C)
        p.add_argument("--cpu-limit-c", type=float, default=CPU_TEMP_LIMIT_C)

    p_duty = sub.add_parser("gpu-duty")
    p_duty.add_argument("--duty", type=float, required=True)
    p_duty.add_argument("--seconds", type=float, required=True)
    p_duty.add_argument("--size", type=int, default=4096)
    p_duty.add_argument("--cuda-lib-dir", default=default_dir)
    p_duty.add_argument("--gpu-limit-c", type=float, default=GPU_TEMP_LIMIT_C)
    p_duty.add_argument("--cpu-limit-c", type=float, default=CPU_TEMP_LIMIT_C)

    args = parser.parse_args(argv)
    try:
        if args.cmd in ("vram-idle", "vram-active"):
            res = run_vram(
                args.cmd,
                args.fraction,
                args.seconds,
                args.headroom_mb,
                args.cuda_lib_dir,
                args.gpu_limit_c,
                args.cpu_limit_c,
            )
        else:
            res = run_gpu_duty(
                args.duty,
                args.seconds,
                args.size,
                args.cuda_lib_dir,
                args.gpu_limit_c,
                args.cpu_limit_c,
            )
    except Exception as exc:
        print(json.dumps({"mode": args.cmd, "aborted_reason": f"error:{exc}"}), flush=True)
        return 1

    print(json.dumps(res), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
