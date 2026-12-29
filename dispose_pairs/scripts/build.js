// 讀 data/raw.json → 每筆新制處置事件找最相關的股期對手 → 算分組統計 → data/data.json；再把 core.js 內嵌進 index.html
const fs = require('fs');
const B = '/mnt/project-files/dispose_pairs';
const PC = require(B + '/ui/core.js');
const D = PC.prep(JSON.parse(fs.readFileSync(B + '/data/raw.json', 'utf8')));
const rows = [];
for (const ev of D.events) {
  const iT = D.idx[ev.ann];
  if (iT == null || iT < PC.N() + PC.PRE || !D.R[ev.code]) continue;
  const p = PC.peers(D, ev.code, iT, { top: 1 })[0];
  if (!p) continue;
  const o = PC.eventStats(D, ev, p.code);
  if (o) { o.pr0 = p.r; rows.push(o); }
}
const groups = {};
for (const t of [0, 0.5, 0.7]) for (const m of ['全部', '上市', '上櫃']) for (const f of ['全部', '初犯', '再犯']) {
  const L = rows.filter(o => (m === '全部' || o.mkt === m) && (f === '全部' || o.off === f) && o.pr0 >= t);
  groups[m + '|' + f + '|' + t] = PC.pool(D, L);
}
const slim = rows.map(o => ({ code: o.code, peer: o.peer, ann: o.ann, mkt: o.mkt, off: o.off, nr: o.normal.r, nn: o.normal.n, pr: o.pre.r, dr: o.disp.r, dn: o.disp.n,
  db: o.disp.b, por: o.post ? o.post.r : null, preS: o.preS, days: o.days.map(d => d.s), postS: o.postS, gap: o.gap, after: o.after, conv: o.conv, done: o.done }));
fs.writeFileSync(B + '/data/evrows.json', JSON.stringify({ pooled: groups, evrows: slim }));
const out = Object.assign({}, D);
delete out.idx;
// 題材＝櫃買中心產業價值鏈（官方）的「產業鏈·類別」，一檔可多個（2026-12-29 用戶要同題材）
try {
  const ic = JSON.parse(fs.readFileSync(B + '/data/ic_chain.json', 'utf8'));
  out.ic = {}; out.ic_asof = ic.asof;
  for (const c in D.stocks) if (ic.map[c]) out.ic[c] = [...new Set(ic.map[c].map(t => t[0] + '·' + t[1]))];
} catch (e) { console.error('ic_chain.json 讀不到，題材欄留空', e.message); }
fs.writeFileSync(B + '/data/data.json', JSON.stringify(out));
const tpl = fs.readFileSync(B + '/ui/template.html', 'utf8');
fs.writeFileSync(B + '/ui/index.html', tpl.replace('/*CORE*/', () => fs.readFileSync(B + '/ui/core.js', 'utf8')));
// 併進處置雷達用的版本（2026-12-29）：放在雷達 App 裡當 pairs.html，資料檔叫 pairs.json
const page = fs.readFileSync(B + '/ui/index.html', 'utf8');
if (!page.includes("fetch('data.json')")) throw new Error('embed: 找不到 fetch(data.json)');
fs.writeFileSync(B + '/ui/embed.html', page.replace("fetch('data.json')", "fetch('pairs.json')"));
const g = groups['全部|全部|0'];
console.log('OK events', rows.length, 'asof', D.asof, 'conv', g.conv + '/' + g.nconv, 'size', (fs.statSync(B + '/data/data.json').size / 1e6).toFixed(2) + 'MB');
