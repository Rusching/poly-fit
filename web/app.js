import {Views} from './views.js';
import {Frame, encode, limit, frameSize, recording, readRecording, sourceCanvas} from './record.js';

const $ = id=>document.getElementById(id);
const offline = !!window.embedded;
const canvases = Object.fromEntries(['original','recon','mesh','error'].map(k=>[k,$(k)]));
const layers = ['overlay','vertices','gradient','delta','trajectory','forces'];
const events = {init:'初始剖分',step:'优化',move:'手动移动',pin:'锁定',unpin:'解锁',rejected:'本步被拒绝'};
let session = '', frames = [], faces, config, view, source, index = 0, best = 0;
let running = false, busy = false, playing = false, preparing = false, dirty = false, runId = 0;
let selection = {selected:-1,face:-1}, loaded, timer, message, drag, capacity, stride;
const atEnd = ()=>index===frames.length-1;
const current = ()=>frames[index].materialize();
const canEdit = ()=>session && !playing && !busy && !preparing && !running && atEnd() && !drag;

function notify(text) {
  clearTimeout(message);
  $('notice').textContent=text;
  $('notice').hidden=false;
  message=setTimeout(()=>$('notice').hidden=true,4800);
}

/** Only the local host can process these calls. */
async function call(name, body) {
  const response=await fetch('/api/'+name,{
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({...body,compact:true})
  });
  const result=await response.json();
  if(!response.ok) throw new Error(result.error || '本地计算服务不可用');
  return result;
}

function release(id) {
  if(id) navigator.sendBeacon('/api/close',new Blob([JSON.stringify({id})],{type:'application/json'}));
}
window.addEventListener('pagehide',e=>{if(!e.persisted) release(session)});

/** Generate calibration images without exposing their construction to the solver. */
function sampleImage(kind, side) {
  const c=document.createElement('canvas');
  const ctx=c.getContext('2d');
  c.width=c.height=side;
  ctx.scale(side,side);
  ctx.fillStyle='#f8f8f8';
  ctx.fillRect(0,0,1,1);
  ctx.fillStyle='#151515';
  if(kind==='line') ctx.fillRect(0,0,.6,1);
  if(kind==='slant'){
    ctx.beginPath();ctx.lineTo(0,0);ctx.lineTo(.85,0);ctx.lineTo(.22,1);ctx.lineTo(0,1);ctx.fill();
  }
  if(kind==='shape'){
    ctx.fillStyle='#006963';ctx.fillRect(.08,.14,.41,.38);
    ctx.fillStyle='#fa9e36';ctx.beginPath();ctx.arc(.65,.6,.27,0,2*Math.PI);ctx.fill();
    ctx.fillStyle='#172d3c';ctx.beginPath();ctx.lineTo(.09,.88);ctx.lineTo(.355,.35);ctx.lineTo(.58,.88);ctx.fill();
  }
  if(kind==='ramp'){
    const g=ctx.createLinearGradient(0,.12,.97,.85);
    g.addColorStop(0,'#000');g.addColorStop(1,'#fff');ctx.fillStyle=g;ctx.fillRect(0,0,1,1);
  }
  if(kind==='sphere'){
    const image=ctx.createImageData(side,side);
    for(let y=0;y<side;y++)for(let x=0;x<side;x++){
      const u=((x+.5)/side-.5)/.398,v=((y+.5)/side-.48)/.398,z=Math.sqrt(1-u*u-v*v);
      let gray=200;
      if(z>=0){
        const light=Math.max(0,-.51*u-.6*v+.615*z);
        gray=24+198*light+22*Math.pow(light,20)+18*Math.max(0,v);
      }
      const p=(y*side+x)*4;
      image.data.set([gray,gray,gray,255],p);
    }
    ctx.putImageData(image,0,0);
  }
  return c;
}

