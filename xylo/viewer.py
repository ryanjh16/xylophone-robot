"""Write a self-contained top and side preview from the actual servo trajectory."""

import json
from pathlib import Path

from .audio import fundamental


def write_viewer(path, rig, targets, plan, synthetic=False):
    frequencies = {}
    for note, item in rig.bars.items():
        try:
            frequencies[note] = item.get("measured_hz") or fundamental(note)
        except ValueError:
            pass
    data = {
        "arm": rig.arm,
        "servos": rig.data["servos"],
        "targets": targets,
        "plan": plan,
        "synthetic": synthetic,
        "frequencies": frequencies,
    }
    html = Path(__file__).with_name("preview-template.html").read_text(encoding="utf-8")
    payload = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    Path(path).write_text(html.replace("__PLAN_DATA__", payload), encoding="utf-8")
