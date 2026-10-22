"""
ANSI colour helpers and simple formatting primitives.

All public functions return a string — they never print directly.
Call print() at the output layer (diagnose.py), not here.
"""

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
CYAN   = "\033[96m"


def ok(msg: str)   -> str: return f"{GREEN}✓{RESET}  {msg}"
def warn(msg: str) -> str: return f"{YELLOW}⚠{RESET}  {msg}"
def err(msg: str)  -> str: return f"{RED}✗{RESET}  {msg}"
def dim(msg: str)  -> str: return f"{DIM}{msg}{RESET}"
def bold(msg: str) -> str: return f"{BOLD}{msg}{RESET}"
def bar(width: int = 58)  -> str: return bold("─" * width)


def signal(pct: int | None) -> str:
    """Colour-code a signal percentage: green ≥70, yellow ≥40, red below."""
    if pct is None:  return dim("?%")
    if pct >= 70:    return f"{GREEN}{pct}%{RESET}"
    if pct >= 40:    return f"{YELLOW}{pct}%{RESET}"
    return f"{RED}{pct}%{RESET}"


def rssi(dbm: int | None) -> str:
    """Format an RSSI value as a dimmed annotation, e.g. ' (-75 dBm)'."""
    return dim(f" ({dbm} dBm)") if dbm is not None else ""


def loss(pct: float) -> str:
    """Colour-code packet loss: green 0%, yellow <25%, red otherwise."""
    if pct == 0:  return f"{GREEN}0% loss{RESET}"
    if pct < 25:  return f"{YELLOW}{pct:.0f}% loss{RESET}"
    return f"{RED}{pct:.0f}% loss{RESET}"


def latency(ms: float | None) -> str:
    """Colour-code round-trip latency: green <30ms, yellow <100ms, red otherwise."""
    if ms is None: return ""
    if ms < 30:    return f"{GREEN}{ms:.0f}ms{RESET}"
    if ms < 100:   return f"{YELLOW}{ms:.0f}ms{RESET}"
    return f"{RED}{ms:.0f}ms{RESET}"


def pad(text: str, width: int) -> str:
    """Left-align text in a field of the given width."""
    return f"{text:<{width}}"