async function prepareImage() {
  const choice=$('sample').value, side=+$('scale').value;
  const label=$('sample').selectedOptions[0].textContent;
  let c;
  if(choice==='local'||choice==='portrait'){
    const blob=choice==='portrait' ? await (await fetch('/api/sample')).blob() : loaded;
    const img=await createImageBitmap(blob);
    const ratio=Math.min(1,side/Math.max(img.width,img.height));
    c=document.createElement('canvas');
    c.width=Math.round(img.width*ratio);c.height=Math.round(img.height*ratio);
    if(Math.min(c.width,c.height)<2){img.close();throw new Error('图像过窄，请换一张图')}
    const ctx=c.getContext('2d');
    ctx.fillStyle='#fff';ctx.fillRect(0,0,c.width,c.height);
    ctx.imageSmoothingQuality='high';
    ctx.drawImage(img,0,0,c.width,c.height);img.close();
  }else c=sampleImage(choice,side);
  const {width,height}=c;
  const rgba=c.getContext('2d').getImageData(0,0,width,height).data;
  const bytes=new Uint8Array(width*height*3);
  for(let i=0,j=0;i<rgba.length;i+=4,j+=3){
    bytes[j]=rgba[i];bytes[j+1]=rgba[i+1];bytes[j+2]=rgba[i+2];
  }
  return {width,height,label,rgb:encode(bytes),seed:+$('seed').value,count:+$('count').value,
          optimizer:$('optimizer').value,strategy:$('strategy').value,lr:+$('lr').value,steps:+$('steps').value};
}

function setExperiment(c, rings, history, id='') {
  release(session);
  session=id; config=c; faces=rings; frames=history;
  source=sourceCanvas(config);
  view=new Views(canvases,source,faces);
  stride=frameSize(faces.length,frames[0].v);
  capacity=Math.min(50000,Math.floor(limit/stride));
  index=history.length-1;
  best=0;
  frames.forEach((f,i)=>{if(f.loss<frames[best].loss)best=i});
  selection={selected:-1,face:-1};
  $('title').textContent=config.label;
  $('dims').textContent=config.width+' × '+config.height;
  $('grid').style.setProperty('--ratio',String(config.width/config.height));
  $('meta').textContent=[faces.length+' 面',frames[0].v+' 顶点','种子 '+config.seed,
    config.optimizer==='adam'?'Adam':'SGD','学习率 '+config.lr,config.strategy==='local'?'逐点回退':'成组回退','固定拓扑','纯 RGB','无几何正则'].join('  ·  ');
  dirty=false;
  render();
}

async function reset() {
  if(busy||running||preparing||drag)return;
  stopPlay();
  preparing=true;controls();
  try{
    const c=await prepareImage();
    const result=await call('start',c);
    setExperiment(c,result.faces,[new Frame(result.frame,c.count)],result.id);
    if(c.steps>=capacity) notify('当前配置最多保留 '+capacity+' 帧。达到容量后暂停，不会丢帧。');
  }catch(e){notify('初始化失败 · '+e.message)}
  finally{preparing=false;controls()}
}

/** Represent every accepted state and intervention, including rejected solver steps. */
async function action(command) {
  if(!session||busy||preparing||playing||!atEnd())return;
  if(frames.length>=capacity){running=false;notify('记录已达容量上限，请先导出实验');controls();return}
  busy=true; controls();
  try{
    const before=frames.length;
    const result=await call('action',{id:session,...command});
    for(const item of result.frames){
      const f=new Frame(item,faces.length);
      frames.push(f);
      if(f.loss<frames[best].loss)best=frames.length-1;
    }
    if(index===before-1)index=frames.length-1;
    if(frames.at(-1).iteration>=config.steps || frames.length>=capacity)running=false;
    if(frames.length>=capacity)notify('记录已满，已暂停。请导出完整记录。');
    render();
  }catch(e){
    running=false;
    notify(e.message);
    render();
  }finally{busy=false;controls()}
}

async function optimize() {
  if(running){running=false;controls();return}
  if(!canEdit())return;
  running=true; controls();
  const active=++runId;
  while(running && active===runId){
    const remaining=Math.min(config.steps-frames.at(-1).iteration,capacity-frames.length);
    if(remaining<=0){running=false;break}
    const batch=frames.length<15?1:Math.min(6,Math.max(1,Math.floor(1500/faces.length)));
    await action({action:'step',steps:Math.min(batch,remaining)});
    await new Promise(resolve=>setTimeout(resolve,8));
  }
  controls();
}

