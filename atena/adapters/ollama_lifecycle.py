"""
Automated Ollama process lifecycle manager.
Verifies whether Ollama is running, starts it in background only when needed,
and terminates child llama-server processes on exit via a Win32 Job Object.
"""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

from atena.adapters.logger import get_logger
from atena.config import load_config

logger = get_logger("OllamaLifecycle")

_OLLAMA_URL = "http://localhost:11434"
DEFAULT_MIN_FREE_RAM_GB: float = 2.5

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32

    class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
            ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_uint64),
            ("WriteOperationCount", ctypes.c_uint64),
            ("OtherOperationCount", ctypes.c_uint64),
            ("ReadTransferCount", ctypes.c_uint64),
            ("WriteTransferCount", ctypes.c_uint64),
            ("OtherTransferCount", ctypes.c_uint64),
        ]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
            ("IoInfo", IO_COUNTERS),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryLimit", ctypes.c_size_t),
            ("PeakJobMemoryLimit", ctypes.c_size_t),
        ]

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_uint64),
            ("ullAvailPhys", ctypes.c_uint64),
            ("ullTotalPageFile", ctypes.c_uint64),
            ("ullAvailPageFile", ctypes.c_uint64),
            ("ullTotalVirtual", ctypes.c_uint64),
            ("ullAvailVirtual", ctypes.c_uint64),
            ("ullAvailExtendedVirtual", ctypes.c_uint64),
        ]

    def get_available_ram_gb() -> float | None:
        """Return currently available physical RAM in GiB via Win32 GlobalMemoryStatusEx."""
        try:
            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return stat.ullAvailPhys / (1024**3)
        except Exception:
            pass
        return None

    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    JobObjectExtendedLimitInformation = 9

    def _create_kill_on_close_job() -> int | None:
        try:
            job = kernel32.CreateJobObjectW(None, None)
            if not job:
                return None
            info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            success = kernel32.SetInformationJobObject(
                job,
                JobObjectExtendedLimitInformation,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if not success:
                kernel32.CloseHandle(job)
                return None
            return job
        except Exception:
            return None

    def _assign_process_to_job(job_handle: int, proc: subprocess.Popen) -> bool:
        try:
            if hasattr(proc, "_handle") and proc._handle:
                return bool(kernel32.AssignProcessToJobObject(job_handle, int(proc._handle)))
        except Exception:
            pass
        return False
else:
    def _create_kill_on_close_job() -> int | None:
        return None

    def _assign_process_to_job(job_handle: int, proc: subprocess.Popen) -> bool:
        return False

    def get_available_ram_gb() -> float | None:
        try:
            with open("/proc/meminfo", encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("MemAvailable:"):
                        kb = int(line.split()[1])
                        return kb / (1024**2)
        except Exception:
            pass
        return None


def is_ollama_running(url: str = _OLLAMA_URL, timeout: float = 2.0) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def start_ollama(timeout_seconds: float = 30.0) -> tuple[subprocess.Popen | None, int | None]:
    """Start `ollama serve` in background with memory constraints and return (process, job_handle)."""
    config = load_config()
    env = os.environ.copy()
    env.setdefault("OLLAMA_NUM_PARALLEL", str(config.get("ollama_num_parallel", 1)))
    env.setdefault("OLLAMA_KEEP_ALIVE", str(config.get("ollama_keep_alive", "5m")))

    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    try:
        proc = subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=creationflags,
        )
    except FileNotFoundError:
        return None, None

    job_handle = _create_kill_on_close_job()
    if job_handle:
        _assign_process_to_job(job_handle, proc)

    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if is_ollama_running():
            return proc, job_handle
        if proc.poll() is not None:
            break
        time.sleep(0.5)

    stop_ollama(proc, job_handle)
    return None, None


def stop_ollama(proc: subprocess.Popen | None, job_handle: int | None = None) -> None:
    if proc is not None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            with contextlib.suppress(Exception):
                proc.kill()
    if job_handle is not None and sys.platform == "win32":
        with contextlib.suppress(Exception):
            kernel32.CloseHandle(job_handle)


class OllamaManager:
    """Context manager ensuring Ollama is online when RAM allows and closed if started by this instance."""

    def __init__(
        self,
        timeout_seconds: float = 30.0,
        min_free_ram_gb: float | None = None,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        if min_free_ram_gb is None:
            config = load_config()
            self._min_free_ram_gb = float(config.get("ollama_min_free_ram_gb", DEFAULT_MIN_FREE_RAM_GB))
        else:
            self._min_free_ram_gb = float(min_free_ram_gb)
        self._proc: subprocess.Popen | None = None
        self._job_handle: int | None = None
        self._started_here: bool = False
        self._ready: bool = False
        self._skip_reason: str | None = None

    @property
    def is_ready(self) -> bool:
        return self._ready

    @property
    def skip_reason(self) -> str | None:
        return self._skip_reason

    def __enter__(self) -> OllamaManager:
        if is_ollama_running():
            self._ready = True
            return self

        avail_gb = get_available_ram_gb()
        if avail_gb is not None and avail_gb < self._min_free_ram_gb:
            self._ready = False
            self._skip_reason = (
                f"Insufficient free RAM ({avail_gb:.2f} GB available < {self._min_free_ram_gb:.2f} GB required)"
            )
            logger.warning("Skipping Ollama startup: %s.", self._skip_reason)
            return self

        self._proc, self._job_handle = start_ollama(self._timeout_seconds)
        self._started_here = self._proc is not None
        self._ready = self._started_here
        if not self._ready:
            self._skip_reason = "Ollama process failed to start or become reachable within timeout."
            logger.warning("Ollama unavailable: %s", self._skip_reason)
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        if self._started_here:
            stop_ollama(self._proc, self._job_handle)
