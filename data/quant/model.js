'use strict';
const controls = {
  pos:['价格位置上限','%',25,5,40,1], dd:['高点回撤下限','%',40,25,80,1],
  age:['距前高至少','日',120,60,600,10], reb:['距年低涨幅上限','%',25,5,40,1],
  quiet:['缩量比上限','倍',0.7,0.2,1,0.05], turn:['启动前或筑底低换手','%',1,0,3,0.1],
  mult:['单日放量门槛','倍',2,1.2,6,0.1], five:['五日放量门槛','倍',1.5,1,3,0.1]
};
const defaults=Object.fromEntries(Object.entries(controls).map(([key,f])=>[key,f[2]]));
const models={A:'低位筑底',B:'首次放量',C:'温和放量',D:'缩量回踩',
 E:'热点低位补涨',F:'低位抗跌转强',G:'极度缩量收敛',H:'长期均线突破',I:'跌破后收复',
 J:'首板缩量回调',K:'连续放量启动',L:'低位多次涨停',M:'跌停后修复',N:'炸板后反包'};
// Also guard snapshots created before the joint volume/price test.
function coupled(r){
  const c=r.closes,v=r.volumes;
  let count=0;
  for(let i=c.length-5;i<c.length;i++){
    if(c[i]>c[i-1]&&v[i]>=1.2*(v.slice(i-20,i).reduce((a,b)=>a+b,0)/20))count++;
  }
  return count>=3;
}
function low(x,p){
  return x.pos<=p.pos+1e-8 && x.dd>=p.dd-1e-8 && x.age>=p.age && x.reb<=p.reb+1e-8;
}
function breakout(r,p){
  return r.breaks.find(x=>low(x,p) && x.mult>=p.mult && x.quiet<=p.quiet);
}
function launch(r,p){
  return r.research?.launches?.find(a=>a.peak>=p.mult&&a.loud>=2&&a.gain>0&&
    (a.quiet<=p.quiet||(a.turn!=null&&a.turn<p.turn)));
}
function evaluate(r,p=defaults){
  const hits={};
  if(!low(r,p))return hits;
  const thin=r.turn!=null && r.turn<p.turn;
  if(r.box && (r.q<=p.quiet||thin)){
    const notes=[];
    if(r.q<=p.quiet)notes.push('缩量比 '+r.q.toFixed(2));
    if(thin)notes.push('20日均换手 '+r.turn.toFixed(2)+'%');
    hits.A='平台企稳，'+notes.join('，');
  }
  if(r.strong && r.q1<=p.quiet && r.mult>=p.mult && r.previous<p.mult)
    hits.B='此前10日未触发放量门槛，今日放量 '+r.mult.toFixed(2)+' 倍并站上20日线';
  if(r.rising && coupled(r) && r.q5<=p.quiet && r.five>=p.five)
    hits.C='5日均量为此前20日的 '+r.five.toFixed(2)+' 倍，20日线向上';
  const br=breakout(r,p);
  if(br?.held)hits.D=br.days+' 个交易日前突破，缩量回踩 '+br.line.toFixed(2)+' 元平台';
  const x=r.research||{},t=r.limits||{},k=launch(r,p);
  if(x.hot5>=3&&x.peer20<0&&x.peer5>0&&r.mult>=1.2&&r.price>x.ma20&&r.pct>0)
    hits.E='近5日同行业涨停 '+x.hot5+' 次，20日落后同行，近5日转强';
  if(x.ret20-x.excess20<0&&x.excess20>0&&x.peer20>0&&x.defense>0&&
     x.freshLow===false&&x.udMean>1&&x.rsChange>0)
    hits.F='指数调整时表现抗跌，20日跑赢沪深300及同行样本';
  if(x.volRank250<=10&&x.volatilityRank<=15&&x.spread<=6&&x.base>=40&&x.freshLow===false)
    hits.G='量价波动均处低分位，横盘 '+x.base+' 日，方向待确认';
  const cross=x.cross?.find(b=>b.mult>=p.mult);
  if(cross)hits.H='放量突破 '+cross.line+' · '+(cross.days>=3?'已守住3日':'确认中，已过 '+cross.days+' 日');
  if(x.reclaim)hits.I='跌破后 '+x.reclaim.days+' 日内收复 '+x.reclaim.line.toFixed(2)+' 元支撑';
  if(t.j==='已确认')hits.J='前60日无涨停，首板后回调 '+t.pull.toFixed(1)+'%，近3日均量降至首板日的 '+(100*t.pullRatio).toFixed(0)+'%';
  if(k)hits.K='近 '+k.span+' 日中 '+k.loud+' 日放量，最高为启动前均量 '+k.peak.toFixed(2)+' 倍，累计上涨 '+k.gain.toFixed(2)+'%';
  if(t.repeat&&x.ret20<=15)hits.L='近60个交易日已确认至少两次间隔5日以上的涨停';
  if(t.repair)hits.M='近10日跌停后收复前收盘价，需核对事件风险';
  if(t.recapture)hits.N='近5日炸板后放量收复炸板日高点';
  return hits;
}
function grade(score){
  return score>=90?'S':score>=80?'A':score>=70?'B':score>=60?'C':'D';
}
function rate(r,hits,p=defaults){
  const scores=Object.entries(hits).map(([key,value])=>oneScore(r,{[key]:value},p));
  scores.sort((a,b)=>b.score-a.score||b.available-a.available);
  if(!scores.length)return {};
  return {...scores[0],individual:scores.map(a=>a.best+' '+a.score+'分').join(' · ')};
}
function oneScore(r,hits,p){
  if(!Object.keys(hits).length)return {};
  const x=r.research||{},c=r.closes,v=r.volumes;
  const avg=a=>a.reduce((s,n)=>s+n,0)/a.length;
  const ma=n=>avg(c.slice(-n));
  const scale=(a,lo,hi)=>Number.isFinite(a)?Math.min(1,Math.max(0,(a-lo)/(hi-lo))):null;
  const parts=[];
  function add(label,weight,...inputs){
    const valid=inputs.filter(Number.isFinite);
    const max=weight*valid.length/inputs.length;
    parts.push({label,weight,max,value:max?max*avg(valid):null});
  }
  add('价格位置',12,scale(r.pos,40,0),...[120,250,500,750].map(n=>scale(x['rank'+n],65,0)));
  add('调整深度与时间',8,scale(r.dd,25,65),scale(r.age,60,400));
  add('筑底稳定性',15,scale(x.lift,-5,4),scale(x.contraction,1.4,.55),scale(x.spread,16,2),
      scale(x.base,10,90),typeof x.steps==='boolean'?Number(x.steps):null);
  const quality={},quiet={A:r.q,B:r.q1,C:r.q5};
  if(hits.A)quality.A=scale(100*(Math.max(...c)/Math.min(...c)-1),25,4);
  if(hits.B)quality.B=scale(r.mult/Math.max(1,r.previous),1,3);
  if(hits.C)quality.C=scale(r.five,1,2.2);
  if(hits.D){
    const b=breakout(r,p);
    quiet.D=b.quiet;
    quality.D=avg([scale(Math.abs(r.price/b.line-1),.035,0),scale(v.at(-1)/v.at(-1-b.days),.6,.15)]);
  }
  const best=Object.keys(hits)[0],t=r.limits||{};
  const blend=(...a)=>avg(a.filter(Number.isFinite));
  if(hits.A)quality.A=blend(quality.A,scale(x.volRank250,65,0),scale(x.contraction,1.4,.5));
  if(hits.B)quality.B=blend(quality.B,scale(x.closePos,50,100),x.platform>0?Number(r.price>x.platform):null);
  if(hits.C)quality.C=blend(quality.C,scale(x.udMean,.6,2));
  if(hits.E)quality.E=blend(scale(x.hot5,1,10),scale(x.peer5,0,6));
  if(hits.F)quality.F=blend(scale(x.excess20,0,10),scale(x.peer20,0,8));
  if(hits.G)quality.G=blend(scale(x.volRank250,20,0),scale(x.volatilityRank,25,0),scale(x.base,20,100));
  if(hits.H){
    const b=x.cross.find(a=>a.mult>=p.mult);
    quality.H=blend(scale(b.days,-1,3),scale(b.mult,1,3));
  }
  if(hits.I)quality.I=blend(scale(x.reclaim.days,5,1),scale(x.closePos,20,100));
  if(hits.J)quality.J=blend(scale(t.pullRatio,.6,.3),scale(x.lift,-5,5));
  if(hits.K){
    const k=launch(r,p);
    quiet.K=k.quiet;
    quality.K=blend(scale(k.loud,1,4),scale(k.peak,1,3),scale(x.closePos,15,95),scale(x.udMean,.5,2));
  }
  if(hits.L)quality.L=blend(scale(t.upCount,1,5),scale(x.lift,-5,4));
  if(hits.M)quality.M=blend(scale(t.lastDown,12,1),scale(x.closePos,0,100));
  if(hits.N)quality.N=blend(scale(r.mult,1,3),scale(x.closePos,0,100));
  if(!Number.isFinite(quality[best]))quality[best]=null;
  add('成交量结构',15,scale(quiet[best]??r.q,1.1,.3),scale(x.upShare,30,65),scale(x.dry60,0,20),scale(x.udMean,.5,2));
  add('形态质量',15,quality[best]);
  add('相对强弱',15,scale(x.excess20,-8,8),scale(x.excess60,-15,15),scale(x.peer20,-8,8),scale(x.wide20,-8,8));
  add('趋势改善',10,scale(x.slope,-8,4),scale(x.delta120,-4,4),scale(x.s250,-8,4),scale(100*(r.price/ma(60)-1),-8,6),scale(100*(ma(5)/ma(20)-1),-4,4));
  add('板块及市场环境',5,scale(x.market,0,2),scale(x.hot5,0,8));
  const cap=Math.min(...[x.resistance,x.pressure,x.gap,x.ma120,x.ma250].filter(a=>a>r.price));
  const floor=Math.max(...[x.support,x.floor].filter(a=>a>0&&a<r.price));
  add('潜在价格空间',5,scale(100*(cap/r.price-1),0,15),scale(100*(1-floor/r.price),12,1));
  const max=parts.reduce((a,b)=>a+b.max,0);
  const score=Math.round(100*parts.reduce((a,b)=>a+(b.value??0),0)/max);
  return {score,best:models[best],grade:grade(score),available:Math.round(max*10)/10,parts};
}
function context(r,p=defaults){
  const x=r.research||{};
  const base=r.volumes.slice(-60,-20).sort((a,b)=>a-b);
  const median=(base[19]+base[20])/2;
  const dryDays=r.volumes.slice(-20).filter(v=>v<median).length;
  let trend='待核实';
  if([x.slope,x.longSlope,x.lift,x.ma60].every(Number.isFinite)){
    if(x.slope<0&&x.longSlope<0&&r.price<x.ma60)trend='中长期下行';
    else if(x.lift>=0&&x.slope>=0&&r.price>=x.ma60)trend='低点企稳';
    else trend='趋势分化';
  }
  const room=x.resistance>r.price?100*(x.resistance/r.price-1):null;
  const distance=x.support>0&&x.support<r.price?100*(1-x.support/r.price):null;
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
  return {trend,dryDays,room,distance,source,risk:f.risk||'待核验',alerts:flags.join(' · '),
    financeTags:(f.tags||[]).join(' · '),todayTurn:x.todayTurn,preTurn:k?.turn,turnMult:k?.turnMult,
    preQuiet:k?.quiet,loudRun:x.loudRun,up30:t.up30,up60:t.up60,up120:t.up120,up250:t.up250,
    lastUp:t.lastUp,lastDown:t.lastDown,chain:t.chain,limitDays:t.observed};

}
if(typeof module!=='undefined')module.exports={evaluate,defaults,rate,grade,context};
