'use strict';
const el=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(x,unit='')=>x==null?'—':Number(x).toFixed(2)+unit;
const palette=[['#dae5f1','#45648b'],['#f0dcdb','#ac525c'],['#e9e0f2','#755695'],['#d9eae3','#396e5c']];
const captions=['横盘缩量或低换手','突破近期成交量门槛','五日量价同步走强','回调守住突破平台'];
const params={...defaults}, storage='mainboard.quant.v1';
let current=null,prior=null,matched=[],visible=[],tab='',order='score',direction=-1,page=1,seq=0,events={};
const columns={code:'股票 / 代码',score:'评分',shape:'形态',sector:'行业 / 概念',trend:'趋势',change:'变化',price:'收盘价',pct:'涨跌 %',pos:'位置 %',dd:'回撤 %',age:'距前高 / 日',mult:'放量倍数',q:'缩量比',turn:'均换手 %',dryDays:'低量天数',room:'距压力 %',distance:'距支撑 %',event:'同日看板'};
const textCols=['code','change','shape','sector','trend','dryDays','event','age'];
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
   return [r.code,{...r,...context(r),...rate(r,hits,params),themes,sector,shape,hits,signal:Object.keys(hits).join(''),date:snap.date}];
 }));
}
function recompute(){
 const last=classify(prior),today=classify(current);
 const before=new Set(prior?.checked),now=new Set(current?.checked);
 matched=[];
 for(const r of today.values()){
   if(!r.signal)continue;
   const prev=last.get(r.code)?.signal||'';
   const change=!before.has(r.code)?'未比较':!prev?'新增':prev===r.signal?'延续':'转组';
   matched.push({...r,prev,change,event:events[r.code]||''});
 }
 const removed=[];
 for(const r of last.values()){
   if(r.signal && now.has(r.code) && !today.get(r.code)?.signal)
     removed.push({...r,change:'移出',event:''});
 }
 el('all').textContent='全部 '+(current?matched.length:'—');
 el('multi').textContent='多模型 '+(current?matched.filter(x=>x.signal.length>1).length:'—');
 el('cards').innerHTML=Object.entries(models).map(([k,label],i)=>{
   const count=matched.filter(r=>r.signal.includes(k)).length;
   return '<button data-tab="'+k+'" aria-pressed="'+(tab===k)+'" style="--t:'+palette[i][0]+';--c:'+palette[i][1]+'"><em>'+k+'</em><b>'+label+'</b><strong>'+(current?count:'—')+'</strong><small>'+captions[i]+'</small></button>';
 }).join('');
 if(el('change').value==='移出') matched=removed;
 filter();
}
function filter(){
 const mode=el('change').value,query=el('search').value.trim().toUpperCase().split(/[+＋\s]+/).filter(Boolean);
 visible=matched.filter(r=>(tab==='multi'?r.signal.length>1:r.signal.includes(tab)) &&
   (!mode||mode===r.change) && query.every(q=>[r.name,r.code,r.sector,r.shape,r.trend].some(s=>s.toUpperCase().includes(q))));
 el('all').setAttribute('aria-pressed',String(!tab));
 el('multi').setAttribute('aria-pressed',String(tab==='multi'));
 visible.sort((a,b)=>{
   const x=a[order],y=b[order];
   if(x==null||y==null)return Number(x==null)-Number(y==null);
   const diff=direction*(typeof x==='number'?x-y:x.localeCompare(y,'zh-CN'));
   return diff||(order==='score'?b.available-a.available:0)||a.code.localeCompare(b.code);
 });
 page=1;
 render();
}
function render(){
 const total=Math.max(1,Math.ceil(visible.length/pageSize));
 el('headers').innerHTML=Object.entries(columns).map(([k,title])=>'<th><button data-sort="'+k+'">'+title+(k===order?(direction===1?' ↑':' ↓'):'')+'</button></th>').join('');
 el('list').innerHTML=visible.slice((page-1)*pageSize,page*pageSize).map((r,i)=>{
   const cells=Object.keys(columns).map(k=>{
     let val=textCols.includes(k)?esc(r[k]??'—'):fmt(r[k]);
     if(k==='code')val='<button><b>'+esc(r.name)+'</b><small>'+esc(r.code)+'</small></button>';
     if(k==='score')val='<strong class="score">'+r.score+'</strong><span class="grade">'+r.grade+'</span>'+(r.available<100?'<small class="scaled">折算</small>':'');
     if(k==='shape')val=[...r.signal].map(s=>'<div><i>'+s+'</i>'+models[s]+'</div>').join('');
     if(k==='sector'){
       const tags=r.themes?r.themes.split('+'):[];
       val='<div class="sector" title="'+esc(r.sector)+'"><b>'+esc(r.industry||'行业待核实')+'</b><small>'+esc(tags.slice(0,2).join('+'))+(tags.length>2?' 等'+tags.length+'项':'')+'</small></div>';
     }
     if(k==='change'&&r.change==='转组')val=esc(r.prev)+' → '+r.signal;
     return '<td class="'+(k==='pct'?(r.pct>0?'up':r.pct<0?'down':''):'')+'">'+val+'</td>';
   });
   return '<tr data-index="'+((page-1)*pageSize+i)+'">'+cells.join('')+'</tr>';
 }).join('');
 el('count').textContent=current?visible.length+' 只':'';
 el('summary').textContent=current?(el('change').value==='移出'?'移出名单按上期 '+prior?.date+' 展示':'每页 20 只 · 点击股票查看依据'):'';
 el('page').textContent=page+' / '+total;
 el('prev').disabled=page===1; el('next').disabled=page===total;
 el('csv').disabled=el('txt').disabled=!visible.length;
 el('message').hidden=!!visible.length;
 if(current)el('message').textContent=current.partial?'已核验样本暂无匹配，仍有股票待查。':'当前条件下没有匹配的股票';
}
el('cards').onclick=e=>{
 const k=e.target.closest('button')?.dataset.tab;
 if(k){tab=tab===k?'':k;recompute()}
};
el('multi').onclick=()=>{tab='multi';recompute()};
el('all').onclick=()=>{tab='';el('change').value='';el('search').value='';recompute()};
el('change').onchange=recompute;
el('search').oninput=filter;
el('headers').onclick=e=>{
 const k=e.target.dataset.sort;
 if(k){direction=order===k?-direction:-1;order=k;filter()}
};
el('prev').onclick=()=>{page--;render()};
el('next').onclick=()=>{page++;render()};
function chart(r){
 const hi=Math.max(...r.closes),lo=Math.min(...r.closes),peak=Math.max(...r.volumes)||1;
 const x=i=>5+i*410/59,y=p=>14+104*(hi-p)/(hi-lo||1);
 const points=r.closes.map((c,i)=>x(i)+','+y(c)).join(' ');
 const bars=r.volumes.map((v,i)=>'<rect x="'+(x(i)-2)+'" y="'+(186-v*48/peak)+'" width="4" height="'+(v*48/peak)+'" fill="'+(r.closes[i]>=r.closes[i-1]?'#c57078':'#67a08c')+'"/>').join('');
 return '<svg viewBox="0 0 420 194" role="img" aria-label="最近60个交易日收盘价与成交量"><path d="M0 14H420M0 66H420M0 118H420" stroke="#dedddd"/><polyline points="'+points+'" fill="none" stroke="#496b98" stroke-width="2.2"/>'+bars+'</svg>';
}
el('list').onclick=e=>{
 const r=visible[e.target.closest('tr')?.dataset.index];if(!r)return;
 el('name').textContent=r.name+' · '+r.code;
 const x=r.research||{};
 const metrics={'低量天数':r.dryDays+' / 20','前高前涨幅':fmt(x.runup,'%'),'距最近支撑':fmt(r.distance,'%'),'距最近压力':fmt(r.room,'%'),'120 日分位':fmt(x.rank120,'%'),'250 日分位':fmt(x.rank250,'%'),'500 日分位':fmt(x.rank500,'%'),'750 日分位':fmt(x.rank750,'%'),
 '波动率比':fmt(x.contraction),'均线离散度':fmt(x.spread,'%'),'低点抬升':fmt(x.lift,'%'),
 '上涨日量占比':fmt(x.upShare,'%'),'60 日均线变化':fmt(x.slope,'%'),'250 日均线变化':fmt(x.longSlope,'%'),'60 日均价':fmt(x.ma60,' 元'),'20 日超额':fmt(x.excess20,' 个百分点'),'60 日超额':fmt(x.excess60,' 个百分点'),
 '近端支撑':fmt(x.support,' 元'),'近端压力':fmt(x.resistance,' 元'),'距年低涨幅':fmt(r.reb,'%'),'距前高':r.age+' 个交易日','昨日缩量比':fmt(r.q1),'5日放量倍数':fmt(r.five),'20日均换手':fmt(r.turn,'%'),'归母净资产':fmt(r.equity,' 亿元')};
 el('detail').innerHTML='<p class="sub">'+esc(r.date)+' · '+esc(r.change)+' · 收盘 '+fmt(r.price)+' 元 · '+esc(r.source)+'</p>'+
 '<div class="why tags"><b>'+esc(r.industry||'行业待核实')+'</b><br>'+esc(r.themes||'暂无明确概念')+
 (r.boardDate?'<small>板块采集于 '+esc(r.boardDate)+'</small>':'')+'</div>'+
 '<div class="why"><div class="title"><h3>量价评分</h3><strong class="score">'+r.score+' 分 · '+r.grade+' 级</strong></div>'+
 '<p class="sub">'+esc(r.trend)+' · 计分形态 '+esc(r.best)+'</p>'+
 r.parts.map(t=>'<div class="part"><span>'+t.label+'</span><progress value="'+(t.value||0)+'" max="'+(t.max||t.weight)+'"></progress><span>'+(t.value==null?'缺项':t.value.toFixed(1)+' / '+Number(t.max.toFixed(1)))+'</span></div>').join('')+
 '<p class="sub">'+(r.available<100?'可用满分 '+r.available+'，已折算为百分制。':'')+'评分衡量形态匹配度，未经收益回测。</p></div>'+
 Object.entries(r.hits).map(([k,v])=>'<div class="why"><b>'+k+' '+models[k]+'</b><br>'+esc(v)+'</div>').join('')+
 '<h3>近 60 日收盘价与成交量</h3>'+chart(r)+'<p class="sub">收盘区间 '+fmt(Math.min(...r.closes))+' — '+fmt(Math.max(...r.closes))+' 元</p><div class="metrics">'+
 Object.entries(metrics).map(([k,v])=>'<div><small>'+k+'</small><b>'+esc(v)+'</b></div>').join('')+'</div><p class="sub">报告期 '+esc(r.period)+' · 公告日 '+esc(r.notice)+'</p>';
 el('drawer').showModal();
};
el('close').onclick=()=>el('drawer').close();
function download(kind){
 if(!visible.length)return;
 const safe=v=>'"'+String(typeof v==='string'&&/^[=+@-]/.test(v)?"'"+v:v??'').replaceAll('"','""')+'"';
 const fields={date:'数据日期',name:'名称',...columns,code:'代码',grade:'评级',available:'可用满分',industry:'细分行业',themes:'概念',boardDate:'板块采集日',signal:'模型',best:'计分形态',source:'历史行情',reason:'依据'};
 const researchFields={rank120:'120日分位%',rank250:'250日分位%',rank500:'500日分位%',rank750:'750日分位%',runup:'前高前涨幅%',contraction:'波动率比',spread:'均线离散度%',lift:'低点抬升%',upShare:'上涨日量占比%',slope:'60日线变化%',longSlope:'250日线变化%',excess20:'20日超额百分点',excess60:'60日超额百分点',support:'支撑',resistance:'压力'};
 const csv=[[...Object.values(fields),...Object.values(researchFields),...visible[0].parts.map(t=>t.label+'分')],...visible.map(r=>[
   ...Object.keys(fields).map(k=>k==='reason'?Object.values(r.hits).join('；'):r[k]),
   ...Object.keys(researchFields).map(k=>r.research?.[k]),...r.parts.map(t=>t.value==null?null:Number(t.value.toFixed(2)))
 ])];
 const payload=kind==='txt'?visible.map(r=>r.code).join('\r\n'):'\uFEFF'+csv.map(row=>row.map(safe).join(',')).join('\r\n');
 const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([payload],{type:'text/plain;charset=utf-8'}));
 a.download=(current.partial?'部分样本_':'主板选股_')+visible[0].date+'_'+(tab||'全部')+el('change').value+'.'+kind;
 a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000);
}
el('txt').onclick=()=>download('txt'); el('csv').onclick=()=>download('csv');

