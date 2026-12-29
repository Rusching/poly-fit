import {collectEdges, rasterize} from './views.js';
import {encode, sourceCanvas} from './record.js';
import {allocationView} from './allocation.js';

const el=id=>document.getElementById(id);
const manifest=el('manifest') && JSON.parse(el('manifest').textContent);
const allocating=document.body.classList.contains('allocation');
const methods=allocating?'ADEF':'ABCD';
const labels=allocating?['固定拓扑','仅 T1','合并分裂','T1 + 合并分裂']:['固定拓扑','短边交换','主动交换','主动＋试探'];
const palette=['#445978','#b5601b','#7955b4','#008579'];
const kinds=allocating?{portrait:'人像',bands:'纯色与色带'}:{portrait:'人像',four:'四区域',line:'斜线',circle:'圆形'};
const counts={portrait:80,custom:80,line:10,circle:30,four:4,bands:30};
const fmt=n=>n.toFixed(7);
const change=n=>Math.abs(n)<.000001 && n!==0 ? n.toExponential(3) : n.toFixed(8);
const pct=n=>Math.abs(n)<.0001 && n!==0 ? (n*100).toPrecision(2)+'%' : (n*100).toFixed(2)+'%';
const lengthOf=s=>Math.hypot(s.xy[0][0]-s.xy[1][0],s.xy[0][1]-s.xy[1][1]);
const gain=e=>e.before.loss-e.newTrace[e.best].loss;
const oldMin=e=>e.oldTrace.reduce((j,t,k)=>t.loss<e.oldTrace[j].loss?k:j,0);
const last=()=>lab.frames.length-1;
const matches=e=>!allocating||(e.kind||'t1')===el('eventKind').value;
const sequence=()=>lab.events[lane].filter(matches);
const selected=()=>sequence()[index];
let lab, cursor=0, lane=3, index=-1, branch='newTrace', tick=0, mode='flat';
let loading=false, busy=false, running=false, timer, playback='', custom;
const cards=[], colors=['#ecb77c','#84b3dd','#b5a0d8','#80c9af'];
const allocation=allocating?allocationView({el,surface,segment,dot,path,snapshot,unpack,labelPoint,change,rgbOf}):null;

function options(id,pairs,value){
  el(id).replaceChildren(...pairs.map(([v,label])=>new Option(label,v,false,v===value)));
}

function setup(keep=false){
  const k=el('kind').value, items=manifest?.filter(x=>x.kind===k);
  const choices=items ? [...new Set(items.map(x=>x.count))].sort((a,b)=>a-b)
    : k==='four' ? [4] : [4,10,20,30,50,80,120,160,240,320,500];
  const n=keep ? +el('count').value : counts[k];
  options('count',choices.map(x=>[x,x]),n);
  const seeds=items ? items.filter(x=>x.count===+el('count').value).map(x=>x.seed)
    : k==='four' ? [42] : [42,0,1,2,3];
  const seed=+el('seed').value;
  options('seed',seeds.map(x=>[x,x]),seeds.includes(seed)&&el('seed').value!==''?seed:42);
}

function warning(message=''){
  el('error').hidden=!message;
  el('error').textContent=message;
}

