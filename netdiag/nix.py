"""
Subprocess wrapper for native Linux/Unix network tools.

Used on native Linux (e.g. Raspberry Pi, dual-boot Ubuntu).
Not used on WSL2 — see detect.py for how the platform is selected.
"""

import subprocess


def run(cmd: list[str], timeout: int = 15) -> str:
    """Run a Linux command; return stdout or '' on failure."""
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
