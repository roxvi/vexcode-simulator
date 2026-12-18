import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { FLAP, MATERIALS, OPTICAL_HEADS, grams, guideBlocks, includePart } from "./shared.mjs";

const el = (id) => document.getElementById(id);
const param = (id) => Number(el(id).value);
const format = (x, n = 1) => x.toFixed(n);
const PALETTE = { hopper: 0xc99b57, shell: 0x91ad9e, guide: 0xe1b877, index: 0x8dbbc0,
                  tray: 0x2dc9ad, base: 0x79939b, optics: 0xbbcb96, lamp: 0xefaf57 };
const HIDDEN_IN_CUTAWAY = new Set(["middle_frame", "hopper_frame", "disk_cover"]);
const EXIT_NAMES = ["Rear steel bin", "Middle-right exit", "Front-right exit", "New guide"];
const STEP_TEXT = { steel_flap: "passive flap", flap_guide: "trial guide",
  feed_motor: "hopper motor", disk_motor: "inspection motor", light_base: "photocell housing",
  outlet_plate: "lower plate", bin_base: "collection base", middle_frame: "station floor",
  ramp_mount: "ramp mount", hopper_frame: "upper plate", drive_gear: "drive gear",
  side_sensor: "side Optical Sensor", top_sensor: "top Optical Sensor" };
let model, replay, data, running = false, previous = 0, time = 0, cycle = -1, checkpoint = -1;
let scene, renderer, camera, orbit, geometry, marquee, motionGroup, rayGroup, leaf, sleeve, opticalLeds, trail;
let worker, workerUrl, busy = false, focus = false, dirty = true;
let current = { hopper:false, flap:true, guide:false, lamp:true, diameter:12.7 };
const balls = new Map();
const cut = { value: true };
const initialEye = new THREE.Vector3(174, -266, 194);
const initialTarget = new THREE.Vector3(-5, 26, -62);
const guideEye = new THREE.Vector3(134, -200, 100);
const guideTarget = new THREE.Vector3(0, 33, -89);
const halfSection = [new THREE.Plane(new THREE.Vector3(-1, 0, 0), 0)];
const isTransfer = () => ["hopper12", "hopper1", "transfer"].includes(data?.scenario);
const vertsToGeom = (vertices, faces, center = [0, 0, 0]) => {
  const result = new THREE.BufferGeometry();
  result.setAttribute("position", new THREE.Float32BufferAttribute(
    Float32Array.from(vertices, (value, i) => value - center[i % 3]), 3));
  result.setIndex(new THREE.Uint32BufferAttribute(faces, 1));
  result.computeVertexNormals();
  return result;
};

