"""Load settings from the .env file next to this script into os.environ.

Format: one NAME=value per line. Lines starting with # are comments. Values may be
wrapped in "double" or 'single' quotes; an unquoted value ends at " #" (a comment).

A value set in .env wins over the same variable set in Windows or the shell, so .env
is the one place to manage settings. A blank value (NAME=) is skipped, so the system
value, if any, still applies.
"""
import os
import re
from pathlib import Path

ENV_PATH = Path(__file__).parent / ".env"
_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def parse(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            print(f".env line {n} ignored (expected NAME=value): {line[:40]}")
            continue
        name, val = m.group(1), m.group(2)
        if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
            val = val[1:-1]
        elif len(val) >= 2 and val[0] in "\"'":
            q = val[0]
            end = val.find(q, 1)
            val = val[1:end] if end > 0 else val[1:]
        else:
            val = re.split(r"\s+#", val, maxsplit=1)[0].strip()
        values[name] = val
    return values


def load(path: Path = ENV_PATH, verbose: bool = False) -> list[str]:
    """Apply .env to os.environ. Returns the names that were set from the file."""
    if not path.exists():
        return []
    try:
        text = path.read_text(encoding="utf-8-sig")   # -sig: Notepad may add a BOM
    except (OSError, UnicodeDecodeError) as e:
        print(f"Could not read {path.name}: {e}")
        return []
    applied = []
    for name, val in parse(text).items():
        if val == "":
            continue
        old = os.environ.get(name)
        if verbose and old not in (None, "", val):
            print(f"Note: {name} is also set in your system environment; using the value from .env.")
        os.environ[name] = val
        applied.append(name)
    return applied
