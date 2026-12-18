import { initialize, SorterPhysics } from './physics.mjs';
import { runScenario } from './scenarios.mjs';
import { readFileSync,writeFileSync } from 'node:fs';
const file=name=>new URL(name,import.meta.url);
const model=JSON.parse(readFileSync(file('model.json')));
await initialize();
const results={source:model.sha256, tests:[]};
for(const [name, material, direction] of [['hopper1','Steel',1],['hopper1','Wood',-1],['transfer','Clear',1],['hand','Wood',1],['hand','Clear',1],['hand','Opaque',1],['hopper12','Steel',1]]) {
 const sim=new SorterPhysics(model,{hopper:name!=='hand', exposed:name==='hand',flap:true});
 const run=runScenario(sim,name,{material,direction});
 const last=run.checkpoints.at(-1).balls;
 const test={name,material,direction,atLoad:last.filter(b=>b.stations.load!==undefined).length,last};
 console.log(name,material,direction,test.atLoad,last.map(b=>[b.position,b.contacts,b.exit?.hole]));
 results.tests.push(test);
 writeFileSync(file('current-paths.json'),JSON.stringify(results,null,2));
 sim.world.free();
}
