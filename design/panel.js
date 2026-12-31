/* ==========================================================
   tsung 面板設計庫 panel.js  v1（2026-12-21）
   小工具：數字格式、漲跌上色、表格排序、點格子看細節、深淺切換
   用法：<script src="panel.js"></script> 後用 window.P
   ========================================================== */
(function(){
  const P = {};

  // ---- 數字格式 ----
  P.num = (v, d=2) => v==null||isNaN(v) ? '—' : Number(v).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
  P.int = v => v==null||isNaN(v) ? '—' : Math.round(v).toLocaleString('en-US');
  P.pct = (v, d=2) => v==null||isNaN(v) ? '—' : (v>0?'+':'') + Number(v).toFixed(d) + '%';
  P.sgn = (v, d=2) => v==null||isNaN(v) ? '—' : (v>0?'+':'') + P.num(v,d);
  P.cls = v => v>0 ? 'up' : v<0 ? 'dn' : 'flat';          // 紅漲綠跌
  P.esc = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

  // 比平均高就上色：v ÷ avg ≥ 1 → 淡色；≥ hi → 深色
  P.heat = (v, avg, hi=1.5) => !avg||v==null ? '' : v/avg>=hi ? 'bg-up2' : v/avg>=1 ? 'bg-up' : '';

  // ---- 建表：cols = [{k:'code',t:'代號',cls:'code',n:false,f:fn,td:fn(row)=>class}] ----
  P.table = (el, cols, rows, opt={}) => {
    const st = {k: opt.sort||null, dir: opt.dir||-1};
    const render = () => {
      let rs = rows.slice();
      if (st.k){ rs.sort((a,b)=>{const x=a[st.k],y=b[st.k];
        if(x==null) return 1; if(y==null) return -1;
        return (typeof x==='number'? x-y : String(x).localeCompare(String(y),'zh-Hant'))*st.dir;}); }
      const th = cols.map(c=>`<th class="${c.n?'n':''} ${(c.cls||'').split(' ').includes('c')?'c':''} ${st.k===c.k?(st.dir>0?'asc':'desc'):''}" ${c.sort===false?'':`data-sort="${c.k}"`} title="${P.esc(c.tip||'')}">${P.esc(c.t)}</th>`).join('');
      const tb = rs.length ? rs.map((r,i)=>`<tr data-i="${rows.indexOf(r)}">`+cols.map(c=>{
        const v=r[c.k]; const txt=c.f?c.f(v,r):P.esc(v??'—');
        const cl=[c.n?'n':'',c.cls||'',c.td?c.td(v,r):''].join(' ');
        return `<td class="${cl}">${txt}</td>`;}).join('')+'</tr>').join('')
        : `<tr><td colspan="${cols.length}" class="empty">${P.esc(opt.empty||'沒有資料')}</td></tr>`;
      el.innerHTML = `<table class="t"><thead><tr>${th}</tr></thead><tbody>${tb}</tbody></table>`;
    };
    el.addEventListener('click', e=>{
      const h=e.target.closest('th[data-sort]');
      if(h){ const k=h.dataset.sort; st.dir = st.k===k ? -st.dir : -1; st.k=k; render(); return; }
      const tr=e.target.closest('tbody tr[data-i]');
      if(tr && opt.onRow){ el.querySelectorAll('tr.sel').forEach(x=>x.classList.remove('sel'));
        tr.classList.add('sel'); opt.onRow(rows[+tr.dataset.i]); }
    });
    render();
    return {set(r){rows=r;render();}};
  };

  // ---- 小浮窗：點格子看倍數、差距 ----
  let pop;
  P.pop = (e, html) => {
    if(!pop){ pop=document.createElement('div'); pop.className='pop'; document.body.appendChild(pop);
      document.addEventListener('click',ev=>{ if(!ev.target.closest('.pop,[data-pop]')) pop.classList.remove('on'); }); }
    pop.innerHTML = html; pop.classList.add('on');
    const w=pop.offsetWidth, h=pop.offsetHeight;
    pop.style.left = Math.min(e.clientX+8, innerWidth-w-8)+'px';
    pop.style.top  = Math.min(e.clientY+8, innerHeight-h-8)+'px';
  };

  // ---- 分頁 ----
  P.tabs = (bar, onChange) => {
    bar.addEventListener('click', e=>{ const b=e.target.closest('button[data-tab]'); if(!b) return;
      bar.querySelectorAll('button').forEach(x=>x.classList.toggle('on', x===b)); onChange(b.dataset.tab); });
  };

  // ---- 版型 A~F（記在瀏覽器，沒權限就不記） ----
  P.STYLES = {A:'券商淺色',B:'看盤深色',C:'終端機',D:'財經報表',E:'試算表',F:'夜藍工作台'};
  P.style = s => {
    const KEY='panel-style';
    if(!s){ try{ s=localStorage.getItem(KEY); }catch(_){} }
    if(!P.STYLES[s]) s = document.documentElement.dataset.style || 'A';
    document.documentElement.dataset.style = s;
    try{ localStorage.setItem(KEY, s); }catch(_){}
    return s;
  };
  // 版型下拉選單：P.stylePicker(selectEl)
  P.stylePicker = sel => {
    sel.innerHTML = Object.entries(P.STYLES).map(([k,v])=>`<option value="${k}">${k} ${v}</option>`).join('');
    sel.value = P.style(); sel.addEventListener('change', ()=>P.style(sel.value));
  };

  window.P = P;
})();
