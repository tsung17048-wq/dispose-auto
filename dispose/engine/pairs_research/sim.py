import sys; sys.path.insert(0,'/mnt/project-files/dispose/engine')
import pandas as pd, numpy as np, pairs
from calc import limit_up, limit_dn
pd.set_option('display.width',250); pd.set_option('display.max_columns',50)
q=pd.read_pickle('/tmp/tpexq.pkl'); t=pd.read_pickle('/tmp/pairs.pkl')
C,O,H,L,V=pairs.wide(q); dates=C.index
t['grp']=t.regime+np.where(t.second,'_再犯','_初犯')
DIR={'new_初犯':1,'old_初犯':1,'old_再犯':1,'new_再犯':-1}
def lockedup(s,i): return C[s].iloc[i]>=limit_up(C[s].iloc[i-1])-1e-9 and H[s].iloc[i]==C[s].iloc[i]
def lockeddn(s,i): return C[s].iloc[i]<=limit_dn(C[s].iloc[i-1])+1e-9 and L[s].iloc[i]==C[s].iloc[i]
def sim(r, direction, entry='c0', exit='cn'):
    d=r.stock_id; P=r.peers.split(','); a=dates.get_loc(r.announce); n=r.n
    # entry
    if entry=='c0':
        i0=a
        if direction>0 and lockedup(d,i0): i0, px0 = a+1, 'o'   # cannot buy locked limit-up -> next open (in auction)
        elif direction<0 and lockeddn(d,i0): i0, px0 = a+1, 'o'
        else: px0='c'
    else: i0,px0=a+1,'o'
    i1 = a+n if exit=='cn' else a+n+1; px1 = 'c' if exit in('cn','cx') else 'o'
    slid=0
    while slid<3:
        if px1=='c' and ((direction>0 and lockeddn(d,i1)) or (direction<0 and lockedup(d,i1))):
            i1+=1; px1='o'; slid+=1
        else: break
    g=lambda s,i,p:(C if p=='c' else O)[s].iloc[i]
    rD=g(d,i1,px1)/g(d,i0,px0)-1
    rP=np.nanmean([g(p,i1,px1)/g(p,i0,px0)-1 for p in P])
    gross=direction*(rD-rP)
    d_auc_in = (i0>a) or r.in_disp_at_entry
    d_auc_out = i1<=a+n
    cost=pairs.pair_cost(direction, i1-i0, d_auc_in, d_auc_out)
    return dict(gross=gross, net=gross-cost, naked=direction*rD - (2*pairs.FEE+pairs.TAX+0.004+(pairs.BORROW_D_ANNUAL*(i1-i0)*1.4/365 if direction<0 else 0)), slid=slid, entry_slid=int(i0>a and entry=='c0'), hold=i1-i0)
def stat(x):
    return pd.Series({'n':len(x),'gross%':x.gross.mean()*100,'net%':x.net.mean()*100,'med_net%':x.net.median()*100,'win%':(x.net>0).mean()*100,
      't':x.net.mean()/x.net.std()*np.sqrt(len(x)),'sd%':x.net.std()*100,'p5%':x.net.quantile(.05)*100,'worst%':x.net.min()*100,
      'naked%':x.naked.mean()*100,'naked_sd%':x.naked.std()*100,'naked_p5%':x.naked.quantile(.05)*100,'naked_worst%':x.naked.min()*100,
      'entry_slid%':x.entry_slid.mean()*100,'exit_slid%':(x.slid>0).mean()*100,'hold':x.hold.mean()})
res={}
for en,ex in [('c0','cn'),('o1','cn'),('c0','ox'),('o1','ox')]:
    rows=[]
    for _,r in t.iterrows():
        o=sim(r,DIR[r.grp],en,ex); o.update(ev=r.ev,grp=r.grp,announce=r.announce); rows.append(o)
    s=pd.DataFrame(rows); res[(en,ex)]=s
    print('==== entry',en,'exit',ex); print(s.groupby('grp').apply(stat).round(2))
pd.to_pickle(res,'/tmp/simres.pkl')
