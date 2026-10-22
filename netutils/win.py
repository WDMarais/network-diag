"""
Thin wrapper for running Windows executables from WSL2.

WSL2 runs Linux but can call Windows .exe files directly.
Network tools like ipconfig.exe and netsh.exe reflect the
*Windows* network stack — not the WSL2 virtual adapter —
so we always use these rather than Linux equivalents.
"""

import subprocess


def run(cmd: list[str], timeout: int = 15) -> str:
    """Run a Windows executable; return stdout or '' on failure."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        return result.stdout
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return ""