async function get(url){
 const res=await fetch(url,{cache:'no-store'});
 if(!res.ok)throw Error('数据尚未发布或暂时不可用');
 return res.json();
}
async function load(requested){
 const token=++seq;
 el('dates').disabled=true;el('change').disabled=true;
 current=prior=null;events={};el('drawer').close();
 el('status').textContent='加载中…';el('coverage').textContent='';
 el('change').value='';el('message').textContent='正在读取快照…';recompute();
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
        !/^(?:60[0135]|00[0123])\d{3}$/.test(r.code)||r.closes?.length!==60||r.volumes?.length!==60||
        ![...r.closes,...r.volumes].every(x=>Number.isFinite(x)&&x>0)))throw Error('快照内容异常');
     return obj;
   };
   const [snap,old,market]=await Promise.all([read(day),last?read(last).catch(()=>null):null,get('../history/'+day+'.json').catch(()=>get('../latest.json')).catch(()=>null)]);
   if(token!==seq)return;
   el('dates').replaceChildren(...days.map(d=>new Option(d+(draft&&d===preview.date?' · 部分':''),d,false,d===day)));
   el('dates').disabled=false;
   current=snap;prior=snap.partial?null:old;
   if(market?.status==='verified'&&market.date===day){
     for(const [key,title] of Object.entries({up:'涨停',down:'跌停',broken:'炸板'}))
       for(const r of market.stocks[key]||[])events[r.code]=title;
   }
   el('change').disabled=!prior;
   const total=Object.values(snap.stats).reduce((a,b)=>a+b,0);
   el('status').classList.toggle('partial',!!snap.partial);
   el('status').textContent=snap.partial
     ?day+' · 部分结果，尚未覆盖全市场 · 有效 '+snap.checked.length+' 只，待查 '+snap.unknown.length+' 只'
     :day+' · 有效 '+snap.checked.length+' 只 · '+(prior?'对比 '+prior.date:'暂无可比快照');
   const sh=snap.checked.filter(code=>code.startsWith('6')).length;
   el('coverage').textContent='主板 '+total+' 只 · 已核验沪 '+sh+' / 深 '+(snap.checked.length-sh)+' · 更新 '+snap.updated.slice(0,16).replace('T',' ');
   recompute();
 }catch(err){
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