function controls(){
  const f=frames[index], locked=running||busy||preparing||!!drag;
  $('badge').textContent=preparing?'正在初始化':running?'优化中':playing?'正在回放':busy?'计算中':
    !f?'未初始化':!session?'只读回放':!atEnd()?'历史帧':frames.length>=capacity?'记录已满':
    f.iteration>=config.steps?'已完成':f.iteration?'已暂停':'就绪';
  $('tip').textContent=!session?'只读回放 · 点击网格检查顶点，拖动时间轴查看任意一帧。':
    !atEnd()?'正在查看历史，点击 ▶| 回到最新帧后可继续优化或编辑。':
    '点击网格检查顶点。暂停后可拖动或锁定顶点。';
  for(const el of $('setup').elements)el.disabled=locked;
  $('reset').textContent=dirty?'应用并重置':'重新初始化';
  $('run').textContent=running?'Ⅱ　暂停优化':f && f.iteration>=config.steps?'优化已完成':f && f.iteration?'▶　继续优化':'▶　开始优化';
  $('run').classList.toggle('active',running);
  const noStep=!canEdit()||f?.iteration>=config?.steps||frames.length>=capacity;
  $('run').disabled=!running && noStep;
  $('step').disabled=noStep;
  $('pin').disabled=!canEdit()||frames.length>=capacity;
  $('play').textContent=playing?'Ⅱ 暂停':'▷ 回放';
  for(const k of ['play','seek','best','compare'])$(k).disabled=locked||frames.length<2;
  for(const k of ['first','prev'])$(k).disabled=locked||index===0;
  for(const k of ['last','next'])$(k).disabled=locked||atEnd();
  $('export').disabled=locked||!f;
  if(locked)$('menu').hidden=true;
  $('import').disabled=locked;
}

function inspect(f){
  const {selected:i,face:j}=selection;
  $('inspector').hidden=i<0&&j<0;
  if($('inspector').hidden)return;
  $('pin').hidden=i<0;
  const pair=(v,fn)=>Array.from(v,fn).join(', ');
  const fixed=x=>x.toFixed(2), scientific=x=>x.toExponential(2);
  if(i>=0){
    const [x,y]=f.points[i];
    const corner=(x===0||x===config.width)&&(y===0||y===config.height);
    $('pin').hidden=corner||!session;
    $('pin').textContent=f.pins.includes(i)?'解锁顶点':'锁定顶点';
    $('entity').textContent='顶点 #'+i+(corner?' · 固定角点':f.pins.includes(i)?' · 已锁定':'');
    const ids=faces.flatMap((face,k)=>face.includes(i)?[k]:[]);
    const edges=view.contributions(i,f).map(({other,gx,gy})=>'→'+other+' ('+pair([gx,gy],scientific)+')');
    $('detail').textContent='坐标 ('+pair(f.points[i],fixed)+')　梯度 ('+pair(f.gradient[i],scientific)+
      ')　位移 ('+pair(f.delta[i],fixed)+')　相邻面 '+ids.join(', ')+(edges.length?'\n各边梯度  '+edges.join('   '):'');
  }else{
    $('entity').textContent='面 #'+j;
    $('detail').textContent='RGB ('+pair(f.colors[j],x=>Math.round(x*255))+')　顶点 '+faces[j].join(' → ');
  }
}

/** Plot the objective on a stable full-history axis while scrubbing. */
function curve(){
  const c=$('curve'), ctx=c.getContext('2d'), d=devicePixelRatio||1;
  const w=c.clientWidth,h=c.clientHeight;
  c.width=Math.round(w*d); c.height=Math.round(h*d);ctx.scale(d,d);
  let max=0;
  for(const f of frames)max=Math.max(max,f.loss);
  const low=frames[best].loss,range=max-low;
  const x=i=>frames.length===1?3:i*(w-6)/(frames.length-1)+3;
  const y=f=>range?5+(max-f.loss)*(h-10)/range:h/2;
  ctx.strokeStyle='#e2ebe9';ctx.lineWidth=1;
  for(let i=0;i<3;i++){
    const a=5+(h-10)*i/2;
    ctx.beginPath();ctx.moveTo(0,a);ctx.lineTo(w,a);ctx.stroke();
  }
  ctx.beginPath();frames.forEach((f,i)=>ctx.lineTo(x(i),y(f)));
  ctx.lineWidth=1.8;ctx.strokeStyle='#008674';ctx.stroke();
  ctx.lineTo(x(frames.length-1),h);ctx.lineTo(3,h);ctx.closePath();
  const grad=ctx.createLinearGradient(0,0,0,h);
  grad.addColorStop(0,'#13af942e');grad.addColorStop(1,'#13af9405');
  ctx.fillStyle=grad;ctx.fill();
  for(let i=1;i<frames.length;i++)if(!['step','rejected'].includes(frames[i].event)){
    ctx.fillStyle='#d96b29';ctx.fillRect(x(i)-1,0,2,h);
  }
  const a=x(index), b=y(frames[index]);
  ctx.strokeStyle='#008674';ctx.lineWidth=1;
  ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(a,h);ctx.stroke();
  ctx.fillStyle='#006d5e';ctx.beginPath();ctx.arc(a,b,3.8,0,Math.PI*2);ctx.fill();
}

