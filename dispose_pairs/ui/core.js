// 處置配對統計核心：瀏覽器與 node（build.js）共用同一份，數字只有一個來源。
// R[code][i] = 第 i 個交易日漲跌幅，單位 0.01%（null = 無資料/停牌）。
var PC = (function () {
  var NORMAL = 30, PRE = 3, POST = 3, MINN = 20, ZWIN = 6;   // NORMAL＝統計期間（交易日），頁面可切換 30/60/120/240
  function themes(D, c) { return (D.ic && D.ic[c]) || []; }
  function shareTheme(D, a, b) { var B = themes(D, b); return themes(D, a).filter(function (t) { return B.indexOf(t) >= 0; }); }
  function setN(n) { NORMAL = n; MINN = Math.max(20, Math.round(n / 4)); }
  function N() { return NORMAL; }
  function pairs(a, b, i0, i1) {
    var x = [], y = [];
    for (var i = Math.max(0, i0); i <= i1; i++) {
      var u = a[i], v = b[i];
      if (u != null && v != null && i < a.length) { x.push(u / 100); y.push(v / 100); }
    }
    return [x, y];
  }
  function cs(x, y) { // 相關係數、跟漲比（x 對 y 的斜率：對手 y 漲 1%，x 跟多少）
    var n = x.length; if (n < 2) return { r: null, b: null, n: n };
    var mx = 0, my = 0, i; for (i = 0; i < n; i++) { mx += x[i]; my += y[i]; } mx /= n; my /= n;
    var sxy = 0, sxx = 0, syy = 0;
    for (i = 0; i < n; i++) { var dx = x[i] - mx, dy = y[i] - my; sxy += dx * dy; sxx += dx * dx; syy += dy * dy; }
    return { r: sxx > 0 && syy > 0 ? sxy / Math.sqrt(sxx * syy) : null, b: syy > 0 ? sxy / syy : null, n: n };
  }
  function seg(a, b, i0, i1) { var p = pairs(a, b, i0, i1); return cs(p[0], p[1]); }
  function diff(a, b, i) { return a[i] == null || b[i] == null ? 0 : (a[i] - b[i]) / 100; }
  // 累積價差：公告日收盤歸零。i>iT：公告後累加；i<iT：往回減。單位 %。
  function spread(a, b, iT, i) {
    var s = 0, k;
    if (i > iT) for (k = iT + 1; k <= i; k++) s += diff(a, b, k);
    else for (k = i + 1; k <= iT; k++) s -= diff(a, b, k);
    return s;
  }
  function volEq(ssf) { if (!ssf) return 0; return (ssf.std ? ssf.std.v : 0) + (ssf.small ? ssf.small.v / 20 : 0); }
  // 找對手：處置公告日（或今天）前的平常期 [iT-NORMAL-2, iT-3] 每日漲跌幅相關性最高、且有股期且期貨量夠
  function peers(D, code, iT, opt) {
    opt = opt || {}; var minVol = opt.minVol == null ? 100 : opt.minVol, top = opt.top || 8;
    var a = D.R[code]; if (!a) return [];
    // rolling：查詢頁用「最近 NORMAL 個交易日（含當天）」每天滾動；事件用公告日前的平常期 T−(NORMAL+2)~T−3
    var out = [], i0 = opt.rolling ? iT - NORMAL + 1 : iT - PRE - NORMAL + 1, i1 = opt.rolling ? iT : iT - PRE;
    for (var c in D.ssf) {
      if (c === code || !D.R[c]) continue;
      if (volEq(D.ssf[c]) < minVol) continue;
      if (opt.sameInd && D.stocks[c] && D.stocks[code] && D.stocks[c].ind !== D.stocks[code].ind) continue;
      if (opt.sameTheme && !shareTheme(D, c, code).length) continue;
      if (opt.onlyTheme && themes(D, c).indexOf(opt.onlyTheme) < 0) continue;
      var s = seg(a, D.R[c], i0, i1);
      if (s.n >= MINN && s.r != null) out.push({ code: c, r: s.r, b: s.b, n: s.n });
    }
    out.sort(function (x, y) { return y.r - x.r; });
    return out.slice(0, top);
  }
  // 一次處置事件 × 一個對手 的分段統計
  function eventStats(D, ev, peer) {
    var a = D.R[ev.code], b = D.R[peer]; if (!a || !b) return null;
    var iT = D.idx[ev.ann], iS = D.idx[ev.start], iE = D.idx[ev.end];
    if (iT == null) return null;
    if (iS == null) iS = iT + 1;
    if (iE == null) { iE = iS; while (iE + 1 < D.dates.length && D.dates[iE + 1] <= ev.end) iE++; }
    var last = D.dates.length - 1, o = { code: ev.code, peer: peer, ann: ev.ann, mkt: ev.mkt, off: ev.off };
    o.normal = seg(a, b, iT - PRE - NORMAL + 1, iT - PRE);
    o.pre = seg(a, b, iT - PRE + 1, iT);
    o.preS = spread(a, b, iT, iT - PRE);            // 平常期結束時的價差（相對公告日）
    o.disp = seg(a, b, iS, Math.min(iE, last));
    o.days = [];
    for (var i = iS; i <= Math.min(iE, last); i++) o.days.push({ d: D.dates[i], s: spread(a, b, iT, i), ra: a[i] == null ? null : a[i] / 100, rb: b[i] == null ? null : b[i] / 100 });
    o.ndisp = iE - iS + 1;
    o.done = iE + POST <= last;                       // 出關後 3 天是否已走完
    if (o.done) {
      o.post = seg(a, b, iE + 1, iE + POST);
      o.postS = spread(a, b, iT, iE + POST);
      var gap = -o.preS;                              // 進處置前 3 天累積出來的價差 = 公告日價差（以平常期結束為基準）
      o.gap = gap; o.after = gap + o.postS;           // 出關後第 3 天，以同一基準量的價差
      o.conv = Math.abs(o.after) < Math.abs(gap);
    }
    o.ann_i = iT; o.start_i = iS; o.end_i = iE;
    return o;
  }
  // 現在是發散還是收斂（判斷規則見統計邏輯頁）
  function state(D, code, peer, iNow) {
    var a = D.R[code], b = D.R[peer]; if (!a || !b) return null;
    if (iNow == null) iNow = D.dates.length - 1;
    var cur = 0, d3 = 0, k;
    for (k = iNow - ZWIN + 1; k <= iNow; k++) cur += diff(a, b, k);
    for (k = iNow - 2; k <= iNow; k++) d3 += diff(a, b, k);
    var sums = [], i0 = iNow - ZWIN - NORMAL + 1, i1 = iNow - ZWIN;
    for (var e = i0 + ZWIN - 1; e <= i1; e++) { var s = 0; for (k = e - ZWIN + 1; k <= e; k++) s += diff(a, b, k); sums.push(s); }
    var n = sums.length, mu = 0, sd = 0; sums.forEach(function (x) { mu += x; }); mu /= n;
    sums.forEach(function (x) { sd += (x - mu) * (x - mu); }); sd = Math.sqrt(sd / (n - 1));
    var z = sd > 0 ? (cur - mu) / sd : 0, dir = Math.sign(d3) * Math.sign(cur - mu), lab;
    if (Math.abs(z) < 1) lab = '正常';
    else if (Math.abs(d3) < 1) lab = '偏離・停滯';
    else lab = dir > 0 ? '發散' : '收斂';
    return { cur: cur, mu: mu, sd: sd, z: z, d3: d3, label: lab, strong: Math.abs(z) >= 2 };
  }
  // 彙總多個事件：平常期/前3天/後3天把所有事件的日資料串起來算；處置第 k 天用跨事件的同一天算
  function pool(D, list) {
    var g = { n: list.length, seg: {}, days: [], conv: 0, nconv: 0 };
    ['normal', 'pre', 'disp', 'post'].forEach(function (s) {
      var x = [], y = [];
      list.forEach(function (o) {
        var a = D.R[o.code], b = D.R[o.peer], r;
        if (s === 'normal') r = [o.ann_i - PRE - NORMAL + 1, o.ann_i - PRE];
        else if (s === 'pre') r = [o.ann_i - PRE + 1, o.ann_i];
        else if (s === 'disp') r = [o.start_i, Math.min(o.end_i, D.dates.length - 1)];
        else { if (!o.done) return; r = [o.end_i + 1, o.end_i + POST]; }
        var p = pairs(a, b, r[0], r[1]); x = x.concat(p[0]); y = y.concat(p[1]);
      });
      g.seg[s] = cs(x, y);
    });
    var sp = [], gp = [], ps = [];
    list.forEach(function (o) {
      sp.push(o.preS);
      if (o.done) { ps.push(o.postS); g.nconv++; if (o.conv) g.conv++; gp.push(o.gap); }
      o.days.forEach(function (d, k) {
        var t = g.days[k] || (g.days[k] = { x: [], y: [], s: [] });
        if (d.ra != null && d.rb != null) { t.x.push(d.ra); t.y.push(d.rb); }
        t.s.push(d.s);
      });
    });
    function avg(v) { return v.length ? v.reduce(function (p, q) { return p + q; }, 0) / v.length : null; }
    g.preS = { v: avg(sp), n: sp.length }; g.postS = { v: avg(ps), n: ps.length }; g.gap = { v: avg(gp), n: gp.length };
    g.days = g.days.map(function (t) { var c = cs(t.x, t.y); return { r: c.r, b: c.b, n: c.n, s: avg(t.s), ns: t.s.length }; });
    return g;
  }
  function prep(D) { D.idx = {}; D.dates.forEach(function (d, i) { D.idx[d] = i; }); return D; }
  return { themes: themes, shareTheme: shareTheme, setN: setN, N: N, peers: peers, eventStats: eventStats, state: state, pool: pool, prep: prep, volEq: volEq, NORMAL: NORMAL, PRE: PRE, POST: POST, ZWIN: ZWIN };
})();
if (typeof module !== 'undefined') module.exports = PC;
