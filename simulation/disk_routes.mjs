// Direction and speed probes with the original lower plate and assumed steel flap.
// Use the same inspection pocket at the optical station for every run.
import {readFileSync,writeFileSync} from 'node:fs';
import {initialize,SorterPhysics,QUARTER} from './physics.mjs';
const file=name=>new URL(name,import.meta.url);
const m=JSON.parse(readFileSync(file('model.json')));
await initialize();
const sim=new SorterPhysics(m,{hopper:false,exposed:true,retrofit:false,flap:true});
const output={source:m.sha256,start:"optical",runs:[]};
for(const speed of [10,20,5,35]) for(const dir of ['forward','reverse']) for(const material of ['Clear','Wood','Opaque']){
  sim.resetMarbleTest('optical');
  const ball=sim.addMarble(material,m.stations.optical);
  sim.advance(.22);
  const initial=sim.location(ball);
  const target=dir==='forward'?-3*QUARTER:QUARTER;
  sim.motorCommand('disk',target,speed);
  sim.advance(Math.abs(target+2*QUARTER)/(12*speed)+1.55);
  const position=sim.location(ball);
  const [x,y,z]=position;
  const hole=ball.exit?.hole;
  const bin=z<-165 && sim.partContacts(ball).includes('bin_base') ?
    hole===1 && x>16 && y>45 && y<68 ? 'middle right' :
    hole===2 && x>16 && y<35 ? 'front right' :
    hole===0 && x<12 && x>-12 && y>60 ? 'rear' : 'unverified' : 'uncaught';
  output.runs.push({speed,dir,material,initial,position,bin,exit:ball.exit,contacts:sim.partContacts(ball),stations:ball.stations});
  console.log(speed,dir,material,bin,hole,position.map(x=>x.toFixed(1)));
  writeFileSync(file('disk-routes.json'),JSON.stringify(output,null,2)+'\n');
}
sim.world.free();
