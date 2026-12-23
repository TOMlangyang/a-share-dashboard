"""Daily measurements. All offsets relative to the last verified close."""
from statistics import fmean, pstdev
from math import isfinite


def pct(a,b):
    return 100*(a/b-1) if b>0 else None


def rank(seq,y):
    return 100*(sum(v<y for v in seq)+.5*sum(v==y for v in seq))/len(seq)


def clean(obj):
    if isinstance(obj,float):
        return round(obj,4) if isfinite(obj) else None
    if isinstance(obj,dict):
        return {k:clean(v) for k,v in obj.items()}
    if isinstance(obj,list):
        return list(map(clean,obj))
    return obj


def runs(c):
    # Distinct swings are separated by a 20% retracement.
    low=peak=0
    count=streak=longest=0
    best=0
    start=end=0
    active=False
    for i in range(1,len(c)):
        streak=streak+1 if c[i]>c[i-1] else 0
        longest=max(streak,longest)
        if c[i]<c[low]:
            low=i
        gain=pct(c[i],c[low])
        if gain>best:
            best,start,end=gain,low,i
        if not active and gain>=60:
            active=True
            peak=i
            count+=1
        if active and c[i]>c[peak]:
            peak=i
        if active and c[i]<=.8*c[peak]:
            active=False
            low=i
    return dict(swing=best,swingDays=end-start,cycles=count,streak=longest,
                fromStart=pct(c[-1],c[start]) if best else None)


def profile(h,l,c,v,n):
    # Approximate daily turnover at the typical price. Never infer ownership.
    typical=[(a+b+d)/3 for a,b,d in zip(h[-n:],l[-n:],c[-n:])]
    floor=min(typical)
    width=max((max(typical)-floor)/32,.01)
    bins=[0.]*32
    for p,vol in zip(typical,v[-n:]):
        bins[min(31,int((p-floor)/width))]+=vol
    centers=[floor+(j+.5)*width for j,b in enumerate(bins) if b>=.6*max(bins)]
    peak=bins.index(max(bins))
    return [floor+peak*width,floor+(peak+1)*width],centers,100*sum(
        b for a,b in zip(typical,v[-n:]) if abs(a/c[-1]-1)<=.03)/sum(v[-n:])


