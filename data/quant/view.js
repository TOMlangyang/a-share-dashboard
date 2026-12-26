'use strict';
const el=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(x,unit='')=>x==null?'—':Number(x).toFixed(2)+unit;
const palette=[['#dae5f1','#45648b'],['#f0dcdb','#ac525c'],['#e9e0f2','#755695'],['#d9eae3','#396e5c']];
const captions=['深度回撤后低点企稳','低量与均线收敛','波幅收窄 · 低点抬高','首次放量收强','多个交易日量价走强','抗跌并跑赢同行','收盘突破前60日高点','回调守住突破平台','快速收复原支撑','缩量整理后再突破','首板后缩量','活跃度提示','独立核查事件风险','收复炸板日高点'];
let pool='';
const params={...defaults}, storage='mainboard.quant.v2';
let current=null,prior=null,matched=[],visible=[],tab='',order='group',direction=-1,page=1,seq=0,events={};
const columns={code:'股票 / 代码',sector:'行业 / 概念',score:'研究分',cycle:'走势阶段',review:'复核状态',shape:'形态',pool:'分组',ratio:'近端 R',ratio2:'第二目标 R',rs20:'强度分位',rsDelta:'分位变化',rotation:'行业分',baseScore:'底部',launchScore:'启动',tradeScore:'交易',sample:'有效日线',sectorScore:'板块强度',risk:'财务风险',trend:'趋势',change:'变化',price:'收盘价',pct:'涨跌 %',pos:'位置 %',dd:'回撤 %',age:'距前高 / 日',mult:'放量倍数',q:'缩量比',todayTurn:'今日换手 %',turn:'20日均换手 %',preTurn:'启动前换手 %',turnMult:'换手放大倍数',loudRun:'连续放量日',dryDays:'低量天数',room:'距压力 %',distance:'距支撑 %',event:'同日看板'};
const textCols=['cycle','pool','stage','review','sample','risk','loudRun','code','change','shape','sector','trend','dryDays','event','age'];
const pageSize=20;
try{
 const saved=JSON.parse(localStorage.getItem(storage));
 for(const [k,[,,,lo,hi]] of Object.entries(controls)){
   if(Number.isFinite(saved?.[k])&&saved[k]>=lo&&saved[k]<=hi)params[k]=saved[k];
 }
}catch{}
el('ranges').innerHTML=Object.entries(controls).map(([k,[title,,,min,max,step]])=>
  '<label>'+title+'<output id="o'+k+'"></output><input type="range" data-key="'+k+'" min="'+min+'" max="'+max+'" step="'+step+'"></label>').join('');
function update(){
 for(const input of el('ranges').querySelectorAll('input')){
   const k=input.dataset.key;
   input.value=params[k];
   el('o'+k).textContent=params[k]+' '+controls[k][1];
 }
 el('preset').textContent=(Object.keys(params).some(k=>params[k]!==defaults[k])?'自定义参数':'默认参数')+' · 本机保存';
 try{localStorage.setItem(storage,JSON.stringify(params))}catch{el('preset').textContent='参数仅本次有效'}
 recompute();
}
el('ranges').oninput=e=>{params[e.target.dataset.key]=Number(e.target.value);update()};
el('reset').onclick=()=>{Object.assign(params,defaults);update()};

