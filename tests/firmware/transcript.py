"""Print the real host's protocol messages for the native firmware replay."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from xylo.rig import Rig, read_json
from xylo.transport import transfer


class Recorder:
    def write(self, packet):
        self.last = packet.decode("ascii").strip()
        print(self.last)

    def readline(self):
        return b"RUNNING\n" if self.last == "RUN" else b"OK\n"


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    config = read_json(root / "config/example.json")
    config.update(rig_id="native-test", hardware_calibrated=True)
    plan = read_json(root / "examples/demo/trajectory.json")
    plan["rig_id"] = "native-test"
    transfer(Recorder(), Rig(config), plan)
