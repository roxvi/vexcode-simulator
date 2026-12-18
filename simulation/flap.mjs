import RAPIER from "@dimforge/rapier3d-compat";

import { FLAP, guideBlocks } from "./shared.mjs";
export { FLAP, GUIDE, guideBlocks, grams } from "./shared.mjs";
const identity = { x: 0, y: 0, z: 0, w: 1 };
const axis = { x: 0, y: 1, z: 0 };
const zero = { x: 0, y: 0, z: 0 };
const vertical = { x: Math.SQRT1_2, y: 0, z: 0, w: Math.SQRT1_2 };
const gravity = 9810;
export class PassiveFlap {
  constructor(sim) {
    this.sim = sim;
    const { world, model, settings } = sim;
    const { arm, top, radius, thickness, massG, maxAngle } = FLAP;
    const [x, y] = model.stations.load;
    const z = top - thickness / 2;
    this.center = { x, y, z };
    this.threshold = settings.thresholdG ?? FLAP.thresholdG;
    this.anchor = world.createRigidBody(RAPIER.RigidBodyDesc.fixed().setTranslation(x - arm, y, z));
    this.body = world.createRigidBody(RAPIER.RigidBodyDesc.dynamic().setTranslation(x, y, z)
      .setCcdEnabled(true).setCanSleep(false).setAdditionalSolverIterations(10));
    this.collider = world.createCollider(RAPIER.ColliderDesc.cylinder(thickness / 2, radius)
      .setRotation(vertical).setMass(massG / 1000).setFriction(0.23).setRestitution(0.02), this.body);
    sim.bodyKeys.set(this.collider.handle, "steel_flap");
    this.joint = world.createImpulseJoint(RAPIER.JointData.revolute(zero,
      { x: -arm, y: 0, z: 0 }, axis), this.anchor, this.body, true);
    this.joint.setLimits(0, maxAngle * Math.PI / 180);
    this.setDamping(settings.damping ?? FLAP.damping);
    if (settings.guide) {
      for (const { center, size, a } of guideBlocks(model)) {
        const collider = world.createCollider(RAPIER.ColliderDesc.cuboid(...size.map((v) => v / 2))
          .setTranslation(...center).setRotation({ x: 0, y: 0, z: Math.sin(a / 2), w: Math.cos(a / 2) })
          .setFriction(0.18).setRestitution(0.04));
        sim.bodyKeys.set(collider.handle, "flap_guide");
      }
    }
    this.reset();
  }

  setDamping(value) {
    // A passive viscous hinge. Zero target rate and zero stiffness mean
    // the damping term can only remove energy. Solving it as a constraint
    // avoids applying a full step of drag at the previous step's velocity.
    this.damping = value;
    this.joint.configureMotorModel(RAPIER.MotorModel.ForceBased);
    this.joint.configureMotor(0, 0, 0, value);
  }

  reset() {
    this.body.setTranslation(this.center, true);
    this.body.setRotation(identity, true);
    this.body.setLinvel(zero, true);
    this.body.setAngvel(zero, true);
    this.body.resetTorques(true);
    this.clearMeasurements();
  }

  clearMeasurements() {
    this.peak = 0;
    this.firstOpen = null;
    this.lastOpen = null;
    this.maxAnchorError = 0;
  }

  get angle() {
    const q = this.body.rotation();
    return Math.atan2(2 * (q.w * q.y + q.x * q.z), 1 - 2 * (q.y * q.y + q.x * q.x));
  }

  beforeStep() {
    // Assumed passive return law: a balancing moment proportional to cos(angle)
    // plus 10% constant closing bias so the leaf returns near vertical.
    // The threshold is the additional static force at the center in gram-force.
    // Impact, damping, radial offset and multiple contacts all affect opening.
    const preload = (this.threshold + FLAP.massG) / 1000 * gravity * FLAP.arm;
    this.body.resetTorques(true);
    const factor = 0.10 + 0.90 * Math.cos(this.angle);
    this.body.addTorque({ x: 0, y: -preload * factor, z: 0 }, true);
  }

  afterStep() {
    const angle = this.angle;
    this.peak = Math.max(this.peak, angle * 180 / Math.PI);
    if (angle > 60 * Math.PI / 180) {
      this.firstOpen ??= this.sim.time;
      this.lastOpen = this.sim.time;
    }
    const p = this.body.translation();
    const error = Math.hypot(p.x - (this.center.x - FLAP.arm + FLAP.arm * Math.cos(angle)),
      p.y - this.center.y, p.z - (this.center.z - FLAP.arm * Math.sin(angle)));
    this.maxAnchorError = Math.max(this.maxAnchorError, error);
  }

  state() {
    return { angle: +(this.angle * 180 / Math.PI).toFixed(3), peak: +this.peak.toFixed(3),
      firstOpen: this.firstOpen, lastOpen: this.lastOpen, maxAnchorError: +this.maxAnchorError.toFixed(4) };
  }
}
