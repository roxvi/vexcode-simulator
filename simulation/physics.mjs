import RAPIER from "@dimforge/rapier3d-compat";
import { PassiveFlap } from "./flap.mjs";
import { RADIUS, MATERIALS, QUARTER, grams, includePart } from "./shared.mjs";
export { RADIUS, MATERIALS, QUARTER } from "./shared.mjs";

export async function initialize() {
  await RAPIER.init();
}
const vector = ([x, y, z]) => ({ x, y, z });
const xyz = ({ x, y, z }) => [x, y, z];
const rad = (degrees) => degrees * (Math.PI / 180);
const rotation = (deg) => ({ x: 0, y: 0, z: Math.sin(rad(deg) / 2), w: Math.cos(rad(deg) / 2) });

function newMotor() {
  return { position: 0, target: 0, speed: 10, reversed: false, stalled: false };
}

export class SorterPhysics {
  constructor(model, settings = {}) {
    this.model = model;
    this.settings = {
      hopper: true, diameter: RADIUS * 2, feedHome: 45,
      diskHome: 180, dt: 1 / 1200, flap: true, guide: false, ...settings,
    };
    this.reset();
  }

  reset() {
    this.world?.free();
    this.world = new RAPIER.World({ x: 0, y: 0, z: -9810 });
    // Rapier lengthUnit is the typical moving object's size, not a factor
    // converting metres to mm. Gravity and all geometry are already in mm.
    this.world.lengthUnit = RADIUS * 2;
    this.world.integrationParameters.contact_natural_frequency = 500;
    this.world.integrationParameters.normalizedAllowedLinearError = 0.018 / this.world.lengthUnit;
    this.world.integrationParameters.normalizedPredictionDistance = 0.185 / this.world.lengthUnit;
    this.world.maxCcdSubsteps = 4;
    this.world.numSolverIterations = 10;
    this.time = 0;
    this.stepRemainder = 0;
    this.motors = { feed: newMotor(), disk: newMotor(), outlet: newMotor() };
    this.marbleBodies = [];
    this.world.timestep = this.settings.dt;
    this.bodyKeys = new Map();
    this.parts = new Map();
    const centerFor = {
      tray: [0,0,0],
      feed_wheel: this.model.feedCenter,
      disk: this.model.diskCenter,
      disk_gear: this.model.diskCenter,
      drive_gear: [32.622, 45.7666, -81],
    };
    for (const part of this.model.parts) {
      const center = centerFor[part.key];
      if (!part.collision || !includePart(part.key, this.settings)) continue;

      const vertices = Float32Array.from(part.vertices, (value, i) =>
        center ? value - center[i % 3] : value);
      const flags = RAPIER.TriMeshFlags.FIX_INTERNAL_EDGES |
                    RAPIER.TriMeshFlags.DELETE_DEGENERATE_TRIANGLES;
      const colliderDesc = RAPIER.ColliderDesc.trimesh(vertices, Uint32Array.from(part.indices), flags)
        .setFriction(0.33).setRestitution(0.16);
      const body = center ? this.world.createRigidBody(RAPIER.RigidBodyDesc.kinematicPositionBased()
        .setTranslation(...center).setRotation(rotation(this.partAngle(part.key)))) : undefined;
      const collider = this.world.createCollider(colliderDesc, body);
      this.bodyKeys.set(collider.handle, part.key);
      this.parts.set(part.key, { body, collider });
    }
    this.movingParts = [...this.parts].filter(([, part]) => part.body);
    this.flap = this.settings.flap ? new PassiveFlap(this) : null;
    this.flap?.beforeStep();
    this.world.step();
  }

  partAngle(key) {
    const feed = this.settings.feedHome + this.motors.feed.position;
    const disk = this.settings.diskHome - this.motors.disk.position * 33 / 20;
    if (key === "tray") return 0;
    if (key === "feed_wheel") return feed;
    if (key === "drive_gear") return this.motors.disk.position;
    return disk;
  }

