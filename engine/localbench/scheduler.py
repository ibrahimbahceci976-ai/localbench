"""Lightweight CPU/RAM-aware admission control for jobs (idea borrowed from UGENE's resource semaphores).

The job pool already bounds concurrency (workers). The gate adds a memory budget: a job declares an estimated
working set; it starts only when the sum of running estimates plus this one fits into the memory that was
available at gate creation minus a reserve, and the machine currently reports enough free memory. A job that can
never fit fails immediately with a clear message instead of waiting forever. Standard library only.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
from typing import Optional


def available_memory_mb() -> Optional[float]:
    """Currently available physical memory in MB, or None when it cannot be determined."""
    try:
        if sys.platform == "win32":
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullAvailPhys / 2**20
            return None
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / 2**20
    except (OSError, ValueError, AttributeError):
        return None


class ResourceExhausted(RuntimeError):
    pass


class ResourceGate:
    def __init__(self, cpu_slots: int = 2, reserve_mb: float = 512.0, budget_mb: Optional[float] = None,
                 probe=available_memory_mb):
        self.cpu_slots = max(1, int(cpu_slots))
        self.reserve_mb = reserve_mb
        self.probe = probe
        avail = probe()
        self.budget_mb = budget_mb if budget_mb is not None else (max(avail - reserve_mb, 256.0) if avail else 2048.0)
        self.used_mb = 0.0
        self.running = 0
        self.cond = threading.Condition()

    def status(self) -> dict:
        with self.cond:
            return {"cpu_slots": self.cpu_slots, "running": self.running, "budget_mb": round(self.budget_mb, 1),
                    "reserved_mb": round(self.used_mb, 1), "available_mb": self.probe()}

    def _fits(self, mem_mb: float) -> bool:
        if self.running >= self.cpu_slots or self.used_mb + mem_mb > self.budget_mb:
            return False
        avail = self.probe()
        return avail is None or avail - mem_mb >= self.reserve_mb or self.running == 0

    def acquire(self, mem_mb: float, timeout: float = 600.0, cancelled=lambda: False) -> None:
        mem_mb = max(float(mem_mb), 1.0)
        if mem_mb > self.budget_mb:
            raise ResourceExhausted(f"job needs ~{mem_mb:.0f} MB but at most {self.budget_mb:.0f} MB can be used "
                                    "on this machine; reduce the input size")
        deadline = time.monotonic() + timeout
        with self.cond:
            while not self._fits(mem_mb):
                if cancelled():
                    raise ResourceExhausted("cancelled while waiting for resources")
                left = deadline - time.monotonic()
                if left <= 0:
                    raise ResourceExhausted(f"waited {timeout:.0f} s for {mem_mb:.0f} MB / a CPU slot")
                self.cond.wait(min(left, 0.5))
            self.running += 1
            self.used_mb += mem_mb

    def release(self, mem_mb: float) -> None:
        with self.cond:
            self.running = max(0, self.running - 1)
            self.used_mb = max(0.0, self.used_mb - max(float(mem_mb), 1.0))
            self.cond.notify_all()
