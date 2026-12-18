// Line-delimited device calls from the exact Python in the two VEXcode files.
// Only the operator/test harness sees positions. Firmware receives V5 readings.
import { readFileSync } from "node:fs";
import { createInterface } from "node:readline";
import { initialize, SorterPhysics } from "./physics.mjs";
import { V5Sensors } from "./optics.mjs";
import { EXPOSED_Z, landed } from "./shared.mjs";
import { benchSensors } from "./scenarios.mjs";

const model = JSON.parse(readFileSync(new URL("./model.json", import.meta.url)));
model.parts.push(...JSON.parse(readFileSync(new URL("./retrofit.json", import.meta.url))));
await initialize();
let sim, sensors, bench, trace, capture, stage, motorLog, lastReadings;

function advance(ms) {
  sim.advance(ms / 1000, capture ? (frame) => {
    if (!trace.length || frame.time - trace.at(-1).time >= 0.023)
      trace.push({ ...frame, stage, power: { ...sensors.power }, readings: { ...lastReadings } });
  } : null);
}

const commands = {
  init({ mechanics = {}, optics = {} }) {
    sim?.world.free();
    sim = new SorterPhysics(model, mechanics);
    sim.setDiskAt("load");
    sensors = new V5Sensors(sim, optics);
    bench = benchSensors(sim, optics);
    capture = false;
    trace = [];
    lastReadings = {};
    motorLog = [];
    stage = "Idle";
    return model.sha256;
  },
  tick({ ms }) { advance(ms); },
  position({ axis }) { return sim.motors[axis].position; },
  move({ axis, target, speed }) {
    motorLog.push({ t: sim.time, axis, target, speed });
    sim.motorCommand(axis, target, speed);
  },
  stop({ axis }) { sim.motorCommand(axis, sim.motors[axis].position); },
  stall({ axis }) { sim.motors[axis].stalled = true; },
  place({ material, hopper, xOffset = 0, yOffset = 0, properties = {}, z }) {
    sim.flap?.clearMeasurements();
    lastReadings = {};
    const [x, y] = hopper ? sim.model.feedCenter : sim.model.stations.load;
    sim.addMarble(material, [x + (hopper ? 0.95 : 0) + xOffset, y + (hopper ? -11.46 : 0) + yOffset,
      hopper ? 81 : z ?? (sim.settings.exposed ? EXPOSED_Z : -78)], undefined, properties);
    if (hopper) advance(550);
  },
  clear() { sim.removeMarbles(); },
  disk({ station, trim = 0 }) { sim.setDiskAt(station, trim); },
  lamp({ on }) { sensors.lamp = on; },
  power({ head, power }) { sensors.power[head] = power; },
  read({ head }) {
    const reading = head === "light" ? sensors.lightReading() : sensors.packet(head);
    lastReadings[head] = reading;
    return reading;
  },
  stage({ title }) { stage = title; },
  capture({ on }) {
    if (on) trace = [];
    capture = on;
    if (!on) return trace;
  },
  live() {
    return { ...sim.state(), lamp: sensors.lamp, power: sensors.power,
      motorLog: motorLog.slice(-8), positions: sim.marbleBodies.map((ball) => ({
        id: ball.id, bin: landed(sim, ball), position: sim.location(ball), contacts: sim.partContacts(ball),
        stations: ball.stations, exit: ball.exit, massG: ball.grams,
      })) };
  },
  bench({ material, offset, attributes }) { return bench.sample(material, offset, attributes); },
};

const lines = createInterface({ input: process.stdin, terminal: false });
for await (const line of lines) {
  try {
    const { command, ...data } = JSON.parse(line);
    const result = commands[command](data);
    process.stdout.write(JSON.stringify({ result: result ?? null }) + "\n");
  } catch (error) {
    process.stdout.write(JSON.stringify({ error: error.message }) + "\n");
  }
}