  motorCommand(key, target, speed = this.motors[key].speed) {
    const motor = this.motors[key];
    motor.target = target;
    motor.speed = speed;
  }

  setDiskAt(name, offset = 0) {
    const slot = ["load", "beam", "optical", "drop"].indexOf(name);
    if (slot < 0) throw new Error("Unknown disk station " + name);
    const motor = this.motors.disk;
    motor.position = motor.target = (180 - this.settings.diskHome) * 20 / -33 - slot * QUARTER + offset;
    for (const key of ["disk", "disk_gear", "drive_gear"]) {
      this.parts.get(key).body.setRotation(rotation(this.partAngle(key)), true);
    }
    this.flap?.beforeStep();
    this.world.step();
  }

  resetMarbleTest(station = "load", trim = 0) {
    this.removeMarbles();
    this.motors.feed = newMotor();
    this.motors.disk = newMotor();
    this.time = 0;
    this.stepRemainder = 0;
    this.flap?.reset();
    const feeder = this.parts.get("feed_wheel");
    if (feeder) feeder.body.setRotation(rotation(this.partAngle("feed_wheel")), true);
    this.setDiskAt(station, trim);
  }

  addMarble(material, start, id = this.marbleBodies.length + 1, overrides = {}) {
    const properties = { ...MATERIALS[material], ...overrides };
    const radius = (this.settings.diameter / 2);
    const body = this.world.createRigidBody(RAPIER.RigidBodyDesc.dynamic()
      .setTranslation(...start).setCcdEnabled(true)
      .setLinearDamping(0.07).setAngularDamping(0.08).setCanSleep(false));
    const collider = this.world.createCollider(RAPIER.ColliderDesc.ball(radius)
      .setDensity(properties.density).setFriction(properties.friction)
      .setRestitution(properties.bounce), body);
    this.bodyKeys.set(collider.handle, "marble");
    const entry = { id, material, properties, body, collider, radius,
      grams: grams(2 * radius, properties.density), last: start.slice(), exit: null,
      stations: {}, lowest: start[2] };
    this.marbleBodies.push(entry);
    return entry;
  }

  removeMarbles() {
    for (const entry of this.marbleBodies) {
      this.bodyKeys.delete(entry.collider.handle);
      this.world.removeRigidBody(entry.body);
    }
    this.marbleBodies = [];
    this.world.timestep = this.settings.dt;
  }

  step() {
    const dt = this.settings.dt;
    for (const motor of Object.values(this.motors)) {
      const error = motor.target - motor.position;
      // The V5 5.5 W unit is limited to 200 rpm. A trapezoid-like approach
      // bounds speed and eases the final few degrees. This is a position model.
      if (motor.stalled) continue;
      const increment = Math.min(12 * motor.speed, Math.max(25, Math.abs(error) * 12)) * dt;
      motor.position += Math.sign(error) * Math.min(increment, Math.abs(error));
    }
    for (const [name, { body }] of this.movingParts) {
      if (name === "tray") {
        body.setNextKinematicTranslation({x:0,y:this.motors.outlet.position * 0.2,z:0});
        continue;
      }
      body.setNextKinematicRotation(rotation(this.partAngle(name)));
    }
    this.flap?.beforeStep();
    this.world.step();
    this.time += dt;
    this.flap?.afterStep();
    for (const ball of this.marbleBodies) this.track(ball);
  }