function classify(snap){
 return new Map((snap?.rows||[]).map(r=>{
   const hits=evaluate(r,params);
   const themes=(r.themes||[]).join('+');
   const sector=[r.industry,themes].filter(Boolean).join(' · ')||'待核实';
   const shape=Object.keys(hits).map(k=>models[k]).join('+');
   const ctx=context(r,params),signal=Object.keys(hits).join('');
   const core=/[A-J]/.test(signal),eventOnly=/[K-N]/.test(signal);
   const rating=signal?rate(r,hits,params):{parts:[],available:0,stage:falling(r)?'下行观察':'无信号',review:'观察'};
   return [r.code,{...r,...ctx,...rating,themes,sector,shape,hits,signal,core,eventOnly,date:snap.date}];
 }));
}
const poolOrder=['交易候选','反转启动','回踩确认','资金异动','低位潜伏','短线事件'];
function compareRows(a,b){
 const grouped=order==='group';
 if(grouped){
   const rank=r=>{const i=poolOrder.indexOf(r.pool);return i<0?poolOrder.length:i};
   const diff=rank(a)-rank(b);
   if(diff)return diff;
 }
 const key=grouped?'score':order, x=a[key], y=b[key];
 const missing=v=>v==null||v===''||Number.isNaN(v);
 if(missing(x)!==missing(y))return missing(x)?1:-1;
 const diff=missing(x)?0:(typeof x==='number'&&typeof y==='number'?x-y:String(x).localeCompare(String(y),'zh-CN'));
 return (grouped?-1:direction)*diff||(key==='score'?(b.available??0)-(a.available??0):0)||a.code.localeCompare(b.code);
}
function recompute(){
 const last=classify(prior),today=classify(current);
 const before=new Set(prior?.checked),now=new Set(current?.checked);
 const subset=(r,scope)=>!r?'':scope==='events'?r.signal.replace(/[A-J]/g,''):scope==='data'?r.signal:r.signal.replace(/[K-N]/g,'');
 const scope=el('screen').value;
 matched=[];
 for(const r of today.values()){

   const prev=subset(last.get(r.code),scope),signal=subset(r,scope);
   const change=!signal||!before.has(r.code)?'未比较':!prev?'新增':prev===signal?'延续':'转组';
   matched.push({...r,prev,shown:signal,change,event:events[r.code]||''});
 }
 const removed=[];
 for(const r of last.values()){
   if(subset(r,scope)&&now.has(r.code)&&!subset(today.get(r.code),scope))
     removed.push({...r,change:'移出',event:''});
 }
 const core=matched.filter(r=>r.core);
 el('all').textContent='核心 '+(current?core.length:'—');
 el('multi').textContent='多模型 '+(current?core.filter(x=>x.signal.replace(/[K-N]/g,'').length>1).length:'—');
 const lost=[...last.values()].filter(r=>r.core&&now.has(r.code)&&!today.get(r.code)?.core);
 const phases=[...poolOrder.slice(0,5),'移出'];
 const eligible=core.filter(r=>r.pool==='交易候选').length;
 el('decision').hidden=!current;
 if(current){
   const title=current.partial?'仅供观察 · 仍在补齐行情':eligible?'交易候选 '+eligible+' 只 · 待逐一复核':'今日暂无满足全部条件的交易候选';
   const mode=current.lab.regime;
   const hint=({强势:'关注突破后的承接',修复:'跟踪率先转强的行业',震荡:'优先观察回踩与收复',偏弱:'只复核相对强势且守住平台的信号',极弱:'暂停新增交易候选'})[mode]||'市场数据待核验';
   el('decision').innerHTML='<strong>'+title+'</strong><p>'+esc(mode)+' · '+hint+'</p><small>已核验范围内有 '+core.length+' 只触发形态。研究分衡量条件匹配程度，高分不保证入选交易候选。</small>';
 }

 el('pools').innerHTML=phases.map(k=>'<button data-pool="'+k+'" aria-pressed="'+(k===pool)+'" '+(k==='移出'&&!prior?'disabled':'')+'>'+k+' · '+(!current||k==='移出'&&!prior?'—':(k==='移出'?lost:core.filter(r=>r.pool===k)).length)+'</button>').join('');
 const cards=Object.entries(models).map(([k,label],i)=>{
   const count=matched.filter(r=>r.signal.includes(k)).length;
   const absent=current&&((k==='K'&&!current.rows.some(r=>r.limits?.up60!=null))||
     (k==='F'&&!current.rows.some(r=>r.research?.peerCount>=10))||
     (['C','D','E','G','J'].includes(k)&&current.engine!==2));
   return '<button data-tab="'+k+'" aria-pressed="'+(tab===k)+'" style="--t:'+palette[i%4][0]+';--c:'+palette[i%4][1]+'"><em>'+k+'</em><b>'+label+'</b><strong>'+ (current?(absent&&!count?'—':count):'—')+'</strong><small>'+captions[i]+'</small></button>';
 });
 el('cards').innerHTML=cards.slice(0,10).join('');
 el('events').innerHTML=cards.slice(10).join('');
 el('eventCount').textContent='独立观察 · '+matched.filter(r=>r.eventOnly).length+' 只';
 el('audit').textContent=!current?'':current.engine!==2?'旧版预筛快照，仅可复核当时留存的标的。缺少启动前特征的模型暂不可用。':
 '通过基础核验 '+today.size+' 只 · 形态入选 '+core.length+' 只 · 交易候选 '+eligible+' 只';
 if(el('change').value==='移出')matched=removed;
 filter();
}
function filter(){
 const mode=el('change').value,query=el('search').value.trim().toUpperCase().split(/[+＋\s]+/).filter(Boolean);
 const scope=el('screen').value;
 visible=matched.filter(r=>(scope==='core'?r.core:scope==='events'?r.eventOnly:scope==='ready'?r.review==='待复核':scope==='watch'?falling(r)&&low(r,params):true)&&
   (!pool||pool==='移出'||r.pool===pool)&&(tab==='multi'?r.signal.replace(/[K-N]/g,'').length>1:r.signal.includes(tab)) &&
   (!mode||mode===r.change) && query.every(q=>[r.name,r.code,r.sector,r.shape,r.trend,r.cycle,r.pool,r.risk,r.financeTags,r.alerts].some(s=>String(s??'').toUpperCase().includes(q))));
 el('all').setAttribute('aria-pressed',String(!tab&&scope==='core'&&!pool));
 el('multi').setAttribute('aria-pressed',String(tab==='multi'));
 visible.sort(compareRows);
 const picker=el('sortMode');
 const custom=order!=='group'&&order!=='score';
 const active=picker.querySelector('[value="column"]');
 active.hidden=!custom;
 if(custom)active.textContent=columns[order]+(direction===1?' ↑':' ↓');
 picker.value=custom?'column':order==='group'?'group':direction===1?'asc':'desc';
 page=1;
 render();
}
function render(){
 const scope=el('screen').value;
 const total=Math.max(1,Math.ceil(visible.length/pageSize));
 el('headers').innerHTML=Object.entries(columns).map(([k,title])=>'<th'+(k===order?' aria-sort="'+(direction===1?'ascending':'descending')+'"':'')+'><button data-sort="'+k+'">'+title+(k===order?(direction===1?' ↑':' ↓'):'')+'</button></th>').join('');
 el('list').innerHTML=visible.slice((page-1)*pageSize,page*pageSize).map((r,i)=>{
   const cells=Object.keys(columns).map(k=>{
     let val=textCols.includes(k)?esc(r[k]??'—'):fmt(r[k]);
     if(k==='code')val='<button><b>'+esc(r.name)+'</b><small>'+esc(r.code)+'</small></button>';
     if(k==='score'&&r.score!=null)val='<strong class="score">'+r.score+'</strong>'+(r.available<100?'<small class="scaled">缺项</small>':'');
     if(k==='cycle')val=esc(r.cycle||r.trend)+'<small class="cellnote">'+esc(r.pool||'未触发')+'</small>';
     if(k==='shape')val=[...r.signal].filter(s=>el('screen').value==='events'?s>='K':el('screen').value!=='core'||s<='J').map(s=>'<div><i>'+s+'</i>'+models[s]+'</div>').join('');
     if(k==='risk')val='<span class="'+(r.risk==='高'?'up':'')+'">'+esc(r.risk)+'</span>';
     if(k==='sector'){
       const tags=r.themes?r.themes.split('+'):[];
       val='<div class="sector" title="'+esc(r.sector)+'"><b>'+esc(r.industry||'行业待核实')+'</b><small>'+esc(tags.slice(0,2).join('+'))+(tags.length>2?' 等'+tags.length+'项':'')+'</small></div>';
     }
     if(k==='change'&&r.change==='转组')val=esc(r.prev)+' → '+esc(r.shown);
     return '<td class="'+(k==='pct'?(r.pct>0?'up':r.pct<0?'down':''):'')+'">'+val+'</td>';
   });
   return '<tr data-index="'+((page-1)*pageSize+i)+'">'+cells.join('')+'</tr>';
 }).join('');
 el('count').textContent=current?visible.length+' 只':'';
 el('summary').textContent=current?(el('change').value==='移出'?'移出名单按上期 '+prior?.date+' 展示':'每页 20 只 · 点击股票查看依据'):'';
 el('page').textContent=page+' / '+total;
 el('prev').disabled=page===1; el('next').disabled=page===total;
 el('csv').disabled=!visible.length;
 el('message').hidden=!!visible.length;
 if(current){
   const pending=tab==='K'?current.rows.filter(r=>r.limits?.j==='前60日待核验'):[];
   const show=pending.length&&!el('search').value.trim()&&!el('change').value;
   el('message').textContent=show?'首板前后记录不完整，前60日仍需核验。未计入的线索有 '+pending.slice(0,5).map(r=>r.code+' '+r.name).join('、')+(pending.length>5?' 等 '+pending.length+' 只':''):
    (pool==='交易候选'||scope==='ready')&&!matched.some(r=>r.pool==='交易候选')?(current.partial?'部分样本仅供观察，等待覆盖核验。':'暂无满足交易条件的标的，继续等待。'):
    tab==='K'&&!current.rows.some(r=>r.limits?.up60!=null)?'此前60个交易日的涨停记录不完整，暂无法确认首板。':current.partial?'已核验样本暂无匹配，仍有股票待查。':'当前条件下没有匹配的股票';
 }
}
function choose(k='',phase='',scope='core'){
 tab=k;pool=phase;el('screen').value=scope;
 el('change').value=phase==='移出'?'移出':'';
 el('search').value='';recompute();
}
el('pools').onclick=e=>{const k=e.target.dataset.pool;if(k)choose('',pool===k?'':k)};
el('cards').onclick=el('events').onclick=e=>{
 const k=e.target.closest('button')?.dataset.tab;
 if(k)choose(tab===k?'':k,'',k>='K'?'events':'core');
};
el('multi').onclick=()=>choose('multi');
el('all').onclick=()=>{order='group';direction=-1;choose()};
el('sortMode').onchange=e=>{
 const mode=e.target.value;
 order=mode==='group'?'group':'score';
 direction=mode==='asc'?1:-1;
 filter();
};
el('screen').onchange=()=>choose('','',el('screen').value);
el('change').onchange=()=>{pool='';recompute()};
el('search').oninput=filter;
el('headers').onclick=e=>{
 const k=e.target.dataset.sort;
 if(k){direction=order===k?-direction:-1;order=k;filter()}
};
el('prev').onclick=()=>{page--;render()};
el('next').onclick=()=>{page++;render()};
function chart(r){
 const hi=Math.max(...r.closes),lo=Math.min(...r.closes),peak=Math.max(...r.volumes)||1;
 const x=i=>5+i*410/Math.max(1,r.closes.length-1),y=p=>14+104*(hi-p)/(hi-lo||1);
 const points=r.closes.map((c,i)=>x(i)+','+y(c)).join(' ');
 const bars=r.volumes.map((v,i)=>'<rect x="'+(x(i)-2)+'" y="'+(186-v*48/peak)+'" width="4" height="'+(v*48/peak)+'" fill="'+(r.closes[i]>=r.closes[i-1]?'#c57078':'#67a08c')+'"/>').join('');
 return '<svg viewBox="0 0 420 194" role="img" aria-label="最近可用交易日收盘价与成交量"><path d="M0 14H420M0 66H420M0 118H420" stroke="#dedddd"/><polyline points="'+points+'" fill="none" stroke="#496b98" stroke-width="2.2"/>'+bars+'</svg>';
}
el('list').onclick=e=>{
 const r=visible[e.target.closest('tr')?.dataset.index];if(!r)return;
 el('name').textContent=r.name+' · '+r.code;
 const x=r.research||{},f=r.finance||{},t=r.limits||{};
 const groups=detailGroups(r);
 const metrics={'低量天数':r.dryDays==null?'—':r.dryDays+' / 20','前高前涨幅':fmt(x.runup,'%'),'距最近支撑':fmt(r.distance,'%'),'距最近压力':fmt(r.room,'%'),'120 日分位':fmt(x.rank120,'%'),'250 日分位':fmt(x.rank250,'%'),'500 日分位':fmt(x.rank500,'%'),'750 日分位':fmt(x.rank750,'%'),
 '波动率比':fmt(x.contraction),'均线离散度':fmt(x.spread,'%'),'低点抬升':fmt(x.lift,'%'),
 '上涨日量占比':fmt(x.upShare,'%'),'60 日均线变化':fmt(x.slope,'%'),'250 日均线变化':fmt(x.longSlope,'%'),'60 日均价':fmt(x.ma60,' 元'),'20 日超额':fmt(x.excess20,' 个百分点'),'60 日超额':fmt(x.excess60,' 个百分点'),
 '第一支撑':fmt(r.s1,' 元'),'第一压力':fmt(r.p1,' 元'),'距近期低点':fmt(r.reb,'%'),'距前高':r.age+' 个交易日','昨日缩量比':fmt(r.q1),'5日放量倍数':fmt(r.five),'20日均换手':fmt(r.turn,'%'),'归母净资产':fmt(r.equity,' 亿元')};
 el('detail').innerHTML='<p class="sub">'+esc(r.date)+' · '+esc(r.change)+' · 收盘 '+fmt(r.price)+' 元 · '+esc(r.source)+'</p>'+
 '<div class="why tags"><b>'+esc(r.industry||'行业待核实')+'</b><br>'+esc(r.themes||'暂无明确概念')+
 (r.boardDate?'<small>板块采集于 '+esc(r.boardDate)+'</small>':'')+'</div>'+
 '<div class="why"><b>财务风险 · '+esc(r.risk)+'</b><p>'+esc(r.financeTags||'暂无已核实的变化标签')+'</p><small>依据已披露财报，经营改善单列计分</small></div>'+
 planCard(r)+
 '<div class="why"><b>'+esc(r.stage)+' · '+esc(r.review)+'</b><p>支撑 '+fmt(r.s1)+' / '+fmt(r.s2)+'　压力 '+fmt(r.p1)+' / '+fmt(r.p2)+'</p><p>参考失效位 '+fmt(r.fail)+'　盈亏比 '+fmt(r.ratio)+'</p><small>按收盘价、第一压力、首个支撑下方0.75倍波幅及往返成本0.2%估算。净空间非正时显示0。跳空、滑点或无法卖出可能扩大损失。</small></div>'+
 (r.alerts?'<p class="why">'+esc(r.alerts)+'</p>':'')+
 '<div class="why"><div class="title"><h3>统一研究评分</h3><strong class="score">'+(r.score==null?'未触发':r.score+' 分')+'</strong></div>'+
 '<p class="sub">'+esc(r.trend)+' · '+esc(r.individual)+'</p>'+
 r.parts.map(t=>'<div class="part"><span>'+t.label+'</span><progress value="'+(t.value||0)+'" max="'+(t.max||t.weight)+'"></progress><span>'+(t.value==null?'缺项':t.value.toFixed(1)+' / '+Number(t.max.toFixed(1)))+'</span></div>').join('')+
 '<p class="sub">'+(r.available<100?'可用满分 '+r.available+'，缺项不补分。':'')+'同一套权重，三项摘要按可用指标折算。风险扣分 '+(r.penalty||0)+'，分数不代表胜率。</p></div>'+
 Object.entries(r.hits).map(([k,v])=>'<div class="why"><b>'+k+' '+models[k]+'</b><br>'+esc(v)+'</div>').join('')+
 groups.map(([title,items])=>'<details><summary>'+title+'</summary><div class="metrics">'+Object.entries(items).map(([k,v])=>'<div><small>'+esc(k)+'</small><b>'+esc(v??'—')+'</b></div>').join('')+'</div></details>').join('')+
 '<h3>近 '+r.closes.length+' 日收盘价与成交量</h3>'+chart(r)+'<p class="sub">收盘区间 '+fmt(Math.min(...r.closes))+' — '+fmt(Math.max(...r.closes))+' 元</p><div class="metrics">'+
 Object.entries(metrics).map(([k,v])=>'<div><small>'+k+'</small><b>'+esc(v)+'</b></div>').join('')+'</div><p class="sub">报告期 '+esc(r.period)+' · 公告日 '+esc(r.notice)+'</p>';
 el('drawer').showModal();
};
el('close').onclick=()=>el('drawer').close();
function downloadCSV(){
 if(!visible.length)return;
 const safe=v=>'"'+String(typeof v==='string'&&/^[=+@-]/.test(v)?"'"+v:v??'').replaceAll('"','""')+'"';
 const fields={date:'数据日期',name:'名称',blocks:'复核限制',plan:'观察要点',s3:'支撑三',p3:'压力三',atr:'ATR14',penalty:'扣分',riskPct:'失效距离含成本%',size:'模拟仓位上限%',...columns,code:'代码',grade:'评级',available:'可用满分',industry:'细分行业',themes:'概念',boardDate:'板块采集日',signal:'模型',individual:'分项评分',s1:'支撑一',s2:'支撑二',p1:'压力一',p2:'压力二',fail:'参考失效位',alerts:'量价提示',financeTags:'财务标签',preQuiet:'启动前缩量比',limitDays:'个股涨停核验天数',up30:'30日涨停',up60:'60日涨停',up120:'120日涨停',up250:'250日涨停',chain:'已知最高连板',lastUp:'距已知涨停日',lastDown:'距已知跌停日',best:'计分形态',source:'历史行情',reason:'依据'};
 const researchFields={cmf20:'CMF20',mfi14:'MFI14',industryRank:'行业内20日分位',rs5:'5日强度',rs10:'10日强度',rs60:'60日强度',rs120:'120日强度',rank120:'120日分位%',rank250:'250日分位%',rank500:'500日分位%',rank750:'750日分位%',runup:'前高前涨幅%',contraction:'波动率比',spread:'均线离散度%',lift:'低点抬升%',upShare:'上涨日量占比%',slope:'60日线变化%',longSlope:'250日线变化%',excess20:'20日超额百分点',excess60:'60日超额百分点',support:'局部低点',resistance:'局部高点'};
 const extra=r=>Object.assign({},...detailGroups(r).map(g=>g[1]));
 const keys=Object.keys(extra(visible[0])), parts=visible.find(r=>r.parts.length)?.parts||[];
 const csv=[[...Object.values(fields),...Object.values(researchFields),...keys,...parts.map(t=>t.label+'分')],...visible.map(r=>[
   ...Object.keys(fields).map(k=>k==='reason'?Object.values(r.hits).join('；'):r[k]),
   ...Object.keys(researchFields).map(k=>r.research?.[k]),...Object.values(extra(r)),...parts.map((_,i)=>r.parts[i]?.value==null?null:Number(r.parts[i].value.toFixed(2)))
 ])];
 const payload='\uFEFF'+csv.map(row=>row.map(safe).join(',')).join('\r\n');
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([payload],{type:'text/csv;charset=utf-8'}));
 a.download=(current.partial?'部分样本_':'主板选股_')+visible[0].date+'_'+(tab||'全部')+el('change').value+'.csv';
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
el('csv').onclick=downloadCSV;

