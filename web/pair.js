import {collectEdges, rasterize} from './views.js';
import {Frame, encode, sourceCanvas} from './record.js';

const get = id => document.getElementById(id);
const manifest = get('manifest') ? JSON.parse(get('manifest').textContent) : null;
const live = !manifest;
const sides = ['group','local'];
const palette = ['#a54e22','#007866'];
const counts = {A:[30,80,240,1000], B:[2,5,10,20]};
const seeds = [42,0,1,2,3];
const percent = x => (x*100).toFixed(1)+'%';
const results = {A:'人像强边',B:'斜线真值'};
let pair, cursor=0, computing=false, fetching=false, playing=false, loading=false;
let mode='flat', focus=null, custom, timer, revision=0;
const end = ()=>pair ? pair.frames.length-1 : 0;
const ref = get('source');
const buffer = document.createElement('canvas');
let pixels;

function warning(message=''){
  get('message').textContent=message;
  get('message').hidden=!message;
}

function makeOptions(el, values, value){
  el.replaceChildren(...values.map(n=>new Option(n,n,false,+n===value)));
}

/** Turn the two float32 frame matrices into shared views without expanding geometry. */
async function recorded(kind,seed,count){
  const item=JSON.parse(get('run_'+[kind,seed,count].join('_')).textContent);
  const bytes=atob(item.data);
  const packed=new Uint8Array(bytes.length);
  for(let i=0;i<bytes.length;i++)packed[i]=bytes.charCodeAt(i);
  const stream=new Blob([packed]).stream().pipeThrough(new DecompressionStream('gzip'));
  const raw=await new Response(stream).arrayBuffer();
  const length=item.steps+1, width=item.v*2+count*3;
  const losses=new Float64Array(raw,0,2*length);
  const bits=new Uint32Array(raw,16*length);
  const matrix=new Float32Array(raw,16*length);
  if(bits.length!==width*length*2)throw new Error('数据长度不符');
  const frames=Array.from({length},()=>[]);
  for(let side=0;side<2;side++){
    for(let i=0;i<length;i++){
      const j=side*length+i, offset=j*width;
      if(i>0)for(let k=offset;k<offset+width;k++)bits[k]^=bits[k-width];
      frames[i].push({loss:losses[j],xyc:matrix.subarray(offset,offset+width)});
    }
  }
  return {frames,faces:item.faces,steps:item.steps,source:sourceCanvas(manifest.images[kind]),lr:.65};
}

async function post(endpoint,body){
  const response=await fetch('/api/'+endpoint,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({...body,compact:true})});
  const result=await response.json();
  if(!response.ok)throw new Error(result.error||'服务连接失败');
  return result;
}

function release(ids=[]){
  for(const id of ids)navigator.sendBeacon('/api/close',new Blob([JSON.stringify({id})],{type:'application/json'}));
}

function compact(item,count){
  const frame=new Frame(item,count);
  return {loss:item.loss,xyc:new Float32Array(frame.data.subarray(0,frame.v*2+count*3))};
}

async function input(kind) {
  if(kind==='B'){
    const out=new Uint8Array(256*256*3);
    for(let y=0,k=0;y<256;y++)for(let x=0;x<256;x++,k+=3)
      if(x+.5>=.85*256-.63*(y+.5))out.fill(255,k,k+3);
    return {width:256,height:256,rgb:encode(out)};
  }
  const photo=await createImageBitmap(kind==='A' ? await (await fetch('/api/sample')).blob() : custom);
  const scale=Math.min(1,512/Math.max(photo.width,photo.height));
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
  const width=canvas.width=Math.round(photo.width*scale);
  const height=canvas.height=Math.round(photo.height*scale);
  if(width<2||height<2){photo.close();throw new Error('图片过窄，请重新选择')}
  ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);
  ctx.imageSmoothingQuality='high';ctx.drawImage(photo,0,0,width,height);photo.close();
  const rgba=ctx.getImageData(0,0,width,height).data;
  const bytes=new Uint8Array(width*height*3);
  for(let i=0,j=0;i<rgba.length;i+=4,j+=3){
    bytes[j]=rgba[i];bytes[j+1]=rgba[i+1];bytes[j+2]=rgba[i+2];
  }
  return {width,height,rgb:encode(bytes)};
}

