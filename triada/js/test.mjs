import {fold,nfold,RNS,triadaTag,triadaVerify} from './triada.js';
import assert from 'node:assert';
for(let x=0;x<100000;x+=137){assert.equal(fold(x,8),x%255);assert.equal(nfold(x,8),x%257);}
const r=new RNS(16); console.log('moduli',r.moduli,'M',r.M);
for(const x of [0,1,262144,123456789%r.M]){const t=r.to(x);assert.ok(r.consistent(t));
  for(let i=0;i<4;i++){const bad=[...t];bad[i]=(bad[i]+1)%r.moduli[i];assert.ok(!r.consistent(bad),'single error must be caught');}}
const tag=triadaTag(new TextEncoder().encode('Semmicore task')); assert.ok(triadaVerify(tag));
console.log('ALL OK',tag);
