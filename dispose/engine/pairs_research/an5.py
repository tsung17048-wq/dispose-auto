import json, glob, os, pandas as pd, numpy as np
t=pd.read_pickle('/tmp/pairs.pkl'); t['grp']=t.regime+np.where(t.second,'_再犯','_初犯')
M={}
for f in glob.glob('/mnt/project-files/dispose/data/tpex_margin/m_*.json'):
    try: j=json.load(open(f)); rows=j['tables'][0]['data']
    except Exception: continue
    if not rows: continue
    d=pd.Timestamp(os.path.basename(f)[2:10])
    M[d]={r[0]:dict(rem=r[-1],lim=float(r[17].replace(',','') or 0),bal=float(r[14].replace(',','') or 0),sell=float(r[11].replace(',','') or 0)) for r in r_ } if False else {r[0]:dict(rem=r[-1],lim=float(r[17].replace(',','') or 0),bal=float(r[14].replace(',','') or 0),sell=float(r[11].replace(',','') or 0)) for r in rows}
def shortable(m,s):
    x=m.get(s); 
    if x is None: return 'no_margin'
    if 'X' in x['rem']: return 'stopped_X'
    if x['lim']<=0: return 'no_limit'
    return 'ok'
out=[]
for _,r in t.iterrows():
    m=M.get(r.announce)
    if m is None: continue
    out.append(dict(grp=r.grp,D=shortable(m,r.stock_id),P=[shortable(m,p) for p in r.peers.split(',')],Drem=m.get(r.stock_id,{}).get('rem')))
o=pd.DataFrame(out); o['P_all_ok']=o.P.map(lambda l: all(x=='ok' for x in l)); o['P_any_ok']=o.P.map(lambda l: any(x=='ok' for x in l))
print(len(o)); print(pd.crosstab(o.grp,o.D,normalize='index').round(3)); print(o.groupby('grp')[['P_all_ok','P_any_ok']].mean().round(3))
print(o.Drem.value_counts().head(15))
res=pd.read_pickle('/tmp/simres.pkl')
o2=[]
for _,r in t.iterrows():
    m=M.get(r.announce); o2.append(dict(ev=r.ev, Dok=(shortable(m,r.stock_id)=='ok') if m else np.nan))
o2=pd.DataFrame(o2)
for k in [('c0','cn'),('o1','ox')]:
    s=res[k].merge(o2,on='ev')
    x=s[(s.grp=='new_再犯')]
    for lab,y in [('all',x),('D可券賣',x[x.Dok==True])]:
        print(k,'new_再犯',lab,len(y),'pair net %.2f naked net %.2f win %.1f'%(y.net.mean()*100,y.naked.mean()*100,(y.naked>0).mean()*100))