async function get(url){
 const res=await fetch(url,{cache:'no-store'});
 if(!res.ok)throw Error('数据尚未发布或暂时不可用');
 return res.json();
}
async function load(requested){
 const token=++seq;
 el('dates').disabled=true;el('change').disabled=true;el('rotation').replaceChildren();el('industryCount').textContent='';
 el('breadth').hidden=true;current=prior=null;events={};el('drawer').close();
 el('status').textContent='加载中…';el('coverage').textContent='';
 el('change').value='';el('message').textContent='量化模型数据接入...';recompute();
 try{
   const [archive,preview]=await Promise.all([
     get('snapshots/index.json').catch(()=>[]),
     get('snapshots/partial.json').catch(()=>null)
   ]);
   const days=Array.isArray(archive)?[...archive]:[];
   const draft=preview?.partial===true && preview.schema===1 &&
     /^\d{4}-\d{2}-\d{2}$/.test(preview.date) && preview.date>(days[0]||'') &&
     Array.isArray(preview.checked) && Array.isArray(preview.rows) && Array.isArray(preview.unknown);
   if(draft)days.unshift(preview.date);
   if(new Set(days).size!==days.length||days.some((d,i)=>i&&d>=days[i-1]))throw Error('归档顺序异常');
   if(!days.length||!days.every(d=>/^\d{4}-\d\d-\d\d$/.test(d)))throw Error('归档索引异常');
   const day=days.includes(requested)?requested:days[0],last=days[days.indexOf(day)+1];
   const read=async d=>{
     const obj=draft&&preview.date===d?preview:await get('snapshots/'+d+'.json');
     if(obj.schema!==1||obj.date!==d||!Array.isArray(obj.rows)||!Array.isArray(obj.checked))throw Error('快照未通过核验');
     const checked=new Set(obj.checked),codes=new Set(obj.rows.map(r=>r.code));
     if(checked.size!==obj.checked.length||codes.size!==obj.rows.length||!Array.isArray(obj.unknown)||
        obj.unknown.some(r=>checked.has(r.code))||obj.rows.some(r=>!checked.has(r.code)||
        !/^(?:60[0135]|00[0123])\d{3}$/.test(r.code)||!Array.isArray(r.closes)||!Array.isArray(r.volumes)||!r.closes.length||r.closes.length>60||r.volumes.length!==r.closes.length||
        ![...r.closes,...r.volumes].every(x=>Number.isFinite(x)&&x>0)))throw Error('快照内容异常');
     return obj;
   };
   const [snap,old,market]=await Promise.all([read(day),last?read(last).catch(()=>null):null,get('../history/'+day+'.json').catch(()=>get('../latest.json')).catch(()=>null)]);
   if(token!==seq)return;
   el('dates').replaceChildren(...days.map(d=>new Option(d+(draft&&d===preview.date?' · 部分':''),d,false,d===day)));
   el('dates').disabled=false;
   snap.lab=prepare(snap);if(old)prepare(old);showRotation(snap);
   current=snap;prior=!snap.partial&&old&&old.engine===snap.engine?old:null;if(!prior&&pool==='移出')pool='';
   if(prior&&pool==='移出')el('change').value='移出';
   if(market?.status==='verified'&&market.date===day){
     for(const [key,title] of Object.entries({up:'涨停',down:'跌停',broken:'炸板'}))
       for(const r of market.stocks[key]||[])events[r.code]=title;
   }
   el('change').disabled=!prior;
   const total=Object.values(snap.stats).reduce((a,b)=>a+b,0);
   el('status').classList.toggle('partial',!!snap.partial);
   el('status').textContent=snap.partial
     ?day+' · 部分结果，尚未覆盖全市场 · 已核验 '+snap.checked.length+' 只，待查 '+snap.unknown.length+' 只'
     :day+' · 已核验 '+snap.checked.length+' 只 · 待核 '+snap.unknown.length+' 只 · '+(prior?'对比 '+prior.date:'暂无可比快照');
   const b=snap.breadth;
   if(b?.size){
     el('breadth').hidden=false;
     el('breadth').innerHTML='<b>行情样本 '+esc(b.size)+' 只 · '+esc(b.state)+' · 热度 '+esc(b.heat)+'/100</b><br>'+
       '上涨 '+fmt(b.green,'%')+' · 站上20日线 '+fmt(b.above20,'%')+' · 站上60日线 '+fmt(b.above60,'%')+
       ' · 年新高 / 新低 '+esc(b.high)+' / '+esc(b.low)+' · 涨停 / 跌停 '+esc(b.up??'—')+' / '+esc(b.down??'—')+
       '<br><small>涨停池覆盖 '+esc(b.archives)+' / '+esc(b.sessions)+' 日 · 缺档留空</small>';
   }
   const sh=snap.checked.filter(code=>code.startsWith('6')).length;
   el('coverage').textContent='主板 '+total+' 只 · 已核验沪 '+sh+' / 深 '+(snap.checked.length-sh)+(snap.roster?' · 沪 '+snap.roster['6']+' / 深 '+snap.roster['0']:'')+' · 更新 '+snap.updated.slice(0,16).replace('T',' ');
   recompute();
 }catch(err){
   console.error(err);
   if(token!==seq)return;
   current=prior=null;recompute();
   el('status').textContent='选股快照不可用';
   el('message').textContent='未取得有效快照，不能判断入选数量。请在选股任务成功发布后刷新。';
   el('dates').disabled=!el('dates').value.match(/^\d{4}-/);
 }
}
el('dates').onchange=e=>load(e.target.value);
el('refresh').onclick=()=>load();
update();load();

