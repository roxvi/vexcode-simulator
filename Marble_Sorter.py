# VEX V5 | 12 x 1/2 inch marbles | passive steel flap
# One load per cycle. The flap has no switch. Only a person can confirm its bin.
from vex import *
import math

USE_HOPPER = True
TOP_PORT = Ports.PORT1
SIDE_PORT = Ports.PORT2
FEED_PORT = Ports.PORT3
DISK_PORT = Ports.PORT4
FLASHLIGHT_PORT_B = True       # VEX flashlight on B power pins, physical switch
TRAY_PORT = Ports.PORT5       # Encoder-equipped Smart Motor, positive moves toward +Y
TRAY_PITCH = 100.0             # 20 mm pocket spacing at 72 mm per motor turn
FEED_INDEX = 90.0              # change sign for a reversed feeder
QUARTER = 90.0 * 20.0 / 33.0   # encoder degrees per inspection disk quarter
DISK_SPEED = 10
FEED_SPEED = 10
SETTLE_MS = 1100               # wait for impact, swing, return and bin arrival
SAMPLE_MS = 130
LOW_LED = 25
HIGH_LED = 65
MIN_SPAN = 8.0
REPEATS = 5
BATCH = 12
EMPTY = "Empty"
STEEL = "Steel"
SPARE = "Spare"
OPTICAL_LABELS = ("Clear", "Wood", "Opaque")
LABELS = (EMPTY,) + OPTICAL_LABELS
CUPS = OPTICAL_LABELS + (STEEL,)
TRAY_STEPS = {"Clear": 1, "Wood": 0, "Opaque": -1}
MODE = "Hopper" if USE_HOPPER else "Hand load"


class Fault(Exception):
    pass