function createScene() {
  const holder = el("viewport");
  scene = new THREE.Scene();
  scene.background = new THREE.Color(0x112225);
  camera = new THREE.PerspectiveCamera(38, 1, 1, 1700);
  camera.up.set(0, 0, 1);
  renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
  renderer.localClippingEnabled = true;
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
  renderer.domElement.setAttribute("aria-label", "Orbitable STEP model of the marble sorter");
  holder.prepend(renderer.domElement);
  orbit = new OrbitControls(camera, renderer.domElement);
  orbit.addEventListener("change", () => { dirty = true; });
  orbit.enableDamping = true;
  orbit.dampingFactor = 0.09;
  orbit.minDistance = 28;
  orbit.maxDistance = 790;
  resetView();

  scene.add(new THREE.HemisphereLight(0xf1f4db, 0x355957, 2.5));
  const main = new THREE.DirectionalLight(0xffe6bf, 2.6);
  main.position.set(125, -156, 210);
  scene.add(main);
  const fill = new THREE.DirectionalLight(0xbceaf6, 1.5);
  fill.position.set(-160, 140, 118);
  scene.add(fill);
  const grid = new THREE.GridHelper(410, 20, 0x65766b, 0x344647);
  grid.rotation.x = Math.PI / 2;
  grid.position.set(0, 20, -184.6);
  scene.add(grid);

  geometry = new THREE.Group();
  motionGroup = new THREE.Group();
  rayGroup = new THREE.Group();
  marquee = new THREE.Group();
  scene.add(geometry, motionGroup, rayGroup, marquee);
  const centerFor = { tray:[0,0,0], disk: model.diskCenter, disk_gear: model.diskCenter,
                      drive_gear: [32.622, 45.7666, -81], feed_wheel: model.feedCenter };
  for (const part of model.parts) {
    const center = centerFor[part.key];
    const object = new THREE.Mesh(vertsToGeom(part.vertices, part.indices, center),
      new THREE.MeshStandardMaterial({
        color: PALETTE[part.group],
        roughness: .62,
        metalness: part.group === "index" ? .19 : .04,
        side: THREE.DoubleSide,
      }));
    object.name = part.key;
    object.userData.group = part.group;
    if (center) object.position.set(...center);
    (center ? motionGroup : geometry).add(object);
  }
  const gold = new THREE.MeshStandardMaterial({ color: 0xf7b64d, metalness: .32, roughness: .38,
    emissive: 0x9f5511, emissiveIntensity: .38, side: THREE.DoubleSide });
  const [cx, cy] = model.stations.load;
  leaf = new THREE.Group();
  leaf.position.set(cx - FLAP.arm, cy, FLAP.top - FLAP.thickness / 2);
  const plate = new THREE.Mesh(new THREE.CylinderGeometry(FLAP.radius, FLAP.radius, FLAP.thickness, 64), gold);
  plate.rotation.x = Math.PI / 2;
  plate.position.x = FLAP.arm;
  leaf.add(plate);
  const pin = new THREE.Mesh(new THREE.CylinderGeometry(.38, .38, 5, 16),
    new THREE.MeshStandardMaterial({ color:0xffdc8e, roughness:.41, metalness:.45 }));
  leaf.add(pin);
  const ring = new THREE.Mesh(new THREE.RingGeometry(FLAP.radius - .32, FLAP.radius, 64),
    new THREE.MeshBasicMaterial({ color:0xffcc66, side:THREE.DoubleSide, depthTest:false }));
  ring.name = "flap-outline";
  ring.position.set(FLAP.arm, 0, FLAP.thickness / 2);
  ring.renderOrder = 9;
  leaf.add(ring);
  scene.add(leaf);
  sleeve = new THREE.Group();
  const sleeveMaterial = new THREE.MeshStandardMaterial({ color:0x7be6b8, transparent:true, opacity:.76 });
  for (const { size, center, a } of guideBlocks(model)) {
    const block = new THREE.Mesh(new THREE.BoxGeometry(...size), sleeveMaterial);
    block.position.set(...center);
    block.rotation.z = a;
    sleeve.add(block);
  }
  scene.add(sleeve);

  for (const from of model.lamps) {
    const light = new THREE.Mesh(new THREE.SphereGeometry(1.25, 10, 6),
      new THREE.MeshBasicMaterial({ color: 0xffd58d }));
    light.position.set(...from);
    rayGroup.add(light);
    const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(...from), new THREE.Vector3(...model.photocell),
    ]), new THREE.LineBasicMaterial({ color: 0xffc576, transparent: true, opacity: .50 }));
    rayGroup.add(line);
  }
  const cell = new THREE.Mesh(new THREE.RingGeometry(2.35, 3.10, 24),
    new THREE.MeshBasicMaterial({ color: 0xffd58d, side: THREE.DoubleSide }));
  cell.position.set(...model.photocell);
  rayGroup.add(cell);

  opticalLeds = Object.fromEntries(Object.entries(OPTICAL_HEADS).map(([key, head]) => {
    const diode = new THREE.Mesh(new THREE.SphereGeometry(1.28, 12, 8),
      new THREE.MeshBasicMaterial({ color: 0xdafaff, transparent: true, depthTest: false }));
    diode.position.set(...head.emitter);
    diode.renderOrder = 9;
    scene.add(diode);
    return [key, diode];
  }));
  trail = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({
    color: 0xf6bd60, transparent: true, opacity: .79, depthTest: false,
  }));
  trail.renderOrder = 8;
  scene.add(trail);

  const marker = new THREE.Mesh(new THREE.RingGeometry(8.2, 9, 30),
    new THREE.MeshBasicMaterial({ color: 0xe9d390, side: THREE.DoubleSide,
      transparent: true, opacity: .83, depthTest: false }));
  marker.name = "station";
  marker.renderOrder = 8;
  marquee.add(marker);
  // Exact section probe, 0.02 mm past the downstream lip of the 15 mm hole.
  // Draw its endpoints on the two measured surfaces in the X=0 section.
  const gap = new THREE.Group();
  gap.name = "transfer-gap";
  const measure = new THREE.MeshBasicMaterial({ color:0xff9876, depthTest:false });
  for (const [length, width, z] of [[12.397076, .23, -1.929917], [.23, 2.5, 4.268621], [.23, 2.5, -8.128455]]) {
    const bar = new THREE.Mesh(new THREE.BoxGeometry(.16, width, length), measure);
    bar.position.set(.1, 36.7618, z);
    bar.renderOrder = 12;
    gap.add(bar);
  }
  marquee.add(gap);
  const resize = () => {
    const { width, height } = holder.getBoundingClientRect();
    if (!width || !height) return;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    dirty = true;
  };
  new ResizeObserver(resize).observe(holder);
  resize();
}