function options() {
  return {...selection,...Object.fromEntries(layers.map(k=>[k,$(k).checked]))};
}

function render(){
  if(!frames.length)return;
  const f=current();
  view.render(f,options(),frames,index);
  const pct=frames[0].loss>1e-15?(1-f.loss/frames[0].loss)*100:0;
  $('improve').textContent=pct.toFixed(2)+'%';
  $('loss').textContent=f.loss.toFixed(6);
  $('rmse').textContent=Math.sqrt(f.loss).toFixed(6);
  $('iteration').textContent=f.iteration;
  $('total').textContent='/ '+config.steps;
  $('pos').textContent='帧 '+index+' / '+(frames.length-1);
  $('event').textContent=events[f.event]+' · 最佳帧 '+best+' · 已锁定 '+f.pins.length;
  $('memory').textContent=frames.length+' 帧 · '+(frames.length*stride/1048576).toFixed(1)+' MiB';
  $('seek').max=frames.length-1;
  $('seek').value=index;
  inspect(f); curve(); controls();
}

function stopPlay(){
  clearTimeout(timer);playing=false;controls();
}

function jump(i){
  if(running||busy||preparing||drag||!frames.length)return;
  stopPlay();
  index=Math.max(0,Math.min(frames.length-1,i));render();
}

function play(){
  if(playing){stopPlay();return}
  if(atEnd())index=0;
  playing=true;
  function tick(){
    if(!playing)return;
    const start=performance.now();
    if(atEnd())playing=false;
    render();
    if(playing)timer=setTimeout(()=>{index++;tick()},Math.max(0,1000/+$('speed').value-performance.now()+start));
  }
  tick();
}

function position(e){
  const r=e.currentTarget.getBoundingClientRect();
  const x=(e.clientX-r.left)*config.width/r.width,y=(e.clientY-r.top)*config.height/r.height;
  return {x:Math.max(0,Math.min(config.width,x)),y:Math.max(0,Math.min(config.height,y)),r:8*config.width/r.width};
}

/** Preview only the wire until release. The solver validates the actual edit. */
function pick(e){
  if(!view||e.button!==0||busy||preparing||running||drag)return;
  stopPlay();
  const {x,y,r}=position(e), f=current();
  selection=view.hit(x,y,r,f);
  const i=selection.selected;
  if(e.currentTarget===$('mesh')&&i>=0&&canEdit()&&!f.pins.includes(i)){
    const [u,v]=f.points[i];
    const fx=u===0||u===config.width,fy=v===0||v===config.height;
    if(!fx||!fy){
      e.currentTarget.setPointerCapture(e.pointerId);
      drag={x,y,i,u,v,fx,fy,pointer:e.pointerId};
    }
  }
  render();
}

function preview(e){
  if(!drag||e.pointerId!==drag.pointer)return;
  const {x,y}=position(e),{i,u,v,fx,fy}=drag;
  const f=current();
  const target=[fx?u:Math.max(0,Math.min(config.width,u+x-drag.x)),
                fy?v:Math.max(0,Math.min(config.height,v+y-drag.y))];
  f.points[i]=target;drag.target=target;
  view.wire($('mesh'),f,options(),frames,index,false);
}

function drop(e){
  if(!drag||drag.pointer!==e.pointerId)return;
  const {i,target,u,v}=drag;
  drag=null;
  if(e.type==='pointerup'&&target&&Math.hypot(target[0]-u,target[1]-v)>.01){
    action({action:'move',index:i,x:target[0],y:target[1]});
  }else render();
}

function download(ext,data){
  const a=document.createElement('a');
  const url=typeof data==='string'?data:URL.createObjectURL(data);
  a.download='polygon-'+config.seed+'-'+index+'.'+ext;
  a.href=url;a.click();
  if(url.startsWith('blob:'))setTimeout(()=>URL.revokeObjectURL(url),30000);
}

function compareFrame(k){
  const i=+$(k).value,f=frames[i].materialize();
  $(k+'Img').src=view.png(f);
  $(k+'Text').textContent='帧 '+i+' · 迭代 '+f.iteration+' · MSE '+f.loss.toFixed(6);
}