class Halt(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Fault(reason)


class Panel:
    def __init__(self, screen):
        self.screen = screen
        self.screen.set_font(FontType.MONO15)

    def show(self, *lines):
        s = self.screen
        s.clear_screen()
        for row, line in enumerate(lines):
            s.print_at(str(line), x=9, y=24 + 27 * row)

    def select(self, actions, *lines):
        self.show(*lines)
        s = self.screen
        width = 480 // len(actions)
        for i, name in enumerate(actions):
            x = i * width
            s.draw_rectangle(x + 3, 172, width - 6, 62)
            s.print_at(name, x=x + (width - s.get_string_width(name)) // 2, y=209)
        while True:
            while s.pressing():
                wait(15, MSEC)
            while not s.pressing():
                wait(15, MSEC)
            x, y = s.x_position(), s.y_position()
            while s.pressing():
                wait(15, MSEC)
            i = x // width
            if 0 <= i < len(actions) and 172 <= y < 234 and 3 <= x % width < width - 3:
                action = actions[i]
                if action == "STOP":
                    raise Halt("Stopped by operator.")
                return action

    def note(self, *lines):
        self.select(("OK",), *lines)

    def delay(self, duration):
        # Every motor move, light exposure and settling wait is interruptible.
        while duration > 0:
            if self.screen.pressing():
                raise Halt("Screen pressed during motion or scan.")
            step = min(duration, 10)
            wait(step, MSEC)
            duration -= step


def middle(a):
    return sorted(a)[len(a) // 2]


def percent(n):
    require(0 <= n <= 100, "Brightness is outside 0 to 100%.")
    return n


def good_light(ref):
    return (len(ref) == 2 and 0 <= ref[0] <= 100 and 0 <= ref[1] <= 100
            and abs(ref[1] - ref[0]) >= MIN_SPAN)


class Machine:
    def __init__(self):
        self.brain = Brain()
        self.ui = Panel(self.brain.screen)
        self.top = Optical(TOP_PORT)
        self.side = Optical(SIDE_PORT)
        ports = self.brain.three_wire_port
        self.cell = Light(ports.a)
        self.lamp = DigitalOut(ports.b) if FLASHLIGHT_PORT_B else None
        self.tray = Motor(TRAY_PORT)
        self.tray_zero = None
        self.disk = Motor(DISK_PORT)
        self.feeder = Motor(FEED_PORT) if USE_HOPPER else None
        self.motors = [self.disk, self.tray]
        if self.feeder is not None:
            self.motors.append(self.feeder)
        self.stations = None
        self.ref = None
        self.feed_target = 0.0

    def start(self):
        if self.lamp is not None:
            self.lamp.set(False)  # Digital Out Low. The lamp's switch controls light.
        for m in self.motors:
            m.set_velocity(DISK_SPEED if m is self.disk else FEED_SPEED, PERCENT)
            m.set_max_torque(30, PERCENT)
            m.set_stopping(HOLD)
        self.stop()

    def stop(self):
        for m in self.motors:
            m.stop(BRAKE)
        for sensor in (self.top, self.side):
            sensor.set_light_power(0, PERCENT)

    def move(self, motor, target):
        name = "Disk" if motor is self.disk else ("Tray" if motor is self.tray else "Feeder")
        pos = motor.position(DEGREES)
        require(-100000 < pos < 100000, name + " encoder fault.")
        if abs(pos - target) <= 0.40:
            return
        self.ui.delay(10)
        motor.spin_to_position(target, DEGREES, wait=False)
        settled = 0
        stalled = 0
        mark = pos
        for _ in range(200):
            self.ui.delay(20)
            pos = motor.position(DEGREES)
            require(-100000 < pos < 100000, name + " encoder fault.")
            if abs(pos - target) <= 0.40:
                settled += 1
                if settled == 3:
                    motor.stop(HOLD)
                    return
            else:
                settled = 0
            if abs(pos - mark) >= 0.25:
                stalled = 0
                mark = pos
            else:
                stalled += 1
            if stalled >= 30:
                break
        motor.stop(BRAKE)
        raise Fault(name + " stalled or missed its position.")

    def teach(self, motor, name, detail, anchor, travel):
        step = 10.0
        while True:
            pos = motor.position(DEGREES)
            action = self.ui.select(("-", "+", "STEP", "SET", "STOP"), name, detail,
                                    "Encoder %.1f deg    Jog %.1f" % (pos, step))
            if action == "SET":
                return pos
            if action == "STEP":
                step = 1.0 if step == 10 else 10.0
            else:
                target = pos + (step if action == "+" else -step)
                if abs(target - anchor) <= travel:
                    self.move(motor, target)

    def set_outlet(self, cup):
        require(cup in TRAY_STEPS and self.tray_zero is not None, "Check tray alignment and label.")
        target = self.tray_zero + TRAY_STEPS[cup] * TRAY_PITCH
        self.ui.show("POSITION  |  " + cup.upper(), "Keep clear of the sliding tray.")
        self.move(self.tray, target)
        self.ui.delay(150)
        require(abs(self.tray.position(DEGREES) - target) <= 0.4, "Tray moved. Release canceled.")

    def beam(self):
        samples = []
        for _ in range(5):
            samples.append(percent(self.cell.brightness(PERCENT)))
            self.ui.delay(32)
        return middle(samples)

    def reference(self):
        levels = []
        for state in ("OFF", "ON"):
            self.ui.select(("READ", "STOP"), "FLASHLIGHT " + state,
                           "Empty the inspection disk.",
                           "Switch the flashlight " + state + ".",
                           "Leave it on after the ON reading.")
            self.ui.delay(270)
            levels.append(self.beam())
        require(good_light(levels), "Weak beam %.0f%% to %.0f%%. Check A/B." % tuple(levels))
        return tuple(levels)

    def align(self):
        self.stations = None
        self.ref = None
        self.ui.select(("BEGIN", "STOP"), "ALIGN  |  " + MODE, "Clear the entire path and bins.",
                       "Use STEP for 10 or 1 degree jogs.", "Tap the screen during motion to stop.")
        if self.feeder is not None:
            self.teach(self.feeder, "FEED PARK", "Cover the outlet with a solid web.",
                       self.feeder.position(DEGREES), 110)
            self.feeder.set_position(0, DEGREES)
            self.feed_target = 0.0
        self.tray_zero = self.teach(self.tray, "TRAY CENTER", "Center WOOD under the right drop.",
                                    self.tray.position(DEGREES), TRAY_PITCH + 8)
        disk = self.disk
        load = self.teach(disk, "LOAD", "Center the pocket over the flap.",
                          disk.position(DEGREES), 220)
        # Nominal direction in the submitted assembly. The operator can jog
        # across LOAD to the opposite quarter if the motor is reversed.
        self.ui.show("LIGHT", "Moving to the nominal beam position.")
        self.move(disk, load - QUARTER)
        beam = self.teach(disk, "LIGHT", "Center it on the flashlight.", load, 70)
        step = QUARTER if beam > load else -QUARTER
        require(abs(beam - load - step) < 8, "LIGHT should be one quarter from LOAD.")
        ref = self.reference()
        positions = [load, beam]
        for i, name, detail in ((2, "OPTICAL", "Face the Optical Sensors."),
                                (3, "DROP", "Center over the right outlet.")):
            target = load + i * step
            self.move(disk, target)
            positions.append(self.teach(disk, name, detail, target, 10))
        self.move(disk, load)
        self.stations = positions
        self.ref = ref

    def index_one(self):
        self.move(self.disk, self.stations[0])
        if self.feeder is not None:
            self.feed_target += FEED_INDEX
            self.move(self.feeder, self.feed_target)
        self.ui.show("WAIT FOR THE FLAP", "Watch the rear bin and the pocket.",
                     "Wait for the flap to close.", "Tap during motion to stop.")
        self.ui.delay(SETTLE_MS)

    def load_result(self):
        # The operator is the only evidence that the unsensed flap dropped steel.
        # No classifier prediction or absent light reading enters this branch.
        self.index_one()
        return self.ui.select(("STEEL", "HELD", "EMPTY", "STOP"), "WHERE IS THE MARBLE?",
                              "STEEL = caught in rear bin, flap closed",
                              "HELD = one marble on the closed flap",
                              "EMPTY = no feed and path is clear",
                              "STOP = jam, double feed or wrong bin")

    def head_read(self, sensor, with_hue):
        brightness = []
        x, y, near = 0.0, 0.0, 0.0
        for i in range(3):
            if i:
                self.ui.delay(SAMPLE_MS)
            brightness.append(percent(sensor.brightness()))
            if with_hue:
                angle = sensor.hue()
                if 0 <= angle <= 360:
                    radians = angle * math.pi / 180.0
                    x += math.cos(radians)
                    y += math.sin(radians)
                if sensor.is_near_object():
                    near += 1
        return middle(brightness), x / 3, y / 3, near / 3

    def illuminate(self, sensor):
        # Two independent low/high windows. Illuminate just one head at a time.
        windows = []
        try:
            sensor.set_light_power(0, PERCENT)
            self.ui.delay(160)
            dark = self.head_read(sensor, False)[0]
            for _ in range(2):
                sensor.set_light_power(LOW_LED, PERCENT)
                self.ui.delay(160)
                low = self.head_read(sensor, False)[0]
                sensor.set_light_power(HIGH_LED, PERCENT)
                self.ui.delay(160)
                high, x, y, near = self.head_read(sensor, True)
                gain = max(0, high - dark)
                strength = min(1.0, gain / 14.0)
                windows.append((max(0, low - dark) / 100, gain / 100,
                                x * strength, y * strength, near))
        finally:
            sensor.set_light_power(0, PERCENT)
        return windows

    def scan(self):
        self.ui.show("LIGHT STATION", "Reading transmission. Tap to stop.")
        self.move(self.disk, self.stations[1])
        self.ui.delay(240)
        dark, lit = self.ref
        beam = [(self.beam() - dark) / (lit - dark) for _ in range(2)]
        self.ui.show("OPTICAL STATION", "Reading top and side. Tap to stop.")
        self.move(self.disk, self.stations[2])
        self.ui.delay(180)
        top = self.illuminate(self.top)
        side = self.illuminate(self.side)
        pair = tuple((beam[i],) + top[i] + side[i] for i in range(2))
        require(valid_pair(pair), "Sensor outside its valid range.")
        return pair

    def scan_empty(self):
        pair = self.scan()
        self.move(self.disk, self.stations[0])
        return pair

    def deliver(self, cup):
        self.set_outlet(cup)
        self.ui.show("RELEASE  |  " + cup.upper(), "Watch the exit. Tap to stop.")
        self.move(self.disk, self.stations[3])
        self.ui.delay(950)
        action = self.ui.select(("CAUGHT", "MISSING", "STOP"), "CHECK THE " + cup.upper() + " CUP",
                                "Confirm the marked bin. Empty if full.",
                                "MISSING stops motion for inspection.")
        require(action == "CAUGHT", "Check disk pocket and lower plate.")


# One neighbor per physical placement. Training, diagnostics and saved CSVs all
# use the same two acquisition windows. Steel has no row in this optical model.
FIELDS = ("beam", "top_low", "top_high", "top_cos", "top_sin", "top_near",
          "side_low", "side_high", "side_cos", "side_sin", "side_near")
BOUNDS = ((-12.5, 12.5),) + ((0, 1), (0, 1), (-1, 1), (-1, 1), (0, 1)) * 2
FLOOR = (0.12,) + (0.035, 0.045, 0.17, 0.17, 0.45) * 2
WEIGHT = (0.30,) + (0.05, 0.12, 0.075, 0.075, 0.03) * 2


def valid_pair(pair):
    if len(pair) != 2:
        return False
    for row in pair:
        if len(row) != len(FIELDS):
            return False
        for value, limits in zip(row, BOUNDS):
            if not limits[0] <= value <= limits[1]:
                return False
    return True


def center(pair):
    return tuple((a + b) * 0.5 for a, b in zip(pair[0], pair[1]))


class Neighbors:
    def __init__(self, rows):
        self.samples = [(label, center(pair)) for label, pair in rows]
        groups = {}
        for label in LABELS:
            group = [v for kind, v in self.samples if kind == label]
            require(len(group) >= 4, "Need more samples for " + label + ".")
            groups[label] = group

        # Reduce the influence of channels that vary between placements of the
        # same material. Floors keep tiny numerical differences from dominating.
        self.weights = []
        for i in range(len(FIELDS)):
            deviations = []
            for label in LABELS:
                values = [v[i] for v in groups[label]]
                mid = middle(values)
                deviations.extend(abs(x - mid) for x in values)
            scale = max(FLOOR[i], 1.4826 * middle(deviations))
            self.weights.append(WEIGHT[i] / (scale * scale))

        self.limit = {}
        self.return_bounds = {}
        for label in LABELS:
            group = groups[label]
            self.return_bounds[label] = []
            # Only use a brightness guard on a head that actually separates
            # training classes. A dim, off-axis head must not veto good data.
            for i in (2, 7):
                levels = [middle([v[i] for v in groups[k]]) for k in OPTICAL_LABELS]
                if max(levels) - min(levels) < 0.045 or label == EMPTY:
                    continue
                values = [v[i] for v in group]
                level = middle(values)
                noise = middle([abs(v - level) for v in values])
                band = max(0.015, 0.30 * level, 4.5 * noise)
                self.return_bounds[label].append((i, min(values) - band, max(values) + band))
            d = []
            for j, point in enumerate(group):
                same = sorted(self.dist(point, v) for i, v in enumerate(group) if i != j)
                d.append(same[1])
            # Ignore one extreme training point when estimating class spread.
            self.limit[label] = min(2.50, max(0.36, 2.5 * sorted(d)[-2]))

    def dist(self, a, b):
        d = 0.0
        for i in range(len(self.weights)):
            diff = a[i] - b[i]
            d += self.weights[i] * diff * diff
        return d

    def vote(self, point):
        ranked = sorted((self.dist(point, x), label) for label, x in self.samples)
        nearest, winner = ranked[0]
        rival = next(d for d, label in ranked if label != winner)
        if rival - nearest <= max(0.035, 0.25 * rival):
            return SPARE
        cutoff = ranked[4][0]
        tied = sum(1 for d, _ in ranked if abs(d - cutoff) <= 0.000001)
        inside = sum(1 for d, _ in ranked if d < cutoff - 0.000001)
        share = (5.0 - inside) / tied
        support, favor, total = 0.0, 0.0, 0.0
        for error, label in ranked:
            if error > cutoff + 0.000001:
                break
            part = 1.0 if error < cutoff - 0.000001 else share
            weight = part / (0.20 + math.sqrt(error))
            total += weight
            if label == winner:
                support += part
                favor += weight
        second = next(d for d, label in ranked[1:] if label == winner)
        if support < 3 or favor < 0.72 * total or second > self.limit[winner]:
            return SPARE
        for i, low, high in self.return_bounds[winner]:
            if not low <= point[i] <= high:
                return SPARE
        return winner

    def predict(self, pair):
        if not valid_pair(pair):
            return SPARE
        label = self.vote(center(pair))
        if label == SPARE or self.vote(pair[0]) != label or self.vote(pair[1]) != label:
            return SPARE
        return label


def validate(examples, checks):
    # Re-fit scaling and radii inside each fold. Holdouts never join training.
    fitted = Neighbors(examples)
    failed = []
    for i, (label, pair) in enumerate(examples):
        fold = Neighbors(examples[:i] + examples[i + 1:])
        if fold.predict(pair) != label and label not in failed:
            failed.append(label)
    for label, pair in checks:
        if fitted.predict(pair) != label and label not in failed:
            failed.append(label)
    return fitted, failed


# The V1 files trained Steel from reflected light. Keep them untouched and
# store V2 separately. A short write can damage only the older slot.
FILES = ("FLHOP0.CSV", "FLHOP1.CSV") if USE_HOPPER else ("FLMAN0.CSV", "FLMAN1.CSV")
SIGNATURE = ("FlapKNN2", MODE, str(TOP_PORT), str(SIDE_PORT), str(LOW_LED),
             str(HIGH_LED), str(REPEATS), str(SAMPLE_MS), str(int(FLASHLIGHT_PORT_B)))
COLUMNS = ",".join(("set", "label") + tuple(
    prefix + field for prefix in ("a_", "b_") for field in FIELDS))
IO_ERRORS = (OSError, ValueError, AttributeError, TypeError, RuntimeError, OverflowError)


def checksum(text):
    a, b = 1, 0
    for char in text:
        a = (a + ord(char)) % 65521
        b = (b + a) % 65521
    return str(a) + "-" + str(b)


def serialize(record, generation):
    ref, train, check, _ = record
    header = SIGNATURE + (str(generation), "%.6f" % ref[0], "%.6f" % ref[1])
    lines = [",".join(header), COLUMNS]
    for role, rows in (("train", train), ("check", check)):
        for label, pair in rows:
            values = tuple("%.7f" % n for n in pair[0] + pair[1])
            lines.append(",".join((role, label) + values))
    body = "\n".join(lines)
    return bytearray(body + "\nchecksum," + checksum(body) + "\n", "utf-8")


def parse_record(raw):
    lines = raw.decode("utf-8").rstrip("\n").split("\n")
    n = REPEATS * len(LABELS)
    if len(lines) != n + len(LABELS) + 3 or lines[1] != COLUMNS:
        return None
    if lines[-1] != "checksum," + checksum("\n".join(lines[:-1])):
        return None
    header = lines[0].split(",")
    if tuple(header[:-3]) != SIGNATURE:
        return None
    generation = int(header[-3])
    ref = float(header[-2]), float(header[-1])
    if not 0 < generation <= 1000000 or not good_light(ref):
        return None
    train, check = [], []
    for i, line in enumerate(lines[2:-1]):
        fields = line.split(",")
        label = LABELS[i // REPEATS] if i < n else LABELS[i - n]
        role = "train" if i < n else "check"
        if len(fields) != 2 + 2 * len(FIELDS) or fields[0] != role or fields[1] != label:
            return None
        data = tuple(float(value) for value in fields[2:])
        pair = data[:len(FIELDS)], data[len(FIELDS):]
        if not valid_pair(pair):
            return None
        rows = train if i < n else check
        rows.append((label, pair))
    model, failed = validate(train, check)
    if failed:
        return None
    return generation, (ref, train, check, model)


class TrainingStore:
    def __init__(self, card):
        self.card = card

    def latest(self):
        newest = None
        read_error = False
        for slot, name in enumerate(FILES):
            try:
                if not self.card.exists(name):
                    continue
                size = self.card.filesize(name)
                if not 0 < size <= 12000:
                    continue
                raw = self.card.loadfile(name)
                if len(raw) != size:
                    read_error = True
                    continue
            except IO_ERRORS:
                read_error = True
                continue
            try:
                item = parse_record(raw)
            except (ValueError, OverflowError, TypeError, Fault):
                item = None
            if item is not None and (newest is None or item[0] > newest[0]):
                newest = item[0], slot, item[1]
        return newest, read_error

    def load(self):
        try:
            if not self.card.is_inserted():
                return None, "No microSD. Training stays in memory."
            newest, error = self.latest()
            if newest:
                return newest[2], "Loaded " + FILES[newest[1]]
            if not error:
                return None, "No saved flap training for this mode."
        except IO_ERRORS:
            pass
        return None, "Could not read microSD."

    def save(self, record):
        try:
            if not self.card.is_inserted():
                return "No microSD. Use DATA to save later."
            newest, error = self.latest()
            if error:
                return "Read error. Both saves left alone."
            sequence, slot = (newest[0] + 1, 1 - newest[1]) if newest else (1, 0)
            data = serialize(record, sequence)
            if parse_record(data) is None:
                return "Training failed its storage check."
            name = FILES[slot]
            self.card.savefile(name, data)
            if self.card.filesize(name) == len(data) and self.card.loadfile(name) == data:
                return "Saved " + name
        except IO_ERRORS:
            pass
        return "Save failed. Training still in memory."


class Sorter:
    def __init__(self, machine):
        self.machine = machine
        self.ui = machine.ui
        self.files = TrainingStore(machine.brain.sdcard)
        self.training = None
        self.ready = False
        self.counts = None

    def collect(self, cup):
        if cup != STEEL:
            self.machine.deliver(cup)
        # Commit the confirmed catch before attempting a return move. A jam
        # on the way home must not erase a marble already in the cup.
        if self.counts is not None:
            self.counts[cup] += 1
            print("CAUGHT", sum(self.counts.values()), cup)
        if cup != STEEL:
            self.machine.move(self.machine.disk, self.machine.stations[0])

    def prompt_load(self, title, label, tip):
        if USE_HOPPER:
            line = "Feed one marble from the hopper."
            if label:
                line = "Put one " + label + " in the hopper."
            action = "FEED"
        else:
            line = "Place one marble at the flap."
            if label:
                line = "Place one " + label + " on the flap."
            action = "LOADED"
        self.ui.select((action, "STOP"), title, line, tip, "Keep hands clear before continuing.")

    def known_load(self, title, label, tip):
        self.prompt_load(title, label, tip)
        for attempt in range(4 if USE_HOPPER else 1):
            route = self.machine.load_result()
            if route == "EMPTY":
                if USE_HOPPER and attempt < 3:
                    self.ui.select(("RETRY", "STOP"), "NO FEED",
                                   "Retry only if the path is clear.",
                                   "Do not add another marble.")
                continue
            if label == STEEL:
                require(route == "STEEL", "Steel stayed on flap. Check return.")
            else:
                require(route == "HELD", label + " fell through. Check flap.")
            return
        raise Fault("No feed. Check ramp, guide and flap.")

    def setup(self):
        self.ready = False
        m = self.machine
        m.align()
        self.known_load("TEST STEEL", STEEL, "Verify it reaches the rear bin.")
        self.ui.select(("CLEAR", "STOP"), "STEEL PATH CHECKED",
                       "Remove the test steel marble.",
                       "Leave the pocket and disk empty.")
        blank = center(m.scan_empty())
        require(abs(blank[0] - 1) <= 0.15, "Open beam changed. Check alignment.")
        self.known_load("TEST OPAQUE", "Opaque", "It must stay on the closed flap.")
        sample = center(m.scan())
        require(blank[0] - sample[0] >= 0.25, "No shadow. Check path to the light.")
        changed = (abs(sample[2] - blank[2]) >= 0.025 or abs(sample[7] - blank[7]) >= 0.025
                   or abs(sample[5] - blank[5]) >= 0.5 or abs(sample[10] - blank[10]) >= 0.5)
        require(changed, "No optical change. Check the pocket.")
        self.collect("Opaque")
        for label in ("Wood", "Clear"):
            self.known_load("TEST " + label.upper(), label, "Check the marked tray compartment.")
            m.scan()
            self.collect(label)
        self.ready = True
        self.ui.note("PATH CHECKED", "All four catches confirmed.",
                     "Empty all bins before sorting.")

    def train(self):
        if self.ui.select(("BEGIN", "BACK"), "TRAIN THE LIGHTER MARBLES",
                          "Five scans and one check per label.",
                          "Leave the machine empty to start.",
                          "Steel uses the flap, not training.") == "BACK":
            return
        examples, checks = [], []
        for role, count, target in (("TRAIN", REPEATS, examples), ("CHECK", 1, checks)):
            for label in LABELS:
                for index in range(count):
                    name = "%s %s  %d/%d" % (role, label.upper(), index + 1, count)
                    if label == EMPTY:
                        if index == 0:
                            self.ui.select(("CLEAR", "STOP"), name, "Clear the pocket and hopper.")
                        pair = self.machine.scan_empty()
                    else:
                        tip = ("Use a different marble if available." if role == "CHECK"
                               else "Rotate or change the marble.")
                        self.known_load(name, label, tip)
                        pair = self.machine.scan()
                        self.collect(label)
                    target.append((label, pair))
                    print(name, pair)
        self.ui.show("VALIDATING", "Testing every placement and holdout.")
        model, errors = validate(examples, checks)
        if errors:
            self.ui.note("TRAINING OVERLAP", ", ".join(errors),
                         "Check lighting and marble positions.",
                         "Earlier training kept if available.")
            return
        self.training = (self.machine.ref, examples, checks, model)
        self.ui.note("TRAINING READY", self.files.save(self.training))

    def check_empty(self):
        saved, _, _, model = self.training
        ref = self.machine.ref
        old, now = saved[1] - saved[0], ref[1] - ref[0]
        require(old * now > 0 and abs(old - now) <= max(4, abs(old) * 0.35),
                "Lamp span changed. Check or retrain.")
        self.ui.select(("CHECK", "STOP"), "CHECK EMPTY",
                       "Start with a clear disk and hopper.",
                       "Empty the steel bin and all cups.")
        pair = self.machine.scan_empty()
        require(abs(center(pair)[0] - 1) <= 0.15 and model.predict(pair) == EMPTY,
                "Empty check failed. Check sensors.")

    def summary(self, title):
        c = self.counts
        self.ui.note(title, "%d of %d confirmed" % (sum(c.values()), BATCH),
                     "Steel %d     Clear %d" % (c[STEEL], c["Clear"]),
                     "Wood %d      Opaque %d" % (c["Wood"], c["Opaque"]))

    def sort(self):
        self.check_empty()
        self.counts = {label: 0 for label in CUPS}
        misses = 0
        if USE_HOPPER:
            self.ui.select(("START", "STOP"), "LOAD THE HOPPER",
                           "Load up to %d marbles." % BATCH,
                           "Check each result before the next feed.")
        while sum(self.counts.values()) < BATCH:
            progress = "%d / %d CONFIRMED" % (sum(self.counts.values()), BATCH)
            self.prompt_load(progress, "", "One marble per cycle.")
            route = self.machine.load_result()
            if route == "EMPTY":
                misses += 1
                require(misses < 4, "Four misses. Check ramp and feeder.")
                self.ui.note("NOT COUNTED", "No feed. Inspect the path first.", progress)
                continue
            if route == "STEEL":
                cup = STEEL
            else:
                pair = self.machine.scan()
                guess = self.training[3].predict(pair)
                # A person saw a held ball. A later empty reading means it may
                # be jammed or missing. Never turn that conflict into a count.
                require(guess != EMPTY, "Held ball vanished. Check disk path.")
                require(guess in OPTICAL_LABELS, "Uncertain. Inspect optical pocket.")
                cup = guess
            self.collect(cup)
            misses = 0
        self.summary("BATCH COMPLETE")
        self.counts = None

    def data(self):
        choice = self.ui.select(("SAVE", "LOAD", "BACK"), "FLAP TRAINING  |  " + MODE,
                                "Training in memory." if self.training else "No training yet.",
                                "This version uses its own CSV files.")
        if choice == "BACK":
            return
        if choice == "SAVE":
            message = self.files.save(self.training) if self.training else "Train before saving."
        else:
            saved, message = self.files.load()
            if saved:
                self.training = saved
        self.ui.note("TRAINING DATA", message)

    def run(self):
        self.machine.start()
        self.training, message = self.files.load()
        while True:
            status = "Run SETUP to check all four bins."
            if self.ready:
                status = "Ready to sort." if self.training else "Choose TRAIN."
            action = self.ui.select(("SETUP", "TRAIN", "SORT", "DATA"), "FLAP SORTER  |  " + MODE,
                                    status, message)
            message = ""
            try:
                if action == "SETUP":
                    self.setup()
                elif action == "DATA":
                    self.data()
                elif not self.ready:
                    self.ui.note("SETUP FIRST", "Test one of each material.")
                elif action == "TRAIN":
                    self.train()
                elif self.training:
                    self.sort()
                else:
                    self.ui.note("TRAIN FIRST", "Collect samples or load saved training.")
            except (Fault, Halt) as problem:
                self.machine.stop()
                self.ready = False
                self.ui.note("STOPPED", str(problem), "Clear the path. Repeat SETUP.")
                if self.counts is not None:
                    self.summary("BATCH STOPPED")
                    self.counts = None


def main():
    machine = Machine()
    try:
        Sorter(machine).run()
    finally:
        machine.stop()


main()