function resetView() {
  focus = false;
  el("focus").setAttribute("aria-pressed", "false");
  camera.position.copy(current.exposed ? guideEye : initialEye);
  orbit.target.copy(current.exposed ? guideTarget : initialTarget);
  orbit.update();
  if (geometry) updateVisibility();
}

function closeUp() {
  focus = isTransfer() ? "transfer" : current.retrofit ? "bins" : "flap";
  el("focus").setAttribute("aria-pressed", "true");
  if (focus === "bins") {
    camera.position.set(149, 12, -13);
    orbit.target.set(21, 40, -148);
  } else if (focus === "transfer") {
    camera.position.set(64, 31, 3);
    orbit.target.set(0, 31, -1);
  } else {
    camera.position.set(52, 132, -65);
    orbit.target.set(0, 75, -109);
  }
  orbit.update();
  updateVisibility();
}

function updateVisibility() {
  const section = focus === "transfer";
  el("focus").textContent = isTransfer() ? "Jam section" : current.retrofit ? "Bin close-up" : "Flap close-up";
  marquee.getObjectByName("transfer-gap").visible = section;
  for (const group of [geometry, motionGroup]) {
    for (const object of group.children) {
      const name = object.name;
      const shell = ["tray","bin_base_new","outlet_plate_new","drop_guide"].includes(name) || HIDDEN_IN_CUTAWAY.has(name) || name === "bin_base" ||
        name.startsWith("detail_") || name === "load_guide" || name === "outlet_plate";
      const hidden = !includePart(name, current) ||
        (focus === "bins" && !["tray","bin_base_new","drop_guide","rear_cover","outlet_plate_new"].includes(name)) ||
        (section && !["hopper_frame", "ramp_mount"].includes(name)) ||
        (focus === "flap" && !["disk", "middle_frame", "outlet_plate", "load_guide", "disk_cover", "bin_base"].includes(name));
      object.visible = !hidden;
      const ghost = !section && cut.value && (shell || (focus && name === "disk"));
      object.material.clippingPlanes = section ? halfSection : null;
      object.material.color.setHex(section && name === "hopper_frame" ? PALETTE.shell :
        PALETTE[object.userData.group]);
      object.material.transparent = ghost;
      object.material.depthWrite = !ghost;
      object.material.opacity = ghost ? (name === "tray" ? .48 : focus ? .09 : name === "bin_base" ? .2 : .15) : 1;
    }
  }
  leaf.visible = !section && current.flap;
  leaf.getObjectByName("flap-outline").visible = cut.value;
  sleeve.visible = !section && current.flap && current.guide;
  el("legend-text").textContent = section ? "Lip gap 12.40 mm · Ø " + current.diameter + " mm ball" :
    current.retrofit ? "Teal tray · " + (focus === "bins" ? "steel at rear" : "proposed guide and passive flap") :
    !current.flap ? "STEP geometry · open inlet" :
    current.guide ? "Gold flap · trial guide in green" : "Gold flap · assumed geometry";
  document.querySelector(".dot").hidden = !current.flap || section;
}

