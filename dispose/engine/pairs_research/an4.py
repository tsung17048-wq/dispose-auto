import pandas as pd, numpy as np
t=pd.read_pickle('/tmp/pairs.pkl'); res=pd.read_pickle('/tmp/simres.pkl')
import sys; sys.path.insert(0,'/mnt/project-files/dispose/engine'); import pairs
q=pd.read_pickle('/tmp/tpexq.pkl'); dates=pd.DatetimeIndex(sorted(q.date.unique())); pos={d:i for i,d in enumerate(dates)}
for key in [('c0','cn'),('o1','cn'),('c0','ox')]:
    s=res[key]
    a=s[s.grp=='new_初犯']; b=s[s.grp=='new_再犯']
    m=[]
    for _,x in a.iterrows():
        for _,y in b.iterrows():
            if abs(pos[x.announce]-pos[y.announce])<=2: m.append(dict(d=x.announce,pnl=x.naked+y.naked,L=x.naked,S=y.naked))
    m=pd.DataFrame(m); m['wk']=m.d.dt.to_period('W'); m['qtr']=m.d.dt.to_period('Q')
    w=m.groupby('wk').pnl.mean()
    print(key,'pairs',len(m),'net mean %.2f med %.2f win %.1f | weekly clusters %d mean %.2f win %.1f t %.2f'%(m.pnl.mean()*100,m.pnl.median()*100,(m.pnl>0).mean()*100,len(w),w.mean()*100,(w>0).mean()*100,w.mean()/w.std()*len(w)**.5))
    print(m.groupby('qtr')[['pnl','L','S']].mean().mul(100).round(2).assign(n=m.groupby('qtr').size()).to_string())
