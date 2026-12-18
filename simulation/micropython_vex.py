# Copied to a temporary vex.py by run_micropython.py. Every I/O operation is
# forwarded to the same virtual V5 devices used by the CAD test harness.
import sys
import ujson


def _call(device, function, *args):
    print("@V5@" + ujson.dumps([device, function, args]))
    line = sys.stdin.readline()
    if not line:
        raise RuntimeError("Device harness disconnected")
    if line.strip() == "QUIT":
        raise SystemExit
    return ujson.loads(line)


class Ports:
    PORT1 = 1
    PORT2 = 2
    PORT3 = 3
    PORT4 = 4
    PORT5 = 5


class FontType:
    MONO15 = "MONO15"


class _ThreeWire:
    a = "a"
    b = "b"
    c = "c"


PERCENT, DEGREES, MSEC = "PERCENT", "DEGREES", "MSEC"
BRAKE, HOLD, FORWARD, REVERSE = "BRAKE", "HOLD", "FORWARD", "REVERSE"


class _Device:
    def __init__(self, name):
        self.name = name

    def __getattr__(self, method):
        def invoke(*args):
            return _call(self.name, method, *args)
        return invoke


class _Screen(_Device):
    def print_at(self, text, x, y):
        _call(self.name, "print_at", text, x, y)


class _Card(_Device):
    def savefile(self, name, data):
        return _call(self.name, "savefile", name, data.decode("utf-8"))

    def loadfile(self, name):
        return bytearray(_call(self.name, "loadfile", name), "utf-8")


class Brain:
    def __init__(self):
        self.screen = _Screen("screen")
        self.sdcard = _Card("card")
        self.three_wire_port = _ThreeWire()


class Motor(_Device):
    def __init__(self, port):
        _Device.__init__(self, "port" + str(port))

    def spin_to_position(self, target, units, wait=True):
        return _call(self.name, "spin_to_position", target, units, wait)


class Motor29(Motor):
    pass


class Optical(Motor):
    pass


class DigitalOut(Motor):
    pass


class Light(Motor):
    pass


def wait(ms, unit):
    _call("timer", "wait", ms, unit)