/** Compare all initial values, including the double-precision gradient. */
async function startPair(kind,seed,count) {
  const lr=+get('lr').value,steps=+get('steps').value;
  const config={...await input(kind),seed,count,optimizer:'adam',lr};
  const sessions=[];
  try{
    for(const strategy of sides)sessions.push(await post('start',{...config,strategy}));
    const [a,b]=sessions;
    if(JSON.stringify(a.faces)!==JSON.stringify(b.faces)||a.frame.data!==b.frame.data||a.frame.loss!==b.frame.loss)
      throw new Error('初始网格或数值不同，已中止');
    const first=sessions.map(s=>compact(s.frame,count));
    if((steps+1)*first[0].xyc.byteLength*2>192*1024*1024)
      throw new Error('两路历史超过 192 MiB，请降低面数或步数');
    return {lr,steps,ids:sessions.map(s=>s.id),faces:a.faces,frames:[first],source:sourceCanvas(config)};
  }catch(e){release(sessions.map(s=>s.id));throw e}
}

/** Keep the previous dataset until its replacement has loaded successfully. */
async function initialize(){
  if(fetching||computing||loading)return;
  stop();
  loading=true;warning();controls();
  const kind=get('kind').value,count=+get(live?'n':'count').value,seed=+get(live?'s':'seed').value;
  try{
    const dataset=await (live?startPair:recorded)(kind,seed,count);
    release(pair?.ids);
    const {width:w,height:h}=dataset.source;
    pair={...dataset,kind,seed,count,w,h,edges:collectEdges(dataset.faces)};
    cursor=live?0:(pair.steps);
    focus=null;get('zoom').checked=false;
    get('truthLabel').hidden=kind!=='B';
    get('identity').textContent=(kind==='A'?'A · 人像':kind==='B'?'B · 斜线':'本地图片')+'　'+count+' 面　·　种子 '+seed;
    get('size').textContent=w+' × '+h;
    get('params').textContent='同一初始剖分已核验　·　Adam '+pair.lr+'　·　'+pair.steps+' 步';
    const scale=Math.max(1,Math.ceil(800/Math.max(w,h)));
    buffer.width=w*scale;buffer.height=h*scale;
    pixels=new ImageData(buffer.width,buffer.height);
    for(const c of [ref,get('group'),get('local')]){
      c.width=buffer.width;c.height=buffer.height;
    }
    document.querySelector('.images').style.setProperty('--ratio',w/h);
    get('marks').replaceChildren();
    for(const k of [0,10,30,100,200,500]){
      if(k>pair.steps)break;
      const b=document.createElement('button');
      b.textContent=k;b.title='跳转到第 '+k+' 步';b.onclick=()=>seek(k);
      get('marks').append(b);
    }
    if(!live)buildReport();
    render();
  }catch(e){warning('载入失败 · '+e.message)}
  finally{loading=false;controls()}
}

/** Commit only complete, iteration-matched batches to the shared timeline. */
async function compute(){
  if(computing){computing=false;controls();return}
  if(!pair?.ids||fetching||loading||playing)return;
  const token=++revision;
  computing=true;cursor=end();controls();
  try{
    while(computing&&token===revision&&end()<pair.steps){
      const steps=Math.min(pair.steps-end(),end()<10?1:pair.count>500?2:5);
      fetching=true;
      const batches=await Promise.all(pair.ids.map(id=>post('action',{id,action:'step',steps})));
      const first=end()+1;
      const additions=Array.from({length:steps},(_,i)=>batches.map(batch=>{
        const f=batch.frames[i];
        if(f?.iteration!==first+i)throw new Error('两路步数不一致');
        return compact(f,pair.count);
      }));
      pair.frames.push(...additions);cursor=end();fetching=false;
      render();
      await new Promise(resolve=>setTimeout(resolve,8));
    }
  }catch(e){
    release(pair.ids);pair.ids=null;
    warning('已保留同步帧。重新初始化后可重试。'+e.message);
  }finally{
    if(token===revision){computing=false;fetching=false;controls()}
  }
}

function controls(){
  const lock=computing||loading||fetching;
  for(const el of get('setup').elements)el.disabled=lock;
  for(const id of ['seek','play','first','last','prev','next'])get(id).disabled=lock||!end();
  get('prev').disabled||=cursor===0;
  get('first').disabled||=cursor===0;
  get('next').disabled||=cursor===end();
  get('last').disabled||=cursor===end();
  get('play').textContent=playing?'Ⅱ 暂停回放':'▶ 同步回放';
  get('run').disabled=loading||playing||!pair?.ids||(!computing&&(fetching||end()>=pair.steps));
  get('run').textContent=computing?'Ⅱ 暂停计算':fetching?'完成当前批次…':end()===pair?.steps?'计算完成':end()?'继续计算':'开始计算';
  get('status').textContent=loading?'正在载入…':computing?'同步计算中':playing?'同步回放中':
    !pair?'等待输入':!live?'离线实测回放':end()===pair.steps?'已完成':end()?'已暂停':'就绪';
  for(const b of get('marks').children){
    b.disabled=lock||+b.textContent>end();
    b.classList.toggle('current',+b.textContent===cursor);
  }
}

