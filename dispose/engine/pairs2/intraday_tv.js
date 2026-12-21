// 在 TradingView 頁面內執行：window.__K[sym] = Float64Array [t,o,h,l,c]*N (5 分 K)；window.__CS = 壓縮事件日規格字串
// 每個事件日、每個門檻(LU/9/7/5%)：處置股第一次碰到門檻的 5 分 K → 在門檻價(或該根開盤若已跳過)空；
// 配對股在同一根收盤價買（保守：比碰價晚一點）；兩邊都在當天最後一根收盤平倉。
(()=>{
const TZ=8*3600, ds=t=>new Date((t+TZ)*1000).toISOString().slice(5,10).replace('-',''), hm=t=>{const d=new Date((t+TZ)*1000);return d.getUTCHours()*100+d.getUTCMinutes();};
const dayBars=(sym,md)=>{const a=__K[sym]; if(!a) return null; const out=[]; for(let i=0;i<a.length;i+=5){ if(ds(a[i])===md) out.push([a[i],a[i+1],a[i+2],a[i+3],a[i+4]]);} return out.length?out:null;};
const res=[];
for(const row of __CS.split(';')){
  const [id,md,prev,lu,og,k,pp]=row.split('|'); const sym=(id[0]=='P'?'O':'L')+id.slice(1);
  const B=dayBars(sym,md); if(!B) {res.push(id+'|'+md+'|nobar'); continue;}
  const P=(pp?pp.split(','):[]).map(x=>x.split(':')).map(([p,pc])=>({p,pc:+pc,B:dayBars('O'+p,md)})).filter(x=>x.B);
  const dClose=B[B.length-1][4]; const parts=[id,md,og,k,dClose,P.length];
  for(const th of ['LU',0.09,0.07,0.05]){
    const lvl= th==='LU'? +lu : +prev*(1+th);
    const i=B.findIndex(b=>b[2]>=lvl-1e-9);
    if(i<0){parts.push('-');continue;}
    const entry=Math.max(lvl,B[i][1]); const T=B[i][0];
    let lowAfter=Infinity; for(let j=i;j<B.length;j++) lowAfter=Math.min(lowAfter,B[j][3]);
    let pa=[],pb=[],po=[];
    for(const x of P){ const j=x.B.findIndex(b=>b[0]>=T); if(j<0) continue; const px=x.B[j][4], pc=x.B[x.B.length-1][4];
      pa.push(pc/px-1); pb.push(px/x.pc-1); }
    const m=a=>a.length?a.reduce((s,v)=>s+v,0)/a.length:NaN;
    parts.push([hm(T),entry.toFixed(2),lowAfter,m(pa).toFixed(4),m(pb).toFixed(4)].join(':'));
  }
  res.push(parts.join('|'));
}
window.__RES=res.join('\n'); return res.length;
})()
