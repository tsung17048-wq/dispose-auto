import sys; sys.path.insert(0,'/mnt/project-files/dispose/engine')
import pandas as pd, numpy as np, pairs
q=pd.read_pickle('/tmp/tpexq.pkl'); t=pd.read_pickle('/tmp/pairs.pkl'); dl=pd.read_pickle('/tmp/pdaily.pkl')
C,O,H,L,V=pairs.wide(q); R=C.pct_change(fill_method=None); dates=C.index
t['grp']=t.regime+np.where(t.second,'_再犯','_初犯')
rows=[]
for _,r in t.iterrows():
    a=dates.get_loc(r.announce); P=r.peers.split(',')
    for lab,sl in [('pre',slice(a-130,a-10)),('run',slice(a-5,a+1)),('in',slice(a+1,a+r.n+1)),('post',slice(a+r.n+1,a+r.n+6))]:
        rd=R[r.stock_id].iloc[sl]; rp=R[P].iloc[sl].mean(axis=1)
        for x,y in zip(rd,rp): rows.append((r.grp,lab,r.ev,x,y))
d=pd.DataFrame(rows,columns=['grp','ph','ev','rD','rP']).dropna()
# within-event demeaned correlation, pooled
d['rDd']=d.rD-d.groupby(['ev','ph']).rD.transform('mean'); d['rPd']=d.rP-d.groupby(['ev','ph']).rP.transform('mean')
out=d.groupby(['grp','ph']).apply(lambda x: pd.Series({'corr':np.corrcoef(x.rDd,x.rPd)[0,1],'beta':np.cov(x.rDd,x.rPd)[0,1]/x.rPd.var(),'sdD%':x.rD.std()*100,'sdP%':x.rP.std()*100,'sdSpread%':(x.rD-x.rP).std()*100}))
print(out.unstack('ph').round(3).to_string())
# cross pair: new 初犯 long vs new 再犯 short announced within +-2 trading days
n1=t[t.grp=='new_初犯']; n2=t[t.grp=='new_再犯']
pos={d:i for i,d in enumerate(dates)}
m=[]
for _,a in n1.iterrows():
    for _,b in n2.iterrows():
        if abs(pos[a.announce]-pos[b.announce])<=2: m.append(dict(a=a.stock_id,b=b.stock_id,da=a.announce,spread=a.D_c0_cn-b.D_c0_cn,same_ind=a.industry==b.industry))
m=pd.DataFrame(m); print('cross pairs',len(m),'mean %.2f med %.2f win %.1f'%(m.spread.mean()*100,m.spread.median()*100,(m.spread>0).mean()*100),'same industry n',m.same_ind.sum(), m[m.same_ind].spread.mean()*100)
# daily long-short portfolio: equal weight new初犯 in disposal (long) vs new再犯 (short), from day1 open-like using close-to-close k>=1
dl['grp']=dl.regime+np.where(dl.second,'_再犯','_初犯')