function showReadings(readings = {}, sampled = false) {
  el("beam-value").textContent = readings.light ? readings.light.percent + "%" : "—";
  el("light-detail").textContent = !current.lamp ? "Lamp off" :
    !readings.light ? "No sample" : sampled ? "Last sample" : "Checkpoint";
  for (const name of ["top", "side"]) {
    const reading = readings[name];
    el(name + "-value").textContent = reading ? format(reading.brightness) + "%" : "—";
    el(name + "-detail").textContent = reading ?
      format(reading.hue, 0) + "° · " + (reading.near ? "near" : "far") : "No sample";
  }
}

function selectRow(index) {
  if (checkpoint === index) return;
  checkpoint = index;
  document.querySelectorAll("#checkpoints tr").forEach((row, i) => row.classList.toggle("selected", i === index));
  document.querySelectorAll(".batch-ball").forEach((b, i) => b.setAttribute("aria-pressed", String(i === index)));
  if (data.scenario === "replay") {
    const run = replay[index];
    el("prev").disabled = index < 1;
    el("next").disabled = index >= replay.length - 1;
    el("status").textContent = "Marble " + (index + 1) + " · " + run.expected + " · " + format(run.massG, 2) +
      " g. " + (run.exit === 0 ? "Rear catch confirmed. No optical scan." :
      "Measured catch in the " + run.cup.toLowerCase() + " bin.");
  } else showReadings(data.checkpoints[index].readings);
}

function updateTrail(index) {
  if (index === cycle) return;
  cycle = index;
  const points = data.scenario === "replay" ? replay[cycle].frames : data.frames;
  trail.geometry.dispose();
  trail.geometry = new THREE.BufferGeometry().setFromPoints(points.map((item) =>
    new THREE.Vector3(...item.balls.at(-1).p)));
}

function showFrame(frame, index) {
  dirty = true;
  const { angles, stage } = frame;
  const recorded = data.scenario === "replay";
  const runIndex = recorded ? frame.cycle : 0;
  updateTrail(runIndex);
  motionGroup.getObjectByName("disk").rotation.z = THREE.MathUtils.degToRad(angles.disk);
  motionGroup.getObjectByName("disk_gear").rotation.z = THREE.MathUtils.degToRad(angles.disk);
  motionGroup.getObjectByName("drive_gear").rotation.z = THREE.MathUtils.degToRad(angles.drive);
  motionGroup.getObjectByName("feed_wheel").rotation.z = THREE.MathUtils.degToRad(angles.feed);
  motionGroup.getObjectByName("tray").position.y = angles.tray ?? 0;
  if (current.retrofit) el("legend-text").textContent = "Teal tray · " + format(angles.tray ?? 0) + " mm · proposed hardware";
  const angle = Math.max(0, frame.flap?.angle ?? 0);
  leaf.rotation.y = THREE.MathUtils.degToRad(angle);
  const peak = recorded ? replay[runIndex].peak : data.checkpoints.at(-1).flap?.peak;
  el("flap-value").textContent = current.flap ? format(angle, 0) + "°" : "—";
  el("flap-detail").textContent = current.flap ? "Peak " + format(peak ?? 0, 0) + "°" : "No flap";
  el("stage").textContent = (recorded ? (runIndex + 1) + "/12 · " : "") + stage;
  el("clock").textContent = format(frame.time, 2) + " s";
  el("encoder-value").textContent = format(angles.motor) + "°";
  for (const object of balls.values()) object.visible = false;
  for (const ball of frame.balls) {
    let object = balls.get(ball.id);
    if (!object) {
      const color = MATERIALS[ball.material].color;
      object = new THREE.Mesh(new THREE.SphereGeometry(1, 36, 22),
        new THREE.MeshStandardMaterial({ color, emissive:color, emissiveIntensity:.2 }));
      const outline = new THREE.Mesh(new THREE.SphereGeometry(1.04, 14, 10),
        new THREE.MeshBasicMaterial({ color: 0xf9e5aa, wireframe:true, transparent:true,
          opacity:.54, depthTest:false }));
      outline.renderOrder = 10;
      outline.name = "position-outline";
      object.add(outline);
      balls.set(ball.id, object);
      scene.add(object);
    }
    const outline = object.getObjectByName("position-outline");
    outline.visible = cut.value && focus !== "transfer";
    outline.material.color.setHex(MATERIALS[ball.material].color);
    const material = object.material;
    material.color.setHex(MATERIALS[ball.material].color);
    material.emissive.setHex(MATERIALS[ball.material].color);
    material.roughness = ball.material === "Steel" ? .16 : .42;
    material.metalness = ball.material === "Steel" ? .52 : .05;
    material.transparent = ball.material === "Clear";
    material.opacity = material.transparent ? .60 : 1;
    object.visible = true;
    object.position.set(...ball.p);
    object.scale.setScalar(current.diameter / 2);
  }
  const marker = marquee.getObjectByName("station");
  const station = recorded ? (stage.startsWith("LIGHT") ? "beam" : stage.startsWith("OPTICAL") ? "optical" :
    stage.startsWith("RELEASE") ? "drop" : "load") : stage.toLowerCase().replace("probe ", "");
  const anchor = model.stations[station];
  marker.visible = !!anchor && !focus && cut.value;
  if (anchor) marker.position.set(anchor[0], anchor[1], -88);
  rayGroup.visible = !focus && current.lamp && station === "beam";
  for (const [key, diode] of Object.entries(opticalLeds)) {
    const power = recorded ? frame.power[key] : current[key];
    diode.visible = !focus && station === "optical" && power > 0;
    diode.material.opacity = power / 100;
  }
  trail.geometry.setDrawRange(0, (recorded ? frame.local : index) + 1);
  trail.visible = cut.value && focus !== "transfer";
  if (recorded) {
    selectRow(runIndex);
    showReadings(frame.readings, true);
  } else {
    const next = data.checkpoints.findIndex((point) => point.t >= frame.time - .0001);
    selectRow(next < 0 ? data.checkpoints.length - 1 : next);
  }
}