/** Use one common crop transform for the input and both results. */
function drawPanel(canvas,frame,side){
  const {source,w,h,edges}=pair;
  const ctx=canvas.getContext('2d');
  const z=get('zoom').checked?2:1;
  const [cx,cy]=focus||[.5,pair.kind==='A' ? .416 : .5];
  const dx=Math.max(0,Math.min(z-1,cx*z-.5)),dy=Math.max(0,Math.min(z-1,cy*z-.5));
  ctx.setTransform(canvas.width*z/w,0,0,canvas.height*z/h,-dx*canvas.width,-dy*canvas.height);
  if(!frame||mode==='overlay')ctx.drawImage(source,0,0);
  if(frame){
    const {xyc}=frame;
    const v=(xyc.length-pair.count*3)/2;
    const points=Array.from({length:v},(_,i)=>xyc.subarray(i*2,i*2+2));
    const colors=Array.from({length:pair.count},(_,i)=>xyc.subarray(v*2+i*3,v*2+i*3+3));
    if(mode==='flat'){
      rasterize(pixels,edges,points,colors,buffer.width/w,buffer.height/h);
      buffer.getContext('2d').putImageData(pixels,0,0);
      ctx.drawImage(buffer,0,0,w,h);
    }else{
      if(mode==='wire'){ctx.fillStyle='#f9fbf9';ctx.fillRect(0,0,w,h)}
      const y=colors.map(([r,g,b])=>.299*r+.587*g+.114*b);
      ctx.beginPath();
      for(const {a,b,i,j} of edges){
        if(mode==='overlay'&&(j<0||Math.abs(y[i]-y[j])<.08))continue;
        ctx.moveTo(...points[a]);ctx.lineTo(...points[b]);
      }
      if(mode==='overlay'){
        ctx.strokeStyle='#07171ad6';ctx.lineWidth=2*w/(z*canvas.clientWidth);ctx.stroke();
      }
      ctx.lineWidth=(mode==='wire' ? .88 : 1.04)*w/(z*canvas.clientWidth);
      ctx.strokeStyle=mode==='wire'?'#173746':side?'#46ffe4':'#ffbc6a';
      ctx.stroke();
    }
  }
  if(pair.kind==='B'&&get('truth').checked){
    const unit=w/(z*canvas.clientWidth);
    ctx.beginPath();ctx.moveTo(.85*w,0);ctx.lineTo(.22*w,h);
    ctx.strokeStyle='#ff5047';ctx.lineWidth=1.65*unit;
    ctx.setLineDash([5*unit,4*unit]);ctx.stroke();ctx.setLineDash([]);
  }
}

function plot(){
  const el=get('curve'),ctx=el.getContext('2d'),d=devicePixelRatio||1;
  const w=el.clientWidth,h=el.clientHeight;
  el.width=Math.round(w*d);el.height=Math.round(h*d);ctx.scale(d,d);
  const x=i=>3+(w-6)*i/Math.max(1,end());
  let max=1e-12;
  for(const [g,l] of pair.frames)max=Math.max(max,g.loss,l.loss);
  const y=loss=>h-5-(h-10)*loss/max;
  ctx.lineWidth=1;ctx.strokeStyle='#dfe7e5';
  for(const level of [0,.5,1]){
    const p=y(level*max);
    ctx.beginPath();ctx.moveTo(0,p);ctx.lineTo(w,p);ctx.stroke();
  }
  ctx.strokeStyle='#789190';
  ctx.beginPath();ctx.moveTo(x(cursor),0);ctx.lineTo(x(cursor),h);ctx.stroke();
  for(let side=0;side<2;side++){
    ctx.beginPath();
    pair.frames.forEach((f,i)=>ctx.lineTo(x(i),y(f[side].loss)));
    ctx.strokeStyle=palette[side];ctx.lineWidth=2;ctx.stroke();
    ctx.fillStyle=palette[side];ctx.beginPath();ctx.arc(x(cursor),y(pair.frames[cursor][side].loss),3.4,0,Math.PI*2);ctx.fill();
  }
}

function render(){
  if(!pair)return;
  const frames=pair.frames[cursor];
  drawPanel(ref);
  sides.forEach((id,i)=>drawPanel(get(id),frames[i],i));
  const [a,b]=frames.map(f=>f.loss);
  get('idx').textContent=cursor;
  get('end').textContent='/ '+end();
  get('old').textContent=a.toFixed(6);
  get('new').textContent=b.toFixed(6);
  const tie=Math.abs(a-b)<1e-12;
  get('change').textContent=tie?'相同':a<=0?'较高':(b<a?'降低 ':'升高 ')+percent(Math.abs(a-b)/a);
  get('change').style.color=tie?'':palette[b<a?1:0];
  get('seek').max=end();get('seek').value=cursor;
  plot();controls();
}

