// Triada prototype for Semmicore — port of F0 ideas (ring fold/nfold, RNS redundant channel)
// Source model: NucBox app\triada\{ring,rns,sieve}.py (Imre Mindak)
// Use: exact integer checks (integrity, divisibility), NOT float particle physics.
export function fold(x,k){const m=(1<<k)-1;let s=0;while(x>0){s+=x&m;x=Math.floor(x/(1<<k));}while(s>m)s=(s&m)+(s>>k);return s===m?0:s;}
export function nfold(x,k){let s=0,sign=1;while(x>0){s+=sign*(x&((1<<k)-1));x=Math.floor(x/(1<<k));sign=-sign;}const mod=(1<<k)+1;return ((s%mod)+mod)%mod;}
export class RNS{
  constructor(n=16){this.n=n;this.info=[2**n-1,2**n,2**n+1];
    let k=n+1; while(true){const m=2**k-1; if(m>Math.max(...this.info)&&this.info.every(q=>gcd(m,q)===1)){this.redundant=m;break;} k++;}
    this.moduli=[...this.info,this.redundant]; this.M=this.info.reduce((a,b)=>a*b,1);}
  to(x){return this.moduli.map(m=>x%m);}
  add(a,b){return a.map((v,i)=>(v+b[i])%this.moduli[i]);}
  mul(a,b){return a.map((v,i)=>(v*b[i])%this.moduli[i]);}
  consistent(r){ // redundant channel catches any single-channel error (BigInt: M_all > 2^53)
    const Mall=this.moduli.reduce((a,b)=>a*BigInt(b),1n);
    let x=0n; for(let i=0;i<this.moduli.length;i++){const m=this.moduli[i],Mi=Mall/BigInt(m);x+=BigInt(r[i])*Mi*BigInt(modInv(Number(Mi%BigInt(m)),m));}
    return (x%Mall)<BigInt(this.M);}
}
function gcd(a,b){return b?gcd(b,a%b):a;}
function modInv(a,m){let [t,nt,r,nr]=[0,1,m,a];while(nr){const q=Math.floor(r/nr);[t,nt]=[nt,t-q*nt];[r,nr]=[nr,r-q*nr];}return t<0?t+m:t;}
// Integrity tag for a task/file payload: three ring folds + RNS consistency.
// Any single-channel corruption is detected, like Baba Yaga double-check.
export function triadaTag(bytes){
  let a=0,b=0,c=0; for(const by of bytes){a=(a+by)%65535;b=(b*257+by)%65537;c=(c*31+by)%65536;}
  const rns=new RNS(16); const x=(a*65536+b)%rns.M;
  return {fold:a,nfold:b,plain:c,rns:rns.to(x),x};
}
export function triadaVerify(tag){const r=new RNS(16);return r.consistent(tag.rns);}
