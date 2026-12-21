"""處置雷達：原始檔存檔、預測存證、隔天對帳、SQLite 資料庫。

用法（scripts/run_daily.sh 會依序呼叫）：
  python3 ledger.py archive     把今天抓到的官方原始檔照日期存到 archive/raw/YYYYMMDD/（只加不改）
  python3 ledger.py snapshot    把今晚 data.json 的預測存成 predictions/<資料日>_for_<預測日>.json，記 SHA-256，嘗試打 OpenTimestamps
  python3 ledger.py reconcile   拿官方隔天的注意／處置公告對帳還沒對過的預測，結果只加不改
  python3 ledger.py db          由原始資料重建 data/dispose.db，並檢查和程式讀到的一樣
  python3 ledger.py summary     印出對帳摘要（給 build_app 用的 reconcile/summary.json）
評分方式寫在 reports/reconcile/SCORING.md，開始記錄前已存證，之後不改。
"""
import sys, os, json, glob, hashlib, shutil, subprocess, sqlite3, datetime as dt
import pandas as pd, numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import load

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DATA = load.DATA; LIVE = os.path.join(DATA, 'live')
ARCH = os.path.join(BASE, 'archive', 'raw')
PRED = os.path.join(BASE, 'predictions')
REC = os.path.join(BASE, 'reconcile')
for d in (ARCH, PRED, REC): os.makedirs(d, exist_ok=True)
APP = os.path.join(DATA, 'app', 'data.json')
ENGINE_FILES = ['engine/rule_engine.py', 'engine/rules.json', 'engine/build_app.py']


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 16), b''): h.update(b)
    return h.hexdigest()


def engine_version():
    h = hashlib.sha256()
    for f in ENGINE_FILES: h.update(open(os.path.join(BASE, f), 'rb').read())
    return h.hexdigest()[:12]


def now_utc():
    return dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')


def append_csv(path, row):
    """只加不改：寫在檔尾，第一次才寫表頭。"""
    new = not os.path.exists(path)
    pd.DataFrame([row]).to_csv(path, mode='a', header=new, index=False)


# ---------- 1. 原始檔照日存檔 ----------
def archive(day=None):
    days = sorted({os.path.basename(f).rsplit('_', 1)[1][:8] for f in glob.glob(f'{LIVE}/*_2*.json')})
    if day: days = [day]
    for d in days:
        out = os.path.join(ARCH, d); os.makedirs(out, exist_ok=True)
        src = glob.glob(f'{LIVE}/*_{d}.json') + glob.glob(f'{DATA}/tpex_raw/q_{d}.json') + glob.glob(f'{DATA}/tpex_insti/i_{d}.json') + glob.glob(f'{DATA}/tpex_margin/m_{d}.json')
        man_p = os.path.join(out, 'manifest.json')
        man = json.load(open(man_p)) if os.path.exists(man_p) else {}
        for f in src:
            name = os.path.basename(f); h = sha(f)
            if name in man and man[name]['sha256'] == h: continue
            if name in man:                                   # 同一天又抓到不同內容：另存一版，舊的不動
                k = 2
                while f'{name}.r{k}' in man: k += 1
                name = f'{name}.r{k}'
            shutil.copy2(f, os.path.join(out, name))
            man[name] = dict(sha256=h, archived=now_utc(), source=os.path.relpath(f, BASE))
        # 歷史 CSV 裡這一天的列（注意、處置）也各存一份
        ts = pd.Timestamp(d)
        for nm, df, col in (('attention', load.load_attention(), 'date'), ('disposal', load.load_disposals(), 'announce')):
            part = df[df[col] == ts]
            if not len(part): continue
            p = os.path.join(out, f'{nm}_{d}.csv')
            if os.path.exists(p): continue
            part.to_csv(p, index=False); man[os.path.basename(p)] = dict(sha256=sha(p), archived=now_utc(), source='load.py')
        json.dump(man, open(man_p, 'w'), ensure_ascii=False, indent=1)
    print('archive days', len(days), 'latest', days[-1] if days else None)


# ---------- 2. 預測存證 ----------
KEEP = ['id', 'name', 'market', 'close', 'limit_up', 'limit_dn', 'vol', 'dispose_price', 'dispose_dn', 'notice_price',
        'c1_up', 'c1_dn', 'c2_up', 'c34_up', 'c34_dn', 'vol3', 'vol4', 'always', 'table', 'trig1', 'trig18', 'min_days',
        'plan2', 'in_jail', 'offense_if', 'days_if', 'verdict']


