"""Read workflow source with timing wrappers removed for ordering checks."""
import re
from pathlib import Path


def workflow_source():
    source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
    return re.sub(r'timed_ui_call\(\s*"[^"]+",\s*(\w+),\s*', r'\1(', source)
