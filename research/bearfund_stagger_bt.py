import gzip,csv,collections,statistics as S,itertools
syms=sorted(f[7:-7] for f in __import__('os').listdir('.') if f.startswith('klines_'))
px={};fd={}
for s in syms:
    d={}
    for r in csv.DictReader(gzip.open(f'klines_{s}.csv.gz','rt')):
        d[int(r['ts'])]=float(r['close'])
    px[s]=d
    f=collections.defaultdict(float)
    for r in csv.DictReader(gzip.open(f'funding_{s}.csv.gz','rt')):
        t=int(r['ts']); f[t//86400*86400]+=float(r['rate'])
    fd[s]=f
D=86400
t0=1609459200; days=[t0+i*D for i in range(0,(max(px['BTCUSDT'])-t0)//D)]
# daily close at 00 UTC = open price of that day's first hour close approx: use close of hour at ts (00:00 bar close ~ 01:00). use bar ts as price
def P(s,t): return px[s].get(t)
btc=[P('BTCUSDT',t) for t in days]
def sma(i,n):
    w=[x for x in btc[max(0,i-n+1):i+1] if x]; return sum(w)/len(w) if len(w)==n else None
def trade(i,H,L,k,cost=0.00075,regime=True,skip=0):
    t=days[i]
    if regime:
        m=sma(i,100)
        if m is None or btc[i] is None or btc[i]>=m: return None
    sc={}
    for s in syms:
        if P(s,t) is None or P(s,t+D) is None: continue
        fs=[fd[s].get(t-j*D) for j in range(1,L+1)]
        if any(x is None for x in fs): continue
        sc[s]=sum(fs)/L
    if len(sc)<6: return None
    pick=sorted(sc,key=lambda s:-sc[s])[:k]
    rets=[]
    for s in pick:
        e=P(s,t+3600) if P(s,t+3600) else P(s,t)
        te=t+H*D
        x=P(s,te)
        if x is None:
            ks=[a for a in px[s] if a<=te]; x=px[s][max(ks)] if ks else None
        if x is None or e is None: continue
        fund=sum(fd[s].get(t+j*D,0) for j in range(1,H+1))
        rets.append(-(x/e-1)+fund-2*cost)
    return S.mean(rets) if rets else None
def pf(r):
    g=sum(x for x in r if x>0);l=-sum(x for x in r if x<0);return g/l if l else float('inf')
IS_end=1735689600  # 2025-01-01
def run(H,L,k,step=1,**kw):
    out=[]
    for i in range(0,len(days)-H-1,step):
        r=trade(i,H,L,k,**kw)
        if r is not None: out.append((days[i],r))
    return out
def rep(name,out):
    a=[r for t,r in out if t<IS_end];b=[r for t,r in out if t>=IS_end]
    # portfolio-approx: each tranche weight 1/H
    def tot(x,H): return sum(x)/H
    return a,b
print('H L k | IS n pf mean% | OOS n pf mean%')
H=7
for L,k in itertools.product((3,5,7),(2,3,4)):
    o=run(H,L,k); a,b=rep('',o)
    print(f'H{H} L{L} k{k} | {len(a)} {pf(a):.2f} {S.mean(a)*100:+.2f} | {len(b)} {pf(b):.2f} {S.mean(b)*100:+.2f}')
print('--- main config by year (daily staggered, H7 L3 k3), mean tranche ret %, n')
o=run(7,3,3)
import datetime
by=collections.defaultdict(list)
for t,r in o: by[datetime.datetime.utcfromtimestamp(t).year].append(r)
for y,v in sorted(by.items()): print(y,len(v),f'{S.mean(v)*100:+.2f}',f'pf{pf(v):.2f}')
print('--- no regime filter')
o=run(7,3,3,regime=False);a,b=rep('',o);print(len(a),f'{pf(a):.2f}',len(b),f'{pf(b):.2f}')
print('--- 2x cost');o=run(7,3,3,cost=0.0015);a,b=rep('',o);print(f'IS {pf(a):.2f} OOS {pf(b):.2f}')
print('--- non-overlapping by offset (H7 L3 k3)')
for off in range(7):
    o=[(t,r) for j,(t,r) in enumerate(run(7,3,3)) if (t-days[0])//D%7==off]
    a=[r for t,r in o if t<IS_end];b=[r for t,r in o if t>=IS_end]
    print(off,len(a),f'IS pf {pf(a):.2f} sum {sum(a)*100:+.0f}%',len(b),f'OOS pf {pf(b):.2f} sum {sum(b)*100:+.0f}%')
o=run(7,3,3); eq=1;pk=1;dd=0;byd=collections.defaultdict(float)
for t,r in o: byd[t+7*D]+=r/7
cum=1
for t in sorted(byd):
    cum*=1+byd[t]; pk=max(pk,cum); dd=min(dd,cum/pk-1)
print('stagger equity end x',round(cum,2),'maxDD',round(dd*100,1),'%')
oo=[(t,r) for t,r in o if t>=IS_end]; cum=1;pk=1;dd=0;bd=collections.defaultdict(float)
for t,r in oo: bd[t+7*D]+=r/7
for t in sorted(bd): cum*=1+bd[t];pk=max(pk,cum);dd=min(dd,cum/pk-1)
print('OOS only x',round(cum,2),'maxDD',round(dd*100,1),'%')
