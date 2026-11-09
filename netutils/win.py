"""
Thin wrapper for running Windows executables from WSL2.

WSL2 runs Linux but can call Windows .exe files directly.
Network tools like ipconfig.exe and netsh.exe reflect the
*Windows* network stack — not the WSL2 virtual adapter —
so we always use these rather than Linux equivalents.

WSL puts the Windows directories on PATH for login shells only: a systemd user
service (the collector) gets none, so a tool not on PATH is looked up in the
Windows system directories before giving up.
"""

import shutil
import subprocess
from pathlib import Path

_SYSTEM32 = Path("/mnt/c/Windows/System32")
_WINDOWS_DIRS = (_SYSTEM32, _SYSTEM32 / "WindowsPowerShell" / "v1.0")


def _resolve(name: str, dirs=_WINDOWS_DIRS) -> str:
    """The name itself when PATH finds it, else its full path in a Windows system
    directory, else the name unchanged (so running it fails as it always did)."""
    if shutil.which(name):
        return name
    for d in dirs:
        candidate = Path(d) / name
        if candidate.is_file():
            return str(candidate)
    return name


def run(cmd: list[str], timeout: int = 15) -> str:
    """Run a Windows executable; return stdout or '' on failure."""
    try:
        result = subprocess.run(
            [_resolve(cmd[0]), *cmd[1:]],
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""
