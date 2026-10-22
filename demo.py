"""
Quick visual demo of the modules built so far.
Run: python3 demo.py
"""

import sys, os
sys.path.insert(0, os.path.dirname(__file__))

# ── display.py ────────────────────────────────────────────────────────────────
from netutils.display import ok, warn, err, signal, loss, latency, rssi, bar, bold, dim

print(bar())
print(bold("  display.py"))
print(bar())
print()
print("  Status prefixes:")
print("  ", ok("gateway reachable"))
print("  ", warn("signal weak"))
print("  ", err("no internet"))
print()
print("  Signal strength  (green ≥70%, yellow ≥40%, red below):")
print("  ", signal(85), " ", signal(55), " ", signal(22))
print()
print("  Packet loss  (green=0, yellow <25%, red otherwise):")
print("  ", loss(0), "  ", loss(18), "  ", loss(66))
print()
print("  Latency  (green <30ms, yellow <100ms, red otherwise):")
print("  ", latency(12), "  ", latency(74), "  ", latency(210))
print()
print("  Annotations:")
print("  ", rssi(-55), " good signal")
print("  ", rssi(-81), " bad signal")
print("  ", dim("secondary info looks like this"))
print()

# ── detect.py + win.py / nix.py ───────────────────────────────────────────────
from netutils import detect
from netutils.win import run as win_run

print(bar())
print(bold("  detect.py + win.py / nix.py"))
print(bar())
print()
print(f"  Platform detected: {bold(detect.PLATFORM)}")
print(f"  Uses Windows tool stack: {bold(str(detect.IS_WINDOWS_STACK))}")
print()
print("  detect.run() — calls ipconfig.exe on Windows/WSL2, ip-addr on Linux:")
raw = detect.run(
    cmd_windows=["ipconfig.exe"],
    cmd_linux=["ip", "addr"],
)
lines = [l for l in raw.splitlines() if l.strip()][:5]
for l in lines:
    print("  ", dim(l))
print()
print("  win.run() with nonexistent binary — should return empty string:")
result = win_run(["does_not_exist.exe"])
print(f"  repr: {repr(result)}")
print()
print(bar())
