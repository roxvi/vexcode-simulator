"""Execute both VEXcode projects through the local CAD sensor and motor bridge."""
import math
import random
from package_v5 import projects
import ast
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType, SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


class Bridge:
    def __enter__(self):
        self.process = subprocess.Popen(
            ["node", str(HERE / "v5_bridge.mjs")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, bufsize=1)
        self.pending_ms = 0
        return self

    def __exit__(self, *_):
        self.process.stdin.close()
        self.process.wait(timeout=15)
        self.process.stdout.close()

    def send(self, name, **fields):
        self.process.stdin.write(json.dumps({"command": name, **fields}) + "\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise RuntimeError("CAD bridge closed before replying.")
        response = json.loads(line)
        if "error" in response:
            raise RuntimeError(response["error"])
        return response["result"]

    def call(self, name, **fields):
        if self.pending_ms:
            self.send("tick", ms=self.pending_ms)
            self.pending_ms = 0
        return self.send(name, **fields)


class MemoryCard:
    def __init__(self):
        self.files = {}
        self.corrupt = False

    def is_inserted(self):
        return getattr(self, "inserted", True)

    def exists(self, file):
        return file in self.files

    def filesize(self, file):
        return len(self.files[file])

    def loadfile(self, file):
        return bytearray(self.files[file])

    def savefile(self, file, data):
        self.files[file] = bytes(data[:10] if self.corrupt else data)
        return len(self.files[file])


class TestEnded(Exception):
    """Allows the simulated operator to close the Brain menu."""


def load_program(bridge, script):
    screen = Touchscreen(bridge)
    brain = SimpleNamespace(screen=screen, sdcard=MemoryCard())
    brain.three_wire_port = SimpleNamespace(a="a", b="b", c="c")
    vex = ModuleType("vex")
    vex.Brain = lambda: brain
    vex.FontType = SimpleNamespace(MONO15="MONO15")
    vex.Ports = SimpleNamespace(PORT1=1, PORT2=2, PORT3=3, PORT4=4, PORT5=5)
    for name in ("PERCENT", "MSEC", "DEGREES", "BRAKE", "HOLD", "FORWARD", "REVERSE"):
        setattr(vex, name, name)
    brightness_packets = {"top": [], "side": []}
    power_history = []

    def wait(ms, _unit):
        bridge.pending_ms += ms

    class Motor:
        def __init__(self, port):
            self.axis = {3: "feed", 4: "disk", 5: "outlet"}[port]
            self.speed = 10
            self.offset = 0

        def position(self, _units):
            return bridge.call("position", axis=self.axis) + self.offset

        def set_position(self, value, units):
            self.offset += value - self.position(units)

        def set_velocity(self, speed, _units):
            self.speed = speed

        def spin_to_position(self, value, _units, wait):
            assert wait is False
            bridge.call("move", axis=self.axis, target=value - self.offset, speed=self.speed)

        def stop(self, _mode=None):
            bridge.call("stop", axis=self.axis)

        def spin(self, direction):
            assert self.axis == "outlet"
            sign = 1 if direction == "FORWARD" else -1
            bridge.call("move", axis=self.axis, target=sign * 10000, speed=self.speed)

        def set_max_torque(self, *_):
            pass  # The motion model does not calculate closed-loop PWM torque.

        def set_stopping(self, *_):
            pass

    class Optical:
        def __init__(self, port):
            self.head = {1: "top", 2: "side"}[port]
            self.power = 0

        def set_light_power(self, power, _units):
            self.power = power
            power_history.append((self.head, power))
            bridge.call("power", head=self.head, power=power)

        def read(self):
            return bridge.call("read", head=self.head)

        def brightness(self):
            packet = self.read()
            brightness_packets[self.head].append((self.power, packet["time"]))
            return packet["brightness"]

        def hue(self):
            return self.read()["hue"]

        def is_near_object(self):
            return self.read()["near"]

    class Light:
        def __init__(self, port):
            assert port == "a"

        def brightness(self, _units):
            return bridge.call("read", head="light")["percent"]

    vex.Motor, vex.Motor29 = Motor, Motor
    vex.Optical, vex.Light = Optical, Light
    vex.DigitalOut = lambda port: SimpleNamespace(set=lambda value: None)
    vex.wait = wait
    sys.modules["vex"] = vex
    ns = {}
    tree = ast.parse(script, feature_version=(3, 4))
    launch = tree.body.pop()
    assert isinstance(launch, ast.Expr) and launch.value.func.id == "main"
    exec(compile(tree, "VEXcode project", "exec"), ns)
    ns["test_brain"] = brain
    ns["test_packets"] = brightness_packets
    ns["test_power"] = power_history
    return ns


class Touchscreen:
    """Click actual buttons by their rendered centers, including motor teach screens."""
    def __init__(self, bridge):
        self.bridge = bridge
        self.operator = None
        self.log = []
        self.force_press = False
        self.clear_screen()

    def set_font(self, font):
        assert font == "MONO15"

    def clear_screen(self):
        self.lines = []
        self.actions = []
        self.phase = 0
        self.selection = None

    def draw_rectangle(self, x, y, w, h):
        assert 0 <= x < x + w <= 480 and 0 <= y < y + h <= 240

    def get_string_width(self, text):
        return 10 * len(text)

    def print_at(self, text, x, y):
        assert x >= 0 and x + self.get_string_width(text) <= 480 and 0 < y <= 240, (text, x, y)
        if y > 172:
            self.actions.append(text)
        else:
            self.lines.append(text)
            if len(self.lines) == 1 and self.operator is not None and self.operator.recording:
                self.bridge.call("stage", title=text)

    def pressing(self):
        if self.force_press:
            return True
        if not self.actions or self.phase >= 3:
            return False
        self.phase += 1
        if self.phase != 2:
            return False
        answer = self.operator.decide(self.lines, self.actions)
        assert answer in self.actions, (self.lines, self.actions, answer)
        self.log.append([self.lines[0], answer])
        self.selection = (self.actions.index(answer) + 0.5) * (480 // len(self.actions))
        return True

    def x_position(self):
        return int(self.selection)

    def y_position(self):
        return 205


def physical_result(snapshot):
    if len(snapshot["positions"]) == 0:
        return "empty"
    ball = snapshot["positions"][-1]
    x, y, z = ball["position"]
    exit_info = ball["exit"]
    if exit_info:
        if ball["bin"] == "Steel":
            if snapshot["flap"] and abs(snapshot["flap"]["angle"]) >= 2:
                return "flap still open"
            return "steel bin"
        return ball["bin"] or "missed bore"
    if (abs(x) < 2 and abs(y - 75) < 2 and -100 < z < -98
            and snapshot["flap"] and abs(snapshot["flap"]["angle"]) < 2 and not exit_info):
        return "held"
    return "blocked"


def start(bridge, script, mechanics=None, optics=None):
    ns = load_program(bridge, script)
    config = {"retrofit": True, "hopper": ns["USE_HOPPER"], "exposed": not ns["USE_HOPPER"], "dt": 1 / 1200}
    config.update(mechanics or {})
    ns["source_hash"] = bridge.call("init", mechanics=config, optics=optics or {})
    return ns


def short_state(snapshot):
    return {"time": snapshot["time"], "flap": snapshot["flap"],
            "positions": snapshot["positions"], "result": physical_result(snapshot)}


class Operator:
    """Use only visible positions for catches. Material labels enter at loading only."""
    def __init__(self, bridge, ns, actions, record=False, offsets=None):
        self.bridge = bridge
        self.ns = ns
        self.actions = list(actions)
        self.screen = ns["test_brain"].screen
        self.screen.operator = self
        self.hopper = ns["USE_HOPPER"]
        self.record = record
        self.recording = False
        self.offsets = offsets or [0.0, -0.35, 0.35, -0.6, 0.6, 0.15]
        self.batch = ["Steel", "Clear", "Wood", "Opaque", "Clear", "Steel",
                      "Opaque", "Wood", "Wood", "Opaque", "Steel", "Clear"]
        self.batch_i = 0
        self.stage = None
        self.route = None
        self.loads = []
        self.active = None
        self.events = []
        self.trace = []
        self.halt = False
        self.startup = None

    def decide(self, lines, buttons):
        title = lines[0]
        if title.startswith("FLAP SORTER"):
            if self.startup is None:
                self.startup = list(lines)
            if not self.actions or self.halt:
                raise TestEnded()
            self.stage = self.actions.pop(0)
            return self.stage
        if title.startswith("FLASHLIGHT "):
            self.bridge.call("lamp", on=title.endswith(" ON"))
        if "SET" in buttons:
            return "SET"
        if title == "TRAIN THE LIGHTER MARBLES":
            return "BEGIN"
        if "LOADED" in buttons or "FEED" in buttons:
            if title.startswith("TEST"):
                material, x = title.split()[-1].title(), 0.0
            elif self.stage == "TRAIN":
                role, name, seq = title.split()
                i = int(seq.split("/")[0]) - 1 if role == "TRAIN" else 5
                material, x = name.title(), self.offsets[i]
            else:
                material = self.batch[self.batch_i]
                x = [0.0, 0.25, -0.25, 0.5, -0.5, 0.75][self.batch_i % 6]
                self.batch_i += 1
            self.active = {"phase": self.stage, "expected": material, "offset": x, "title": title}
            self.loads.append(self.active)
            if self.record and self.stage == "SORT":
                self.recording = True
                self.bridge.call("capture", on=True)
            self.bridge.call("place", material=material, hopper=self.hopper, xOffset=x)
        if title == "WHERE IS THE MARBLE?":
            snapshot = self.bridge.call("live")
            result = physical_result(snapshot)
            self.active["load"] = short_state(snapshot)
            if result == "steel bin":
                self.active["cup"] = "Steel"
                self.finish()
                return "STEEL"
            if result == "held":
                return "HELD"
            # An unfilled feeder pocket can index past the outlet. A ball
            # still above the feed wheel is a miss, not a catch or a jam.
            if result == "empty" or (self.hopper and len(snapshot["positions"]) == 1
                    and snapshot["positions"][0]["position"][2] > 20):
                return "EMPTY"
            return "STOP"
        if title.startswith("CHECK THE ") and title.endswith(" CUP"):
            snapshot = self.bridge.call("live")
            self.active["drop"] = short_state(snapshot)
            self.active["cup"] = physical_result(snapshot)
            if self.active["cup"].upper() != title[10:-4]:
                return "MISSING"
            self.finish()
            return "CAUGHT"
        if title in ("STOPPED", "TRAINING OVERLAP", "BATCH COMPLETE", "BATCH STOPPED",
                     "TRAINING READY", "PATH CHECKED", "TRAIN FIRST", "SETUP FIRST"):
            self.events.append(list(lines))
            if title in ("STOPPED", "TRAINING OVERLAP"):
                self.halt = True
        return buttons[0]

    def finish(self):
        print(self.active["title"], self.active["cup"],file=sys.stderr,flush=True)
        if self.recording:
            frames = self.bridge.call("capture", on=False)
            self.trace.append({"run": self.active, "frames": frames})
            self.recording = False
        if self.stage != "SORT":
            self.bridge.call("clear")
        else:
            bins = [ball["bin"] for ball in self.bridge.call("live")["positions"]]
            self.active["allBins"] = bins
            assert bins == self.batch[:self.batch_i], (bins, self.batch_i, self.bridge.call("live")["positions"])

    def run(self):
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                self.ns["main"]()
        except TestEnded:
            pass
        snapshot = self.bridge.call("live")
        assert snapshot["power"] == {"top": 0, "side": 0}
        return {"startup": self.startup, "actions": self.screen.log, "events": self.events, "loads": self.loads,
                "log": output.getvalue().splitlines(), "final": short_state(snapshot)}


def run_device(bridge, hand, actions, **kwargs):
    path, content = list(projects())[int(hand)]
    source = json.loads(path.read_text())["textContent"]
    assert source == content
    ns = start(bridge, source, kwargs.pop("mechanics", None), kwargs.pop("optics", None))
    op = Operator(bridge, ns, actions, **kwargs)
    result = op.run()
    return result, op, ns


def record_for(ns):
    store = ns["TrainingStore"](ns["test_brain"].sdcard)
    record, message = store.load()
    assert record is not None, message
    return record


def reboot_test(bridge, script, prior):
    # Power cycle with no retained Python state. Only the card contents survive.
    files = dict(prior["test_brain"].sdcard.files)
    ns = start(bridge, script)
    ns["test_brain"].sdcard.files = files.copy()
    operator = Operator(bridge, ns, ["SORT", "SETUP", "SORT"])
    # Unbalanced batch to catch accidental assumptions of three per type.
    operator.batch = ["Clear", "Steel", "Steel", "Wood", "Steel", "Opaque",
                      "Clear", "Steel", "Wood", "Steel", "Steel", "Steel"]
    run = operator.run()
    assert run["startup"][-1] == "Loaded " + ns["FILES"][0]
    assert ns["test_brain"].sdcard.files == files
    assert run["events"][0][0] == "SETUP FIRST" and run["events"][-1][0] == "BATCH COMPLETE"
    assert run["events"][-1][2:4] == ["Steel 7     Clear 2", "Wood 2      Opaque 1"]
    batch = [r for r in run["loads"] if r["phase"] == "SORT"]
    assert [r["cup"] for r in batch] == operator.batch
    assert not any(r["phase"] == "TRAIN" for r in run["loads"])
    return {"startup": run["startup"], "events": run["events"],
            "retrained": False, "card_preserved": True, "batch": batch}


def card_checks(ns, record):
    card = ns["test_brain"].sdcard
    store = ns["TrainingStore"](card)
    card.files = {}
    assert store.save(record) == "Saved " + ns["FILES"][0]
    prior = dict(card.files)
    assert store.save(record) == "Saved " + ns["FILES"][1]
    card.corrupt = True
    assert store.save(record).startswith("Save failed")
    assert store.load()[1].endswith(ns["FILES"][1])
    card.corrupt = False
    # Bad checksums, invalid bytes, old format and another feed mode are refused.
    corrupt = bytearray(card.files[ns["FILES"][1]])
    corrupt[10] ^= 1
    assert ns["parse_record"](corrupt) is None
    card.files = {ns["FILES"][0]: bytes([255, 255, 0])}
    assert store.load()[0] is None
    card.files = prior
    card.inserted = False
    assert store.load()[0] is None and store.save(record).startswith("No microSD")
    card.inserted = True
    assert store.load()[0] is not None
    return {"slots": ns["FILES"], "interrupted_write": "recovered previous valid file",
            "invalid_bytes": "rejected", "removed_card": "handled", "checksum": "rejected altered data"}


def logic_checks(ns, record):
    # Use measured simulation windows for an independent counting/fault fixture.
    pairs = dict(record[2])
    messages = []
    queue = [("EMPTY", None)] + [("STEEL", None), ("HELD", "Clear"), ("HELD", "Wood"),
                                ("HELD", "Opaque")] * 3
    state = {"samples": 0, "delivered": [], "attempts": 0}

    def load():
        state["attempts"] += 1
        route, state["label"] = queue.pop(0)
        return route

    def scan():
        state["samples"] += 1
        return pairs[state["label"]]

    class UI:
        def select(self, actions, *lines):
            return actions[0]

        def note(self, *lines):
            messages.append(lines)

    machine = SimpleNamespace(ui=UI(), ref=record[0], brain=ns["test_brain"], disk=object(),
                              stations=[0, 1, 2, 3], move=lambda *_: None, load_result=load,
                              scan=scan, deliver=state["delivered"].append, scan_empty=lambda: pairs["Empty"])
    app = ns["Sorter"](machine)
    app.training = record
    with contextlib.redirect_stdout(io.StringIO()):
        app.sort()
    assert not queue and state["attempts"] == 13 and state["samples"] == 9
    assert len(state["delivered"]) == 9 and "Steel" not in state["delivered"]
    assert messages[-1][0] == "BATCH COMPLETE" and messages[-1][1] == "12 of 12 confirmed"
    assert messages[-1][2] == "Steel 3     Clear 3"
    queue.extend([("EMPTY", None)] * 4)
    try:
        app.sort()
        raise AssertionError("Repeated empty attempts must stop")
    except ns["Fault"] as error:
        assert "Four misses" in str(error) and sum(app.counts.values()) == 0
    queue.append(("HELD", "Empty"))
    try:
        app.sort()
        raise AssertionError("An empty reading cannot mean steel")
    except ns["Fault"] as error:
        assert "vanished" in str(error) and sum(app.counts.values()) == 0

    def jam(*_):
        raise ns["Fault"]("Stalled fixture")

    machine.move = jam
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            app.collect("Wood")
        raise AssertionError("Return stall fixture did not fire")
    except ns["Fault"]:
        assert app.counts["Wood"] == 1
    machine.deliver = jam
    try:
        app.collect("Clear")
        raise AssertionError("Drop failure fixture did not fire")
    except ns["Fault"]:
        assert app.counts["Clear"] == 0
    # No disambiguation by training order and no silent contradictory samples.
    model = record[3]
    assert model.predict((pairs["Wood"][0], pairs["Opaque"][1])) == "Spare"
    assert model.predict((pairs["Clear"][0], (float("nan"),) + pairs["Clear"][1][1:])) == "Spare"
    duplicated = [(label, pairs["Wood"] if label == "Opaque" else pair) for label, pair in record[1]]
    _, errors = ns["validate"](duplicated, record[2])
    assert "Wood" in errors and "Opaque" in errors
    return {"attempts": 13, "counted": 12, "steel": 3, "optical_scans": 9,
            "four_misses": "stopped, zero credited", "missing_held_ball": "stopped, zero credited",
            "missing_catch": "zero credited", "stall_after_catch": "confirmed catch preserved",
            "disagreeing_windows": "spare", "overlap": errors}


def perturbation_checks(ns, record, seed=3712, sample_count=500):
    # Reproducible sensitivity test, not a measured error distribution.
    rng = random.Random(seed)
    model = record[3]
    report = {}
    for name, gain_range, noise, angle in (("mild", .10, .005, 4), ("stress", .35, .023, 25)):
        counts = {}
        for label, pair in record[2]:
            confusion = {}
            for _ in range(sample_count):
                gain = rng.uniform(1 - gain_range, 1 + gain_range)
                shift = math.radians(rng.uniform(-angle, angle))
                trial = []
                for row in pair:
                    v = list(row)
                    v[0] += rng.uniform(-noise * 2, noise * 2)
                    for head in (1, 6):
                        for j in (head, head + 1):
                            v[j] = max(0, min(1, row[j] * gain + rng.uniform(-noise, noise)))
                        a = math.atan2(row[head + 3], row[head + 2]) + shift
                        strength = min(1.0, v[head + 1] / .14)
                        v[head + 2] = math.cos(a) * strength
                        v[head + 3] = math.sin(a) * strength
                    trial.append(tuple(v))
                outcome = model.predict(trial)
                confusion[outcome] = confusion.get(outcome, 0) + 1
            counts[label] = confusion
            assert set(confusion) <= {label, "Spare"}, (label, name, seed, confusion)
            if name == "mild":
                assert confusion.get(label) == sample_count, (label, seed, confusion)
            else:
                assert confusion.get(label, 0) > 0, (label, seed, confusion)
        report[name] = {"seed": seed, "per_label": sample_count, "gain_range": gain_range, "brightness_noise": noise,
                        "hue_shift_deg": angle, "decisions": counts}
    return report


def verify_packets(ns):
    result = {}
    for name, reads in ns["test_packets"].items():
        high = [time for level, time in reads if level == ns["HIGH_LED"]]
        assert len(high) % 3 == 0 and high
        windows = [len(set(high[i:i + 3])) for i in range(0, len(high), 3)]
        assert min(windows) == 3
        result[name] = {"windows": len(windows), "minimum_distinct_packets": min(windows)}
    return result


def write_replay(trace):
    # Keep the readings actually delivered to the Brain, including the gap
    # before it samples and steel cycles that never switch on either head.
    replay = []
    for i, item in enumerate(trace):
        run, raw = item["run"], item["frames"]
        assert raw and all(len(f["balls"]) == i+1 for f in raw)
        start_time = raw[0]["time"]
        checkpoint = run.get("drop", run["load"])["positions"][-1]
        peak = run["load"]["flap"]["peak"]
        batch = {"index": i + 1, "expected": run["expected"], "cup": run["cup"],
                 "exit": checkpoint["exit"]["hole"], "massG": checkpoint["massG"],
                 "peak": peak, "offset": run["offset"], "frames": []}
        for f in raw:
            ball = f["balls"][0]
            sensor = f["readings"]
            readings = {}
            for key, view in sensor.items():
                readings[key] = {k: v for k, v in view.items() if k in ("percent", "brightness", "hue", "near")}
            batch["frames"].append({"time": round(f["time"] - start_time, 5), "stage": f["stage"],
                                    "angles": f["angles"], "flap": {"angle": f["flap"]["angle"]},
                                    "balls": f["balls"], "power": f["power"], "readings": readings})
        replay.append(batch)
    assert len(replay) == 12
    (HERE / "brain-replay.json").write_text(json.dumps(replay, separators=(",", ":")) + "\n")


def fault_cases(bridge, script, hand):
    result = {}
    for key, optics in (("lamp", {"beamSpan": 3}), ("motor", {})):
        ns = start(bridge, script, optics=optics)
        if key == "motor":
            bridge.call("stall", axis="disk")
        op = Operator(bridge, ns, ["SETUP"])
        run = op.run()
        error = run["events"][0]
        assert error[0] == "STOPPED" and ("Weak beam" if key == "lamp" else "stalled") in error[1]
        result[key] = error[1]
    if hand:
        # The same stiff hinge wedges a low-energy drop but kicks the higher
        # one sideways. Neither can be confirmed as a successful steel catch.
        for exposed, expected in ((False, "blocked"), (True, "missed bore")):
            ns = start(bridge, script, {"thresholdG": 10, "exposed": exposed})
            run = Operator(bridge, ns, ["SETUP"]).run()
            assert run["events"][0][0] == "STOPPED", run["events"]
            assert run["loads"][0]["load"]["result"] == expected, run["loads"][0]
            assert not any(line.startswith("CAUGHT") for line in run["log"])
            result["stiff_high_drop" if exposed else "stiff_low_drop"] = run["loads"][0]
        ns = start(bridge, script, {"flap": False})
        run = Operator(bridge, ns, ["SETUP"]).run()
        assert run["events"][0][:2] == ["STOPPED", "Opaque fell through. Check flap."]
        result["no_flap"] = run["events"][0]
    return result


def main():
    report = {}
    with Bridge() as bridge:
        for i, (path, script) in enumerate(projects()):
            hand = bool(i)
            run, op, ns = run_device(bridge, hand, ["SETUP", "TRAIN", "SORT"], record=hand)
            print(path.name, run["events"], run["loads"][-1:] if run["events"][-1][0]!="BATCH COMPLETE" else "", flush=True)
            if hand:
                batch = [r for r in run["loads"] if r["phase"] == "SORT"]
                assert len(batch) == 12 and run["events"][-1][0] == "BATCH COMPLETE", run["events"]
                assert all(r["cup"] == r["expected"] for r in batch)
                for item in batch:
                    steel = item["expected"] == "Steel"
                    assert (item["load"]["result"] == "steel bin") == steel
                    if steel:
                        assert "drop" not in item
                    else:
                        ball = item["drop"]["positions"][-1]
                        assert item["drop"]["result"] == item["expected"] and "optical" in ball["stations"]
                write_replay(op.trace)
                run["packets"] = verify_packets(ns)
                record = record_for(ns)
                run["perturbations"] = perturbation_checks(ns, record)
                run["fresh_perturbations"] = perturbation_checks(ns, record, seed=18049, sample_count=2000)
                (HERE / "retest-card.json").write_text(json.dumps({k:v.decode() for k,v in ns["test_brain"].sdcard.files.items()}))
                run["step"]=ns["source_hash"]
                report[path.name]=run
                (HERE / "v5-results.json").write_text(json.dumps(report, indent=2)+"\n")
                run["reboot"] = reboot_test(bridge, script, ns)
                print("Reloaded without retraining", run["reboot"]["events"][-1], flush=True)
                run["card"] = card_checks(ns, record)
                run["fixtures"] = logic_checks(ns, record)
                print("KNN sensitivity", run["perturbations"], flush=True)
            else:
                assert run["events"][-1][0] == "STOPPED" and len(run["loads"]) == 1
                point = run["loads"][0]["load"]["positions"][0]
                assert "ramp_mount" in point["contacts"] and not point["exit"]
                assert not any(line.startswith("CAUGHT") for line in run["log"])
            run["faults"] = fault_cases(bridge, script, hand)
            run["step"] = ns["source_hash"]
            report[path.name] = run
        # Counting and SD behavior must also work with the hopper constants.
        # Use the hand fixture's examples, not a hand-mode CSV on the Brain.
        _, script = list(projects())[0]
        hopper = load_program(bridge, script)
        assert hopper["parse_record"](ns["serialize"](record, 1)) is None
        hopper_report = report["Marble_Sorter.v5python"]
        hopper_report["card_fixture"] = card_checks(hopper, record)
        hopper_report["logic_fixture"] = logic_checks(hopper, record)
    (HERE / "v5-results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("Both projects passed their firmware assertions. See v5-results.json for physical failures.")


if __name__ == "__main__":
    main()