def official_list(day):
    """交易所自己公布的「累計次數可能達處置」名單（基準）。"""
    out = []
    for name, code in (('twse_notetrans', 'Code'), ('tpex_note', 'SecuritiesCompanyCode')):
        f = f'{LIVE}/{name}_{day}.json'
        if os.path.exists(f):
            out += [r[code] for r in json.load(open(f)) if len(str(r.get(code, ''))) == 4]
    return sorted(set(out))


def snapshot():
    D = json.load(open(APP))
    asof, target = D['asof'], D['next_day']
    d8 = asof.replace('-', '')
    snap = dict(asof=asof, target=target, built=D.get('built'), created=now_utc(), engine=engine_version(),
                replay_passed=(D.get('replay') or {}).get('passed'), official_list=official_list(d8),
                risk=[{k: r.get(k) for k in KEEP} for r in D['risk']])
    base = f'{asof}_for_{target}'
    p = os.path.join(PRED, base + '.json')
    if os.path.exists(p):
        old = json.load(open(p))
        if old['risk'] == snap['risk']: print('snapshot exists, same', base); return p
        k = 2
        while os.path.exists(os.path.join(PRED, f'{base}.r{k}.json')): k += 1
        p = os.path.join(PRED, f'{base}.r{k}.json')
    json.dump(snap, open(p, 'w'), ensure_ascii=False, separators=(',', ':'))
    h = sha(p)
    ots = stamp(p)
    append_csv(os.path.join(PRED, 'ledger.csv'), dict(asof=asof, target=target, file=os.path.basename(p), sha256=h,
               created=snap['created'], engine=snap['engine'], ots=ots))
    print('snapshot', os.path.basename(p), h[:16], ots)
    return p


def stamp(path):
    """OpenTimestamps：成功留 .ots 證明檔；連不到日曆伺服器就記 pending，之後 ots_retry 再補。"""
    try:
        r = subprocess.run(['ots', 'stamp', path], capture_output=True, text=True, timeout=60)
        if r.returncode == 0 and os.path.exists(path + '.ots'): return 'stamped'
        return 'pending: ' + (r.stderr or r.stdout).strip().splitlines()[-1][:80] if (r.stderr or r.stdout) else 'pending'
    except FileNotFoundError: return 'pending: ots 未安裝'
    except Exception as e: return f'pending: {type(e).__name__}'


def ots_retry():
    for f in sorted(glob.glob(f'{PRED}/*.json')) + [os.path.join(REC, 'SCORING.md')]:
        if os.path.exists(f) and not os.path.exists(f + '.ots'): print(os.path.basename(f), stamp(f))
    for f in sorted(glob.glob(f'{PRED}/*.ots')) + glob.glob(f'{REC}/*.ots'):
        subprocess.run(['ots', 'upgrade', f], capture_output=True, timeout=60)


# ---------- 3. 隔天對帳 ----------
def clauses_at(r, close, lots):
    seg = None
    for s in r['table'] or []:
        if close >= s[0] - 1e-9: seg = s
    if seg is None: return set()
    c = set(seg[2])
    if seg[3]:
        if r.get('vol3') is not None and lots >= r['vol3']: c.add(3)
        if r.get('vol4') is not None and lots >= r['vol4']: c.add(4)
    return c