function showComparison(){
  stopPlay();
  for(const k of ['left','right']){
    $(k).max=frames.length-1;
    $(k).value=k==='left'?0:index||frames.length-1;
    compareFrame(k);
  }
  $('modal').showModal();
}

async function openRecord(file){
  if(!file)return;
  stopPlay();preparing=true;controls();
  try{
    if(file.size>limit+6000000)throw new Error('记录超过容量上限');
    const result=readRecording(await file.arrayBuffer());
    setExperiment(result.config,result.faces,result.frames);
  }catch(e){notify('无法加载回放 · '+e.message)}
  finally{preparing=false;controls()}
}

function bind(){
  $('help').onclick=()=>$('guide').showModal();
  for(const b of document.querySelectorAll('.close'))b.onclick=()=>b.closest('dialog').close();
  $('setup').onsubmit=e=>{e.preventDefault();reset()};
  $('setup').oninput=()=>{dirty=true;controls()};
  $('optimizer').onchange=()=>{
    const adam=$('optimizer').value==='adam';
    $('lr').value=adam ? .65 : 50000;
    $('lr').max=adam?100:1e9;
  };
  $('open').onclick=()=>$('image').click();
  $('image').onchange=()=>{
    const file=$('image').files[0];
    if(!file)return;
    loaded=file;
    const s=$('sample');
    if(!s.querySelector('option[value="local"]'))s.add(new Option('本地图片','local'));
    s.value='local';s.selectedOptions[0].textContent=file.name;
    $('image').value='';dirty=true;controls();
    notify('图片已选中，点击「应用并重置」开始新实验');
  };
  $('run').onclick=optimize;
  $('step').onclick=()=>action({action:'step',steps:1});
  $('play').onclick=play;
  $('first').onclick=()=>jump(0);
  $('last').onclick=()=>jump(frames.length-1);
  $('prev').onclick=()=>jump(index-1);
  $('next').onclick=()=>jump(index+1);
  $('best').onclick=()=>jump(best);
  $('seek').oninput=e=>jump(+e.target.value);
  $('curve').onclick=e=>jump(Math.round((e.offsetX-3)/Math.max(1,$('curve').clientWidth-6)*(frames.length-1)));
  $('dismiss').onclick=()=>{selection={selected:-1,face:-1};render()};
  $('pin').onclick=()=>action({action:'pin',index:selection.selected});
  for(const c of Object.values(canvases))c.onpointerdown=pick;
  $('mesh').onpointermove=preview;
  $('mesh').onpointerup=$('mesh').onpointercancel=drop;
  for(const k of layers)$(k).onchange=render;
  for(const b of document.querySelectorAll('.cap button')){
    b.onclick=()=>{
      const article=b.closest('article');
      const on=article.classList.toggle('large');
      $('grid').classList.toggle('focus',on);
      b.textContent=on?'收起':'⤢';
      b.setAttribute('aria-expanded',String(on));
      render();
    };
  }
  $('compare').onclick=showComparison;
  for(const k of ['left','right'])$(k).oninput=()=>compareFrame(k);
  $('export').onclick=()=>$('menu').hidden=!$('menu').hidden;
  document.addEventListener('click',e=>{if(e.target!==$('export'))$('menu').hidden=true});
  $('save').onclick=()=>download('plab',recording(config,faces,frames));
  $('svg').onclick=()=>download('svg',new Blob([view.svg(current())],{type:'image/svg+xml'}));
  $('png').onclick=()=>download('png',view.png(current()));
  $('import').onclick=()=>$('file').click();
  $('file').onchange=()=>{openRecord($('file').files[0]);$('file').value=''};
  window.addEventListener('resize',render);
}

bind();
if(offline){
  document.body.classList.add('offline');
  async function example(key) {
    stopPlay();
    const raw=atob(window.embedded[key]);
    const bytes=new Uint8Array(raw.length);
    for(let i=0;i<bytes.length;i++)bytes[i]=raw.charCodeAt(i);
    await openRecord(new Blob([bytes]));
  }
  for(const key of Object.keys(window.embedded)){
    const b=document.createElement('button');
    b.textContent=key+' 面';
    b.onclick=()=>example(key);
    $('help').before(b);
  }
  example('1000');
}else{
  if(location.search.includes('portrait')){
    $('pairLink').href='pair.html?portrait';
    $('topologyLink').href='topology.html?portrait';
    $('sample').add(new Option('人像样本','portrait'));
    $('sample').value='portrait';
  }
  reset();
}