function detailGroups(r){
 const x=r.research||{},t=r.limits||{},f=r.finance||{};
 const pc=v=>fmt(v,'%'),zone=a=>a?.map(v=>fmt(v)).join(' – '),rs={};
 for(const [prefix,title] of Object.entries({excess:'沪深300',wide:'中证全指',peer:'同行样本',size:'近似市值组'}))
   for(const n of [5,20,60,120])rs[title+' · '+n+'日']=fmt(x[prefix+n],' 点');
 const lines={};
 for(const n of [5,10,20,30,60,120,250])lines['MA'+n]=fmt(x['ma'+n]);
 for(const n of [60,120,250]){
    lines[n+'日线斜率']=pc(x['s'+n]);
    lines[n+'日线变化量']=fmt(x['delta'+n],' 点');
 }
 return [
 ['启动与量价',{'当日换手':pc(x.todayTurn),'启动前均换手':pc(r.preTurn),'启动前缩量比':fmt(r.preQuiet),'换手倍数':fmt(r.turnMult),
 '连续高量日':x.loudRun,'近60日地量次数':x.dry60,'250日量分位':pc(x.volRank250),'500日量分位':pc(x.volRank500),
 '120日量分位':pc(x.minRank),'距上次倍量日':x.lastSpike,'涨跌量比':fmt(x.ud),'涨跌日均量比':fmt(x.udMean),
 '放量上涨日':x.upLoud,'放量下跌日':x.downLoud,'缩量下跌日':x.downDry,'最大量日涨幅':pc(x.peakChange),
 '上影占比':pc(x.upper),'下影占比':pc(x.lower),'有向实体占比':pc(x.body),'收盘位置':pc(x.closePos),
 '距最近倍量上涨日':x.spikeAge,'随后3日最低收盘表现':pc(x.hold3),'随后5日最低收盘表现':pc(x.hold5)}],
 ['涨跌停记录',{'个股涨停核验天数':t.observed,'涨停线索待查':t.pendingUp,'跌停线索待查':t.pendingDown,'已知涨停次数':t.upCount,'近20日涨停':t.up20,'近30日涨停':t.up30,
 '近60日涨停':t.up60,'近120日涨停':t.up120,'近250日涨停':t.up250,'已知最高连板数':t.chain,
 '距最近已知涨停':t.lastUp,'距最近已知跌停':t.lastDown,'近60日跌停':t.down60,'近60日炸板':t.broken60,
 '涨停后回撤':pc(t.pull),'回调量比':fmt(t.pullRatio),'首板核查':t.j}],
 ['历史与筑底',{'样本日线数':x.sample,'缩量对照日数':x.quietRef,'可用价格分位':pc(r.rank),'成交量分位（最多250日）':pc(x.volRankAvailable),'板块比较样本':x.sectorN,'行业上涨占比':pc(x.sectorBreadth),'5日涨停覆盖':pc(x.sectorUp),'5日相对全指':fmt(x.sectorRS5),'20日相对全指':fmt(x.sectorRS20),'成交额估算倍数':fmt(x.sectorFlow),'1250日价格分位':pc(x.rank1250),'可用区间最大阶段涨幅':pc(x.swing),'阶段上涨天数':x.swingDays,
 '独立上涨轮次':x.cycles,'最长连涨':x.streak,'距该轮起点':pc(x.fromStart),'横盘日数（最多250）':x.base,
 '波动率分位':pc(x.volatilityRank),'分段低点':x.floors?.map(a=>fmt(a)).join(' → '),...lines}],
 ['相对强弱 · 超额百分点',{'行业组':f.group,'同行20日样本数':x.peerCount,'同市值20日样本数':x.sizeCount,'行业5日涨停次数':x.hot5,
 '指数跌时日均超额':fmt(x.defense),'指数涨时日均超额':fmt(x.rally),'20日超额改善':fmt(x.rsChange),...rs}],
 ['成交密集区与空间估算',{'120日密集区':zone(x.area120),'250日密集区':zone(x.area250),'500日密集区':zone(x.area500),
 '现价附近250日量占比':pc(x.near250),'密集区支撑':fmt(x.floor),'密集区压力':fmt(x.pressure),
 '低点锚定均价':fmt(x.lowVWAP),'突破锚定均价':fmt(x.breakVWAP),'平台上沿':fmt(x.platform),'上方未补缺口':fmt(x.gap)}],
 ['财务趋势',{'最近季度归母利润':fmt(f.quarter,' 亿'),'近四季归母利润':fmt(f.profit,' 亿'),'近四季经营现金流':fmt(f.cash,' 亿'),
 '资产负债率':pc(f.debt),'财报期':r.period,'公告日期':r.notice}]
 ];
}

