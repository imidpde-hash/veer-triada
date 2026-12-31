// Particle update: pos += vel; vel += (target-pos)*k  (spring to humanoid shape)
const N=28000, FRAMES=120;
function bench(name,fn){ fn(); const t0=performance.now(); for(let f=0;f<FRAMES;f++) fn(); const ms=(performance.now()-t0)/FRAMES; console.log(name, ms.toFixed(3),'ms/frame', (1000/ms).toFixed(0),'fps-cap'); return ms; }
// float32 (current WebGL/JS way)
const px=new Float32Array(N),py=new Float32Array(N),vx=new Float32Array(N),vy=new Float32Array(N),tx=new Float32Array(N),ty=new Float32Array(N);
for(let i=0;i<N;i++){tx[i]=Math.sin(i)*100;ty[i]=Math.cos(i)*100;}
bench('float32 spring',()=>{for(let i=0;i<N;i++){vx[i]+=(tx[i]-px[i])*0.02;vy[i]+=(ty[i]-py[i])*0.02;vx[i]*=0.92;vy[i]*=0.92;px[i]+=vx[i];py[i]+=vy[i];}});
// plain int32 fixed point (scale 256)
const ix=new Int32Array(N),iy=new Int32Array(N),ivx=new Int32Array(N),ivy=new Int32Array(N),itx=new Int32Array(N),ity=new Int32Array(N);
for(let i=0;i<N;i++){itx[i]=Math.sin(i)*25600;ity[i]=Math.cos(i)*25600;}
bench('int32 fixed spring',()=>{for(let i=0;i<N;i++){ivx[i]+=((itx[i]-ix[i])>>6);ivy[i]+=((ity[i]-iy[i])>>6);ivx[i]=(ivx[i]*235)>>8;ivy[i]=(ivy[i]*235)>>8;ix[i]+=ivx[i];iy[i]+=ivy[i];}});
// Triada RNS n=8: moduli 255,256,257 (+redundant omitted for speed, note it)
const M=[255,256,257];
const rx=M.map(()=>new Int32Array(N)), ry=M.map(()=>new Int32Array(N));
const rvx=M.map(()=>new Int32Array(N)), rvy=M.map(()=>new Int32Array(N));
const rtx=M.map(m=>{const a=new Int32Array(N);for(let i=0;i<N;i++)a[i]=((Math.round(Math.sin(i)*100)%m)+m)%m;return a;});
const rty=M.map(m=>{const a=new Int32Array(N);for(let i=0;i<N;i++)a[i]=((Math.round(Math.cos(i)*100)%m)+m)%m;return a;});
bench('RNS 255/256/257 spring (no CRT back)',()=>{for(let c=0;c<3;c++){const m=M[c],X=rx[c],Y=ry[c],VX=rvx[c],VY=rvy[c],TX=rtx[c],TY=rty[c];
 for(let i=0;i<N;i++){VX[i]=((VX[i]+(((TX[i]-X[i])%m+m)%m>>2))%m);VY[i]=((VY[i]+(((TY[i]-Y[i])%m+m)%m>>2))%m);X[i]=(X[i]+VX[i])%m;Y[i]=(Y[i]+VY[i])%m;}}});
// CRT reconstruction cost alone (needed every frame to draw)
const out=new Float32Array(N);
bench('CRT reconstruct 28k x1 coord',()=>{for(let i=0;i<N;i++){out[i]=(rx[0][i]*32896+rx[1][i]*65793+rx[2][i]*32640)%16776960;}});
console.log('note: RNS spring above is NOT equivalent math: >>2 and damping in residue space, sign/comparison unavailable; CRT needed per frame to render.');