  track(ball) {
    const p = this.location(ball);
    const [x, y, z] = p;
    ball.lowest = Math.min(z, ball.lowest);
    if (z < -87 && z > -110) {
      for (const [name, center] of Object.entries(this.model.stations)) {
        if (ball.stations[name] === undefined && Math.hypot(x - center[0], y - center[1]) <= 5)
          ball.stations[name] = +this.time.toFixed(5);
      }
    }
    // Record the *first downward crossing* through the middle of the 3 mm
    // outlet plate. A ball that escapes at an edge is not a successful catch.
    const plane = -125.7712;
    const prev = ball.last;
    if (!ball.exit && prev[2] >= plane && z < plane) {
      const f = (plane - prev[2]) / (z - prev[2]);
      const px = prev[0] + f * (x - prev[0]), py = prev[1] + f * (y - prev[1]);
      const delta = this.model.exits.map(([u, v]) => Math.hypot(px - u, py - v));
      if (this.settings.retrofit) delta.push(Math.hypot(px - 35, py - 40.014398));
      const d = Math.min(...delta);
      const hole = d + ball.radius <= (delta.indexOf(d) === 3 ? 7.6 : 7.25) + 0.10 ? delta.indexOf(d) : -1;
      ball.exit = { hole, x: +px.toFixed(3), y: +py.toFixed(3), offset: +d.toFixed(3),
        time: +this.time.toFixed(5) };
    }
    ball.last = p;
  }

  advance(seconds, log) {
    this.stepRemainder += seconds / this.settings.dt;
    const steps = Math.floor(this.stepRemainder + 0.0000001);
    this.stepRemainder -= steps;
    for (let i = 0; i < steps; i++) {
      this.step();
      if (log && (i % Math.max(1, Math.round(1 / (90 * this.settings.dt))) === 0 ||
          i === steps - 1)) log(this.state());
    }
  }

  location(entry) {
    return xyz(entry.body.translation());
  }

  // Sweep the actual sphere, not a centerline ray. Report every obstructing
  // CAD solid independently, even those behind the first surface hit.
  pathObstacles(from, to, radius = this.settings.diameter / 2) {
    const sphere = new RAPIER.Ball(radius);
    const velocity = vector(to.map((n, i) => n - from[i]));
    const result = [];
    for (const [name, { collider }] of this.parts) {
      const hit = collider.castShape({ x: 0, y: 0, z: 0 }, sphere, vector(from),
        { x: 0, y: 0, z: 0, w: 1 }, velocity, 0, 1, true);
      if (hit) {
        const t = hit.time_of_impact;
        result.push({ name, t, center: from.map((n, i) => +(n + t * (to[i] - n)).toFixed(4)) });
      }
    }
    return result.sort((a, b) => a.t - b.t);
  }

  partContacts(entry) {
    const result = new Set();
    // Query the actual shapes at the checkpoint. A cached solver manifold
    // can be absent on a resting contact or stale after a fast departure.
    const reach = entry.radius + 0.05;
    this.world.collidersWithAabbIntersectingAabb(entry.body.translation(),
      { x: reach, y: reach, z: reach }, (other) => {
      if (other.handle !== entry.collider.handle && entry.collider.contactCollider(other, 0.05))
        result.add(this.bodyKeys.get(other.handle));
      return true;
    });
    return [...result].filter(Boolean);
  }

  cast(from, to, exclude = []) {
    const diff = to.map((v, i) => v - from[i]);
    const length = Math.hypot(...diff);
    if (length <= 0.05) return null;
    const ray = new RAPIER.Ray(vector(from), vector(diff.map((n) => n / length)));
    const hit = this.world.castRay(ray, length - 0.03, false, undefined, undefined,
      undefined, undefined, (collider) => {
        const key = this.bodyKeys.get(collider.handle);
        return key !== "marble" && !exclude.includes(key);
      });
    return hit ? { part: this.bodyKeys.get(hit.collider.handle), distance: hit.timeOfImpact } : null;
  }

  state() {
    return {
      time: +this.time.toFixed(5),
      flap: this.flap?.state() ?? null,
      angles: { tray: this.parts.get("tray")?.body.translation().y ?? 0, disk: this.partAngle("disk"), motor: this.motors.disk.position,
                drive: this.partAngle("drive_gear"), feed: this.partAngle("feed_wheel") },
      balls: this.marbleBodies.map((m) => ({ id: m.id, material: m.material,
        p: this.location(m).map((v) => +v.toFixed(4)),
        speed: +Math.hypot(...xyz(m.body.linvel())).toFixed(3) })),
    };
  }
}
