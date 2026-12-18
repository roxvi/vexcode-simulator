"""Optional second runtime. Run unmodified VEXcode source on desktop MicroPython.

Usage: python3 simulation/run_micropython.py /path/to/micropython
The interpreter must include ujson and math. Device calls use the local CAD engine.
"""
import argparse
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import tempfile

from package_v5 import projects
from test_v5 import Bridge, HERE, Operator, TestEnded, short_state, start


def run(interpreter, path, source, bridge, hand, card, reboot=False):
    ns = start(bridge, source)
    operator = Operator(bridge, ns, ["SETUP", "SORT"] if reboot else ["SETUP", "TRAIN", "SORT"])
    if reboot:
        operator.batch = ["Steel", "Opaque", "Clear", "Steel", "Wood", "Clear",
                          "Steel", "Opaque", "Clear", "Steel", "Steel", "Wood"]
    brain = ns["test_brain"]
    brain.sdcard.files = card
    vex = sys.modules["vex"]
    devices = {"screen": brain.screen, "card": brain.sdcard, "timer": vex,
               "port1": vex.Optical(1), "port2": vex.Optical(2), "port4": vex.Motor(4),
               "porta": vex.Light("a"), "portb": vex.DigitalOut("b"), "port5": vex.Motor(5)}
    if not hand:
        devices["port3"] = vex.Motor(3)
    logs = []
    with tempfile.TemporaryDirectory() as d:
        copyfile(HERE / "micropython_vex.py", Path(d) / "vex.py")
        (Path(d) / "main.py").write_text(source)
        with subprocess.Popen([str(interpreter), "main.py"], cwd=d,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              text=True, bufsize=1) as proc:
            try:
                for raw in proc.stdout:
                    if not raw.startswith("@V5@"):
                        logs.append(raw.strip())
                        continue
                    device, method, args = json.loads(raw[4:])
                    if device == "card" and method == "savefile":
                        args[1] = args[1].encode()
                    try:
                        result = getattr(devices[device], method)(*args)
                        if isinstance(result, bytearray):
                            result = result.decode()
                        answer = json.dumps(result)
                    except TestEnded:
                        answer = "QUIT"
                    proc.stdin.write(answer + "\n")
                    proc.stdin.flush()
                if proc.wait(timeout=10):
                    raise RuntimeError("MicroPython failed in " + path.name + " " + str(logs[-3:]))
            finally:
                if proc.poll() is None:
                    proc.terminate()
    assert operator.events, "No screen results"
    last = operator.events[-1]
    if hand:
        assert last[0] == "BATCH COMPLETE" and last[1] == "12 of 12 confirmed", operator.events
        assert all(r["cup"] == r["expected"] for r in operator.loads if r["phase"] == "SORT")
        if reboot:
            assert operator.startup[-1] == "Loaded " + ns["FILES"][0]
            assert not any(t[0] == "TRAINING READY" for t in operator.events)
        else:
            assert any(t[0] == "TRAINING READY" and t[1].startswith("Saved ") for t in operator.events)
    else:
        assert last[0] == "STOPPED" and not any(line.startswith("CAUGHT") for line in logs)
    return {"startup": operator.startup, "events": operator.events, "loads": operator.loads,
            "final": short_state(bridge.call("live")), "step": ns["source_hash"],
            "files": list(brain.sdcard.files), "log": logs}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("interpreter", type=Path)
    cli.add_argument("--reload", type=Path, help="Use the mock SD card from the desktop test for a cross-runtime batch")
    args = cli.parse_args()
    executable = args.interpreter.resolve()
    version = subprocess.check_output([str(executable), "-c", "import sys;print(sys.implementation)"], text=True).strip()
    report = {"runtime": version, "device_interface": "local simulated V5 API"}
    with Bridge() as bridge:
        if args.reload:
            card={k:v.encode() for k,v in json.loads(args.reload.read_text()).items()}
            prior=dict(card)
            path, expected=list(projects())[1]
            source=json.loads(path.read_text())["textContent"]
            assert source==expected
            report["reboot"]=run(executable,path,source,bridge,True,card,reboot=True)
            assert prior==card
            print("Desktop calibration loaded by MicroPython",report["reboot"]["events"],flush=True)
            (HERE / "cross-runtime-results.json").write_text(json.dumps(report,indent=2)+"\n")
            return
        for i, (path, expected) in enumerate(projects()):
            source = json.loads(path.read_text())["textContent"]
            assert source == expected
            card = {}
            report[path.name] = run(executable, path, source, bridge, bool(i), card)
            print(path.name, report[path.name]["events"], flush=True)
            if i:
                prior = dict(card)
                report["reboot"] = run(executable, path, source, bridge, True, card, reboot=True)
                assert prior == card
                print("Fresh MicroPython process", report["reboot"]["events"], flush=True)
    (HERE / "micropython-results.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