function renderHeadings(labels) {
  const header = el("headings");
  header.replaceChildren();
  const row = header.insertRow();
  for (const label of labels) {
    const cell = document.createElement("th");
    cell.scope = "col";
    cell.textContent = label;
    row.append(cell);
  }
  el("checkpoints").replaceChildren();
}

function addRow(label, cells, jump) {
  const row = el("checkpoints").insertRow();
  const button = document.createElement("button");
  button.type = "button";
  button.className = "jump";
  button.textContent = label;
  button.addEventListener("click", jump);
  row.insertCell().append(button);
  for (const value of cells) row.insertCell().textContent = value;
}

function prepareReplay() {
  const frames = [], starts = [];
  let t = 0;
  renderHeadings(["Marble", "Input", "Measured bin", "Opening", "Peak opening", "Mass"]);
  let matched = 0;
  replay.forEach((run, i) => {
    starts.push(t);
    run.frames.forEach((f, j) => frames.push({ ...f, time:t + f.time, cycle:i, local:j }));
    t += run.frames.at(-1).time + .2;
    if (run.cup === run.expected) matched++;
    addRow("Play " + (i + 1), [run.expected, run.cup, EXIT_NAMES[run.exit] ?? "Unverified",
      format(run.peak, 1) + "°", format(run.massG, 2) + " g"], () => playBall(i));
  });
  el("batch-total").textContent = matched + " / " + replay.length;
  el("results-heading").textContent = "V5 hand-load replay";
  el("findings").textContent = "Three per bin. Each catch was checked again after subsequent tray movements. Empty disk returns are skipped.";
  return { scenario:"replay", frames, starts };
}

