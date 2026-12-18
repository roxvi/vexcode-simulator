import { MATERIALS, QUARTER } from "./physics.mjs";
import { V5Sensors } from "./optics.mjs";
import { FLAP } from "./flap.mjs";
import { EXPOSED_Z, landed } from "./shared.mjs";

export const STAGES = ["load", "beam", "optical", "drop"];
const COLORS = Object.keys(MATERIALS);
export const EXIT_NAMES = ["rear steel bin", "middle-right bin", "front-right bin"];

export function locate(model, ball) {
  const [x, y, z] = ball.position;
  if (z < -184 || x < -84 || x > 72 || y > 109 || y < -50) return "outside the assembly";
  if (z < -165 && ball.exit?.hole >= 0) return EXIT_NAMES[ball.exit.hole];
  if (z < -165) return "unverified base entry";
  if (z < -128) return "below outlet plate";
  if (z < -116) return "lower outlet plate";
  if (z > 20) return "hopper";
  if (z > -12 && y < 34) return "upper chute / transfer";
  if (z > -83) return "inlet ramp";
  for (const [name, center] of Object.entries(model.stations)) {
    if (Math.hypot(x - center[0], y - center[1]) < 10) return name + " station";
  }
  return z > -112 ? "inspection disk path" : "under inspection disk";
}

export function snapshot(sim, ball) {
  const result = { id: ball.id, material: ball.material, massG: +ball.grams.toFixed(4),
    position: sim.location(ball).map((v) => +v.toFixed(3)), contacts: sim.partContacts(ball),
    exit: ball.exit, stations: { ...ball.stations } };
  result.bin = landed(sim, ball);
  result.destination = sim.settings.retrofit && result.bin ? result.bin + " bin" : locate(sim.model, result) ?? "unverified";
  return result;
}

export function atRestOnFlap(sim, ball) {
  const [x, y, z] = sim.location(ball);
  const [u, v] = sim.model.stations.load;
  return !!sim.flap && Math.hypot(x - u, y - v) < 2.1 && Math.abs(sim.flap.angle) < 0.035 &&
    Math.abs(z - (FLAP.top + ball.radius)) < 0.35 && !ball.exit;
}

