'use strict';
// All periods describe evidence for a signal. Listing age never gates a security.
const controls={
 pos:['低位上限基准','%',25,5,85,1],dd:['深度调整回撤','%',45,0,90,1],
 reb:['启动前反弹上限基准','%',25,5,90,1],quiet:['缩量比上限','倍',.7,.2,1,.05],
 turn:['低换手提示','%',1,0,3,.1],mult:['首次放量门槛','倍',2,1.2,6,.1],
 five:['五日放量门槛','倍',1.5,1,3,.1],minR:['观察盈亏比下限','',1.8,1,5,.1]
};
const defaults=Object.fromEntries(Object.entries(controls).map(([k,a])=>[k,a[2]]));
const models={A:'深度调整筑底',B:'低量横盘',C:'波动逐轮收缩',D:'首次有效倍量',E:'持续温和放量',
 F:'相对强度反转',G:'放量突破平台',H:'缩量回踩',I:'假跌破收复',J:'二次放量确认',
 K:'首板缩量回调',L:'间隔涨停',M:'跌停后修复',N:'炸板反包'};
const finite=Number.isFinite;
const mean=a=>a.reduce((s,n)=>s+n,0)/a.length;
const scale=(x,l,h)=>finite(x)?Math.max(0,Math.min(1,(x-l)/(h-l))):null;
function position(z,p,offset=0){
 return !!z&&finite(z.pos)&&finite(z.reb)&&z.pos<=p.pos+offset+1e-7&&z.reb<=p.reb+offset+1e-7
    &&(!finite(z.rank)||z.rank<=Math.max(35,p.pos+offset+10));
}
function low(r,p=defaults){
 const x=r.research||{},ranks=[x.rank250,x.rank500,x.rank750].filter(finite);
 return position(r,p,5)&&(!ranks.length||ranks.filter(a=>a<=p.pos+10).length>=Math.ceil(ranks.length/2));
}
function falling(r){
 const x=r.research||{};
 return x.slope<0&&x.longSlope<0&&r.price<x.ma60;
}
function dry(a,p){return finite(a)&&a<=p.quiet}
function launch(r,p){
 return r.research?.launches?.find(a=>a.peak>=p.mult&&a.loud>=2&&a.gain>0&&dry(a.quiet,p));
}
function breakout(r,p){
 return r.breaks?.find(b=>position(b,p,5)&&b.mult>=p.mult&&dry(b.quiet,p));
}
function coupled(r){
 const c=r.closes,v=r.volumes;
 return c.length>=25&&c.slice(-5).filter((a,j)=>{
    const i=c.length-5+j;
    return a>c[i-1]&&v[i]>=1.2*mean(v.slice(i-20,i));
 }).length>=3;
}
function evaluate(r,p=defaults){
 const h={},x=r.research||{},t=r.limits||{};
 const vol=x.volRank250??x.volRankAvailable;
 const stable=finite(x.lift)&&x.lift>=0&&x.freshLow===false;
 const weak=falling(r)||x.slope< -5;
 const quiet=dry(r.q,p)||vol<=20&&finite(vol);
 const quality=r.pct>0&&x.closePos>=60&&!(x.upper>35);
 const before=x.before, b=breakout(r,p), k=launch(r,p);
 if(low(r,p)&&stable&&r.box&&quiet&&!weak){
   if(r.dd>=p.dd&&position(r,p))h.A='高点回撤 '+r.dd.toFixed(1)+'%，相邻低点企稳，量能收缩';
   if(vol<=20&&finite(vol)&&x.spread<=10&&finite(x.spread))h.B='低量横盘，成交量分位 '+vol.toFixed(1)+'%';
 }
 if(low(r,p)&&x.vcp&&!weak)h.C='三个20日区间依次收窄，低点抬升，靠近平台上沿';
 if(position(before,p,5)&&r.strong&&dry(r.q1,p)&&r.mult>=p.mult&&r.previous<p.mult&&
    r.pct>=2&&r.pct<=7&&x.closePos>=70&&!(x.upper>30)&&(!finite(x.mult60)||x.mult60>=1.5))
    h.D='放量 '+r.mult.toFixed(2)+' 倍，收在日内上部，前 '+Math.min(30,r.closes.length-21)+' 个可比交易日无同级强势放量';
 if(quality&&r.price>=x.ma20&&x.freshLow!==true&&position(x.before5,p,10)&&
     ((r.rising&&coupled(r)&&dry(r.q5,p)&&r.five>=p.five)||
      (k&&k.loud>=2&&x.upLoud>=2&&x.upLoud>x.downLoud&&r.five>=p.five)))
   h.E='多日放量上涨，最新收盘仍强，五日量比 '+r.five.toFixed(2);
 if(low(r,p)&&!weak&&stable&&x.ret20>0&&x.excess20>0&&x.rsChange>0&&x.defense>0&&
    x.udMean>1&&x.peerCount>=10&&x.peer20>0&&r.price>x.ma20)
    h.F='近20日绝对上涨，跑赢沪深300及同行，指数下跌时表现抗跌';
 if(quality&&position(before,p,10)&&x.break60===true&&r.mult>=p.mult&&r.price>x.platform)
    h.G='放量收复此前60日平台 '+x.platform.toFixed(2)+' 元';
 if(b?.held&&!(r.mult>=1.5&&r.pct<0))h.H=b.days+' 日前突破，回踩守住 '+b.line.toFixed(2)+' 元平台';
 if(position(r,p)&&quality&&x.reclaim&&x.reclaim.days<=3)
   h.I='假跌破后 '+x.reclaim.days+' 日收复 '+x.reclaim.line.toFixed(2)+' 元';
 const again=x.second?.find(a=>position(a,p,5)&&dry(a.quiet,p)&&a.mult>=p.mult);
 if(again&&quality)h.J='首次放量后整理 '+again.days+' 日，缩量守位，再次放量突破 '+again.high.toFixed(2);
 if(t.j==='已确认')h.K='首板记录完整，缩量回踩';
 if(t.repeat&&x.ret20<=15&&position(r,p,15))h.L='已知两次涨停相隔至少5日，仅作活跃度提示';
 if(t.repair)h.M='跌停后收复前收盘价，需单独核实事件风险';
 if(t.recapture)h.N='放量收复炸板日高点';
 return h;
}
function levels(r){
 const x=r.research||{},price=r.price;
 const sort=(a,dir)=>[...new Set(a.filter(z=>finite(z)&&z>0&&dir*(z-price)>0)
    .map(z=>Math.round(z*100)/100).filter(z=>z>0&&dir*(z-price)>1e-8))].sort((a,b)=>dir*(a-b));
 const [s1,s2]=sort([x.support,...(x.supports||[]),x.floor],-1);
 const [p1,p2]=sort([x.resistance,...(x.resistances||[]),x.pressure,x.gap,x.ma120,x.ma250],1);
 const fail=s1?Math.floor(s1*99+1e-7)/100:null;
 const ratio=fail>0&&p1&&price>fail?(p1-price-.002*price)/(price-fail+.002*price):null;
 return {s1,s2,p1,p2,fail,ratio,room:p1?100*(p1/price-1):null,distance:s1?100*(1-s1/price):null};
}
function sector(x){
 if(!(x.sectorN>=10))return null;
 const v=[scale(x.sectorRS5,-3,5),scale(x.sectorRS20,-6,10),scale(x.sectorFlow,.7,1.6),
    scale(x.sectorBreadth,25,75),scale(x.sectorUp,0,15),scale(x.sectorRepeat,0,5)];
 return v.every(finite)?Math.round(v.reduce((s,a,i)=>s+a*[20,15,20,15,15,15][i],0)):null;
}
function grade(s){return s>=90?'S':s>=80?'A':s>=70?'B':s>=60?'C':'D'}
function stage(h){
 return h.J||h.G?'启动确认':h.H?'回踩观察':h.E||h.F?'趋势跟踪':h.D||h.I?'首次异动':h.A||h.B||h.C?'低位潜伏':'短线事件';
}
function rate(r,h,p=defaults){
 if(!Object.keys(h).length)return {};
 const x=r.research||{},z=levels(r),s=stage(h);
 const parts=[];
 function group(label,weight,...v){
   const ok=v.filter(finite),max=weight*ok.length/v.length;
   parts.push({label,weight,max,value:max?max*mean(ok):null});
 }
 group('位置与分位',30,scale(r.pos,60,0),scale(x.rank250??r.rank,65,0),scale(r.dd,0,60));
 group('低点与波动',40,scale(x.lift,-5,4),scale(x.contraction,1.4,.55),scale(x.spread,16,2),scale(x.base,10,90));
 group('缩量质量',30,scale(h.H?breakout(r,p)?.quiet:h.D?r.q1:r.q,1.1,.3),scale(x.volRank250??x.volRankAvailable,65,0));
 group('量价配合',35,scale(x.udMean,.6,2),scale(x.upShare,30,65),scale(x.closePos,20,85));
 group('持续性',35,scale(x.slope,-6,4),scale(x.rsChange,-6,6),scale(x.excess20,-8,8));
 group('有效启动',30,Number(!!(h.J||h.G||h.E||h.F||h.D||h.I||h.H)),scale(x.upLoud,0,5),
     finite(x.downLoud)?scale(x.downLoud,5,0):null);
 group('盈亏空间',55,scale(z.ratio,0,3),scale(z.room,0,15));
 group('市场与板块',20,scale(x.market,0,2),scale(sector(x),0,100));
 group('结构风险',25,finite(x.slope)?scale(x.slope,-7,1):null,finite(x.lift)?scale(x.lift,-5,1):null,
      finite(x.closePos)?Number(!(r.pct<0&&r.mult>=1.5)&&!(x.upper>45)):null);
 const weights={'低位潜伏':[.7,.15,.15],'回踩观察':[.3,.3,.4],'短线事件':[.1,.5,.4]}[s]||[.2,.45,.35];
 const block=i=>Math.round(parts.slice(i,i+3).reduce((a,b)=>a+(b.value??0),0));
 const [baseScore,launchScore,tradeScore]=[0,3,6].map(block);
 const total=key=>parts.reduce((a,b,i)=>a+weights[Math.floor(i/3)]*(b[key]||0),0);
 const score=Math.round(total('value')),available=+total('max').toFixed(1);
 const ready=!!(h.J||h.G||h.H||h.E||h.I)&&!falling(r)&&z.ratio>=p.minR&&
   !['高','待核验',undefined].includes(r.finance?.risk)&&x.market!==0&&finite(x.market);
 return {score,available,parts,grade:grade(score),baseScore,launchScore,tradeScore,stage:s,
   review:ready?'待复核':!finite(z.ratio)?'空间待核':z.ratio<p.minR?'空间不足':'观察',
   individual:'底部 '+baseScore+' · 启动 '+launchScore+' · 交易 '+tradeScore,best:s};
}
function context(r,p=defaults){
  const x=r.research||{};
  const base=r.volumes.slice(-60,-20).sort((a,b)=>a-b);
  const median=(base[19]+base[20])/2;
  const dryDays=r.volumes.length<60?null:r.volumes.slice(-20).filter(v=>v<median).length;
  let trend='待核实';
  if([x.slope,x.longSlope,x.lift,x.ma60].every(Number.isFinite)){
    if(x.slope<0&&x.longSlope<0&&r.price<x.ma60)trend='中长期下行';
    else if(x.lift>=0&&x.slope>=0&&r.price>=x.ma60)trend='低点企稳';
    else trend='趋势分化';
  }
  const source=r.provider==='sina'?'新浪前复权':'腾讯前复权';
  const k=launch(r,p),t=r.limits||{},f=r.finance||{};
  const flags=[];
  if(x.rank750>60&&r.pos<=25)flags.push('区间低位但分位偏高');
  if(r.mult>=10)flags.push('异常巨量');
  if(r.mult>=2&&r.pct<0)flags.push('放量下跌');
  if(r.mult>=2&&r.pct>=0&&r.pct<1)flags.push('放量滞涨');
  if(r.mult>=2&&x.upper>45)flags.push('放量长上影');
  if(t.j==='前60日待核验')flags.push('首板历史待核验');
  if(r.mult>=2&&r.pct>=1&&x.closePos>=80)flags.push('放量收近高位');
  if(r.turn!=null&&r.turn<p.turn)flags.push("低换手");
  return {trend,dryDays,...levels(r),sectorScore:sector(x),sample:x.sample,source,risk:f.risk||'待核验',alerts:flags.join(' · '),
    financeTags:(f.tags||[]).join(' · '),todayTurn:x.todayTurn,preTurn:k?.turn,turnMult:k?.turnMult,
    preQuiet:k?.quiet,loudRun:x.loudRun,up30:t.up30,up60:t.up60,up120:t.up120,up250:t.up250,
    lastUp:t.lastUp,lastDown:t.lastDown,chain:t.chain,limitDays:t.observed};

}
if(typeof module!=='undefined')module.exports={evaluate,defaults,rate,grade,context};