async function post(route,body){
  const reply=await fetch((allocating?'/api/allocation/':'/api/topology/')+route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const result=await reply.json();
  if(!reply.ok)throw new Error(result.error||'无法连接本机实验');
  return result;
}

function closeLab(){
  if(!lab?.id)return;
  navigator.sendBeacon('/api/close',new Blob([JSON.stringify({id:lab.id})],{type:'application/json'}));
  lab.id=null;
}

async function picture(kind){
  if(!['portrait','custom'].includes(kind))return {};
  const file=kind==='custom'?custom:await (await fetch('/api/sample')).blob();
  const img=await createImageBitmap(file),s=Math.min(1,512/Math.max(img.width,img.height));
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
  const width=canvas.width=Math.round(img.width*s),height=canvas.height=Math.round(img.height*s);
  if(Math.min(width,height)<2){img.close();throw new Error('图片过窄，请选择其他照片')}
  ctx.fillStyle='white';ctx.fillRect(0,0,width,height);
  ctx.imageSmoothingQuality='high';ctx.drawImage(img,0,0,width,height);img.close();
  const pixels=ctx.getImageData(0,0,width,height).data, data=new Uint8Array(width*height*3);
  for(let j=0,i=0;i<pixels.length;i+=4)for(let k=0;k<3;k++)data[j++]=pixels[i+k];
  return {width,height,rgb:encode(data)};
}

function bytes(s){
  const raw=atob(s),buf=new Uint8Array(raw.length);
  for(let i=0;i<buf.length;i++)buf[i]=raw.charCodeAt(i);
  return buf;
}

async function readCase(kind,count,seed){
  if(!manifest)return post('start',{kind,count,seed,steps:+el('steps').value,...await picture(kind)});
  const i=manifest.findIndex(x=>x.kind===kind&&x.count===count&&x.seed===seed);
  const stream=new Blob([bytes(el('run'+i).textContent)]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).json();
}

// Share unchanged rings between frames. Events remain ordered within each iteration.
function append(frames){
  for(const group of frames){
    group.forEach((f,i)=>{
      f.data=new Float32Array(bytes(f.data).buffer);
      f.faces=lab.frames.at(-1)?.[i].faces||lab.faces;
      if(f.events.length)f.faces=f.faces.slice();
      f.events.forEach((e,order)=>{
        e.order=order;e.index=lab.events[i].length;
        lab.events[i].push(e);
        e.ids.forEach((id,j)=>f.faces[id]=e.newFaces[j]);
      });
      f.accepted=lab.events[i].length;
    });
    lab.frames.push(group);
  }
}

async function openLab(){
  if(loading||running||busy)return;
  halt();warning();loading=true;controls();
  const kind=el('kind').value,count=+el('count').value,seed=+el('seed').value;
  try{
    const run=await readCase(kind,count,seed);
    closeLab();
    lab={...run,kind,seed,count,frames:[],events:labels.map(()=>[]),input:sourceCanvas(run)};
    append(run.frames);
    el('board').hidden=false;
    el('size').textContent=lab.width+' × '+lab.height;
    el('meta').textContent=kinds[kind]+' · '+count+' 面 · 种子 '+seed;
    cursor=last();lane=3;index=-1;tick=0;branch='newTrace';
    if(allocating){
      el('eventKind').value='move';
      allocation.reset(lab);
      if(manifest&&sequence().length)focusAllocation();
    }else if(manifest){
      const list=sequence();
      const uphill=list.filter(e=>e.newTrace[0].loss>e.before.loss && lengthOf(e.before)>1);
      const pick=(uphill.length?uphill:list).reduce((p,e)=>!p||gain(e)>gain(p)?e:p,null);
      if(pick){cursor=pick.step;index=pick.index}
    }
    drawAll();
  }catch(e){
    warning(e.message);
    if(lab){el('kind').value=lab.kind;setup();el('count').value=lab.count;setup(true);el('seed').value=lab.seed}
  }finally{loading=false;controls()}
}

async function compute(){
  if(running){running=false;controls();return}
  if(!lab?.id||busy||loading)return;
  halt();running=true;busy=true;warning();controls();
  try{
    while(running&&last()<lab.steps){
      const k=last(), steps=Math.min(4,lab.steps-k,10-k%10);
      const result=await post('advance',{id:lab.id,steps});
      append(result.frames);cursor=last();
      const events=lab.frames[cursor][lane].events.filter(matches);
      if(events.length){point(events[0]);if(el('stop').checked)running=false}
      drawAll();
      await new Promise(requestAnimationFrame);
    }
    if(last()===lab.steps)closeLab();
  }catch(e){closeLab();warning(e.message+'。已保留收到的轨迹，可回看或重新初始化。')}
  finally{busy=running=false;controls()}
}

function controls(){
  const lock=loading||busy;
  for(const node of el('setup').querySelectorAll('input,select,#reset,#upload'))node.disabled=lock;
  el('run').disabled=loading||!lab?.id||(busy&&!running);
  el('run').textContent=running?'Ⅱ 暂停计算':busy?'正在暂停…':lab&&last()===lab.steps?'计算完成':lab&&last()?'继续计算':'开始计算';
  el('status').textContent=loading?'正在加载…':busy?'实时计算中':manifest?'离线回放':!lab?'等待初始化':last()===lab.steps?'计算完成':last()?'计算已暂停':'实时实验';
  if(!lab)return;
  const n=last(),e=selected();
  el('slider').max=n;el('slider').value=cursor;
  el('step').textContent='第 '+cursor+' / '+lab.steps+' 步';
  el('tip').textContent='已记录 '+n+' 步　·　'+(allocating?'圆点为 T1，菱形为合并分裂':'点击彩点定位交换');
  el('back').disabled=el('home').disabled=lock||!cursor;
  el('next').disabled=el('end').disabled=lock||cursor===n;
  el('play').disabled=el('slider').disabled=lock||!n;
  el('play').textContent=playback==='global'?'Ⅱ 暂停':'▶ 回放';
  el('reel').textContent=playback==='reel'?'Ⅱ 暂停连看':allocating?'▶ 连看操作':'▶ 连看交换';
  el('trialPlay').textContent=playback==='trial'?'Ⅱ 暂停试探':'▶ 逐步试探';
  el('event').disabled=el('reel').disabled=lock||!sequence().length;
  el('prevEvent').disabled=lock||index<=0;
  el('nextEvent').disabled=lock||index>=sequence().length-1;
  el('later').disabled=lock||!e||e.step+10>n;
  el('locate').disabled=lock||!e||e.step===cursor;
  for(const node of el('trials').querySelectorAll('button'))node.disabled=lock;
  el('lane').disabled=lock;cards.forEach(c=>c.disabled=loading);
  el('fit').disabled=el('detail').disabled=!e;
  if(allocation){
    allocation.controls(lane,lock);
    el('restart').disabled=lock||!n;
  }
}

function unpack(f){
  const n=lab.count,v=(f.data.length-3*n)/2;
  return {points:Array.from({length:v},(_,j)=>f.data.subarray(2*j,2*j+2)),
          colors:Array.from({length:n},(_,j)=>f.data.subarray(2*v+3*j,2*v+3*j+3)),faces:f.faces.slice()};
}

// Undo later exchanges in reverse before inserting a single recorded branch snapshot.
function snapshot(e,state,old){
  const f=lab.frames[e.step][lane], mesh=unpack(f);
  function set(event,s,rings){
    event.uv.forEach((id,j)=>mesh.points[id]=s.xy[j]);
    event.ids.forEach((id,j)=>{mesh.colors[id]=s.colors[j];mesh.faces[id]=rings[j]});
  }
  for(let i=f.events.length-1;i>e.order;i--){
    const later=f.events[i];set(later,later.before,later.oldFaces);
  }
  set(e,state,old?e.oldFaces:e.newFaces);
  return mesh;
}

function surface(canvas){
  const w=canvas.clientWidth,h=canvas.clientHeight,r=Math.min(2,window.devicePixelRatio||1);
  canvas.width=Math.round(w*r);canvas.height=Math.round(h*r);
  const ctx=canvas.getContext('2d');ctx.scale(r,r);
  return {ctx,w,h};
}

function path(ctx,pts,close=false){
  ctx.beginPath();
  for(const [x,y] of pts)ctx.lineTo(x,y);
  if(close)ctx.closePath();
}

function dot(ctx,[x,y],radius,color,border){
  ctx.beginPath();ctx.arc(x,y,radius,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
  if(border){ctx.strokeStyle=border;ctx.lineWidth=1.4;ctx.stroke()}
}

function segment(ctx,a,b,color,weight){
  path(ctx,[a,b]);ctx.strokeStyle=color;ctx.lineWidth=weight;ctx.stroke();
}

const buffer=document.createElement('canvas');
function overview(canvas,f,region){
  const {ctx,w,h}=surface(canvas),{width,height}=lab;
  const s=Math.min(w/width,h/height);
  ctx.translate((w-s*width)/2,(h-s*height)/2);ctx.scale(s,s);
  if(!f||mode==='overlay')ctx.drawImage(lab.input,0,0);
  if(f){
    const m=unpack(f),edges=collectEdges(m.faces);
    if(mode==='flat'){
      buffer.width=width;buffer.height=height;
      const c=buffer.getContext('2d'),out=c.createImageData(width,height);
      rasterize(out,edges,m.points,m.colors,1,1);c.putImageData(out,0,0);
      ctx.drawImage(buffer,0,0);
    }else{
      if(mode==='line'){ctx.fillStyle='#fcfcfb';ctx.fillRect(0,0,width,height)}
      ctx.beginPath();
      for(const {a,b} of edges){ctx.moveTo(...m.points[a]);ctx.lineTo(...m.points[b])}
      if(mode==='overlay'){ctx.strokeStyle='#0a1c26aa';ctx.lineWidth=2/s;ctx.stroke()}
      ctx.strokeStyle=mode==='line'?'#263e4c':'#a2fff4';ctx.lineWidth=.85/s;ctx.stroke();
    }
  }
  if(region){
    ctx.strokeStyle='#10252c';ctx.lineWidth=3/s;ctx.strokeRect(...region);
    ctx.strokeStyle='#ffdb58';ctx.lineWidth=1.6/s;ctx.strokeRect(...region);
  }
}

// Use a common field of view for all recorded trial positions, including overshoots.
function crop(e){
  const c=el('before'),ratio=(c.clientWidth||300)/(c.clientHeight||190);
  const all=[...e.oldTrace,...e.newTrace].flatMap(a=>a.xy);
  const bound=k=>[Math.min(...all.map(p=>p[k])),Math.max(...all.map(p=>p[k]))];
  const [x,u]=bound(0),[y,v]=bound(1);
  const h=Math.max(5,2.1*Math.max(v-y,(u-x)/ratio),.42*Math.sqrt(lab.width*lab.height/lab.count));
  const w=h*ratio;
  const start=(a,b,size,limit)=>Math.min(Math.max(0,(a+b-size)/2),Math.max(0,limit-size)) + Math.min(0,(limit-size)/2);
  return [start(x,u,w,lab.width),start(y,v,h,lab.height),w,h];
}

// Find interior label locations in the visible crop.
function labelPoint(poly,w,h,ends,taken){
  let score=-Infinity,best;
  for(let y=13;y<=h-12;y+=5)for(let x=17;x<=w-17;x+=5){
    if(taken.some(([a,b])=>Math.abs(x-a)<34&&Math.abs(y-b)<23))continue;
    let inside=false,d=Infinity,nearest;
    for(let i=0;i<poly.length;i++){
      const [a,b]=poly[i],[u,v]=poly[(i+1)%poly.length];
      if((b>y)!==(v>y)&&x<a+(u-a)*(y-b)/(v-b))inside=!inside;
      const t=Math.max(0,Math.min(1,((x-a)*(u-a)+(y-b)*(v-b))/((u-a)**2+(v-b)**2||1)));
      const nx=a+t*(u-a),ny=b+t*(v-b),dist=Math.hypot(x-nx,y-ny);
      if(dist<d){d=dist;nearest=[nx,ny]}
    }
    const away=Math.min(...ends.map(([a,b])=>Math.hypot(x-a,y-b)));
    const value=(inside?Math.min(d,40):-d-40)-.07*Math.hypot(x-w/2,y-h/2)-Math.max(0,26-away);
    if(value>score){score=value;best=[x,y,inside?null:nearest]}
  }
  return best;
}

function detail(canvas,e,state,old,region){
  const mesh=snapshot(e,state,old),{ctx,w,h}=surface(canvas);
  let [left,top,rw,rh]=region;
  if(el('fit').checked&&lengthOf(state)*2.4<Math.min(rw,rh)){
    const [[x,y],[u,v]]=state.xy;
    rh=Math.max(1e-5,lengthOf(state)*2.4)*Math.max(1,h/w);rw=rh*w/h;
    left=(x+u-rw)/2;top=(y+v-rh)/2;
  }
  const sx=w/rw,sy=h/rh;
  const pos=([x,y])=>[(x-left)*sx,(y-top)*sy];
  const p=mesh.points.map(pos),ends=e.uv.map(i=>p[i]),style=el('detail').value;
  const line=old?'#d73525':'#00865c';
  if(style==='overlay')ctx.drawImage(lab.input,left,top,rw,rh,0,0,w,h);
  const polygons=mesh.faces.map(ring=>ring.map(i=>p[i]));
  ctx.lineJoin='round';
  polygons.forEach((poly,i)=>{
    if(poly.every(q=>q[0]<0)||poly.every(q=>q[1]<0)||poly.every(q=>q[0]>w)||poly.every(q=>q[1]>h))return;
    path(ctx,poly,true);
    if(style!=='overlay'){
      const j=e.ids.indexOf(i);
      ctx.fillStyle=style==='regions'?(j<0?'#dde3e7':colors[j]):'rgb('+rgbOf(mesh.colors[i])+')';
      ctx.fill();ctx.strokeStyle=ctx.fillStyle;ctx.lineWidth=1;ctx.stroke();
    }
  });
  for(const i of e.ids){
    path(ctx,polygons[i],true);
    if(style!=='regions'){ctx.strokeStyle='#101b29bb';ctx.lineWidth=2.4;ctx.stroke()}
    ctx.strokeStyle=style==='regions'?'#324552':'#ffffffda';ctx.lineWidth=1.1;ctx.stroke();
  }
  ctx.lineCap='round';
  segment(ctx,...ends,'#fff',7);segment(ctx,...ends,line,4);
  for(const q of ends)dot(ctx,q,4.6,line,'white');
  const taken=[];
  ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 12px Segoe UI, sans-serif';
  e.ids.forEach((id,i)=>{
    const at=labelPoint(polygons[id],w,h,ends,taken);
    if(!at)return;
    taken.push(at);
    const [x,y,anchor]=at;
    if(anchor){
      segment(ctx,[x,y],anchor,'#fff',3);
      segment(ctx,[x,y],anchor,'#142c3d',1.3);
    }
    ctx.beginPath();ctx.roundRect(x-15,y-10,30,20,5);
    ctx.fillStyle='#142c3de8';ctx.fill();ctx.strokeStyle=style==='regions'?colors[i]:'white';ctx.lineWidth=1.6;ctx.stroke();
    ctx.fillStyle='white';ctx.fillText(id,x,y);
  });
}

// B and C have no local Adam trace. Compare the two observed seams over the input.
function seamMap(canvas,e,region){
  const {ctx,w,h}=surface(canvas),[x,y,rw,rh]=region;
  ctx.drawImage(lab.input,x,y,rw,rh,0,0,w,h);
  for(const [s,color] of [[e.before,'#d73525'],[e.newTrace[e.best],'#00865c']]){
    const ends=s.xy.map(([a,b])=>[(a-x)*w/rw,(b-y)*h/rh]);
    segment(ctx,...ends,'white',6);segment(ctx,...ends,color,3.5);
    for(const q of ends)dot(ctx,q,4.5,color,'white');
  }
}

function rgbOf(c){return [0,1,2].map(i=>Math.round(255*c[i])).join(',')}

function timeline(){
  const {ctx,w,h}=surface(el('curve')),n=Math.max(1,last());
  const x=k=>8+(w-16)*k/n;
  const values=lab.frames.flatMap(g=>g.map(f=>f.loss));
  const min=Math.min(...values),max=Math.max(...values);
  const y=v=>5+(h-40)*(max-v)/(max-min||1);
  for(const yy of [5,h-35])segment(ctx,[8,yy],[w-8,yy],'#e3e9eb',1);
  for(let i=0;i<4;i++){
    path(ctx,lab.frames.map((g,k)=>[x(k),y(g[i].loss)]));
    ctx.strokeStyle=palette[i];ctx.lineWidth=i===lane?2.3:1.4;ctx.stroke();
    dot(ctx,[x(cursor),y(lab.frames[cursor][i].loss)],3,palette[i]);
    if(!i)continue;
    const cy=h-25+(i-1)*10;
    segment(ctx,[8,cy],[w-8,cy],'#e9eef0',1);
    lab.frames.forEach((g,k)=>{
      const len=g[i].events.length;
      if(!len)return;
      if(allocating&&g[i].events.some(e=>e.kind==='move')){
        if(len>1)dot(ctx,[x(k)-5,cy],3,palette[i]);
        path(ctx,[[x(k),cy-5],[x(k)+5,cy],[x(k),cy+5],[x(k)-5,cy]],true);
        ctx.fillStyle=palette[i];ctx.fill();ctx.strokeStyle='white';ctx.lineWidth=1;ctx.stroke();
      }else dot(ctx,[x(k),cy],Math.min(4.7,2+len*.6),palette[i]);
    });
  }
  segment(ctx,[x(cursor),0],[x(cursor),h],'#193349aa',1.1);
}

function tracePlot(e){
  const {ctx,w,h}=surface(el('trace'));
  const values=[...e.oldTrace,...e.newTrace].map(s=>s.loss);
  const min=Math.min(...values),max=Math.max(...values);
  const x=k=>10+(w-20)*k/6,y=v=>8+(h-32)*(max-v)/(max-min||1);
  for(const val of [min,e.before.loss,max])segment(ctx,[10,y(val)],[w-10,y(val)],'#e1e7ea',1);
  segment(ctx,[x(tick),3],[x(tick),h-18],'#92a0a8',1);
  for(const b of ['oldTrace','newTrace']){
    const color=b==='oldTrace'?'#cc4536':'#008579';
    path(ctx,e[b].map((s,k)=>[x(k),y(s.loss)]));
    ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke();
    e[b].forEach((s,k)=>dot(ctx,[x(k),y(s.loss)],tick===k&&branch===b?5:2.5,color,'white'));
  }
  ctx.textAlign='center';ctx.font='11px Segoe UI';ctx.fillStyle='#54697a';
  for(let k=0;k<=6;k++)ctx.fillText(k+(k===e.best?' ✓':''),x(k),h-4);
}

function inspect(){
  const e=selected();
  el('empty').hidden=!!e;el('eventBody').hidden=!e;
  if(allocation){
    allocation.prepare(e,cursor,lane);
    if(!e)return;
  }
  if(!e){
    el('empty').textContent=!lane?'A 保持初始邻接。选择 B、C 或 D 检查交换。':
      '截至第 '+last()+' 步，本组还没有接受过交换。'+(lane===1?'B 只检查不足 1 像素的合格内边。':'每 10 步检查一轮。');
    return;
  }
  const a=e.before,z=e.newTrace[e.best],t=e[branch][tick],old=branch==='oldTrace';
  const two=e.newTrace.length>1, ids=e.ids;
  el('when').textContent='第 '+e.step+' 步 · 步内第 '+(e.order+1)+' / '+lab.frames[e.step][lane].events.length+' 次';
  if(e.kind==='move'){
    allocation.inspectMove(e,t,old,tick);
  }else inspectExchange(e,a,z,t,old,two,ids);
  el('gain').textContent=change(gain(e));el('percent').textContent='↓ '+pct(gain(e)/a.loss);
  el('oldGain').textContent=two?'比旧结构最优再低 '+change(e.oldTrace[oldMin(e)].loss-z.loss):'直接比较展开与交换前的损失';
  el('traceBox').hidden=el('trials').hidden=!two;
  if(two){
    tracePlot(e);
    for(const b of el('branch').children)b.classList.toggle('on',b.dataset.branch===branch);
    [...el('ticks').children].forEach((b,k)=>{
      b.classList.toggle('on',k===tick);b.classList.toggle('chosen',k===(old?oldMin(e):e.best));
    });
  }
}

function inspectExchange(e,a,z,t,old,two,ids){
  const r=crop(e);
  const chip=(id,j)=>el('detail').value==='regions'?'<b class="chip" style="background:'+colors[j]+'">'+Number(id)+'</b>':String(id);
  const chips=ids.map(chip);
  el('change').innerHTML='面 '+chips.slice(0,2).join(' / ')+' 分离，面 '+chips.slice(2).join(' / ')+' 相邻';
  const size=s=>lengthOf(s)<.01?lengthOf(s).toPrecision(2):lengthOf(s).toFixed(2);
  el('linkSize').textContent='边长 '+size(a)+' → '+size(z)+' px';
  el('oldPair').textContent='旧边 '+ids[0]+'–'+ids[1];
  el('newPair').textContent='新边 '+ids[2]+'–'+ids[3];
  el('trialTitle').textContent=!two?'原图对照':tick?'局部试探 '+tick+' / 6':old?'原始连接':'新边展开';
  el('branchLabel').textContent=!two?'同一位置':old?'旧连接':'新连接';
  el('branchLabel').style.color=old?'#cc4536':'#007f72';
  detail(el('before'),e,a,true,r);detail(el('after'),e,z,false,r);
  if(two)detail(el('trial'),e,t,old,r);else seamMap(el('trial'),e,r);
  const digits=gain(e)<1e-8?12:9;
  el('beforeLabel').textContent='MSE '+a.loss.toFixed(digits);
  el('trialLabel').textContent=two?'MSE '+t.loss.toFixed(digits)+(t.loss>a.loss?' ↑ 暂升':t.loss<a.loss?' ↓ 下降':''):'旧边为红色，新边为绿色';
  el('trialLabel').className='caption '+(!two?'':t.loss>a.loss?'worse':'better');
  el('afterLabel').textContent='MSE '+z.loss.toFixed(digits)+(two?' · 第 '+e.best+' 步':' · 直接接受');
  el('decision').textContent=two?(e.newTrace[0].loss>a.loss?'展开时误差上升。':'展开时误差已降低。')+
      '新连接第 '+e.best+' 步最优，旧连接第 '+oldMin(e)+' 步最优。':'本组没有额外试探。展开后已达到验收条件。中图在原图上标出了新旧边。';
  el('note').textContent=(el('fit').checked?'各短边独立放大，长度以像素数值为准。':'短边可能缩成一个点，可勾选「分别放大短边」。')+
    '数字为面编号。'+(el('detail').value==='regions'?'示意色仅标识四个面。':'')+
    (two?'第 0 步是试探起点，下划线标记本分支最优。':'')+'上方全图显示第 '+cursor+' 步结束后的状态，黄色框标识本次观察位置。';
}

function resultTable(){
  const group=lab.frames[last()],budget=Math.min(...group.map(f=>f.seconds));
  el('cutoff').textContent='按已记录的 '+last()+' 步比较　·　共同预算 '+budget.toFixed(3)+' 秒';
  el('stats').innerHTML=group.map((f,i)=>{
    const k=lab.frames.findLastIndex(g=>g[i].seconds<=budget),rel=1-f.loss/group[0].loss;
    const name='<span style="--lane:'+palette[i]+'">'+methods[i]+'</span> '+labels[i];
    const counts=allocating?f.t1_count+' / '+f.move_count:f.accepted+' / '+f.attempts;
    const fields=[name,counts,fmt(f.loss),i?pct(rel):'—',f.seconds.toFixed(3)+' s',
      f.exchange_seconds.toFixed(3)+' s',k,fmt(lab.frames[k][i].loss)];
    return '<tr>'+fields.map((s,j)=>'<td class="'+(j===3&&i?(rel>0?'better':rel<0?'worse':''):'')+'">'+s+'</td>').join('')+'</tr>';
  }).join('');
}

function refresh(){
  const e=selected(),region=e&&e.kind!=='move'?crop(e):null;
  if(allocation)allocation.render(cursor,lane,e);
  overview(el('ref').querySelector('canvas'),null,region);
  cards.forEach((card,i)=>{
    const f=lab.frames[cursor][i];
    overview(card.querySelector('canvas'),f,null);
    card.classList.toggle('selected',i===lane);
    card.querySelector('small').textContent=allocating?f.move_count+' 次分配':f.accepted+' 次';
    card.querySelector('.caption').innerHTML='MSE '+fmt(f.loss)+'<small>'+f.seconds.toFixed(2)+' s</small>';
  });
  el('event').value=index;el('lane').value=lane;
  timeline();inspect();controls();
}

function drawAll(){
  const list=sequence();
  const choices=list.map((e,i)=>[i,(i+1)+' / '+list.length+'　·　第 '+e.step+' 步 #'+(e.order+1)+(e.newTrace[0].loss>e.before.loss?'　先升后降':'')]);
  if(allocating&&list.length)choices.unshift([-1,'选择记录查看']);
  options('event',list.length?choices:[[-1,'暂无操作']],index);
  if(allocating&&list.length)el('event').options[0].disabled=true;
  el('eventBody').hidden=!selected();
  refresh();resultTable();
}

function halt(){
  clearTimeout(timer);playback='';controls();
}

function point(e){
  index=sequence().indexOf(e);branch='newTrace';tick=0;
}

// Start the offline page with several transfers already visible on the shared map.
function focusAllocation(){
  const list=sequence(),pool=list.slice(5,10);
  const pick=(pool.length?pool:list).reduce((p,e)=>gain(e)>gain(p)?e:p);
  point(pick);cursor=pick.step;
}

function jump(k){
  cursor=Math.max(0,Math.min(k,last()));
  const list=lab.frames[cursor][lane].events.filter(matches);
  if(list.length)point(list[0]);
  else if(allocating)point(sequence().findLast(e=>e.step<=cursor));
  refresh();
}

function focusEvent(i){
  const e=sequence()[i];if(!e)return;
  point(e);cursor=e.step;refresh();
}

function switchLane(i,k=cursor,kind){
  if(loading||busy)return;
  halt();lane=i;
  if(allocating){
    el('eventKind').value=kind||(i===1?'t1':'move');
    cursor=k;
  }
  const list=sequence(),e=list.find(t=>t.step===k)||list.findLast(t=>t.step<=k)||(!allocating&&list[0]);
  point(e);
  if(e&&!allocating)cursor=e.step;
  drawAll();
}

function trial(b,k){
  if(!selected()||busy||loading)return;
  branch=b;tick=k;inspect();controls();
}

function play(type){
  const was=playback;halt();
  if(was===type||busy||loading)return;
  playback=type;
  if(type==='global'&&cursor===last())jump(0);
  if(type==='trial')trial(branch,0);
  if(type==='reel')focusEvent(index<0||index===sequence().length-1?0:index);
  controls();
  function advance(){
    if(playback!==type)return;
    if(type==='global'){
      if(cursor>=last())return halt();
      jump(cursor+1);
      if(cursor===last()||(el('stop').checked&&lab.frames[cursor][lane].events.some(matches)))return halt();
    }else if(type==='reel'){
      if(tick+1<selected().newTrace.length)trial('newTrace',tick+1);
      else if(index+1>=sequence().length)return halt();
      else focusEvent(index+1);
    }else{
      if(tick>=6)return halt();
      trial(branch,tick+1);
      if(tick===6)return halt();
    }
    timer=setTimeout(advance,delay());
  }
  const delay=()=>type==='global'?1000/+el('speed').value:type==='reel'?
    (tick+1===selected().newTrace.length?1650:tick===0?900:350):620;
  timer=setTimeout(advance,delay());
}

function bind(){
  document.body.classList.toggle('offline',!!manifest);
  if(!manifest&&!location.search.includes('portrait'))delete kinds.portrait;
  const choices=Object.entries(kinds).filter(([k])=>!manifest||manifest.some(x=>x.kind===k));
  options('kind',choices,'portrait');setup();
  options('lane',labels.map((v,i)=>[i,methods[i]+'　'+v]),3);
  if(allocation){
    allocation.bind(methods,labels,switchLane,k=>{if(!busy&&!loading){halt();jump(k)}});
    el('eventKind').onchange=()=>switchLane(lane,cursor,el('eventKind').value);
    el('restart').onclick=()=>{halt();jump(0);play('global')};
  }else if(location.search.includes('portrait'))el('allocationLink').href='allocation.html?portrait';
  labels.forEach((name,i)=>{
    const card=document.createElement('button');card.className='card';card.style.setProperty('--lane',palette[i]);
    card.innerHTML='<div class="heading"><span class="tag">'+methods[i]+'</span>'+name+'<small></small></div><canvas></canvas><div class="caption"></div>';
    card.title='检查'+name+'的交换';card.onclick=()=>switchLane(i);
    el('overview').append(card);cards.push(card);
  });
  for(let k=0;k<=6;k++){
    const b=document.createElement('button');b.textContent=k;b.onclick=()=>{halt();trial(branch,k)};el('ticks').append(b);
  }
  el('setup').onsubmit=event=>{event.preventDefault();openLab()};
  el('kind').onchange=()=>{setup();openLab()};
  el('count').onchange=()=>{setup(true);openLab()};
  el('seed').onchange=openLab;
  el('steps').onchange=()=>{if(el('steps').reportValidity())openLab()};
  el('upload').onclick=()=>el('file').click();
  el('file').onchange=()=>{
    if(!el('file').files.length)return;
    custom=el('file').files[0];el('file').value='';
    kinds.custom='上传照片';options('kind',Object.entries(kinds),'custom');setup();openLab();
  };
  el('run').onclick=compute;
  const view=m=>{
    mode=m;
    for(const b of el('mode').children)b.classList.toggle('on',b.dataset.mode===mode);
    if(lab)refresh();
  };
  view('flat');
  for(const b of el('mode').children)b.onclick=()=>view(b.dataset.mode);
  el('play').onclick=()=>play('global');
  el('reel').onclick=()=>play('reel');
  el('trialPlay').onclick=()=>play('trial');
  el('lane').onchange=()=>switchLane(+el('lane').value);
  el('detail').onchange=inspect;
  el('fit').onchange=inspect;
  const seek=k=>{halt();jump(k)};
  el('home').onclick=()=>seek(0);el('end').onclick=()=>seek(last());
  el('back').onclick=()=>seek(cursor-1);el('next').onclick=()=>seek(cursor+1);
  el('slider').oninput=()=>{const k=+el('slider').value;seek(k)};
  el('locate').onclick=()=>{halt();focusEvent(index)};
  el('later').onclick=()=>{halt();cursor=selected().step+10;refresh()};
  el('event').onchange=()=>{halt();focusEvent(+el('event').value)};
  el('prevEvent').onclick=()=>{halt();focusEvent(index-1)};
  el('nextEvent').onclick=()=>{halt();focusEvent(index+1)};
  el('oldBest').onclick=()=>{halt();trial('oldTrace',oldMin(selected()))};
  el('chosen').onclick=()=>{halt();trial('newTrace',selected().best)};
  for(const b of el('branch').children)b.onclick=()=>{halt();trial(b.dataset.branch,tick)};
  el('trace').onclick=ev=>{
    if(busy||loading)return;
    halt();trial(branch,Math.min(6,Math.max(0,Math.round((ev.offsetX-10)*6/(el('trace').clientWidth-20)))));
  };
  el('curve').onclick=ev=>{
    if(busy||loading)return;
    const chart=el('curve'),width=chart.clientWidth-16;
    const i=Math.round((ev.offsetY-chart.clientHeight+25)/10)+1;
    if(i>0&&i<4){
      const events=lab.events[i].filter(e=>Math.abs(8+width*e.step/last()-ev.offsetX)<=7);
      const e=events.find(t=>t.kind==='move'&&ev.offsetX>=5+width*t.step/last())||events[0];
      if(e)return switchLane(i,e.step,e.kind||'t1');
    }
    seek(Math.round((ev.offsetX-8)*last()/width));
  };
  window.addEventListener('resize',()=>{if(lab)refresh()});
  window.addEventListener('pagehide',e=>{if(!e.persisted)closeLab()});
  el('curve').previousElementSibling.lastElementChild.textContent=methods.slice(1).split('').join('\n');
  openLab();
}

bind();