def technical(bars,opening=None):
    dates,h,l,c,v,t=zip(*bars)
    n=len(c)
    price=c[-1]
    def avg(seq,span,end=n):
        return fmean(seq[end-span:end])
    def ma(span,end=n):
        return avg(c,span,end)
    def mul(i):
        return v[i]/avg(v,20,i)
    def quiet(i):
        return avg(v,20,i)/avg(v,min(120,i-20),i-20) if i>=40 else None
    def turn(i):
        return avg(t,20,i) if None not in t[i-20:i] else None
    z=runs(c) if min(c)>0 else {}
    z.update(todayTurn=t[-1],sample=n)
    z.update(structure(h,l,c,v))
    if n>=1250:
        z['rank1250']=rank(c[-1250:],price)
    for m in (5,10,20,30,60,120,250):
        if n<m: continue
        z['ma'+str(m)]=ma(m)
        if m>=60 and n>=m+20:
            slope=pct(ma(m),ma(m,n-20))
            prev=pct(ma(m,n-20),ma(m,n-40)) if n>=m+40 else None
            z['s'+str(m)]=slope
            z['delta'+str(m)]=slope-prev if None not in (slope,prev) else None
    if n>=60:
        floors=[min(l[-60:-40]),min(l[-40:-20]),min(l[-20:])]
        z.update(floors=list(floors),steps=floors[0]<floors[1]<floors[2])
    base=0
    for span in range(10,min(n,250)+1):
        if max(h[-span:])>min(l[-span:])*1.25:
            break
        base=span
    z['base']=base
    if n>=61:
        z['platform']=max(h[-61:-1])
        z['break60']=price>z['platform']
    if n>=40:
        z['freshLow']=min(l[-5:])<min(l[-65:-5])*.98
    if n>=41:
        sample=c[-270:]
        changes=[a/b-1 for a,b in zip(sample[1:],sample)]
        # Sliding population variance for trailing 20-return windows.
        total=sum(changes[:20])
        sq=sum(a*a for a in changes[:20])
        volas=[]
        for i in range(19,len(changes)):
            if i>=20:
                a,b=changes[i],changes[i-20]
                total+=a-b
                sq+=a*a-b*b
            volas.append(round(max(0,sq/20-(total/20)**2),12))
        z['volatilityRank']=rank(volas,volas[-1])
    for m in (250,500):
        if n>=m:
            z['volRank'+str(m)]=rank(v[-m:],v[-1])
    z['volRankAvailable']=rank(v[-250:],v[-1])
    if n>=120:
        z['minRank']=rank(v[-120:],v[-1])
    if n>=60:
        z['dry60']=sum(rank(v[max(0,i-249):i+1],v[i])<=10 for i in range(n-60,n))
    z['lastSpike']=next((n-i-1 for i in range(n-1,max(19,n-251),-1) if mul(i)>=2),None)
    if n<21:
        return clean(z)
    days=range(n-20,n)
    up=[i for i in days if c[i]>c[i-1]]
    down=[i for i in days if c[i]<c[i-1]]
    u=sum(v[i] for i in up)
    d=sum(v[i] for i in down)
    top=max(days,key=lambda i:v[i])
    z.update(ud=u/d if d else None,udMean=u*len(down)/(d*len(up)) if d and u else None,
             upLoud=sum(mul(i)>=1.2 for i in up if i>=20),downDry=sum(mul(i)<1 for i in down if i>=20),
             downLoud=sum(mul(i)>=1.2 for i in down if i>=20),peakChange=pct(c[top],c[top-1]))
    amplitude=h[-1]-l[-1]
    if amplitude:
        z['closePos']=100*(price-l[-1])/amplitude
        if opening is not None and l[-1]<=opening<=h[-1]:
            z.update(upper=100*(h[-1]-max(price,opening))/amplitude,
                     lower=100*(min(price,opening)-l[-1])/amplitude,
                     body=100*(price-opening)/amplitude)
    first=next((i for i in range(n-1,max(19,n-61),-1) if mul(i)>=2 and c[i]>c[i-1]),None)
    if first is not None:
        z['spikeAge']=n-1-first
        for span in (3,5):
            if first+span<n:
                z['hold'+str(span)]=pct(min(c[first+1:first+1+span]),c[first])
    # Each launch has a frozen pre-launch denominator. No post-launch turn cap.
    z['launches']=[]
    for i in range(max(20,n-5),n-1):
        ref=avg(v,20,i)
        ratios=[a/ref for a in v[i:]]
        if ratios[0]<1.5 or sum(a>=1.5 for a in ratios)<2 or price<=c[i-1]:
            continue
        z['launches'].append(dict(span=n-i,quiet=quiet(i),turn=turn(i),peak=max(ratios),
            first=ratios[0],loud=sum(a>=1.5 for a in ratios),gain=pct(price,c[i-1]),
            turnMult=t[-1]/turn(i) if t[-1] and turn(i) else None))
    z['loudRun']=next((j for j in range(min(n-20,20)) if mul(n-1-j)<1.5),min(20,n-20))
    # Count the previous sessions below the line, not just yesterday.
    z['cross']=[]
    for m,span in ((60,120),(120,250),(250,250)):
        for i in range(n-1,n-5,-1):
            if i<span+m-1: continue
            if (c[i]>ma(m,i+1) and mul(i)>=1.5 and
                all(c[j]<=ma(m,j+1) for j in range(i-span,i)) and
                all(c[j]>=ma(m,j+1) for j in range(i,n))):
                z['cross'].append(dict(line='MA'+str(m),days=n-1-i,mult=mul(i)))
    # Falling line through two confirmed, descending 60-session highs.
    for i in range(n-1,n-5,-1):
        if i<130: continue
        a=max(range(i-130,i-70),key=h.__getitem__)
        b=max(range(i-70,i-10),key=h.__getitem__)
        if h[b]>=h[a] or b-a<20:
            continue
        line=lambda j:h[a]+(h[b]-h[a])*(j-a)/(b-a)
        if mul(i)>=1.5 and all(c[j]<=line(j) for j in range(b,i)) and all(c[j]>line(j) for j in range(i,n)):
            z['cross'].append(dict(line='下降趋势线',days=n-i-1,mult=mul(i)))
            break
    for j in range(n-2,max(39,n-5),-1):
        support=min(l[max(0,j-60):j])
        dip=min(l[j:])/support
        if (.95<=dip<=.99 and l[j]<support and c[-2]<support<=price
                and price>c[-2] and v[-1]>=avg(v,20,n-1)):
            z['reclaim']=dict(days=n-1-j,line=support)
            break
    levels=[]
    for m in (120,250,500):
        if n<m: continue
        area,centers,share=profile(h,l,c,v,m)
        z['area'+str(m)]=area
        z['near'+str(m)]=share
        levels.extend(centers)
    def avwap(start):
        return sum((h[i]+l[i]+c[i])*v[i] for i in range(start,n))/(3*sum(v[start:]))
    z['lowVWAP']=avwap(min(range(max(0,n-250),n),key=l.__getitem__))
    last=next((i for i in range(n-1,max(19,n-251),-1) if c[i]>max(h[i-20:i]) and mul(i)>=2),None)
    if last is not None:
        z['breakVWAP']=avwap(last)
    z['gap']=next((l[i-1] for i in range(n-1,max(0,n-250),-1) if max(h[i:])<l[i-1]),None)
    z['pressure']=min((x for x in levels if x>price),default=None)
    z['floor']=max((x for x in levels if x<price),default=None)
    return clean(z)

def structure(h,l,c,v):
    """Use only completed sessions and confirmed pivots."""
    n=len(c)
    z={}
    if n>=15:
        tr=[max(h[i]-l[i],abs(h[i]-c[i-1]),abs(l[i]-c[i-1])) for i in range(n-14,n)]
        z['atr14']=fmean(tr)
        tp=[(a+b+d)/3 for a,b,d in zip(h[-15:],l[-15:],c[-15:])]
        flows=[(a-b,p*a) for a,b,p in zip(tp[1:],tp,v[-14:])]
        gross=sum(m for delta,m in flows if delta)
        if gross:
            z['mfi14']=100*sum(m for delta,m in flows if delta>0)/gross
    if n>=21:
        z['cmf20']=sum(v[i]*(2*c[i]-l[i]-h[i])/(h[i]-l[i]) for i in range(-20,0) if h[i]>l[i])/sum(v[-20:])
        z['obv20']=sum(v[i]*((c[i]>c[i-1])-(c[i]<c[i-1])) for i in range(-20,0))/sum(v[-20:])
        z['high20']=max(h[-21:-1])
        z['low20']=min(l[-21:-1])
        z['pivotHigh']=sorted(set(h[i] for i in range(max(3,n-120),n-3)
                                   if h[i]==max(h[i-3:i+4]) and h[i]>c[-1]))[:6]
        z['pivotLow']=sorted(set(l[i] for i in range(max(3,n-120),n-3)
                                  if l[i]==min(l[i-3:i+4]) and l[i]<c[-1]),reverse=True)[:6]
    return z
