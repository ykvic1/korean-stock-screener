"""Short-term research observations only; no operational score changes."""
import numpy as np

def observe(df, asof):
    if len(df)<75 or df.index.has_duplicates or not df.index.is_monotonic_increasing or df.index[-1].date().isoformat()!=asof:
        return None
    a=df[['Open','High','Low','Close','Volume']].iloc[-90:].to_numpy(dtype=float)
    if (not np.isfinite(a).all() or (a<=0).any()
        or (a[:,1]<np.maximum(a[:,0],a[:,3])).any()
        or (a[:,2]>np.minimum(a[:,0],a[:,3])).any()
        or (abs(a[1:,3]/a[:-1,3]-1)>.31).any()):
        return None
    o,h,l,c,v=a.T
    n=len(c)
    ma=np.convolve(c,np.ones(20)/20,mode='valid')
    def m(i): return ma[i-19]
    def cross(i):
        return (m(i)<m(i-5) and all(c[j]<m(j) for j in range(i-5,i))
                and o[i]<m(i)<c[i] and m(i)<np.mean(c[i-59:i+1]))
    events=[i for i in range(n-11,n) if cross(i)]
    event=events[-1] if events else None
    age=n-1-event if event is not None else None
    price=float(c[-1]); ma20=float(m(n-1)); ma60=float(np.mean(c[-60:]))
    vr=float(v[-1]/np.mean(v[-21:-1]))
    ratio=None if event is None else float((c[event]-m(event))/(c[event]-o[event]))
    pullback=bool(event is not None and 1<=age<=10 and c[-1]>=ma20
        and l[-1]<=ma20*1.03 and all(c[j]>=m(j)*.98 for j in range(event+1,n))
        and v[-1]<v[event])
    box=bool(np.ptp(c[-6:-1])/np.mean(c[-6:-1])<=.05 and c[-1]>max(h[-11:-1]) and vr>=1.5)
    kind=('body_cross' if age is not None and age<=2 and c[-1]>=ma20
          else 'pullback' if pullback else 'box_breakout' if box else None)
    obv5=float(np.sum(np.sign(np.diff(c[-6:]))*v[-5:])/np.sum(v[-5:]))
    money=None
    if 'Amount' in df.columns:
        a=df['Amount'].iloc[-21:].to_numpy(dtype=float)
        if len(a)==21 and np.isfinite(a).all() and (a>=0).all() and np.mean(a[:-1])>0:
            money={'avg5_eok':float(np.mean(a[-5:])/1e8),'avg10_eok':float(np.mean(a[-10:])/1e8),
                   'avg20_eok':float(np.mean(a[-20:])/1e8),'day_ratio':float(a[-1]/np.mean(a[:-1]))}
    entry=ma20 if kind in ('body_cross','pullback') else float(max(h[-11:-1])) if kind=='box_breakout' else None
    stop=target=None
    if entry is not None and entry<=price:
        support=float(min(l[-5:]))
        if support<entry: stop=round(support*.995)
        levels=[float(h[i]) for i in range(n-60,n-2) if h[i]>price and h[i]>=max(h[i-2:i+3])]
        if ma60>price: levels.append(ma60)
        if levels: target=round(min(levels))
        entry=round(entry)
        if not(stop is not None and target is not None and 0<stop<entry<target):
            entry=stop=target=None
    else: entry=None
    return {'schema':'short-term-observation-v1','asof':asof,'kind':kind,'cross_age':age,
            'body_ratio':ratio,'ma20':round(ma20,2),'ma60':round(ma60,2),
            'volume_day_ratio':round(vr,3),'volume5_vs_prior15':round(float(np.mean(v[-5:])/np.mean(v[-20:-5])),3),
            'obv5_signed_share':round(obv5,4),'money':money,'entry':entry,'stop':stop,'target':target,
            'source_regular_session_verified':False,'corporate_actions_verified':False,'performance_validated':False}
