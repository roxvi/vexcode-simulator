import { OPTICAL_HEADS } from "./shared.mjs";
export { OPTICAL_HEADS } from "./shared.mjs";

const add = (a, b) => a.map((v, i) => v + b[i]);
const subtract = (a, b) => a.map((v, i) => v - b[i]);
const times = (a, n) => a.map((v) => v * n);
const norm = (v) => Math.hypot(...v);
const unit = (v) => times(v, 1 / norm(v));
const dot = (a, b) => a.reduce((total, value, i) => total + value * b[i], 0);
const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
const rad = (degrees) => degrees * Math.PI / 180;

const CELL_RADIUS = 2.22;
const LAMP_EXCLUDE = ["lamp_leds"];
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
const normalCache = new Map();
function sphereNormals(count) {
  if (!normalCache.has(count)) normalCache.set(count, Array.from({ length: count }, (_, i) => {
    const z = 1 - 2 * (i + 0.5) / count;
    const r = Math.sqrt(1 - z * z);
    return [r * Math.cos(i * GOLDEN_ANGLE), r * Math.sin(i * GOLDEN_ANGLE), z];
  }));
  return normalCache.get(count);
}

function hitSphere(origin, dir, center, radius, exiting = false) {
  const offset = subtract(origin, center);
  const projection = dot(offset, dir);
  const determinant = projection * projection - dot(offset, offset) + radius * radius;
  if (determinant < 0) return null;
  const distance = -projection + Math.sqrt(determinant) * (exiting ? 1 : -1);
  return distance > 0.001 ? add(origin, times(dir, distance)) : null;
}

function refract(incident, normal, relativeIndex) {
  const cosine = -dot(incident, normal);
  const sinSq = relativeIndex ** 2 * (1 - cosine ** 2);
  if (sinSq >= 1) return null;
  return unit(add(times(incident, relativeIndex),
    times(normal, relativeIndex * cosine - Math.sqrt(1 - sinSq))));
}

function fresnel(cosine, ior) {
  const center = ((1 - ior) / (1 + ior)) ** 2;
  return center + (1 - center) * (1 - clamp(cosine, 0, 1)) ** 5;
}

function hueDegrees([r, g, b]) {
  const max = Math.max(r, g, b);
  const delta = max - Math.min(r, g, b);
  if (delta <= 0.00001) return 0;
  return (6 + (max === r ? (g - b) / delta :
    max === g ? 2 + (b - r) / delta : 4 + (r - g) / delta)) % 6 * 60;
}

function brightness(rgb) {
  const value = dot(rgb, [0.30, 0.53, 0.17]);
  return +clamp(100 * (1 - Math.exp(-1.25 * value)), 0, 100).toFixed(2);
}

export class V5Sensors {
  constructor(physics, settings = {}) {
    this.physics = physics;
    this.settings = {
      room: 14, beamSpan: 52, opticalPeriod: 0.12, beamGamma: 0.72,
      lampScale: 1, sensorGain: 1, surfaceSamples: 1536,
      rayPitch: 0.47, rayExtent: 9.87, ...settings,
    };
    this.lamp = true;
    this.power = { top: 0, side: 0 };
    this.packets = {};
    this.sampleTimes = { top: [], side: [] };
    this.memo = new Map();
    this.normals = sphereNormals(this.settings.surfaceSamples);
    this.rays = this.buildLampRays();
  }

  buildLampRays() {
    const { lamps, photocell: cell } = this.physics.model;
    const rays = [];
    const { rayPitch: spacing, rayExtent } = this.settings;
    const extent = Math.round(rayExtent / spacing);
    for (const from of lamps) {
      for (let i = -extent; i <= extent; i++) {
        for (let j = -extent; j <= extent; j++) {
          const target = [cell[0] + spacing * i, cell[1] + spacing * j, cell[2]];
          const diff = subtract(target, from);
          const dir = unit(diff);
          rays.push({ from, target, dir, direct: Math.hypot(spacing * i, spacing * j) < CELL_RADIUS,
                      energy: dir[2] ** 5 / dot(diff, diff) });
        }
      }
    }
    return rays;
  }

  nearby(anchor, radius = 15) {
    return this.physics.marbleBodies
      .map((m) => ({ ...m, p: this.physics.location(m) }))
      .filter((m) => norm(subtract(m.p, anchor)) <= radius);
  }

  lampCoupling(marbles) {
    const { photocell: cell } = this.physics.model;
    const { rays, physics } = this;
    let total = 0, free = 0, through = 0, directCount = 0, openCount = 0;
    for (const { from, target, dir, direct, energy } of rays) {
      if (direct) {
        free += energy;
        directCount++;
      }
      let closest = null;
      for (const ball of marbles) {
        const hit = hitSphere(from, dir, ball.p, ball.radius);
        if (hit && hit[2] < cell[2] && (!closest || hit[2] < closest.hit[2])) {
          closest = { hit, ball };
        }
      }
      if (!closest) {
        if (direct && !physics.cast(from, target, LAMP_EXCLUDE)) {
          total += energy;
          openCount++;
        }
        continue;
      }
      const { hit, ball } = closest;
      const ior = ball.properties.ior;
      if (!ior) continue;
      const inletNormal = unit(subtract(hit, ball.p));
      const inner = refract(dir, inletNormal, 1 / ior);
      if (!inner) continue;
      const exit = hitSphere(hit, inner, ball.p, ball.radius, true);
      if (!exit) continue;
      const exitNormal = unit(subtract(exit, ball.p));
      const emerging = refract(inner, times(exitNormal, -1), ior);
      if (!emerging || emerging[2] <= 0) continue;
      const landing = add(exit, times(emerging, (cell[2] - exit[2]) / emerging[2]));
      if (landing[2] <= exit[2] || Math.hypot(landing[0] - cell[0], landing[1] - cell[1]) >= CELL_RADIUS) continue;
      if (physics.cast(from, hit, LAMP_EXCLUDE) || physics.cast(exit, landing, LAMP_EXCLUDE)) continue;
      const energyAtCell = 0.98 * energy * (1 - fresnel(-dot(dir, inletNormal), ior))
        * (1 - fresnel(dot(inner, exitNormal), ior));
      through += energyAtCell;
      total += energyAtCell;
    }
    return { fraction: total / free, refracted: through / free, directCount, openCount };
  }