function report(run) {
  el("results-heading").textContent = "Live path results";
  renderHeadings(["Checkpoint", "Marble location", "Contacts", "Peak flap", "Light"]);
  for (const point of run.checkpoints) {
    const positions = new Map(), contacts = new Set();
    for (const ball of point.balls) {
      positions.set(ball.destination, (positions.get(ball.destination) ?? 0) + 1);
      for (const name of ball.contacts) contacts.add(STEP_TEXT[name] ?? name.replaceAll("_", " "));
    }
    const where = Array.from(positions, ([name, n]) => point.balls.length > 1 ? n + " × " + name : name).join(" · ");
    addRow(point.name, [where, [...contacts].join(", ") || "—",
      point.flap ? format(point.flap.peak, 1) + "°" : "—", point.readings.light.percent + "%"],
    () => { play(false); seek(point.t); });
  }
  const last = run.checkpoints.at(-1);
  const ball = last.balls[0];
  const mass = format(ball.massG, 2) + " g";
  let result;
  if (run.scenario === "access") {
    result = run.blockers.length ? "Straight entry blocked by " +
      run.blockers.map(({ name }) => STEP_TEXT[name] ?? name.replaceAll("_", " ")).join(", ") + "." :
      "Clear straight entry to the lower guide.";
  } else if (run.scenario === "hopper12") {
    const load = last.balls.filter(b => b.stations.load !== undefined).length;
    const escaped = last.balls.filter(b => b.destination === "outside the assembly").length;
    result = load + " of 12 reached LOAD. " + escaped + " left the assembly in this forced-feed test.";
  } else if (ball.destination === "outside the assembly" || ball.exit?.hole === -1) {
    result = "Missed the drilled exits. Check the release height and the flap guide.";
  } else if (ball.exit?.hole >= 0) {
    const reached = current.retrofit ? !!ball.bin : ball.position[2] < -165;
    const where = EXIT_NAMES[ball.exit.hole];
    result = where + " · crossed at " + format(ball.exit.time, 2) + " s. ";
    if (!reached) result += "Arrival unconfirmed.";
    else if (run.scenario === "hole") result += "Isolated exit probe.";
    else if (ball.exit.hole === 0) result += current.flap && ball.material === "Steel" ?
      "Steel bypassed inspection." : "The marble bypassed inspection.";
    else if (current.retrofit) result += ball.bin ? "Measured bin · " + ball.bin : "No verified catch.";
    else result += "Original plate. No automatic bin selection.";
  } else if (run.held && run.scenario === "flap") {
    result = ball.material === "Steel" ? "Steel stayed on the flap. Check the opening load." :
      "The closed flap supported this marble.";
  } else if (ball.contacts.includes("ramp_mount")) result = "Blocked where the hopper plate meets the ramp mount.";
  else if (ball.contacts.includes("outlet_plate")) result = "The marble stopped on the solid section of the lower plate.";
  else if (run.held === false) result = "Load did not settle. Inspect the flap and pocket.";
  else result = "Final location · " + ball.destination;
  el("findings").textContent = result;
  el("status").textContent = (last.balls.length === 1 ? mass + " · " : "") + result;
}

function seek(seconds) {
  if (!data) return;
  const frames = data.frames;
  const end = frames.at(-1).time;
  time = Math.min(end, Math.max(0, seconds));
  let lo = 0, hi = frames.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (frames[mid].time <= time + .000001) lo = mid;
    else hi = mid - 1;
  }
  el("timeline").value = Math.round(10000 * time / Math.max(end, .001));
  showFrame(frames[lo], lo);
}

function play(active) {
  running = active;
  previous = performance.now();
  el("play").textContent = active ? "Pause" : data && time > 0 && time < data.frames.at(-1).time ? "Resume" : "Replay";
}

let until = null;
function tick(now) {
  if (running && data) {
    const end = until ?? data.frames.at(-1).time;
    const next = time + Math.max(0, now - previous) / 1000 * param("rate");
    previous = now;
    seek(Math.min(next, end));
    if (next >= end) {
      play(false);
      until = null;
    }
  }
  orbit.update();
  if (dirty) {
    renderer.render(scene, camera);
    dirty = false;
  }
  requestAnimationFrame(tick);
}

function present(result, params) {
  const switchAssembly = params.exposed !== current.exposed || params.hopper !== current.hopper;
  data = result;
  current = params;
  checkpoint = -1;
  cycle = -1;
  until = null;
  if (["flap", "transfer"].includes(result.scenario)) closeUp();
  else if (focus || switchAssembly) resetView();
  else updateVisibility();
  if (data.scenario !== "replay") report(data);
  el("timeline").disabled = false;
  el("play").disabled = false;
  seek(0);
  play(true);
}

