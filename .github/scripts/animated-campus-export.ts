import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { buildHuman } from '../src/core/human';
import { DEFAULT_PARAMS } from '../src/core/params';
import { planExport, runExport, DEFAULT_EXPORT } from '../src/export';
import { nodeLibrary } from './node-assets';
const lib = await nodeLibrary();
const out = process.env.OUTPUT_DIR!;
mkdirSync(out, {recursive:true});
const chars = [
 {name:'A01_Asian_Male_Student_Casual', seed:91, gender:1, age:0.39, height:0.52, weight:0.48, hair:'short02', outfit:'male_casualsuit01', shoes:'shoes01'},
 {name:'A02_Asian_Female_Student_Casual',seed:92,gender:0,age:0.40,height:0.49,weight:0.45,hair:'long01',outfit:'female_casualsuit02',shoes:'shoes03'},
 {name:'A03_Asian_Male_Student_Jacket',seed:93,gender:1,age:0.45,height:0.55,weight:0.53,hair:'short01',outfit:'male_casualsuit05',shoes:'shoes06'},
 {name:'A04_Asian_Female_Student_Sport',seed:94,gender:0,age:0.44,height:0.48,weight:0.48,hair:'ponytail01',outfit:'female_sportsuit01',shoes:'shoes03'},
 {name:'A05_Asian_Male_Teacher',seed:95,gender:1,age:0.63,height:0.52,weight:0.60,hair:'short04',outfit:'male_elegantsuit01',shoes:'shoes02'},
 {name:'A06_Asian_Female_Teacher',seed:96,gender:0,age:0.62,height:0.49,weight:0.52,hair:'bob02',outfit:'female_elegantsuit01',shoes:'shoes02'}
];
for (const p of chars) {
 const params = {...DEFAULT_PARAMS, african:0.02, asian:0.94, caucasian:0.04, muscle:0.45, hairTint:'#33302b', eyes:'brownlight', detail:'high' as const, rig:'game' as const, animations:true, ...p};
 const character = await buildHuman(lib, params);
 const settings={...DEFAULT_EXPORT,format:'glb' as const,clips:['idle','walk','run','wave'],rootMotion:false};
 const file=await runExport(lib,character,planExport(character,settings));
 writeFileSync(join(out,file.name),file.data);
 console.log(file.name, file.data.length, planExport(character,settings).summary);
}
