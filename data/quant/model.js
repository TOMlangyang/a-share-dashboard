'use strict';
const controls = {
  pos:['价格位置上限','%',25,5,40,1], dd:['高点回撤下限','%',40,25,80,1],
  age:['距前高至少','日',120,60,600,10], reb:['距年低涨幅上限','%',25,5,40,1],
  quiet:['缩量比上限','倍',0.7,0.2,1,0.05], turn:['低换手上限','%',1,0,3,0.1],
  mult:['单日放量门槛','倍',2,1.2,6,0.1], five:['五日放量门槛','倍',1.5,1,3,0.1]
};
const defaults=Object.fromEntries(Object.entries(controls).map(([key,f])=>[key,f[2]]));
const models={A:'低位筑底',B:'首次放量',C:'温和放量',D:'缩量回踩'};
function evaluate(r,p=defaults){
  const low=x=>x.pos<=p.pos+1e-8 && x.dd>=p.dd-1e-8 && x.age>=p.age && x.reb<=p.reb+1e-8;
  const hits={};
  if(!low(r))return hits;
  const thin=r.turn!=null && r.turn<p.turn;
  if(r.box && (r.q<=p.quiet||thin)){
    const notes=[];
    if(r.q<=p.quiet)notes.push('缩量比 '+r.q.toFixed(2));
    if(thin)notes.push('20日均换手 '+r.turn.toFixed(2)+'%');
    hits.A='平台企稳，'+notes.join('，');
  }
  if(r.strong && r.q1<=p.quiet && r.mult>=p.mult && r.previous<p.mult)
    hits.B='此前10日未触发放量门槛，今日放量 '+r.mult.toFixed(2)+' 倍并站上20日线';
  if(r.rising && r.q5<=p.quiet && r.five>=p.five)
    hits.C='5日均量为此前20日的 '+r.five.toFixed(2)+' 倍，20日线向上';
  const br=r.breaks.find(x=>low(x) && x.mult>=p.mult && x.quiet<=p.quiet);
  if(br?.held)hits.D=br.days+' 个交易日前突破，缩量回踩 '+br.line.toFixed(2)+' 元平台';
  return hits;
}
if(typeof module!=='undefined')module.exports={evaluate,defaults};
