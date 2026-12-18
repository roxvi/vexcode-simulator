// Isolate successive blockages by removing only the upstream obstruction.
import {initialize,SorterPhysics} from "./physics.mjs";
import {readFileSync,writeFileSync} from "node:fs";
const file = name=>new URL(name,import.meta.url);
const model=JSON.parse(readFileSync(file("model.json")));
await initialize();
const tests=[];
for(const omit of [[],["hopper_frame"],["hopper_frame","ramp"]]) {
 const sim=new SorterPhysics(model,{hopper:true,flap:true,omit});
 sim.setDiskAt("load");
 const ball=sim.addMarble("Wood",[0,29.241,5.3]);
 sim.advance(2);
 const result={omit,position:sim.location(ball),contacts:sim.partContacts(ball),stations:ball.stations,exit:ball.exit};
 tests.push(result);console.log(result);
 sim.world.free();
}
writeFileSync(file("downstream.json"),JSON.stringify({sha256:model.sha256,tests},null,2));
