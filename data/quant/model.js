'use strict';
const controls = {
  pos:['价格位置上限','%',25,5,40,1], dd:['高点回撤下限','%',40,25,80,1],
  age:['距前高至少','日',120,60,600,10], reb:['距年低涨幅上限','%',25,5,40,1],
  quiet:['缩量比上限','倍',0.7,0.2,1,0.05], turn:['低换手上限','%',1,0,3,0.1],
  mult:['单日放量门槛','倍',2,1.2,6,0.1], five:['五日放量门槛','倍',1.5,1,3,0.1]
};
const defaults=Object.fromEntries(Object.entries(controls).map(([key,f])=>[key,f[2]]));
const models={A:'低位筑底',B:'首次放量',C:'温和放量',D:'缩量回踩'};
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
  return hits;
}
function grade(score){
  return score>=90?'S':score>=80?'A':score>=70?'B':score>=60?'C':'D';
}
function rate(r,hits,p=defaults){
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
  add('筑底稳定性',15,scale(x.lift,-5,4),scale(x.contraction,1.4,.55),scale(x.spread,16,2));
  const quality={},quiet={A:r.q,B:r.q1,C:r.q5};
  if(hits.A)quality.A=scale(100*(Math.max(...c)/Math.min(...c)-1),25,4);
  if(hits.B)quality.B=scale(r.mult/Math.max(1,r.previous),1,3);
  if(hits.C)quality.C=scale(r.five,1,2.2);
  if(hits.D){
    const b=breakout(r,p);
    quiet.D=b.quiet;
    quality.D=avg([scale(Math.abs(r.price/b.line-1),.035,0),scale(v.at(-1)/v.at(-1-b.days),.6,.15)]);
  }
  const best=Object.keys(quality).sort((a,b)=>quality[b]-quality[a])[0];
  add('成交量结构',15,scale(quiet[best],1.1,.3),scale(x.upShare,30,65));
  add('形态质量',15,quality[best]);
  add('相对沪深300',15,scale(x.excess20,-8,8),scale(x.excess60,-15,15));
  add('趋势改善',10,scale(x.slope,-8,4),scale(100*(r.price/ma(60)-1),-8,6),scale(100*(ma(5)/ma(20)-1),-4,4));
  add('市场环境',5,scale(x.market,0,2));
  add('上方空间',5,scale(x.resistance==null?null:100*(x.resistance/r.price-1),0,15));
  const max=parts.reduce((a,b)=>a+b.max,0);
  const score=Math.round(100*parts.reduce((a,b)=>a+(b.value??0),0)/max);
  return {score,best:models[best],grade:grade(score),available:Math.round(max*10)/10,parts};
}
function context(r){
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
  return {trend,dryDays,room,distance,source};
}
if(typeof module!=='undefined')module.exports={evaluate,defaults,rate,grade,context};
