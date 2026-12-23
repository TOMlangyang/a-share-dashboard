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
 if(low(r,p)&&!weak&&(x.vcp||waves(r)))h.C=x.vcp?'三个20日区间依次收窄，低点抬升':'已确认的三段回撤逐轮收窄，低点抬升且缩量';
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
 if(!h.F&&low(r,p)&&stable&&!weak&&x.oldRS<=30&&x.rs20>=70&&x.peer20>0&&x.excess20>0&&
    x.ret20>0&&r.price>x.ma20&&x.upLoud>x.downLoud)h.F='20日涨幅分位从后30%升至前30%，跑赢同行与沪深300';
 if(quality&&position(before,p,10)&&x.break60===true&&r.mult>=p.mult&&r.price>x.platform)
    h.G='放量收复此前60日平台 '+x.platform.toFixed(2)+' 元';
 if(b?.held&&r.price>=b.line*.98&&!(r.mult>=1.5&&r.pct<0))h.H=b.days+' 日前突破，回踩守住 '+b.line.toFixed(2)+' 元平台';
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
// Cross-sectional inputs are computed once from the selected session, never a later one.
function prepare(snap){
 const rows=snap.rows||[], heat=snap.breadth?.heat;
 const market=rows.find(r=>finite(r.research?.market))?.research.market;
 const regime=!finite(heat)||!finite(market)?'待核验':heat<=20?'极弱':heat<36||market===0?'偏弱':
   heat>=65&&market===2?'强势':heat>=50&&market===1?'修复':'震荡';
 const groups=new Map();
 for(const r of rows){
   const x=r.research??={},c=r.closes||[];
   x.regime=regime;x.preview=!!snap.partial;
   const sectorKey=r.finance?.group||r.industry;
   if(sectorKey){if(!groups.has(sectorKey))groups.set(sectorKey,[]);groups.get(sectorKey).push(r)}
   for(const n of [5,10,20,60,120]){
     if(!finite(x['ret'+n])&&c.length>n)x['ret'+n]=100*(c.at(-1)/c.at(-1-n)-1);
   }
   if(c.length>40)x.old20=100*(c.at(-21)/c.at(-41)-1);
 }
 function rank(set,field,key){
   const a=set.filter(r=>finite(r.research[field])).sort((a,b)=>a.research[field]-b.research[field]);
   if(a.length<10)return;
   for(let i=0,j;i<a.length;i=j){
     j=i+1;while(j<a.length&&a[j].research[field]===a[i].research[field])j++;
     for(let k=i;k<j;k++)a[k].research[key]=Math.round(500*(i+j)/a.length)/10;
   }
 }
 for(const n of [5,10,20,60,120])rank(rows,'ret'+n,'rs'+n);
 rank(rows,'old20','oldRS');
 for(const r of rows){
   const x=r.research;
   x.rsDelta=finite(x.rs20)&&finite(x.oldRS)?+(x.rs20-x.oldRS).toFixed(1):null;
 }
 const sectors=[];
 for(const [name,a] of groups){
   rank(a,'ret20','industryRank');
   const ok=a.filter(r=>[r.research.ret5,r.research.ret20,r.pct,r.research.ma20,r.five].every(finite));
   if(ok.length<10)continue;
   const avg=f=>mean(ok.map(f));
   const month=avg(r=>r.research.ret20),week=avg(r=>r.research.ret5),breadth=100*avg(r=>+(r.price>r.research.ma20)),
     advance=100*avg(r=>+(r.pct>0)),flow=avg(r=>Math.min(4,r.five));
   const score=Math.round(25*scale(week,-4,5)+20*scale(month,-10,10)+.25*breadth+.15*advance+15*scale(flow,.7,1.6));
   sectors.push({name,n:ok.length,week,month,breadth,advance,flow,score});
   for(const r of a)r.research.rotation=score;
 }
 return {regime,sectors:sectors.sort((a,b)=>b.score-a.score)};
}
function waves(r){
 const c=r.closes||[],v=r.volumes||[],n=c.length,legs=[];
 let peak=null;
 for(let i=2;i<n-2;i++){
   const w=c.slice(i-2,i+3);
   if(c[i]===Math.max(...w)&&c[i]>c[i-1]&&(peak===null||c[i]>=c[peak]))peak=i;
   if(peak!==null&&c[i]===Math.min(...w)&&c[i]<c[i-1]&&c[i]<.985*c[peak]){
     legs.push({drop:1-c[i]/c[peak],low:c[i],high:c[peak],vol:mean(v.slice(peak,i+1))});
     peak=null;
   }
 }
 const [a,b,d]=legs.slice(-3);
 return !!d&&a.drop>b.drop&&b.drop>d.drop&&d.drop<.12&&a.low<b.low&&b.low<d.low&&
    d.vol<a.vol&&r.price>=.95*Math.max(b.high,d.high)&&r.five<1;
}
function recentBreak(r,p){
 return r.breaks?.find(z=>z.days>0&&z.days<=10&&z.mult>=p.mult&&position(z,p,10));
}
function state(r,h,p){
 const x=r.research||{},c=r.closes||[],v=r.volumes||[],b=recentBreak(r,p);
 const lost=!!b&&r.price<.98*b.line;
 const rebound=r.pct>0&&r.price>x.ma20&&x.closePos>=60;
 const confirmed=!!b&&r.price>=b.line&&c.slice(-b.days).every(a=>a>=.98*b.line)&&rebound;
 const fade=(r.mult>=2&&(r.pct<1||x.upper>45))||lost;
 const flow=c.length>20? v.slice(-20).reduce((a,m,i)=>a+Math.sign(c.at(i-20)-c.at(i-21))*m,0)/v.slice(-20).reduce((a,m)=>a+m,0):null;
 const diverge=x.lift<0&&flow>0&&x.ret20<0;
 const easing=finite(x.ret20)&&x.ret20<0&&x.ret20>x.old20&&r.five<1;
 const advancing=x.slope>0&&r.price>=x.ma60&&r.price>x.ma20;
 const burst=(h.D||h.E||h.G||h.J||h.I)&&rebound;
 const cycle=lost||x.freshLow&&r.mult>=1.5&&r.pct<0?'结构破坏':fade?'放量分歧':
   x.ret5>=15&&r.price>x.ma20*1.15?'加速上涨':h.H?(confirmed?'回踩转强':'回踩观察'):
   burst&&!advancing?'反转初期':advancing&&confirmed?'突破确认':advancing?'趋势延续':
   rebound&&x.rsDelta>=20?'相对转强':easing||diverge?'下跌衰竭观察':falling(r)||x.freshLow?'下跌延续':
   r.box?'底部构筑':'趋势分化';
 return {cycle,flow,diverge,easing,confirmed,fade,lost,line:b?.line};
}
function levels(r){
 const x=r.research||{},price=r.price,c=r.closes||[];
 // Legacy snapshots have no high/low history. Label the close-only proxy explicitly.
 const atr=x.atr14>0?x.atr14:null;
 const proxy=c.length>14?mean(c.slice(-14).map((a,i)=>Math.abs(a-c.at(i-15)))):null;
 const noise=Math.max(.01,atr||proxy||price*.01);
 const line=r.breaks?.find(b=>b.days<=10&&b.mult>=1.5)?.line;
 const shared=[line,x.breakVWAP,x.ma60,x.high20];
 function zones(list,dir){
   const prices=[...new Set(list.filter(z=>finite(z)&&z>0).map(z=>Math.round(z*100)/100)
    .filter(z=>dir*(z-price)>1e-8))].sort((a,b)=>dir*(a-b));
   const result=[];
   for(const z of prices)if(!result.length||Math.abs(result.at(-1)-z)>=noise*.35)result.push(z);
   return result;
 }
 const [s1,s2,s3]=zones([...shared,x.support,...(x.supports||[]),...(x.pivotLow||[]),x.floor,x.low20,x.lowVWAP],-1);
 const [p1,p2,p3]=zones([...shared,x.resistance,...(x.resistances||[]),...(x.pivotHigh||[]),x.pressure,x.gap,x.platform,x.ma120,x.ma250],1);
 const limit=s1?Math.floor((s1-.75*noise)*100+1e-7)/100:null;
 const fail=limit>0?limit:null;
 const net=z=>fail&&z?Math.max(0,(z-price-.002*price)/(price-fail+.002*price)):null;
 return {s1,s2,s3,p1,p2,p3,fail,atr,noise,ratio:net(p1),ratio2:net(p2),room:p1?100*(p1/price-1):null,distance:s1?100*(1-s1/price):null};
}
function sector(x){
 if(!(x.sectorN>=10))return null;
 const v=[scale(x.sectorRS5,-3,5),scale(x.sectorRS20,-6,10),scale(x.sectorFlow,.7,1.6),
    scale(x.sectorBreadth,25,75),scale(x.sectorUp,0,15),scale(x.sectorRepeat,0,5)];
 return v.every(finite)?Math.round(v.reduce((s,a,i)=>s+a*[20,15,20,15,15,15][i],0)):null;
}
function grade(s){return s>=90?'S':s>=80?'A':s>=70?'B':s>=60?'C':'D'}
function stage(h){
 return h.J?'二次确认':h.G?'突破待验':h.H?'回踩观察':h.E||h.F?'趋势跟踪':h.D||h.I?'首次异动':h.A||h.B||h.C?'低位潜伏':'短线事件';
}
function rate(r,h,p=defaults){
 if(!Object.keys(h).length)return {};
 const x=r.research||{},z=levels(r),t=state(r,h,p),s=stage(h);
 const parts=[];
 function group(label,weight,...v){
   const ok=v.filter(finite),max=weight*ok.length/v.length;
   parts.push({label,weight,max,value:max?max*mean(ok):null});
 }
 const before=h.H?breakout(r,p)?.quiet:h.D?r.q1:h.E?launch(r,p)?.quiet??r.q5:r.q;
 const fit=x.regime==='强势'?1:x.regime==='修复' ? .8:x.regime==='震荡' ? .6:
    x.regime==='偏弱'?((h.H||h.F||h.I) ? .4 : .15):x.regime==='极弱'?0:scale(x.market,0,2);
 const level=finite(x.ma20)?scale(r.price/x.ma20,.96,1.06):null;
 group('位置与分位',10,scale(r.pos,55,0),scale(x.rank250??r.rank,60,0),scale(r.dd,0,60));
 group('趋势与结构',15,scale(x.lift,-5,4),scale(x.slope,-8,4),level,scale(x.delta60,-4,4));
 group('启动前缩量',8,scale(before,1.1,.3),scale(x.dry60,0,32));
 group('量价持续性',12,scale(t.flow,-.3,.5),scale(x.cmf20,-.2,.25),scale(x.closePos,20,85),
   finite(x.downLoud)&&finite(x.upLoud)?scale(x.upLoud-x.downLoud,-3,4):null);
 group('横向强度',15,scale(x.rs20,10,90),scale(x.rsDelta,-30,35),scale(x.excess20,-8,8),
   scale(x.industryRank,10,90),scale(x.defense,-1,1));
 group('行业轮动',10,scale(x.rotation??sector(x),0,100));
 // A headline alone has no known positive sign. Use disclosed improvements only.
 const tags=r.finance?.tags||[];
 group('经营改善',5,r.finance?.complete?scale(tags.filter(v=>/同比扭亏|连续同比减亏|营收同比增长|现金流同比改善/.test(v)).length,0,3):null);
 group('近端盈亏',15,scale(z.ratio,0,3));
 group('市场适配',10,fit);
 const total=k=>parts.reduce((a,b)=>a+(b[k]||0),0);
 const component=ids=>{
   const sum=k=>ids.reduce((a,i)=>a+(parts[i][k]||0),0);
   return sum('max')?Math.round(100*sum('value')/sum('max')):null;
 };
 const baseScore=component([0,1,2]),launchScore=component([3,4]),tradeScore=component([5,6,7,8]);
 const available=+total('max').toFixed(1);
 const penalty=t.lost?18:t.fade?10:t.cycle==='加速上涨'?6:0;
 const score=Math.max(0,Math.round(total('value')-penalty));
 const reasons=[];
 const pull=!!h.H&&t.confirmed;
 const candidate=!!(pull||h.J||h.I||h.E&&!h.G||(h.F||h.G)&&t.confirmed);
 if(!candidate)reasons.push(h.H?'回踩尚未转强':h.G?'首破待确认':'启动待确认');
 if(t.lost||t.fade||penalty)reasons.push(t.cycle);
 if(falling(r)||x.freshLow)reasons.push('下行风险');
 if(!finite(z.ratio)||!z.atr)reasons.push('风险数据待核');
 else if(z.ratio<p.minR)reasons.push('近端空间不足');
 if(!['低','中'].includes(r.finance?.risk))reasons.push('财务风险待核');
 if(r.news?.some(n=>n.risk))reasons.push('风险公告待核');
 if(!finite(x.market)||!x.regime||x.regime==='待核验')reasons.push('环境待核');
 else if(x.regime==='极弱'||x.regime==='偏弱'&&!(x.rs20>=80&&x.defense>0&&t.confirmed))reasons.push('弱市确认不足');
 if(available<80)reasons.push('评分资料不足');
 if(x.preview)reasons.push('部分样本');
 const ready=!reasons.length;
 const riskPct=z.fail?100*((r.price-z.fail)/r.price+.002):null;
 const size=ready&&riskPct?Math.min(10,50/riskPct):0;
 const pool=ready?'交易候选':h.H?'回踩确认':h.G&&!t.confirmed?'资金异动':h.J||h.I||h.E||h.F?'反转启动':h.G||h.D?'资金异动':h.A||h.B||h.C?'低位潜伏':'短线事件';
 const review=ready?'待复核':reasons[0];
 const plan=t.lost?'跌回平台，等待重新收复':h.H?'回踩守住平台后，观察能否放量转强':
   h.G||h.D||h.E?'观察缩量回踩，放量跌回平台则重估':h.A||h.B||h.C?'等待低点抬高、放量收复整理上沿':'观察低点能否守住并持续跑赢同行';
 return {score,available,parts,grade:grade(score),baseScore,launchScore,tradeScore,stage:s,review,
   pool,plan,penalty,riskPct,size,...t,rs20:x.rs20,rsDelta:x.rsDelta,rotation:x.rotation,blocks:reasons.join(' · '),
   individual:'底部 '+(baseScore??'—')+' · 启动 '+(launchScore??'—')+' · 交易 '+(tradeScore??'—'),best:s};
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
if(typeof module!=='undefined')module.exports={evaluate,defaults,rate,grade,context,prepare,state,levels,waves};