def reconcile():
    led = os.path.join(PRED, 'ledger.csv')
    if not os.path.exists(led): print('no predictions'); return
    L = pd.read_csv(led, dtype=str)
    done_p = os.path.join(REC, 'daily.csv')
    done = set(pd.read_csv(done_p, dtype=str).file) if os.path.exists(done_p) else set()
    q = load.load_quotes_all(); att = load.load_attention(); disp = load.load_disposals()
    for _, row in L.iterrows():
        if row.file in done: continue
        T = pd.Timestamp(row.target)
        qT = q[q.date == T].set_index('stock_id')
        aT = att[att.date == T].set_index('stock_id')
        dT = disp[disp.announce == T]
        if not len(qT) or not (len(aT) or (len(att) and att.date.max() > T)):
            print('not yet', row.file, 'quotes', len(qT), 'attention', len(aT)); continue
        S = json.load(open(os.path.join(PRED, row.file)))
        actual = {r.stock_id: r for r in dT.itertuples()}
        out = []
        for r in S['risk']:
            sid = r['id']
            if sid not in qT.index: out.append(dict(id=sid, name=r['name'], market=r['market'], status='沒有收盤（停牌或資料缺）')); continue
            x = qT.loc[sid]; close = float(x.close); lots = float(x.volume) / 1000
            pc = clauses_at(r, close, lots)
            oc = set(c for c in (aT.loc[sid].clauses if sid in aT.index else []) if 1 <= c <= 4)
            oall = list(aT.loc[sid].clauses) if sid in aT.index else []
            pd_ = bool(pc and (r['trig18'] or (r['trig1'] and 1 in pc)))
            ad = sid in actual
            listed = r.get('dispose_price') is not None or r.get('dispose_dn') is not None or bool(r['trig18'] and (r.get('c34_up') is not None or r.get('always')))
            reached = (r.get('dispose_price') is not None and close >= r['dispose_price'] - 1e-9) or (r.get('dispose_dn') is not None and close <= r['dispose_dn'] + 1e-9)
            if pd_ and ad: status = '命中'
            elif pd_ and not ad: status = '規則錯：算會處置、官方沒關'
            elif ad and not pd_:
                status = '規則外：官方因盤後條款處置' if r['trig18'] and any(c >= 5 for c in oall) else '規則錯：漏算處置'
            elif listed and not reached: status = '價格沒到（正常）'
            else: status = '沒事'
            out.append(dict(id=sid, name=r['name'], market=r['market'], close=close, lots=round(lots), dispose_price=r.get('dispose_price'),
                            listed=listed, reached=bool(reached), pred_clauses=' '.join(map(str, sorted(pc))), off_clauses=' '.join(map(str, sorted(oall))),
                            clause_match=(pc == oc), pred_dispose=pd_, actual_dispose=ad, official_list=sid in S['official_list'], status=status))
        known = {r['id'] for r in S['risk']}
        for sid, a in actual.items():
            if sid in known: continue
            out.append(dict(id=sid, name=a.name, market=a.market, actual_dispose=True, pred_dispose=False, listed=False,
                            official_list=sid in S['official_list'], status='漏列：不在風險名單' + ('（人工管制）' if a.manual else '')))
        R = pd.DataFrame(out)
        R.to_csv(os.path.join(REC, f'rows_{row.target}_{row.file[:-5]}.csv'), index=False)
        n_act = int(R.actual_dispose.fillna(False).sum()); n_pred = int(R.pred_dispose.fillna(False).sum())
        hit = int((R.status == '命中').sum())
        ol = set(S['official_list']); oh = len(ol & set(actual))
        cm = R.dropna(subset=['close']) if 'close' in R else R.iloc[0:0]
        append_csv(done_p, dict(target=row['target'], asof=row['asof'], file=row['file'], sha256=row['sha256'], engine=row['engine'],
            reconciled=now_utc(), actual=n_act, predicted=n_pred, hit=hit,
            rule_fp=int(R.status.str.startswith('規則錯：算會').sum()), rule_fn=int(R.status.str.startswith('規則錯：漏').sum()),
            off_rule=int(R.status.str.startswith('規則外').sum()), not_listed=int(R.status.str.startswith('漏列').sum()),
            listed=int(R.listed.fillna(False).sum()), listed_reached=int((R.listed.fillna(False) & R.reached.fillna(False)).sum()),
            listed_disposed=int((R.listed.fillna(False) & R.actual_dispose.fillna(False)).sum()),
            clause_rows=len(cm), clause_match=int(cm.clause_match.fillna(False).sum()) if len(cm) else 0,
            official_list=len(ol), official_list_disposed=oh))
        print('reconciled', row.file, 'actual', n_act, 'pred', n_pred, 'hit', hit)


