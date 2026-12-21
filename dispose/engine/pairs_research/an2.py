import pandas as pd, numpy as np
pd.set_option('display.width',250); pd.set_option('display.max_columns',50)
t=pd.read_pickle('/tmp/pairs.pkl'); res=pd.read_pickle('/tmp/simres.pkl')
t['grp']=t.regime+np.where(t.second,'_再犯','_初犯')
DIR={'new_初犯':1,'old_初犯':1,'old_再犯':1,'new_再犯':-1}
t['dir']=t.grp.map(DIR)
# 1) market-hedged (futures-like, beta 1 to OTC eq-wt) vs peer-hedged vs naked, gross, c0->cn
t['naked']=t.dir*t.D_c0_cn; t['mkt_h']=t.dir*(t.D_c0_cn-t.M_c0_cn); t['ind_h']=t.dir*(t.D_c0_cn-t.I_c0_cn); t['pair']=t.dir*t.S_c0_cn
f=lambda x: pd.Series({c+'_'+k:v for c in ['naked','mkt_h','ind_h','pair'] for k,v in [('m',x[c].mean()*100),('sd',x[c].std()*100),('t',x[c].mean()/x[c].std()*len(x)**.5)]})
print('gross c0->cn, hedge comparison'); print(t.groupby('grp').apply(f).round(2))
# 2) corr filter
t['ctile']=pd.qcut(t.corr_pre,3,labels=['lowC','midC','hiC'])
g=t.groupby(['grp','ctile'],observed=True)
print(pd.DataFrame({'n':g.size(),'pair_m':g.pair.mean()*100,'pair_sd':g.pair.std()*100,'naked_sd':g.naked.std()*100,'ratio':g.pair.std()/g.naked.std()}).round(2))
# 3) mean reversion conditioning on pre-run spread
t['pre_spread']=t.D_pre6-t.P_pre6
for gname,x in t.groupby('grp'):
    x=x.copy(); x['q']=pd.qcut(x.pre_spread,3,labels=['小漲','中','大漲'])
    print(gname, x.groupby('q',observed=True).agg(n=('pair','size'),pre=('pre_spread','mean'),S_c0_cn=('S_c0_cn','mean'),S_c0_c1=('S_c0_c1','mean'),S_o1_cn=('S_o1_cn','mean')).mul([1,100,100,100,100]).round(2).to_string())
# 4) stability by half-year for realistic o1->ox and c0->cn
s=res[('o1','ox')].merge(t[['ev','grp']],on=['ev','grp'])
s['half']=pd.to_datetime(s.announce).dt.to_period('Q').astype(str)
print(s.groupby(['grp','half']).net.agg(['size','mean','median']).assign(mean=lambda d:d['mean']*100,median=lambda d:d['median']*100).round(2).to_string())