function stop(){
  clearTimeout(timer);playing=false;controls();
}

function seek(n){
  if(loading||computing||fetching||!pair)return;
  stop();cursor=Math.min(end(),Math.max(0,n));render();
}

function play(){
  if(playing){stop();return}
  if(cursor===end())cursor=0;
  playing=true;
  function tick(){
    const start=performance.now();
    if(cursor===end())playing=false;
    render();
    if(playing)timer=setTimeout(()=>{cursor++;tick()},Math.max(0,1000/+get('fps').value-performance.now()+start));
  }
  tick();
}

/** Summarize matched seeds. Never count a numerical tie as a win. */
function buildReport(){
  const {kind,count}=pair;
  get('report').hidden=false;get('reportName').textContent=results[kind]+' · 500 步';
  get('rows').replaceChildren();
  for(const n of counts[kind]){
    const rows=manifest.rows.filter(r=>r.case===kind&&+r.count===n);
    const group=rows.filter(r=>r.strategy==='group');
    const local=group.map(g=>rows.find(l=>l.strategy==='local'&&l.seed===g.seed));
    const mean=(list,key)=>list.reduce((sum,r)=>sum+Number(r[key]),0)/list.length;
    const a=mean(group,'loss500'),b=mean(local,'loss500');
    const wins=group.filter((g,i)=>+g.loss500-Number(local[i].loss500)>1e-12).length;
    const row=get('rows').insertRow();
    if(n===count)row.className='selected';
    row.onclick=()=>{if(!loading){get('count').value=n;initialize()}};
    for(const value of [n,a.toFixed(6),b.toFixed(6),percent(1-b/a),wins+' / '+group.length,
        ...['cover500','fraction'].flatMap(field=>[group,local].map(data=>percent(mean(data,field))))]){
      row.insertCell().textContent=value;
    }
  }
  get('note').textContent=kind==='A'?'覆盖统计包含眉毛、胡须等强亮度边缘，仅反映本图。密集网格更容易偶然命中。':
    '斜线真值只用于评估。试试 2 面的种子 42 与种子 1，注意唯一的公共边连接到哪两条画框边。';
}

function chooseKind(){
  const b=get('kind').value==='B';
  if(live){
    get('n').value=b?10:240;
    warning('点击「重新初始化」应用新设置，两路会同时重置。');
    return;
  }
  makeOptions(get('count'),counts[get('kind').value],b?10:240);
  initialize();
}

function bindPair(){
  get('setup').onsubmit=e=>{e.preventDefault();initialize()};
  get('run').onclick=compute;
  get('play').onclick=play;
  get('first').onclick=()=>seek(0);
  get('prev').onclick=()=>seek(cursor-1);
  get('next').onclick=()=>seek(cursor+1);
  get('last').onclick=()=>seek(end());
  get('seek').oninput=e=>seek(+e.target.value);
  get('curve').onclick=e=>seek(Math.round((e.offsetX-3)/Math.max(1,get('curve').clientWidth-6)*end()));
  get('mode').onclick=e=>{
    if(!e.target.dataset.mode)return;
    mode=e.target.dataset.mode;
    for(const b of get('mode').children)b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
    render();
  };
  get('truth').onchange=render;
  get('zoom').onchange=()=>{focus=null;render()};
  for(const c of [ref,get('group'),get('local')]){
    c.onclick=e=>{
      if(get('zoom').checked)return;
      focus=[e.offsetX/c.clientWidth,e.offsetY/c.clientHeight];get('zoom').checked=true;render();
    };
    c.ondblclick=()=>{focus=null;get('zoom').checked=false;render()};
  }
  get('open').onclick=()=>get('file').click();
  get('file').onchange=e=>{
    const file=e.target.files[0];
    if(!file)return;
    custom=file;
    if(!get('kind').querySelector('[value="custom"]'))get('kind').add(new Option('本地图片','custom'));
    get('kind').value='custom';get('file').value='';
    warning('已选 '+file.name+'，点击「重新初始化」应用。');
  };
  get('kind').onchange=chooseKind;
  get('count').onchange=get('seed').onchange=initialize;
  get('help').onclick=()=>get('guide').showModal();
  get('close').onclick=()=>get('guide').close();
  window.addEventListener('resize',render);
  window.addEventListener('pagehide',e=>{if(!e.persisted)release(pair?.ids)});
}

bindPair();
if(live){
  if(location.search.includes('portrait'))get('lab').href='/?portrait';
  else{get('kind').options[0].remove();get('n').value=10}
  initialize();
}else{
  document.body.classList.add('offline');
  makeOptions(get('seed'),seeds,42);
  chooseKind();
}