function playBall(index) {
  if (busy || index < 0 || index >= replay.length) return;
  if (data?.scenario !== "replay" || el("test").value !== "replay") launchReplay();
  const start = data.starts[index];
  until = start + replay[index].frames.at(-1).time;
  seek(start);
  play(true);
}

function launchReplay() {
  el("test").value = "replay";
  updateTestControls();
  present(prepareReplay(), { hopper:false, retrofit:true, exposed:true, flap:true, guide:false, lamp:true, diameter:12.7 });
}

function updateTestControls() {
  const name = el("test").value;
  const recorded = name === "replay", many = name === "hopper12";
  el("replay-panel").hidden = !recorded;
  el("parameters").hidden = recorded;
  el("tray-row").hidden = name !== "hand" || el("inlet").value === "bare";
  el("station-row").hidden = name !== "station";
  el("hole-row").hidden = name !== "hole";
  const inlet = ["hand","flap","hopper1","hopper12"].includes(name) ||
    (name === "station" && el("station").value === "load");
  el("inlet-row").hidden = !inlet;
  el("mass-row").hidden = many;
  el("height-row").hidden = !["hand","flap"].includes(name) && !(name === "station" && el("station").value === "load");
  el("threshold-row").hidden = !inlet || el("inlet").value === "bare";
  el("damping").parentElement.hidden = el("threshold-row").hidden;
  el("speed").parentElement.hidden = name !== "hand";
  el("trim").parentElement.hidden = !["hand", "flap", "station"].includes(name);
  for (const id of ["park", "direction"]) el(id).parentElement.hidden = !(many || name === "hopper1");
  for (const input of document.querySelectorAll("#parameters input, #parameters select")) {
    input.disabled = recorded || !!input.closest("[hidden]") || (input.id === "material" && many);
  }
  const g = grams(param("diameter"), MATERIALS[el("material").value].density);
  el("mass").placeholder = "Auto · " + format(g, 2);
  const mass = "Blank mass uses " + format(g, 2) + " g. ";
  el("mass-hint").textContent = many ? "Three of each material. This diagnostic advances 12 times even if the transfer blocks." :
    name === "access" ? "Checks the full assembly above the guide, starting 95 mm above the CAD origin." :
    mass + (!inlet ? "The marble starts at the selected checkpoint." : el("threshold-row").hidden ?
      "The marble starts inside the STEP assembly with no flap." : name.startsWith("hopper") ?
      "The hopper test keeps all upper parts." : name === "hand" ? "Manual tray target for a live physics test. The V5 replay uses the classifier." : "Upper feed removed. Opening load is measured at the flap center.");
  if (!busy) el("run").textContent = recorded ? "Play all 12" : "Run test";
}

function setBusy(value) {
  busy = value;
  el("test").disabled = value;
  el("run").classList.toggle("cancel", value);
  if (value) {
    el("run").textContent = "Cancel test";
    el("play").disabled = el("timeline").disabled = true;
    for (const input of document.querySelectorAll("#parameters input, #parameters select")) input.disabled = true;
    el("status").textContent = "Computing sphere contacts, hinge motion and light paths…";
  } else {
    el("play").disabled = el("timeline").disabled = !data;
    updateTestControls();
  }
}

function cancel(message) {
  worker?.terminate();
  worker = null;
  setBusy(false);
  el("status").textContent = message;
}