// Interactive probes stop at a failed transfer. The Python test harness also
// runs the complete V5 setup, training, SD save, and 12-piece batch separately.
export function runScenario(sim, scenario, options = {}) {
  const material = options.material ?? "Steel";
  const diagnostic = { frames: [], checkpoints: [], scenario, material };
  const stage = options.stage ?? "drop";
  const trim = options.trim ?? 0;
  const offset = options.offset ?? 0;
  const props = options.massG > 0 ?
    { density: options.massG * 6 / (1000 * Math.PI * sim.settings.diameter ** 3) } : {};
  const startZ = options.height == null ? (sim.settings.exposed ? EXPOSED_Z : -78) :
    FLAP.top + sim.settings.diameter / 2 + options.height;
  sim.resetMarbleTest(scenario === "station" ? stage : "load", trim);
  const sensors = new V5Sensors(sim, options);
  sensors.lamp = options.lamp ?? true;
  const power = { top: options.top ?? 65, side: options.side ?? 65 };
  let currentStage = "Start";
  const recordFrame = (state) => diagnostic.frames.push({ ...state, stage: currentStage });
  const wait = (seconds) => sim.advance(seconds, recordFrame);
  const add = (point) => sim.addMarble(material, point, 1, props);
  function checkpoint(name) {
    const balls = sim.marbleBodies.map((m) => snapshot(sim, m));
    // Each displayed head reading is taken with only that head illuminated.
    const readings = { light: sensors.lightReading(), top: sensors.opticalReading("top", power.top),
      side: sensors.opticalReading("side", power.side) };
    diagnostic.checkpoints.push({ name, t: +sim.time.toFixed(5), readings, balls,
      flap: sim.flap?.state() ?? null });
    recordFrame(sim.state());
  }

  if (scenario === "station") {
    const [x, y, z] = sim.model.stations[stage];
    currentStage = "Probe " + stage;
    const initial = stage === "load" ? startZ : stage === "beam" ? -100 : z + 0.15;
    add([x + offset, y, initial]);
    wait(1.10);
    checkpoint(stage);
    return diagnostic;
  }
  if (scenario === "transfer") {
    currentStage = "Upper transfer";
    add([offset, 29.241, 7.4]);
    wait(1.10);
    checkpoint(currentStage);
    return diagnostic;
  }
  if (scenario === "access") {
    const y = sim.model.stations.load[1];
    currentStage = "Straight drop above guide";
    diagnostic.blockers = sim.pathObstacles([offset, y, 95], [offset, y, -78]);
    add([offset, y, 95]);
    recordFrame(sim.state());
    wait(1.10);
    checkpoint(currentStage);
    return diagnostic;
  }
  if (scenario === "hole") {
    const [x, y] = sim.model.exits[options.hole ?? 0];
    currentStage = "Drilled exit " + ((options.hole ?? 0) + 1);
    add([x + offset, y, -117.02]);
    wait(0.78);
    checkpoint(currentStage);
    return diagnostic;
  }
  if (scenario === "hopper12" || scenario === "hopper1") {
    currentStage = "Load hopper";
    const [x, y] = sim.model.feedCenter;
    const count = scenario === "hopper12" ? 12 : 1;
    for (let i = 0; i < count; i++) {
      const theta = ((i + 2) * 137.5) * Math.PI / 180;
      const spread = count === 1 ? 11.5 : 8 + 4.5 * (i % 2);
      // Handful loaded in sequence just above the rim, not a 15 cm high stack.
      sim.addMarble(count === 1 ? material : COLORS[i % 4],
        [x + offset + spread * Math.cos(theta), y + spread * Math.sin(theta), 84], i + 1,
        count === 1 ? props : {});
      if (count > 1) wait(0.14);
    }
    wait(0.55);
    checkpoint(currentStage);
    for (let i = 1; i <= (count === 1 ? 4 : 12); i++) {
      currentStage = "Hopper index " + i;
      sim.motorCommand("feed", i * 90 * (options.direction ?? 1));
      wait(2.0);
      if (count === 1 || i % 4 === 0) checkpoint(currentStage);
    }
    return diagnostic;
  }

  currentStage = "Load";
  const ball = add([offset, sim.model.stations.load[1], startZ]);
  recordFrame(sim.state());
  wait(1.10);
  checkpoint("Load");
  diagnostic.held = atRestOnFlap(sim, ball);
  if (scenario === "flap" || !diagnostic.held) return diagnostic;

  const position = sim.motors.disk.position;
  for (const [i, name] of STAGES.entries()) {
    if (i === 0) continue;
    if (name === "drop" && sim.settings.retrofit) {
      currentStage = "Position tray";
      sim.motorCommand("outlet", options.selector ?? 0, 10);
      wait(1.30);
    }
    currentStage = name[0].toUpperCase() + name.slice(1);
    const speed = options.speed ?? 10;
    sim.motorCommand("disk", position - i * QUARTER, speed);
    let steps = 0;
    while (Math.abs(sim.motors.disk.position - sim.motors.disk.target) > 0.40 && steps++ < 200)
      wait(0.02);
    wait(0.04);
    sim.motorCommand("disk", sim.motors.disk.position);
    wait(name === "beam" ? 0.56 : name === "optical" ? 4.38 : 0.95);
    checkpoint(currentStage);
    if (name !== "drop" && ball.stations[name] === undefined) break;
  }
  return diagnostic;
}

export function benchSensors(sim, options = {}) {
  const sensors = new V5Sensors(sim, options);
  const snapshot = (kind, station, offset, attributes) => {
    sim.resetMarbleTest(station);
    if (kind !== "Empty") {
      const [x, y, z] = sim.model.stations[station];
      sim.addMarble(kind, [x + offset[0], y + offset[1], z + offset[2]], 1, attributes);
      sim.advance(0.5);
    }
    if (station === "beam") {
      sensors.lamp = false;
      const off = sensors.lightReading();
      sensors.lamp = true;
      return { off, on: sensors.lightReading() };
    }
    return Object.fromEntries(["top", "side"].map((head) => [head,
      [0, 25, 65].map((power) => sensors.opticalReading(head, power))]));
  };

  return {
    sample(kind, offset = [0, 0, 0], attributes = {}) {
      return { material: kind, offset,
        light: snapshot(kind, "beam", offset, attributes),
        optical: snapshot(kind, "optical", offset, attributes) };
    },
  };
}
