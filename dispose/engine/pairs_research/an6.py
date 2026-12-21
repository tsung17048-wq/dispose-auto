exec(open('/tmp/an5.py').read().split("res=pd.read_pickle")[0])
res=pd.read_pickle('/tmp/simres.pkl')
q=pd.read_pickle('/tmp/tpexq.pkl'); dates=pd.DatetimeIndex(sorted(q.date.unique())); pos={d:i for i,d in enumerate(dates)}
ok={r.ev:(shortable(M.get(r.announce,{}),r.stock_id)=='ok') for _,r in t.iterrows()}
s=res[('c0','cn')]; a=s[s.grp=='new_初犯']; b=s[(s.grp=='new_再犯')&s.ev.map(ok)]
m=[]
for _,x in a.iterrows():
    for _,y in b.iterrows():
        if abs(pos[x.announce]-pos[y.announce])<=2: m.append(dict(d=x.announce,pnl=x.naked+y.naked))
m=pd.DataFrame(m); m['wk']=m.d.dt.to_period('W'); w=m.groupby('wk').pnl.mean()
print(len(m),'mean %.2f win %.1f weeks %d wmean %.2f wwin %.1f t %.2f'%(m.pnl.mean()*100,(m.pnl>0).mean()*100,len(w),w.mean()*100,(w>0).mean()*100,w.mean()/w.std()*len(w)**.5))
print((w*100).round(2).to_string())
