'use strict'
const $=id=>document.getElementById(id)
const source=document.createElement('canvas'), methods={growth:'渐进生长',random:'随机起步',reduction:'渐进合并'}
const colors={random:'#266983',growth:'#dc461e',reduction:'#558045'}
let mode='single',lanes=[],step=0,limit=200,zoom=null,busy=false,running=false,timer,dirty=true
const actual=()=>lanes.length?lanes[0].frames.length-1:0
const show=(message,error=false)=>{ $('status').textContent=message;$('status').style.color=error?'#ae290a':'' }
async function post(endpoint,payload){
  const res=await fetch('/api/'+endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})
  const data=await res.json()
  if(!res.ok)throw Error(data.error)
  return data
}
function closeSessions(){
  for(const lane of lanes)post('close',{id:lane.id}).catch(()=>{})
  lanes=[]
}
window.addEventListener('pagehide',()=>{
  for(const lane of lanes)navigator.sendBeacon('/api/close',new Blob([JSON.stringify({id:lane.id})],{type:'application/json'}))
})
function controls(){
  for(const id of ['single','compare','inspect','reset','file'])$(id).disabled=busy||running
  for(const el of $('controls').elements)el.disabled=busy||running
  $('run').disabled=busy&&!running||dirty||actual()>=limit
  $('run').textContent=running?'暂停':actual()?'继续优化':'开始优化'
  $('one').disabled=busy||running||dirty||actual()>=limit
  $('play').disabled=busy||running||!actual()
  $('play').textContent=timer?'暂停回放':'回放'
  $('seek').disabled=busy||running
  for(const id of ['png','svg','html'])$(id).disabled=!lanes.length||busy||running
}
function options(correct=false){
  const multi=mode==='compare',reduce=multi||$('method').value==='reduction'
  $('methodField').hidden=multi
  for(const id of ['startField','ruleField'])$(id).hidden=!reduce
  if(correct&&+$('initial').value<=+$('count').value)$('initial').value=Math.max(240,2*+$('count').value)
}
function stop(){clearInterval(timer);timer=null;controls()}
function drawMesh(ctx,frame,layer){
  frame.f.forEach((face,i)=>{
    ctx.beginPath()
    for(const index of face)ctx.lineTo(...frame.p[index])
    ctx.closePath()
    ctx.fillStyle='rgb('+frame.c[i]+')'
    if(layer!=='photo')ctx.fill()
    ctx.strokeStyle=layer==='photo'?'#ff5a19':layer==='grid'?'#fffc':ctx.fillStyle
    ctx.lineWidth=layer==='photo'?1.1:.72
    ctx.stroke()
  })
}
function paint(canvas,frame){
  const ctx=canvas.getContext('2d'),w=source.width,h=source.height
  const a=canvas.width=Math.ceil(canvas.clientWidth*devicePixelRatio),b=canvas.height=Math.ceil(canvas.clientHeight*devicePixelRatio)
  const s=Math.min(a/w,b/h)*(zoom?2.5:1)
  ctx.setTransform(s,0,0,s,a/2-(zoom?.x??w/2)*s,b/2-(zoom?.y??h/2)*s)
  ctx.beginPath();ctx.rect(0,0,w,h);ctx.clip()
  const layer=$('layer').value
  if(!frame||layer==='photo')ctx.drawImage(source,0,0)
  if(frame){
    drawMesh(ctx,frame,layer)
    if(layer==='error'){
      ctx.globalCompositeOperation='difference';ctx.drawImage(source,0,0)
      const map=ctx.getImageData(0,0,a,b),d=map.data
      for(let i=0;i<d.length;i+=4){
        const e=Math.min(1,Math.hypot(d[i],d[i+1],d[i+2])/180)
        d[i]=18+235*e;d[i+1]=31+174*e*e;d[i+2]=65-32*e
      }
      ctx.putImageData(map,0,0)
    }
  }
  canvas.onclick=e=>{
    const m=ctx.getTransform().inverse(),p=m.transformPoint({x:e.offsetX*a/canvas.clientWidth,y:e.offsetY*b/canvas.clientHeight})
    zoom=zoom?null:{x:p.x,y:p.y};render()
  }
  canvas.ondblclick=()=>{zoom=null;render()}
}
function plot(){
  const g=$('graph').getContext('2d'),max=Math.max(.000001,...lanes.map(l=>Math.max(...l.frames.map(f=>f.loss))))
  g.clearRect(0,0,1100,240)
  g.font='20px monospace';g.fillStyle='#716f65';g.lineWidth=1
  for(let i=0;i<=2;i++){
    g.fillText((max*(2-i)/2).toFixed(4),0,28+i*94)
    g.fillRect(93,21+i*94,998,1)
  }
  g.lineWidth=4
  for(const lane of lanes){
    g.beginPath();g.strokeStyle=colors[lane.name]
    lane.frames.forEach((f,k)=>g.lineTo(93+k*998/limit,209-188*f.loss/max))
    g.stroke()
  }
  g.fillRect(93+step*998/limit,13,2,208)
}
function render(){
  const frames=lanes.map(l=>l.frames[step])
  const figures=[...$('canvases').children]
  if(!figures.length)return
  paint(figures[0].firstElementChild)
  frames.forEach((f,i)=>{
    paint(figures[i+1].firstElementChild,f)
    figures[i+1].querySelector('span').textContent=f.f.length+' 面 · '+f.loss.toFixed(6)+' · '+f.seconds.toFixed(2)+' s'
  })
  $('seek').max=actual();$('seek').value=step
  $('frame').textContent=step+' / '+limit
  plot()
}
function layout(){
  $('canvases').className=lanes.length>1?'multi':''
  $('canvases').replaceChildren();$('lane').replaceChildren()
  ;[null,...lanes].forEach((l,i)=>{
    const fig=document.createElement('figure'),cap=document.createElement('figcaption')
    cap.textContent=l?methods[l.name]:'原图'
    const meta=document.createElement('span')
    if(l){
      $('lane').add(new Option(methods[l.name],i-1))
      cap.style.color=colors[l.name]
    }else meta.textContent=source.width+' × '+source.height
    cap.append(meta);fig.append(document.createElement('canvas'),cap);$('canvases').append(fig)
  })
  render()
}
async function reset(){
  if(busy||running||mode==='inspect')return
  if((mode==='compare'||$('method').value==='reduction')&&+$('initial').value<=+$('count').value){
    show('合并起点必须大于目标面数。请调整后再重置。',true)
    $('initial').focus()
    return
  }
  stop();busy=true;dirty=true;controls()
  show('正在准备本地实验…')
  try{
    const selected=$('sample').value
    const file=selected==='custom'?$('file').files[0]:await (await fetch('site/gallery/'+selected+'.png')).blob()
    const img=await createImageBitmap(file),ratio=Math.min(1,512/Math.max(img.width,img.height))
    source.width=Math.round(img.width*ratio);source.height=Math.round(img.height*ratio)
    const ctx=source.getContext('2d')
    ctx.fillStyle='white';ctx.fillRect(0,0,source.width,source.height);ctx.drawImage(img,0,0,source.width,source.height);img.close()
    const pixels=ctx.getImageData(0,0,source.width,source.height).data
    const bytes=new Uint8Array(source.width*source.height*3)
    for(let i=0,j=0;i<pixels.length;i++)if(i%4!==3)bytes[j++]=pixels[i]
    let binary=''
    for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192))
    closeSessions();zoom=null;step=0;limit=+$('steps').value
    for(const name of mode==='compare'?['random','growth','reduction']:[$('method').value]){
      const payload={width:source.width,height:source.height,rgb:btoa(binary),count:+$('count').value,
        method:name,steps:limit,seed:+$('seed').value,lr:+$('rate').value,t1:$('t1').checked,merge:$('rule').value}
      if(name==='reduction')payload.start=+$('initial').value
      const data=await post('fit/start',payload)
      lanes.push({name,id:data.id,frames:[data.frame]})
    }
    layout();dirty=false;show('就绪 · 点击开始优化')
  }catch(e){closeSessions();$('canvases').replaceChildren();show(e.message,true)}
  finally{busy=false;controls()}
}
async function advance(single=false){
  if(busy||dirty)return
  stop();busy=true;running=!single;controls()
  try{
    do{
      const n=single?1:Math.min(3,limit-actual())
      show('计算中 · '+actual()+' / '+limit)
      const results=await Promise.all(lanes.map(l=>post('fit/advance',{id:l.id,steps:n})))
      results.forEach((r,i)=>lanes[i].frames.push(...r.frames))
      step=actual();render()
      await new Promise(resolve=>requestAnimationFrame(resolve))
    }while(running&&actual()<limit)
    show(actual()===limit?'优化完成 · 拖动时间轴或回放':'已暂停 · 可以继续计算或查看历史')
  }catch(e){dirty=true;show(e.message+' · 请重置实验',true)}
  finally{busy=false;running=false;controls()}
}
function download(blob,ext){
  const link=document.createElement('a')
  link.href=URL.createObjectURL(blob);link.download='poly-fit-'+lanes[+$('lane').value].name+'-'+step+'.'+ext;link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),3000)
}
async function save(ext){
  const lane=lanes[+$('lane').value],frame=lane.frames[step],w=source.width,h=source.height
  if(ext==='png'){
    const canvas=document.createElement('canvas');canvas.width=w;canvas.height=h
    drawMesh(canvas.getContext('2d'),frame,'flat');canvas.toBlob(b=>download(b,ext));return
  }
  if(ext==='svg'){
    let svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 '+w+' '+h+'">'
    frame.f.forEach((r,i)=>svg+='<polygon points="'+r.map(j=>frame.p[j].join(',')).join(' ')+'" fill="rgb('+frame.c[i]+')"/>')
    download(new Blob([svg+'</svg>'],{type:'image/svg+xml'}),ext);return
  }
  const text=await (await fetch('standalone.html')).text()
  download(new Blob([text.replace('/*DATA*/',JSON.stringify({width:w,height:h,frames:lane.frames}))],{type:'text/html'}),ext)
}
for(const ext of ['svg','html','png'])$(ext).onclick=()=>save(ext).catch(e=>show(e.message,true))
function switchMode(next){
  if(busy)return
  stop();mode=next
  for(const key of ['single','compare','inspect'])$(key).classList.toggle('active',mode===key)
  $('heading').textContent=$(mode).textContent
  $('editor').hidden=mode==='inspect';$('inspector').hidden=mode!=='inspect'
  options(true)
  if(mode!=='inspect')reset()
}
for(const key of ['single','compare','inspect'])$(key).onclick=()=>switchMode(key)
$('controls').onsubmit=e=>{e.preventDefault();reset()}
$('controls').oninput=e=>{dirty=true;options(e.target.id==='method');controls();show('参数已改变 · 请应用并重置')}
$('count').onchange=()=>options(true)
$('sample').onchange=reset
$('file').onchange=()=>{
  if(!$('file').files[0])return
  if(!$('sample').querySelector('[value="custom"]'))$('sample').add(new Option('本地图片','custom'))
  $('sample').value='custom';reset()
}
$('run').onclick=()=>{if(running){running=false;controls()}else advance()}
$('one').onclick=()=>advance(true)
$('layer').onchange=render
$('unzoom').onclick=()=>{zoom=null;render()}
$('play').onclick=()=>{
  if(timer)return stop()
  if(step===actual())step=0
  render()
  timer=setInterval(()=>{step++;render();if(step===actual())stop()},60);controls()
}
$('seek').oninput=()=>{stop();step=+$('seek').value;render()}
window.addEventListener('resize',()=>{if(mode!=='inspect')render()})
async function init(){
  busy=true;controls()
  const param=new URLSearchParams(location.search)
  try{
    const data=await (await fetch('site/data/catalog.json')).json()
    if(data.featured){
      const ordered=new Map([...data.items,...(data.examples||[])].map(item=>[item.id,item]))
      data.items=[...data.featured.map(id=>ordered.get(id)),...data.items.filter(item=>!data.featured.includes(item.id))]
    }
    $('sample').replaceChildren()
    for(const item of data.items)$('sample').add(new Option(item.title,item.id))
    if(data.items.some(item=>item.id===param.get('image')))$('sample').value=param.get('image')
  }catch{}
  busy=false;controls()
  switchMode(['compare','inspect'].includes(param.get('mode'))?param.get('mode'):'single')
}
init()
