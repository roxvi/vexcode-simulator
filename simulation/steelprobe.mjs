// Rear retention stress test. Sequential impacts without removing any balls.
import { initialize, SorterPhysics } from "./physics.mjs";
import { landed } from "./shared.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import assert from "node:assert/strict";
const file = (name) => new URL(name, import.meta.url);
const read = (name) => JSON.parse(readFileSync(file(name)));
const model = read("model.json");
model.parts.push(...read("retrofit.json"));
await initialize();
const sim = new SorterPhysics(model, { hopper:false, exposed:true, retrofit:true });
sim.setDiskAt("load");
const checks = [];
for (const dx of [0.25, -0.25, -0.5, 0.25, 0.5, -0.5, 0.75, 0]) {
  sim.addMarble("Steel", [dx, model.stations.load[1], -36]);
  sim.advance(1.2);
  const stack = sim.marbleBodies.map(ball => ({
    bin:landed(sim,ball), position:sim.location(ball), contacts:sim.partContacts(ball), exit:ball.exit
  }));
  checks.push(stack);
  assert(stack.every(b => b.bin === "Steel"), JSON.stringify(stack));
}
// Negative controls for the access window and a marble outside the floor.
for (const position of [[0,92.2,-161], [6,91,-160], [0,91,-175], [0,75,-176]]) {
  assert.equal(landed({settings:sim.settings, location:()=>position,partContacts:()=>[]}, {radius:6.35,exit:{hole:0}}),null);
}
// Replay the bottom marble of a seven-ball stack. Require positive
// contact evidence for any exceptional floor compression.
for (const supported of [true,false]) {
  const test = {settings:sim.settings, location:()=>[-2.84009,76.95676,-175.52582],
                partContacts:()=>supported ? ["bin_base_new","marble"] : ["marble"]};
  assert.equal(landed(test,{radius:6.35,exit:{hole:0}}),supported ? "Steel" : null);
}
writeFileSync(file("retention-results.json"),JSON.stringify(checks,null,2)+"\n");
console.log(checks.length,"consecutive steel catches, all retained");
sim.world.free();
