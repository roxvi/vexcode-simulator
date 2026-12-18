// Geometry, material assumptions and probe settings shared by rendering and physics.
export const RADIUS = 6.35;
export const QUARTER = 90 * 20 / 33;
// Hand feeding into an exposed guide requires a straight entry path. Removing
// only the funnel and feeder leaves a ceiling across the guide in the STEP.
export const EXPOSED_Z = -36;
export const FEED_PARTS = ["funnel", "feed_wheel", "feed_motor"];
export const OVERHEAD = ["hopper_frame", "ramp_mount", "ramp"];
export function includePart(name, settings) {
  const added = ["tray", "drop_guide", "outlet_plate_new", "bin_base_new", "rear_cover"];
  if (!settings.retrofit && added.includes(name)) return false;
  if (settings.retrofit && ["outlet_plate", "bin_base"].includes(name)) return false;
  if ((settings.omit ?? []).includes(name)) return false;
  if (settings.hopper) return true;
  return !FEED_PARTS.includes(name) && !(settings.exposed && OVERHEAD.includes(name));
}
export const MATERIALS = {
  Clear: { density: 1.18e-6, friction: 0.24, bounce: 0.43, rgb: [0.045, 0.047, 0.049], ir: 0.12, shine: 0.20, gloss: 24, ior: 1.49, color: 0x8ae9f5 },
  Wood: { density: 0.67e-6, friction: 0.41, bounce: 0.23, rgb: [0.58, 0.34, 0.17], ir: 0.51, shine: 0.04, gloss: 8, color: 0xe7a361 },
  Opaque: { density: 1.12e-6, friction: 0.28, bounce: 0.36, rgb: [0.23, 0.38, 0.70], ir: 0.36, shine: 0.12, gloss: 20, color: 0x8583ff },
  Steel: { density: 7.85e-6, friction: 0.23, bounce: 0.47, rgb: [0.15, 0.16, 0.17], ir: 0.43, shine: 1.12, gloss: 63, color: 0xe4ebf0 },
};

// The STEP has an open bore at LOAD. These dimensions describe the proposed
// add-on only. A Y-axis hinge on the -X edge lets the leaf swing down into it.
// All simulation units are kg, mm, rad, s.
export const FLAP = Object.freeze({
  radius: 7.05, thickness: 0.65, arm: 6.92, top: -105.56,
  massG: 0.50, maxAngle: 88, thresholdG: 4.5, damping: 46,
});
// A half sleeve on the far side can catch horizontal kick without occupying
// the space swept by the hinge. It is a separate proposed part, not in STEP.
export const GUIDE = Object.freeze({ radius: 7.28, wall: 0.8, top: -107.1, bottom: -124.15,
  halfAngle: 83, segments: 24 });
export function guideBlocks(model) {
  const { radius, wall, top, bottom, halfAngle, segments } = GUIDE;
  const step = 2 * halfAngle * Math.PI / (180 * segments);
  const [x, y] = model.stations.load;
  return Array.from({ length: segments }, (_, i) => {
    const a = (i + 0.5 - segments / 2) * step;
    const r = radius + wall / 2;
    return { center: [x + r * Math.cos(a), y + r * Math.sin(a), (top + bottom) / 2],
      size: [wall, 2 * (radius + wall) * Math.tan(step / 2), top - bottom], a };
  });
}
export const grams = (diameter, density) => Math.PI * diameter ** 3 / 6 * density * 1000;

// CAD face apertures, transformed from both Optical Sensor occurrences.
// The two conical openings are modeled as receiver and white emitter.
export const OPTICAL_HEADS = {
  top: { receiver: [-3.519, 5.769, -89.74], emitter: [3.481, 5.769, -89.74],
         aim: [0, 0, -1], exclude: ["top_sensor"] },
  side: { receiver: [3.462, -6.90, -86.926], emitter: [-3.538, -6.90, -86.926],
          aim: [0, 1, 0], exclude: ["side_sensor"] },
};


// Measured in the local frame of the sliding tray. Labels follow engraved
// compartment order, independent of the controller's requested motor target.
export function landed(sim, ball) {
  const [x,y,z] = sim.location(ball), r = ball.radius - 0.10;
  if (ball.exit?.hole === 0) {
    // Assembly 69 has an open channel into the rear extension.
    // The proposed removable insert closes it at Y=95.64.
    const room = Math.min(x + 11.8, 11.53182 - x, y - 60.79319, -130 - z,
                          z + 181.66, (sim.settings.retrofit ? 95.64 : 95.6) - y);
    const compression = ball.radius - room;
    if (compression > 0.30) return null;
    if (compression > 0.20) {
      const contacts = sim.partContacts(ball);
      if (!contacts.includes("bin_base_new") && !contacts.includes("rear_cover")) return null;
    }
    return "Steel";
  }
  if (!sim.settings.retrofit || ball.exit?.hole !== 3 || x < 19+r || x > 51-r ||
      z < -178.8+r || z > -128.6-r) return null;
  const local = y - sim.parts.get("tray").body.translation().y - 40.014398;
  return ["Clear","Wood","Opaque"].find((name,i) => Math.abs(local - (i-1)*20) <= 9-r) ?? null;
}
