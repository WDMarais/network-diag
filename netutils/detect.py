"""
Platform detection and unified command runner.

Three cases:
  - Native Windows        → use win.py (.exe tools via cmd)
  - WSL2                  → use win.py (.exe tools are on PATH and see real hardware)
  - Native Linux / macOS  → use nix.py (native tools)

WSL2 looks like Linux at the kernel level but its /proc/version contains
"microsoft", which is how we tell it apart from a real Linux machine.
"""

import sys


def _detect() -> str:
    if sys.platform == "win32":
        return "windows"
    try:
        with open("/proc/version") as f:
            if "microsoft" in f.read().lower():
                return "wsl2"
    except OSError:
        pass
    return "linux"


PLATFORM = _detect()
IS_WINDOWS_STACK = PLATFORM in ("windows", "wsl2")


def run(cmd_windows: list[str], cmd_linux: list[str], timeout: int = 15) -> str:
    """
    Run the appropriate command for the current platform.

    Callers supply both variants; detect.py picks which to execute.
    This keeps platform branching out of the parsers and checks.

    Example:
        raw = detect.run(
            cmd_windows=["ipconfig.exe", "/all"],
            cmd_linux=["ip", "addr"],
        )
    """
    if IS_WINDOWS_STACK:
        from netutils import win
        return win.run(cmd_windows, timeout=timeout)
    else:
        from netutils import nix
        return nix.run(cmd_linux, timeout=timeout)