  lightReading() {
    const marbles = this.nearby(this.physics.model.stations.beam, 13);
    const key = "lamp/" + this.geometryKey(marbles);
    let coupling = this.memo.get(key);
    if (!coupling) {
      coupling = this.lampCoupling(marbles);
      this.cache(key, coupling);
    }
    const { room, beamSpan, beamGamma, lampScale } = this.settings;
    const invert = (p) => (p / (100 - p)) ** (1 / beamGamma);
    const lightOff = invert(clamp(room, 0.1, 97));
    const unblocked = invert(clamp(room + beamSpan, 0.2, 99));
    const irradiance = lightOff + (this.lamp ? (unblocked - lightOff) * coupling.fraction * lampScale : 0);
    const response = irradiance ** beamGamma;
    return { percent: Math.round(100 * response / (1 + response)), ...coupling };
  }

  geometryKey(marbles) {
    return Math.round(this.physics.partAngle("disk") * 10) + "/" + marbles.map((m) =>
      m.material + "," + m.radius + "," + m.p.map((v) => Math.round(v * 10)).join(",") +
      "," + JSON.stringify(m.properties)).join("/");
  }

  cache(key, value) {
    if (this.memo.size >= 512) this.memo.clear();
    this.memo.set(key, value);
  }

  opticalSignal(head, marbles) {
    const { aim, emitter, receiver, exclude } = head;
    let ir = 0, lit = [0, 0, 0], passive = [0, 0, 0], visible = 0;
    for (const ball of marbles) {
      const { radius, properties, p } = ball;
      // Equal-area quadrature. The original gain estimate used 96 patches on
      // the nominal ball. Preserve total gain as resolution increases.
      const area = 96 / this.normals.length * (radius / 6.35) ** 2;
      for (const normal of this.normals) {
        const point = add(p, times(normal, radius));
        const toRx = subtract(receiver, point);
        const toTx = subtract(emitter, point);
        const rxRange = norm(toRx), txRange = norm(toTx);
        const rx = unit(toRx), tx = unit(toTx);
        const rxCos = dot(rx, normal), txCos = dot(tx, normal);
        const rxAxis = -dot(rx, aim), txAxis = -dot(tx, aim);
        if (rxCos <= 0 || txCos <= 0 || rxAxis < Math.cos(rad(68)) || txAxis < Math.cos(rad(72))) continue;
        if (this.physics.cast(receiver, point, exclude) || this.physics.cast(emitter, point, exclude)) continue;
        const front = rxCos * txCos * rxAxis ** 2 * txAxis * area;
        const distanceLoss = (45 / (rxRange * txRange)) ** 2;
        const specular = Math.max(0, dot(normal, unit(add(rx, tx)))) ** properties.gloss;
        const reflected = properties.rgb.map((channel) => channel + specular * properties.shine);
        lit = add(lit, times(reflected, front * distanceLoss * 0.26));
        passive = add(passive, times(properties.rgb, 0.014 * front * (9 / rxRange) ** 2));
        ir += 0.063 * front * distanceLoss * properties.ir;
        visible++;
      }
    }
    return { ir, lit, passive, visible };
  }

  opticalReading(name, power = this.power[name]) {
    const head = OPTICAL_HEADS[name];
    const marbles = this.nearby(this.physics.model.stations.optical, 18);
    const key = name + "/" + this.geometryKey(marbles);
    let signal = this.memo.get(key);
    if (!signal) {
      signal = this.opticalSignal(head, marbles);
      this.cache(key, signal);
    }
    const { sensorGain, room } = this.settings;
    const other = name === "top" ? "side" : "top";
    const roomLevel = room / 220;
    const rgb = add([roomLevel, roomLevel, roomLevel],
      add(times(signal.passive, room / 16), times(signal.lit, sensorGain * power / 100)));
    // Small enclosure scatter and leakage between lamps are assumptions.
    const scatter = (power + this.power[other] * 0.08) / 3200;
    const result = add(rgb, times([0.80, 0.90, 1.0], scatter));
    return { brightness: brightness(result), hue: +hueDegrees(result).toFixed(2),
             near: signal.ir > 0.12, visible: signal.visible,
             ir: +signal.ir.toFixed(4) };
  }

  packet(name) {
    const period = this.settings.opticalPeriod;
    const packetTime = Math.floor((this.physics.time + 0.00001) / period) * period;
    if (this.packets[name]?.time !== packetTime) {
      this.packets[name] = { time: packetTime, ...this.opticalReading(name) };
      this.sampleTimes[name].push(packetTime);
    }
    return this.packets[name];
  }
}