async function study(){
 const root=el('study');
 try{
   const a=await get('replay/study.json');
   root.innerHTML='<p>'+esc(a.start)+' 至 '+esc(a.end)+'　固定抽样 '+a.total+' 只，实际回放 '+a.scanned+' 只。全段不足750日的 '+a.short+' 只中，'+a.shortHits+' 只曾触发信号。</p>'+
   '<div class="track" id="periods"></div><div class="scroll"><table><thead><tr><th>分组</th><th>有效 / 信号</th><th>均值</th><th>中位数</th><th>正收益占比</th><th>超额均值</th><th>盈亏均值比</th><th>剔除最佳后</th><th>最差单次</th></tr></thead><tbody id="studyRows"></tbody></table></div>'+
   '<p>按信号次日开盘至第 N 日收盘计算，往返成本 '+fmt(a.costBps/100,'%')+'。按股票、期限及分组独立去重，组间可能重叠。缺行情、交易端除权、开盘涨停、收盘跌停和未到期单列。超额对比沪深300。</p>'+
   '<p>仅检验可还原的默认量价规则。缺历史行业、财务、风险状态及完整涨停记录，未验证 F、短线事件和自定义参数。当前名单抽样存在幸存者偏差。年份分段属于历史复核，未做独立样本外检验。单笔收益并非组合收益。</p><p id="issues"></p>';
   const pc=v=>finite(v)?fmt(100*v,'%'):'—';
   function draw(period){
     el('periods').innerHTML=Object.keys(a.periods).map(n=>'<button data-n="'+n+'" aria-pressed="'+(n===period)+'">'+n+' 日</button>').join('');
     el('studyRows').innerHTML=Object.entries(a.periods[period]).map(([name,b])=>'<tr><td>'+esc(models[name]?name+' '+models[name]:name)+'</td><td>'+b.valid+' / '+b.total+'</td><td>'+pc(b.avg)+'</td><td>'+pc(b.median)+'</td><td>'+pc(b.positive)+'</td><td>'+pc(b.excess)+'</td><td>'+fmt(b.payoff)+'</td><td>'+pc(b.trimmed)+'</td><td>'+pc(b.worst)+'</td></tr>').join('');
     el('issues').textContent='全部组未纳入收益的记录　'+Object.entries(a.periods[period]['全部'].issues).map(([k,n])=>k+' '+n).join(' · ');
   }
   el('periods').onclick=e=>{if(e.target.dataset.n)draw(e.target.dataset.n)};
   draw('20');
 }catch{root.textContent='新版复核数据暂不可用'}
}
study();

