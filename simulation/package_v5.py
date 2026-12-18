"""Build both VEXcode V5 projects from the single editable Brain source."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
METADATA = {
    "mode": "Text", "hardwareTarget": "brain", "textLanguage": "python",
    "robotConfig": [], "slot": 0, "platform": "V5", "sdkVersion": "20240802.15.00.00",
    "appVersion": "4.0.12", "minVersion": "3.1.0", "fileFormat": "2.0.0",
    "targetBrainGen": "First", "v5Sounds": [], "v5SoundsEnabled": False, "target": "Physical",
}


def projects():
    source = (ROOT / "Marble_Sorter.py").read_text()
    assert source.count("USE_HOPPER = True") == 1
    for hand in (False, True):
        name = "Marble_Sorter_No_Funnel" if hand else "Marble_Sorter"
        content = source.replace("USE_HOPPER = True", "USE_HOPPER = False") if hand else source
        yield ROOT / (name + ".v5python"), content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mpy-cross", help="Optional path to a MicroPython cross-compiler")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as work:
        for path, content in projects():
            compile(content, path.name, "exec")
            if args.mpy_cross:
                source = Path(work) / (path.stem + ".py")
                source.write_text(content)
                subprocess.run([args.mpy_cross, "-msmall-int-bits=31", str(source)], check=True)
            path.write_text(json.dumps(dict(METADATA, textContent=content), separators=(",", ":")) + "\n")
            print(path.name, len(content), "characters")


if __name__ == "__main__":
    main()
