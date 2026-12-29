#!/usr/bin/env python3
"""抓櫃買中心「產業價值鏈資訊平台」(ic.tpex.org.tw，官方) 各產業鏈的公司名單 → data/ic_chain.json。
用在配對儀表板的「題材」欄與「只看同題材」。每檔股票可屬多個產業鏈／子類。資料約每季更新，所以 30 天內抓過就略過。"""
import re, json, os, sys, time, html, datetime, requests
B = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = B + '/data/ic_chain.json'
U = 'https://ic.tpex.org.tw/'
if os.path.exists(OUT) and '--force' not in sys.argv:
    age = (datetime.date.today() - datetime.date.fromisoformat(json.load(open(OUT))['asof'])).days
    if age < 30: print('ic_chain 新鮮（%d 天），略過' % age); sys.exit(0)
S = requests.Session(); S.headers['User-Agent'] = 'Mozilla/5.0'
def get(p):
    for k in range(3):
        try:
            r = S.get(U + p, timeout=30); r.encoding = 'utf-8'
            if r.status_code == 200 and '產業鏈' in r.text: return r.text
        except Exception: pass
        time.sleep(10)
    raise SystemExit('抓不到 ' + p)
idx = get('index.php')
chains = sorted(set(re.findall(r'introduce\.php\?ic=([A-Z0-9]+)', idx)))
out = {}
for ic in chains:
    s = get('introduce.php?ic=' + ic); time.sleep(1.5)
    chain = re.search(r'<title>[^<]*>\s*([^<]*?)產業鏈簡介', s).group(1).strip()
    chain = re.sub(r'(.{2,})產業$', r'\1', chain.replace('產業產業', '產業'))
    names = {m.group(1): html.unescape(m.group(2)).strip().rstrip('/')
             for m in re.finditer(r'id="(?:ic|sc)_link_(\w+)"[^>]*>(?:<span>[^<]*</span>&nbsp;)?((?:[^<&]|&(?!nbsp;)[#\w]+;)+)', s)}
    names.update({k: re.sub(r'\s*[(（].*?[)）]', '', html.unescape(v)).strip() for k, v in re.findall(r'id="companyList_(\w+)" title="([^"]+)"', s)})
    mid = sub = None
    for m in re.finditer(r'id="companyList_(\w+)"|id="sc_company_(\w+)"|stk_code=(\w+)', s):
        if m.group(1): mid, sub = m.group(1), None
        elif m.group(2): sub = m.group(2)
        elif mid and re.fullmatch(r'\d{4}', m.group(3)):
            t = [chain, names.get(mid, ''), names.get(sub, '') if sub else '']
            L = out.setdefault(m.group(3), [])
            if t[1] and t not in L: L.append(t)
if len(out) < 1500: raise SystemExit('ic_chain 公司數太少：%d' % len(out))
json.dump({'asof': datetime.date.today().isoformat(), 'source': '櫃買中心 產業價值鏈資訊平台 ic.tpex.org.tw',
           'map': {k: sorted(v) for k, v in sorted(out.items())}}, open(OUT, 'w'), ensure_ascii=False)
print('ic_chain OK', len(out), '檔', len(chains), '條產業鏈')
