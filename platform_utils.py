"""Process helpers that behave the same on Windows, Linux and macOS."""
import os
import signal
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"


def popen_kwargs() -> dict:
    """Start each agent worker in its own process group, without a console window on Windows,
    so Ctrl+C in the server's terminal doesn't hit the agents; the server stops them itself."""
    if IS_WINDOWS:
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW}
    return {"start_new_session": True}


def request_stop(p: subprocess.Popen) -> None:
    """Polite stop. On Linux/macOS: SIGTERM. On Windows there is no signal that reaches a process
    without a console, so nothing is sent: the worker notices its run token was withdrawn and exits."""
    if not IS_WINDOWS:
        try:
            p.send_signal(signal.SIGTERM)
        except OSError:
            pass


def kill_tree(pid: int) -> None:
    """Force-stop a process and everything it started.

    On Windows this matters: .venv\\Scripts\\python.exe is a launcher that runs the real Python as a
    child process, so killing only the launcher would leave the agent running."""
    if not pid:
        return
    if IS_WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        return
    try:
        os.killpg(os.getpgid(pid), signal.SIGKILL)  # workers run in their own session/group
    except (ProcessLookupError, PermissionError):
        try:
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def pid_alive(pid: int) -> bool:
    if not pid:
        return False
    if IS_WINDOWS:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        PROCESS_QUERY_LIMITED_INFORMATION, STILL_ACTIVE = 0x1000, 259
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            return bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)  # signal 0 only checks; never use this on Windows (it would kill the process)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def is_our_worker(pid: int, agent_id: str) -> bool | None:
    """True/False where the command line can be read (Linux); None where it can't (Windows, macOS)."""
    cmdline = Path(f"/proc/{pid}/cmdline")
    if not cmdline.exists():
        return None
    try:
        cmd = cmdline.read_bytes().decode(errors="ignore")
    except OSError:
        return None
    return "worker.py" in cmd and agent_id in cmd


def install_stop_handler(handler) -> None:
    signal.signal(signal.SIGTERM, handler)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handler)