async function checkPublished(){
 if(document.hidden||el('drawer').open||el('dates').selectedIndex>0||(new Date().getUTCHours()+8)%24<15)return;
 const snap=current;
 try{
  const data=await get('stamp.json?v='+Date.now());
  if(current===snap&&!el('drawer').open&&el('dates').selectedIndex<=0&&(!snap||data.date>snap.date||(data.date===snap.date&&data.updated>snap.updated)))await load();
 }catch{}
}
setInterval(checkPublished,60000);
document.addEventListener('visibilitychange',checkPublished);

function showRotation(snap){
 const sectors=snap.lab.sectors,n=snap.rows.filter(r=>r.news?.length).length;
 const info=snap.announcements;
 el('industryCount').textContent=sectors.length+' 个行业 · '+n+' 只含公告线索';
 el('rotation').innerHTML='<small>按已核验样本计算，每行业至少 10 只。分数综合 5 日与 20 日涨幅、站上 20 日线比例、上涨占比和成交量变化。</small>'+
 '<div class="scroll"><table><thead><tr><th>行业</th><th>强度</th><th>样本</th><th>5日</th><th>20日</th><th>站上20日线</th><th>5日量比</th></tr></thead><tbody>'+
 sectors.map(g=>'<tr><td>'+esc(g.name)+'</td><td>'+g.score+'</td><td>'+g.n+'</td><td>'+fmt(g.week,'%')+'</td><td>'+fmt(g.month,'%')+'</td><td>'+fmt(g.breadth,'%')+'</td><td>'+fmt(g.flow)+'</td></tr>').join('')+
 '</tbody></table></div><small>东方财富公告 · '+(info?.read?'已读取 '+info.read+' 条'+(info.complete?'':'，覆盖不完整'):'本期未取得')+'。标题仅作核查线索，未命中不表示无风险。</small>'+
 snap.rows.filter(r=>r.news?.length).sort((a,b)=>Number(b.news[0].risk)-Number(a.news[0].risk)).map(r=>'<p>'+esc(r.name)+' · '+esc(r.code)+' · '+fmt(r.price,' 元')+'　'+announcement({...r.news[0],code:r.code})+'</p>').join('');
}
function announcement(n){
 if(!/^AN\d{12,28}$/.test(n.ref))return '';
 return '<a style="display:inline-block;max-width:100%;padding:3px 6px;margin:3px 0" target="_blank" rel="noopener noreferrer" href="https://data.eastmoney.com/notices/detail/'+esc(n.code)+'/'+n.ref+'.html">'+esc((n.risk?'风险核查 · ':'')+n.title)+' ↗</a>';
}
function planCard(r){
 const x=r.research||{},zones=values=>values.map(z=>fmt(z)).join(' / ');
 const items={'支撑 S1 · S2 · S3':zones([r.s1,r.s2,r.s3]),'压力 R1 · R2 · R3':zones([r.p1,r.p2,r.p3]),
 '近端 / 第二目标盈亏比':zones([r.ratio,r.ratio2]),'参考失效位':fmt(r.fail,' 元'),
 [r.atr?'ATR · 14日':'收盘波动估计']:fmt(r.noise,' 元'),'含成本风险距离':fmt(r.riskPct,'%'),
 '20日强度分位':fmt(x.rs20),'较前一窗口变化':fmt(x.rsDelta,' 点'),'行业内20日分位':fmt(x.industryRank),
 '行业强度':fmt(x.rotation),'量能净方向 · 20日':fmt(r.flow),'CMF20 / MFI14':zones([x.cmf20,x.mfi14])};
 const notes=[r.diverge?'低点下移，量能方向改善':'',r.easing?'跌幅收窄且缩量':'',r.confirmed?'平台守稳后收强':''].filter(Boolean);
 return '<div class="why plan"><b>'+esc(r.pool||'未触发')+' · '+esc(r.cycle||r.trend)+'</b><p>'+esc(r.plan||'等待量价信号')+'</p>'+
 '<p>'+esc(r.blocks||r.review)+'</p><small>'+esc(notes.join(' · '))+'</small>'+
 (r.size?'<p>模拟仓位上限 '+fmt(r.size,'%')+' · 单次净值风险预算 0.5%，单股上限 10%</p>':'')+
 '<p>次日若跳空越过首个阻力或跌破失效位，原计划作废。第二目标仅在首个阻力有效突破后复核。</p></div>'+
 '<div class="metrics">'+Object.entries(items).map(([k,v])=>'<div><small>'+k+'</small><b>'+esc(v)+'</b></div>').join('')+'</div>'+
 '<p class="sub">强度分位 · 5 / 10 / 20 / 60 / 120 日　'+zones([x.rs5,x.rs10,x.rs20,x.rs60,x.rs120])+'</p>'+
 (r.news?.length?'<div class="why"><b>当日公告核查</b><br>'+r.news.map(n=>announcement({...n,code:r.code})+'<small> '+esc(n.time)+'</small>').join('<br>')+'</div>':'');
}
async function validation(){
 const root=el('results');
 try{
   const data=await get('replay/compare.json');
   const pc=x=>finite(x)?fmt(100*x,'%'):'—';
   root.innerHTML='<p>2021-12-23 至 2026-12-22 · 仅复核可还原的量价信号与排序。行业、公告、财务、历史准入及完整交易候选条件未复原。</p>'+
    data.map((a,i)=>'<h3>'+(i?'新增样本':'原样本')+' · '+a.actual+' / '+a.total+' 只</h3><div class="scroll"><table><thead><tr><th>持有期</th><th>比较日</th><th>首位胜出</th><th>首位超额¹</th><th>组合累计</th><th>最大回撤</th><th>2025年起重置</th><th>Rank IC</th><th>IC天数</th></tr></thead><tbody>'+
     Object.entries(a.periods).map(([n,t])=>'<tr><td>'+n+' 日</td><td>'+t.days+'</td><td>'+pc(t.beat)+'</td><td>'+pc(t.spread)+'</td><td>'+pc(t.net)+'</td><td>'+pc(t.draw)+'</td><td>'+pc(t.late)+'</td><td>'+(finite(t.ic)?t.ic.toFixed(3):'—')+'</td><td>'+t.icDays+'</td></tr>').join('')+'</tbody></table></div>').join('')+
   '<small>¹ 首位与其余信号平均净收益之差。仅计算有至少两只、首位无同分且全组可算的交易日。Rank IC 为至少五只时的日均秩相关。窗口重叠，排名优势未经证实。</small>'+
   '<small>组合对全部核心信号按分数排序，最多 10 只，次日开盘尝试买入，涨停不买、跌停顺延，单边成本 0.1%。上市名单存在幸存者偏差。新增样本与原样本股票不重复，时间相同，未做独立未来验证。</small>'+
   '<a href="replay/compare.json" download>下载分年与分组统计</a>';
 }catch{root.textContent='研究结果未加载，请稍后重试。'}
}
validation();
async function forwardStudy(){
 const root=el('tracking');
 try{
   const a=await get('snapshots/forward.json');
   const pc=x=>finite(x)?fmt(100*x,'%'):'—';
   root.innerHTML='<p>'+esc(a.day)+' · 同版正式记录 '+a.formal+' 期</p>'+
     (a.rows.length?'<div class="scroll"><table><thead><tr><th>分组</th><th>期限</th><th>可算 / 到期</th><th>平均净收益</th><th>正收益占比</th><th>平均最差浮动</th><th>平均最佳浮动</th></tr></thead><tbody>'+
       a.rows.map(t=>'<tr><td>'+esc(t.label)+'</td><td>'+t.n+' 日</td><td>'+t.valid+' / '+t.total+'</td><td>'+pc(t.mean)+'</td><td>'+pc(t.positive)+'</td><td>'+pc(t.low)+'</td><td>'+pc(t.high)+'</td></tr>').join('')+'</tbody></table></div>':'<p>尚无到期的正式信号</p>')+
     '<small>默认条件，每组最近 120 个到期信号日。组内等权，次日开盘至到期收盘，扣 0.2% 成本。组内任一只无法核验或按规则无法成交，整组当日不计。浮动按单股逐日收盘、扣费前计算。窗口可重叠，非实盘净值。</small>';
 }catch{root.textContent='等待首份正式跟踪记录。部分样本不计入。'}
}
forwardStudy();