function run() {
  if (busy) return cancel("Test canceled. The previous result is still available.");
  if (el("test").value === "replay") {
    el("rate").value = "4";
    launchReplay();
    return;
  }
  const scenario = el("test").value;
  const inlet = scenario === "access" ? "bare" : el("inlet-row").hidden ? "flap" : el("inlet").value;
  const hopper = ["hopper1", "hopper12", "transfer", "access"].includes(scenario) || inlet === "bare";
  const retrofit = !el("tray-row").hidden && el("tray-setting").value !== "original";
  const mechanics = { hopper, retrofit, exposed:!hopper,
    diameter:param("diameter"), feedHome:el("park").disabled ? 45 : param("park"), flap:inlet !== "bare",
    damping:el("damping").disabled ? FLAP.damping : param("damping"),
    guide:inlet === "guide", thresholdG:el("threshold").disabled ? FLAP.thresholdG : param("threshold") };
  const options = { selector: retrofit ? param("tray-setting") : 0, material:el("material").value, stage:el("station").value, hole:param("hole"),
    direction:param("direction"), trim:el("trim").disabled ? 0 : param("trim"), speed:param("speed"), offset:param("offset"),
    room:param("room"), beamSpan:param("span"), top:param("top"), side:param("side"),
    lamp:el("lamp").checked, massG:param("mass"), height:param("height") };
  if (scenario === "hopper12") options.massG = 0;
  play(false);
  setBusy(true);
  try {
    if (!worker) {
      worker = new Worker(workerUrl);
      worker.postMessage({ model });
    }
    worker.onerror = (event) => cancel("Simulation stopped. " + event.message);
    worker.onmessage = ({ data:response }) => {
      if (response.ready) return;
      if (response.error) return cancel("Simulation stopped. " + response.error);
      setBusy(false);
      el("rate").value = scenario === "flap" ? ".15" : scenario === "hopper12" ? "4" : "1";
      present(response.result, { ...mechanics, ...options });
    };
    worker.postMessage({ mechanics, options, scenario });
  } catch (error) {
    cancel("Simulation stopped. " + error.message);
  }
}

async function unpack(id, json = true) {
  const bytes = Uint8Array.from(atob(el(id).textContent.trim()), (c) => c.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  const result = new Response(stream);
  return json ? result.json() : result.text();
}

async function boot() {
  const [diagram, report] = await Promise.all([unpack("path-diagram", false), unpack("test-report", false)]);
  el("map").srcdoc = diagram;
  el("download-report").href = URL.createObjectURL(new Blob([report], { type:"text/markdown;charset=utf-8" }));
  el("results").addEventListener("click", () => {
    if (data) play(false);
    el("summary").showModal();
  });
  el("dismiss").addEventListener("click", () => el("summary").close());
  [model, replay] = await Promise.all([unpack("cad"), unpack("recorded")]);
  model.parts.push(...await unpack("retrofit"));
  workerUrl = URL.createObjectURL(new Blob([el("engine").textContent], { type:"text/javascript" }));
  createScene();
  for (const name of ["test", "station", "inlet", "material", "diameter"]) {
    el(name).addEventListener("change", () => {
      if (name === "test") {
        play(false);
        el("status").textContent = "Select your settings and run the test.";
        if (el("test").value === "replay") launchReplay();
      }
      updateTestControls();
    });
  }
  replay.forEach((ball, i) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "batch-ball";
    button.setAttribute("aria-label", "Replay marble " + (i + 1) + ", " + ball.expected);
    const number = document.createElement("span"), marker = document.createElement("i");
    marker.style.backgroundColor = "#" + MATERIALS[ball.expected].color.toString(16).padStart(6, "0");
    number.append(marker, String(i + 1).padStart(2, "0"));
    button.append(number, ball.expected);
    button.addEventListener("click", () => playBall(i));
    el("batch-list").append(button);
  });
  el("prev").addEventListener("click", () => playBall(checkpoint - 1));
  el("next").addEventListener("click", () => playBall(checkpoint + 1));
  el("setup").addEventListener("submit", (event) => { event.preventDefault(); run(); });
  el("cutaway").addEventListener("click", () => {
    cut.value = !cut.value;
    el("cutaway").setAttribute("aria-pressed", String(cut.value));
    updateVisibility();
    seek(time);
  });
  el("view").addEventListener("click", () => { resetView(); seek(time); });
  el("focus").addEventListener("click", () => { if (focus) resetView(); else closeUp(); seek(time); });
  el("play").addEventListener("click", () => {
    if (!running && time >= data.frames.at(-1).time) seek(0);
    play(!running);
  });
  el("timeline").addEventListener("input", () => {
    until = null;
    seek(data.frames.at(-1).time * param("timeline") / 10000);
    play(false);
  });
  el("run").disabled = false;
  el("rate").value = "2";
  launchReplay();
  requestAnimationFrame(tick);
}

boot().catch((error) => {
  el("stage").textContent = "Simulator unavailable";
  el("status").textContent = error.message + " · Open the file in a browser with WebGL 2.";
  console.error(error);
});