def summary():
    p = os.path.join(REC, 'daily.csv')
    out = dict(days=0, rows=[], latest=[], scoring_sha256=sha(os.path.join(REC, 'SCORING.md')) if os.path.exists(os.path.join(REC, 'SCORING.md')) else None)
    led = os.path.join(PRED, 'ledger.csv')
    if os.path.exists(led):
        P = pd.read_csv(led, dtype=str).tail(30).fillna('')
        P['ots'] = [('已送出（等比特幣區塊確認）' if os.path.getsize(os.path.join(PRED, f) + '.ots') < 1000 else '已完成') if os.path.exists(os.path.join(PRED, f) + '.ots') else '未打' for f in P.file]
        out['predictions'] = P.to_dict('records')
    if os.path.exists(p):
        D = pd.read_csv(p).sort_values('target')
        out['days'] = int(D.target.nunique()); out['rows'] = D.fillna('').to_dict('records')
        s = D[['actual', 'predicted', 'hit', 'rule_fp', 'rule_fn', 'off_rule', 'not_listed', 'clause_rows', 'clause_match', 'official_list', 'official_list_disposed']].sum()
        out['total'] = {k: int(v) for k, v in s.items()}
        last = D.iloc[-1]
        rf = os.path.join(REC, f"rows_{last.target}_{last.file[:-5]}.csv")
        if os.path.exists(rf):
            R = pd.read_csv(rf, dtype={'id': str})
            R = R[R.status != '沒事']
            out['latest'] = json.loads(R.to_json(orient='records', force_ascii=False))
    json.dump(out, open(os.path.join(REC, 'summary.json'), 'w'), ensure_ascii=False)
    print('summary days', out['days'], out.get('total'))


# ---------- 4. SQLite ----------
def db():
    p = os.path.join(DATA, 'dispose.db'); tmp = p + '.tmp'
    if os.path.exists(tmp): os.remove(tmp)
    con = sqlite3.connect(tmp)
    q = load.load_quotes_all(); att = load.load_attention(); disp = load.load_disposals()
    q.assign(date=q.date.dt.strftime('%Y-%m-%d')).to_sql('quotes', con, index=False)
    att.assign(date=att.date.dt.strftime('%Y-%m-%d'), clauses=att.clauses.map(lambda c: ','.join(map(str, c)))).to_sql('attention', con, index=False)
    dd = disp.copy()
    for c in ('announce', 'start', 'end'): dd[c] = dd[c].dt.strftime('%Y-%m-%d')
    dd.to_sql('disposal', con, index=False)
    pd.DataFrame({'date': sorted(q.date.dt.strftime('%Y-%m-%d').unique())}).to_sql('calendar', con, index=False)
    comp = []
    for f, m in (('twse_company.json', 'TWSE'), ('tpex_company.json', 'TPEx')):
        fp = os.path.join(DATA, f)
        if os.path.exists(fp):
            for r in json.load(open(fp)):
                k = r.get('公司代號') or r.get('SecuritiesCompanyCode')
                if k: comp.append(dict(stock_id=k, name=r.get('公司簡稱') or r.get('CompanyAbbreviation') or r.get('公司名稱'), market=m, industry=r.get('產業別') or r.get('SecuritiesIndustryCode')))
    pd.DataFrame(comp).to_sql('stocks', con, index=False)
    led = os.path.join(PRED, 'ledger.csv')
    if os.path.exists(led): pd.read_csv(led, dtype=str).to_sql('predictions', con, index=False)
    rp = os.path.join(REC, 'daily.csv')
    if os.path.exists(rp): pd.read_csv(rp, dtype=str).to_sql('reconcile', con, index=False)
    con.commit()
    # 檢查：資料庫讀回來要和程式直接讀原始資料一模一樣
    back = pd.read_sql('select * from quotes order by stock_id, date', con)
    a = q.assign(date=q.date.dt.strftime('%Y-%m-%d')).sort_values(['stock_id', 'date']).reset_index(drop=True)
    ok_q = len(back) == len(a) and np.allclose(back.close.values, a.close.values)
    ok_a = pd.read_sql('select count(*) n from attention', con).n[0] == len(att)
    ok_d = pd.read_sql('select count(*) n from disposal', con).n[0] == len(disp)
    con.close(); os.replace(tmp, p)
    print('db', p, 'quotes', len(q), 'attention', len(att), 'disposal', len(disp), 'check', ok_q and ok_a and ok_d)
    if not (ok_q and ok_a and ok_d): sys.exit(1)


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    dict(archive=lambda: archive(sys.argv[2] if len(sys.argv) > 2 else None), snapshot=snapshot, reconcile=reconcile,
         summary=summary, db=db, ots_retry=ots_retry).get(cmd, lambda: print(__doc__))()
