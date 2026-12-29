#!/bin/bash
# 把兩個 App 組成 GitHub Pages 網站：/radar/ 處置雷達、/pairs/ 配對儀表板。
# 每頁加一段狀態檢查：最近一次更新失敗、或超過 3 天沒更新，頁面頂端顯示紅條。
set -euo pipefail
rm -rf _site; mkdir -p _site/radar _site/pairs
cp dispose/data/app/data.json _site/radar/
cp dispose_pairs/data/data.json _site/pairs/
cp dispose_pairs/data/data.json _site/radar/pairs.json   # 配對儀表板併進處置雷達（2026-12-29）
[ -f status/last_run.json ] && cp status/last_run.json _site/status.json || echo '{}' > _site/status.json
banner(){ # app_key 名稱
cat <<H
<script>
fetch('../status.json',{cache:'no-store'}).then(r=>r.json()).then(s=>{
 const k='$1',msg=[];
 if(s[k]==='fail')msg.push('$2 最近一次自動更新失敗（'+(s.run_at||'')+'），下面是 '+(s[k+'_asof']||'上一次')+' 的資料。');
 const t=Date.parse((s.run_at||'').replace(' ','T')+':00+08:00');
 if(t&&Date.now()-t>3*864e5)msg.push('已超過 3 天沒有自動更新（上次 '+s.run_at+'）。');
 if(!msg.length)return;
 const d=document.createElement('div');d.textContent='⚠ '+msg.join(' ');
 d.style.cssText='position:sticky;top:0;z-index:9999;background:#c8371e;color:#fff;padding:8px 14px;font:600 14px/1.4 system-ui';
 document.body.prepend(d);
}).catch(()=>{});
</script>
H
}
inject(){ python3 - "$1" "$2" <<'PY'
import sys
src, extra = sys.argv[1], open(sys.argv[2]).read()
h = open(src).read(); i = h.rfind('</body>')
print(h[:i] + extra + h[i:] if i >= 0 else h + extra, end='')
PY
}
banner radar 處置雷達 > /tmp/b1; inject dispose/ui/index.html /tmp/b1 > _site/radar/index.html
banner pairs 配對儀表板 > /tmp/b2; inject dispose_pairs/ui/index.html /tmp/b2 > _site/pairs/index.html
cp dispose_pairs/ui/embed.html _site/radar/pairs.html
cat > _site/index.html <<'H'
<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>處置工具</title><body style="font:17px/1.6 system-ui;max-width:640px;margin:40px auto;padding:0 16px">
<h1>處置工具</h1><ul><li><a href="radar/">處置雷達</a>（處置中／出關、處置統計、配對儀表板）</li><li><a href="pairs/">處置配對儀表板（單獨頁）</a></li></ul>
<p id="st" style="color:#666">每個交易日晚上約 8 點半由 GitHub 自動更新，只用證交所、櫃買中心、期交所官方資料。</p>
<script>fetch('status.json',{cache:'no-store'}).then(r=>r.json()).then(s=>{if(s.run_at)document.getElementById('st').append(' 上次更新 '+s.run_at+'：處置雷達 '+(s.radar==='ok'?'成功':'失敗')+'、配對儀表板 '+(s.pairs==='ok'?'成功':'失敗')+'。')}).catch(()=>{})</script></body></html>
H
