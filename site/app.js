'use strict'
const $=id=>document.getElementById(id)
const reduced=window.matchMedia('(prefers-reduced-motion: reduce)').matches
const hosted=new URLSearchParams(location.search).get('local')==='1' && location.hostname==='127.0.0.1'
const palette={R:'#187780',G:'#dd441c','M2-240':'#856194'}
const paths=['R','G','M2-240']
const names={R:'Random',G:'Growth','M2-240':'Reduction'}
const cache=new Map()
let data,lead,lookup,collection,subject,photo,frames,hero,fixtures,version=0,step=200,mode='G',layer='flat',budget=30
let zoom=1,center=[.5,.5],heroTimer=0,playTimer=0
function fail(e){
  $('notice').hidden=false
  const rawFile=location.protocol==='file:'&&!window.offlineAssets
  const message=rawFile?'Use preview.cmd or serve the site directory over HTTP.':e.message
  $('notice').textContent=message
  $('playerStatus').textContent=message
}
function asset(file){return window.offlineAssets?.[file]||file}
async function fetchChecked(file){
  const r=await fetch(asset(file)).catch(()=>{throw Error('Could not load '+file)})
  if(!r.ok)throw Error('Could not load '+file)
  return r
}
function activate(id,key){
  for(const b of $(id).querySelectorAll('button')){
    const on=b.dataset.key===key
    b.classList.toggle('active',on);b.setAttribute('aria-pressed',on)
  }
}
function tabs(id,fn){
  for(const btn of $(id).querySelectorAll('button'))btn.onclick=()=>{
    activate(id,btn.dataset.key);fn(btn.dataset.key)
  }
}
function setTime(id,t){
  $(id).value=t;$(id).style.setProperty('--fill',t/2+'%')
}
function traces(id){
  if(!cache.has(id)){
    if(cache.size>2)cache.delete([...cache.keys()].find(k=>k!==lead.id))
    const response=fetchChecked('data/'+id+'.pf').then(r=>{
      const raw=r.body.pipeThrough(new DecompressionStream('gzip'))
      return new Response(raw).json()
    })
    response.catch(()=>cache.delete(id))
    cache.set(id,response)
  }
  return cache.get(id)
}
function draw(canvas,geom,frame,original,style='flat',marked=false,scale=1){
  const {width:w,height:h}=geom
  const ctx=canvas.getContext('2d'),a=canvas.width,b=canvas.height
  ctx.resetTransform();ctx.clearRect(0,0,a,b)
  const left=scale===1?0:Math.min(scale-1,Math.max(0,center[0]*scale-.5))
  const top=scale===1?0:Math.min(scale-1,Math.max(0,center[1]*scale-.5))
  ctx.setTransform(a*scale/w,0,0,b*scale/h,-a*left,-b*top)
  if(!frame||style==='overlay')ctx.drawImage(original,0,0,w,h)
  if(frame){
    const {p,c,f}=frame
    ctx.lineJoin='round'
    for(let i=0;i<f.length;i++){
      ctx.beginPath()
      for(const j of f[i])ctx.lineTo(...p[j])
      ctx.closePath()
      ctx.fillStyle='rgb('+c[i]+')'
      if(style!=='overlay')ctx.fill()
      ctx.lineWidth=style==='flat'||style==='error'?1.05*w/a/scale:1.25/Math.sqrt(scale)
      ctx.strokeStyle=style==='overlay'?'#fa4a18':style==='grid'?'#ffffffe6':ctx.fillStyle
      ctx.stroke()
    }
    if(style==='error'){
      ctx.globalCompositeOperation='difference';ctx.drawImage(original,0,0,w,h)
      ctx.globalCompositeOperation='source-over'
      const map=ctx.getImageData(0,0,a,b),d=map.data
      for(let i=0;i<d.length;i+=4){
        const e=Math.min(1,Math.sqrt(d[i]**2+d[i+1]**2+d[i+2]**2)/180)
        d[i]=18+235*e;d[i+1]=31+174*e*e;d[i+2]=65-32*e
      }
      ctx.putImageData(map,0,0)
    }
  }
  if(marked)for(const line of geom.lines){
    ctx.beginPath();for(const p of line)ctx.lineTo(...p)
    ctx.lineWidth=4/scale;ctx.strokeStyle='#152116aa';ctx.stroke()
    ctx.lineWidth=2/scale;ctx.strokeStyle='#c1ff4e';ctx.stroke()
  }
}
function tile(parent,geom,title,action){
  const fig=document.createElement('figure'),cv=document.createElement('canvas')
  cv.width=geom.width*2;cv.height=geom.height*2
  cv.tabIndex=0;cv.setAttribute('role','button');cv.setAttribute('aria-label',title+' · enlarge')
  const cap=document.createElement('figcaption'),label=document.createElement('b'),meta=document.createElement('span')
  label.textContent=title;meta.className='meta'
  cap.append(label,meta)
  const info=document.createElement('div');info.className='meta metric'
  fig.append(cv,cap,info);$(parent).append(fig)
  cv.onclick=action||(()=>{
    $('detailTitle').textContent=title
    const dst=$('large');dst.width=cv.width;dst.height=cv.height
    dst.getContext('2d').drawImage(cv,0,0);$('detail').showModal()
  })
  cv.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();cv.click()}}
  return {cv,label,meta,info}
}
$('dismiss').onclick=()=>$('detail').close()
$('detail').onclick=e=>{if(e.target===$('detail'))$('detail').close()}
function setDivider(v){
  $('divider').value=v;$('wipe').style.setProperty('--cut',v+'%')
}
$('divider').oninput=()=>setDivider(+$('divider').value)
function heroFrame(t){
  const f=hero?hero[t]:lead.final.G
  draw($('heroMesh'),lead,f)
  $('heroCount').textContent=f.f.length+(f.f.length===1?' face':' faces')
  $('hStep').textContent=t+' / 200';setTime('heroTime',t)
}
function stopHero(){
  clearInterval(heroTimer);heroTimer=0
  $('heroPlay').textContent='▶';$('heroPlay').setAttribute('aria-label','Play growth')
  $('grow').innerHTML='<span class="triangle"></span>Replay growth'
}
async function playHero(restart){
  if(heroTimer){stopHero();return}
  try{
    if(!hero)hero=(await traces(lead.id)).G
    if(heroTimer)return
    let t=restart||+$('heroTime').value===200?0:+$('heroTime').value
    if(restart)setDivider(data.featured?84:16)
    heroFrame(t)
    $('heroPlay').textContent='Ⅱ';$('heroPlay').setAttribute('aria-label','Pause growth')
    $('grow').textContent='Ⅱ   Pause growth'
    heroTimer=setInterval(()=>{heroFrame(++t);if(t>=200)stopHero()},42)
  }catch(e){fail(e)}
}
$('grow').onclick=()=>playHero(true)
$('heroPlay').onclick=()=>playHero(false)
$('heroTime').oninput=async()=>{
  stopHero()
  try{
    if(!hero)hero=(await traces(lead.id)).G
    heroFrame(+$('heroTime').value)
  }catch(e){fail(e)}
}
function gallery(){
  $('galleryTiles').replaceChildren()
  for(const n of [0,30,80,240]){
    const f=n?subject.final[mode+(n===30?'':n)]:null
    const t=tile('galleryTiles',subject,n?n+' faces':'Original')
    draw(t.cv,subject,f,photo)
    t.meta.textContent=f?'MSE '+f.loss.toFixed(5):subject.category
  }
}
tabs('galleryMode',key=>{mode=key;if(subject)gallery()})
let panels=[]
function compare(){
  if(!panels.length)return
  const settings=[null,...paths]
  settings.forEach((name,i)=>{
    const f=name?(frames?frames[name][step]:subject.final[name]):null
    const {cv,meta,info}=panels[i]
    draw(cv,subject,f,photo,layer,$('refs').checked,zoom)
    if(f){
      meta.textContent=f.f.length+(f.f.length===1?' face':' faces')
      info.textContent=f.loss.toFixed(6)+' MSE · '+f.seconds.toFixed(2)+'s'
    }else info.textContent=subject.title
  })
  setTime('time',step);$('at').value=step+' / 200'
  $('phase').textContent=step<=20?'Warm-up':step<=120?'Splits & merges':'Refinement'
  if(frames)plot()
}
function plot(){
  const ctx=$('plot').getContext('2d'),w=1500,h=345
  ctx.clearRect(0,0,w,h)
  const top=Math.max(...paths.map(k=>Math.max(...frames[k].map(f=>f.loss))))*1.03
  const x=t=>110+t*6.72,y=v=>287-260*v/top
  ctx.font='23px monospace';ctx.fillStyle='#686b62'
  for(const fraction of [0,.5,1]){
    const row=y(top*fraction)
    ctx.fillText((fraction*top).toFixed(3),4,row+8)
    ctx.fillStyle='#d4d5cd';ctx.fillRect(110,row,1344,2);ctx.fillStyle='#686b62'
  }
  for(const t of [0,20,60,120,160,200])ctx.fillText(t,x(t)-12,329)
  for(const name of paths){
    ctx.beginPath()
    frames[name].forEach((f,t)=>ctx.lineTo(x(t),y(f.loss)))
    ctx.strokeStyle=palette[name];ctx.lineWidth=5;ctx.stroke()
  }
  ctx.fillStyle='#1c1e16';ctx.fillRect(x(step)-1,7,3,281)
  for(const name of paths){
    ctx.fillStyle=palette[name];ctx.beginPath();ctx.arc(x(step),y(frames[name][step].loss),8,0,7);ctx.fill()
  }
}
function zoomTo(event){
  const rect=event.currentTarget.getBoundingClientRect()
  center=event.detail===0?[.5,.5]:[(event.clientX-rect.left)/rect.width,(event.clientY-rect.top)/rect.height]
  zoom=zoom===1?2.4:1;$('zoom').textContent='Zoom '+zoom+'×';compare()
}
$('zoom').onclick=()=>{center=[.5,.5];zoom=zoom===1?2.4:1;$('zoom').textContent='Zoom '+zoom+'×';compare()}
$('refs').onchange=compare
tabs('layers',key=>{layer=key;compare()})
function pause(){clearInterval(playTimer);playTimer=0;$('play').textContent='▶ Play'}
function seek(t){if(!frames)return;pause();step=Math.max(0,Math.min(200,t));compare()}
$('play').onclick=()=>{
  if(playTimer)return pause()
  if(!frames)return
  if(step===200)step=0
  compare();$('play').textContent='Ⅱ Pause'
  playTimer=setInterval(()=>{step++;compare();if(step===200)pause()},54)
}
$('prev').onclick=()=>seek(step-1);$('next').onclick=()=>seek(step+1)
$('time').oninput=()=>seek(+$('time').value)
for(const button of document.querySelectorAll('[data-t]'))button.onclick=()=>seek(+button.dataset.t)
$('plot').onclick=e=>seek(Math.round((e.offsetX*1500/$('plot').clientWidth-110)/6.72))
function links(){
  for(const a of document.querySelectorAll('.local')){
    if(hosted){
      a.href='../studio.html?mode='+(a.dataset.mode||'single')+'&image='+subject.id
      if(!a.dataset.mode)a.textContent='Open lab ↗'
    }
    else if(!a.dataset.mode)a.textContent='Run locally ↓'
    else a.textContent=a.dataset.mode==='inspect'?'Inspect locally ↓':'Run locally ↓'
  }
  if(hosted)$('entry').innerHTML='<a class="action dark" href="../studio.html?image='+subject.id+'">Open local lab ↗</a>'
}
async function choose(id){
  const token=++version
  pause()
  $('notice').hidden=true
  for(const key of ['play','time','prev','next'])$(key).disabled=true
  $('playerStatus').textContent='Loading measured frames…'
  const current=lookup.get(id)
  if(!collection.some(item=>item.id===id))renderFilm(data.items.includes(current)?'study':'featured')
  const original=id===lead.id?$('heroPhoto'):new Image()
  if(!original.src)original.src=asset('gallery/'+id+'.png')
  try{await original.decode()}
  catch{
    if(version!==token)return
    throw Error('Could not load gallery/'+id+'.png')
  }
  if(version!==token)return
  pause()
  subject=current;photo=original;links()
  $('refs').parentElement.hidden=!current.lines.length
  if(!current.lines.length)$('refs').checked=false
  operations=null;$('subjectEdits').textContent=' · '+subject.title
  $('editPair').replaceChildren();$('choices').replaceChildren()
  if($('eventPanel').open)loadEdits().catch(fail)
  $('subject').textContent=subject.title
  $('subjectSelect').value=subject.id
  $('dimensions').textContent=subject.category+' · '+subject.width+' × '+subject.height+' px'
  activate('film',id)
  frames=null;step=200;zoom=1;$('zoom').textContent='Zoom 1×'
  gallery()
  $('compareTiles').replaceChildren()
  panels=[null,...paths].map(name=>{
    const t=tile('compareTiles',subject,names[name]||'Original',zoomTo)
    if(name)t.label.style.color=palette[name]
    return t
  })
  $('plot').getContext('2d').clearRect(0,0,1500,345)
  compare()
  const animation=await traces(id)
  if(version!==token)return
  frames=animation
  if(id===lead.id)hero=frames.G
  for(const key of ['play','time','prev','next'])$(key).disabled=false
  $('playerStatus').textContent=''
  compare()
}
$('subjectSelect').onchange=()=>choose($('subjectSelect').value).catch(fail)
const label={R:'Random',G:'Growth','M1-80':'M1 · 80 → 30','M1-240':'M1 · 240 → 30','M2-80':'M2 · 80 → 30','M2-240':'M2 · 240 → 30'}
function scores(){
  const all=$('scope').value==='all'
  const base=all?data:data.items.find(i=>i.id===$('scope').value)
  const rows=(base.summary||[]).filter(i=>i.target===budget)
  if(!rows.length)return
  const low=rows.reduce((a,b)=>a.loss<b.loss?a:b)
  const best=rows.reduce((a,b)=>a.coverage>b.coverage?a:b)
  $('scores').replaceChildren()
  for(const r of rows){
    const row=$('scores').insertRow()
    row.innerHTML='<th scope="row">'+label[r.method]+'</th><td class="'+(r===low?'best':'')+'">'+r.loss.toFixed(6)+'<span class="meta">± '+r.loss_sd.toFixed(5)+'</span></td><td class="'+(r===best?'best':'')+'">'+(100*r.coverage).toFixed(1)+'%<span class="meta">± '+(100*r.coverage_sd).toFixed(1)+' pp</span></td><td>'+r.seconds.toFixed(2)+'s</td><td>'+r.failures+' / '+(all?60:5)+'</td>'
  }
  const a=rows.find(r=>r.method==='R'),who=label[low.method]
  $('reading').textContent=who+' has the lowest mean RGB error'+(low===a?'.':', '+(100-100*low.loss/a.loss).toFixed(1)+'% below random initialization. ')+(best===low?' It also covers the most traced boundary points.':' The highest boundary coverage comes from '+label[best.method]+'.')
}
tabs('sizes',key=>{budget=+key;scores()})
$('scope').onchange=scores
$('arch').onclick=async()=>{
  $('scope').value='arch';budget=240;activate('sizes','240');scores()
  mode='G';activate('galleryMode',mode)
  renderFilm('study')
  await choose('arch').catch(fail)
  $('gallery').scrollIntoView()
}
function fixture(){
  const item=fixtures[+$('fixture').value]
  $('synthetic').replaceChildren()
  for(const key of ['truth','R','G']){
    const t=tile('synthetic',item,names[key]||'Known partition')
    draw(t.cv,item,item[key],null)
    t.meta.textContent=item[key].f.length+' faces'
    if(key!=='truth'){
      const m=item.summary[key]
      t.info.textContent='Edge '+(100*m.coverage).toFixed(1)+'% · F1 '+(100*m.adjacency).toFixed(1)+'%'
    }
  }
  $('truthNote').textContent='At the known geometry, refitting only the colors gives MSE '+item.referenceLoss.toFixed(6)+'. Random and growth reach '+item.summary.R.loss.toFixed(6)+' and '+item.summary.G.loss.toFixed(6)+', respectively.'
}
$('fixture').onchange=fixture
function moves(){
  const examples=[
    ['Move','Shared vertices slide to reduce total RGB error.'],
    ['Swap','A short seam changes direction. Two other faces become neighbors.'],
    ['Split','One face gains a cut. Both sides get new mean colors.'],
    ['Merge','An internal seam and its endpoints disappear.']
  ]
  const views=examples.map(([name,text])=>{
    const block=document.createElement('article')
    block.innerHTML='<canvas width="480" height="300" aria-label="'+name+' diagram"></canvas><h3>'+name+'</h3><p>'+text+'</p>'
    document.querySelector('.moves').append(block)
    return block.querySelector('canvas').getContext('2d')
  })
  function frame(now){
    const t=.5-.5*Math.cos(now*.0015)
    const a=[0,0],b=[240,0],c=[240,150],d=[0,150]
    const warm='#f37848',cream='#edddc4',blue='#8db4af',gold='#edaf63'
    views.forEach((ctx,i)=>{
      ctx.setTransform(2,0,0,2,0,0)
      function region(color,...pts){
        ctx.beginPath();for(const p of pts)ctx.lineTo(...p)
        ctx.closePath();ctx.fillStyle=color;ctx.fill();ctx.strokeStyle='#22251f';ctx.lineWidth=1;ctx.stroke()
      }
      function dot([x,y]){
        ctx.fillStyle='#20231d';ctx.beginPath();ctx.arc(x,y,4,0,Math.PI*2);ctx.fill()
      }
      if(!i){
        const p=[67+98*t,54+44*t],q=[118,0],r=[157,150]
        region(cream,a,q,p,d);region(blue,q,b,c,p);region(gold,d,p,r);region(warm,r,p,c);dot(p)
      }else if(i===1){
        const x=Math.max(0,.5-t)*99,y=Math.max(0,t-.5)*79
        const l=[120-x,75-y],r=[120+x,75+y]
        const ring=t<.5?[[a,b,r,l],[b,c,r],[c,d,l,r],[d,a,l]]:[[a,b,l],[b,c,r,l],[c,d,r],[d,a,l,r]]
        ring.forEach((pts,j)=>region([cream,warm,gold,blue][j],...pts));dot(l);dot(r)
      }else{
        const v=i===2?t:1-t,top=[81,0],bot=[139,150]
        if(v<.1){region('#dfa16b',a,b,c,d);return}
        const end=[81+58*Math.min(1,v*1.8),150*Math.min(1,v*1.8)]
        if(v<.56)region('#dfa16b',a,b,c,d)
        else{region(warm,a,top,bot,d);region(cream,top,b,c,bot)}
        ctx.beginPath();ctx.moveTo(...top);ctx.lineTo(...end);ctx.stroke();dot(top);dot(end)
      }
    })
  }
  frame(1540)
  if(reduced)return
  let handle
  function tick(now){frame(now);handle=requestAnimationFrame(tick)}
  new IntersectionObserver(entries=>{
    cancelAnimationFrame(handle)
    if(entries[0].isIntersecting)handle=requestAnimationFrame(tick)
  }).observe(document.querySelector('.moves'))
}
// The film uses the original pictures only when its row enters the viewport.
const filmObserver=new IntersectionObserver(entries=>{
  for(const entry of entries){
    if(!entry.isIntersecting)continue
    const img=entry.target
    filmObserver.unobserve(img)
    img.src=asset(img.dataset.file)
  }
})
function renderFilm(which){
  const front=which==='featured'
  collection=front?data.featured.map(id=>lookup.get(id)):data.items
  activate('sets',which)
  $('collectionNote').textContent=front?'7 AI-generated images · 5 travel photographs':'Benchmark · 12 images with reference lines'
  filmObserver.disconnect()
  $('film').replaceChildren()
  $('subjectSelect').replaceChildren()
  for(const item of collection){
    const btn=document.createElement('button'),img=new Image()
    btn.dataset.key=item.id;btn.title=item.title;img.alt=item.title
    img.dataset.file='gallery/'+item.id+'.png'
    img.width=img.height=96
    img.decoding='async'
    img.onerror=()=>{if(img.isConnected)fail(Error('Could not load '+img.dataset.file))}
    btn.append(img);$('film').append(btn)
    if(item===lead){
      img.fetchPriority='high'
      img.src=asset(img.dataset.file)
    }else{
      img.loading='lazy'
      img.fetchPriority='low'
      filmObserver.observe(img)
    }
    $('subjectSelect').add(new Option(item.title,item.id))
  }
  tabs('film',k=>choose(k).catch(fail))
}
async function init(){
  moves()
  if(window.offlineAssets){
    for(const link of document.querySelectorAll('a[href^="data/"]')){
      const key=link.getAttribute('href')
      link.download=key.split('/').at(-1);link.href=asset(key)
    }
  }
  data=await (await fetchChecked('data/catalog.json')).json()
  lookup=new Map([...data.items,...(data.examples||[])].map(i=>[i.id,i]))
  lead=data.featured?lookup.get(data.featured[0]):data.items[0]
  const opening=asset('gallery/'+lead.id+'.png')
  if($('heroPhoto').getAttribute('src')!==opening)$('heroPhoto').src=opening
  renderFilm(data.featured?'featured':'study')
  $('heroPhoto').alt=lead.title+' · '+lead.category
  if(data.featured){
    $('sets').hidden=false
    tabs('sets',which=>{
      renderFilm(which)
      choose(collection[0].id).catch(fail)
    })
    $('protocol').prepend('These results cover the original 12 study images. ')
    $('featuredCredit').hidden=false
    $('wipe').classList.add('portrait')
    if(lead.category.startsWith('AI-generated'))$('wipe').querySelector('.tags span').textContent='AI source'
    $('film').setAttribute('aria-live','polite')
  }
  for(const item of data.items)$('scope').add(new Option(item.title,item.id))
  heroFrame(200)
  setDivider(data.featured?68:45)
  for(const key of ['heroPlay','heroTime','grow'])$(key).disabled=false
  scores()
  const first=choose(lead.id)
  const recovery=fetchChecked('data/recovery.json').then(r=>r.json()).then(items=>{
    fixtures=items
    fixtures.forEach((f,i)=>$('fixture').add(new Option(f.title,i)))
    fixture()
  })
  await Promise.all([first,recovery])
  if(!reduced && !location.hash && !$('divider').matches(':focus') && scrollY < 100){
    const touched=()=>{clearTimeout(auto);window.removeEventListener('pointerdown',touched)}
    const auto=setTimeout(()=>{if(scrollY<100&&!document.hidden&&!heroTimer)playHero(false)},3600)
    window.addEventListener('pointerdown',touched,{once:true})
    window.addEventListener('keydown',touched,{once:true})
  }
}
// Each event is a transaction, including multiple edits inside one global step.
let operations,editMethod='G',editIndex=0
const lossLabel=n=>(n>0?'+':'')+n.toFixed(8)
function nearSeam(cv,frame,e,highlight,title){
  const {width:w,height:h}=subject
  cv.width=840;cv.height=840
  const ctx=cv.getContext('2d'),[a,b]=e.seam
  const side=Math.min(Math.max(w,h),Math.max(Math.min(w,h)*.29,2*Math.hypot(b[0]-a[0],b[1]-a[1])))
  const left=Math.max(0,Math.min(w-side,(a[0]+b[0]-side)/2))
  const top=Math.max(0,Math.min(h-side,(a[1]+b[1]-side)/2))
  const r=840/side
  const dx=side>w?(side-w)/2:-left,dy=side>h?(side-h)/2:-top
  ctx.setTransform(r,0,0,r,r*dx,r*dy)
  for(const [i,ring] of frame.f.entries()){
    ctx.beginPath()
    for(const v of ring)ctx.lineTo(...frame.p[v])
    ctx.closePath();ctx.fillStyle='rgb('+frame.c[i]+')';ctx.fill()
    ctx.strokeStyle='#ffffffa8';ctx.lineWidth=1.8/r;ctx.stroke()
  }
  if(highlight){
    ctx.beginPath();ctx.moveTo(...a);ctx.lineTo(...b)
    ctx.strokeStyle='#262620';ctx.lineWidth=11/r;ctx.stroke()
    ctx.strokeStyle='#bfff57';ctx.lineWidth=6/r;ctx.stroke()
    for(const [x,y] of e.seam){
      ctx.beginPath();ctx.arc(x,y,9/r,0,Math.PI*2)
      ctx.fillStyle='#bfff57';ctx.fill();ctx.lineWidth=3/r;ctx.strokeStyle='#222';ctx.stroke()
    }
  }
  cv.setAttribute('aria-label',title+' local mesh, enlarge')
}
function localGraph(e){
  const ctx=$('trialPlot').getContext('2d'),loss=e.trials.flat()
  const floor=Math.min(...loss),range=Math.max(1e-15,Math.max(...loss)-floor)
  const x=i=>32+i*122, y=v=>283-250*(v-floor)/range
  ctx.clearRect(0,0,800,350)
  ctx.font='23px monospace';ctx.fillStyle='#646860'
  for(let i=0;i<7;i++){
    ctx.fillText(i,x(i)-6,332);ctx.fillStyle='#dadbd0';ctx.fillRect(x(i),15,2,283);ctx.fillStyle='#646860'
  }
  for(const [i,arr] of e.trials.entries()){
    ctx.beginPath();arr.forEach((v,j)=>ctx.lineTo(x(j),y(v)))
    ctx.strokeStyle=i===e.winner?'#d4411a':'#7e8984'
    ctx.lineWidth=i===e.winner?6:3;ctx.stroke()
  }
  ctx.fillStyle='#d4411a';ctx.beginPath();ctx.arc(x(e.best),y(e.trials[e.winner][e.best]),10,0,7);ctx.fill()
}
function showEdit(index){
  if(!operations)return
  const list=operations[editMethod],g=editMethod==='G'
  editIndex=Math.max(0,Math.min(index,list.length-1))
  const e=list[editIndex]
  $('editTime').max=list.length;$('editTime').value=editIndex+1
  $('editTime').style.setProperty('--fill',100*editIndex/(list.length-1)+'%')
  $('editIndex').value=(editIndex+1)+' / '+list.length+' · Step '+e.step
  $('editPair').replaceChildren()
  for(const side of ['before','after']){
    const f=e[side],title=side==='before'?'Before':'After'
    const pane=tile('editPair',subject,title)
    nearSeam(pane.cv,f,e,side===(g?'after':'before'),title)
    pane.meta.textContent=f.f.length+(f.f.length===1?' face':' faces')
    pane.info.textContent='MSE '+f.loss.toFixed(8)
  }
  $('editHeading').textContent=(g?'Split ':'Merge ')+(editIndex+1)
  $('delta').textContent='ΔMSE '+lossLabel(e.after.loss-e.before.loss)+' · '+(e.after.loss>e.before.loss?'increased':e.after.loss===e.before.loss?'unchanged':'decreased')
  localGraph(e)
  $('choices').replaceChildren()
  for(const [i,row] of e.trials.entries()){
    const item=document.createElement('div')
    item.className='meta'+(i===e.winner?' best':'')
    item.textContent=(i===e.winner?'✓ ':'  ')+(i+1)+' · '+row[0].toFixed(8)+' → '+Math.min(...row).toFixed(8)
    $('choices').append(item)
  }
  const note=document.createElement('p')
  note.textContent='Direct → best RGB error. Candidate '+(e.winner+1)+' won at local step '+e.best+' of 6.'
  $('choices').append(note)
  $('locate').disabled=!list.some(changedWinner)
}
function changedWinner(e){
  return e.trials[e.winner][0]>Math.min(...e.trials.map(t=>t[0]))+1e-13
}
async function loadEdits(){
  const id=subject.id
  $('subjectEdits').textContent=' · Loading…'
  const stream=await fetchChecked('data/'+id+'-edits.pf')
  const events=await new Response(stream.body.pipeThrough(new DecompressionStream('gzip'))).json()
  if(id!==subject.id)return
  operations=events
  $('subjectEdits').textContent=' · '+subject.title
  showEdit(0)
}
$('eventPanel').ontoggle=()=>{if($('eventPanel').open&&subject&&!operations)loadEdits().catch(fail)}
tabs('editMethod',key=>{editMethod=key;showEdit(0)})
$('editTime').oninput=()=>showEdit(+$('editTime').value-1)
$('backEdit').onclick=()=>showEdit(editIndex-1)
$('forwardEdit').onclick=()=>showEdit(editIndex+1)
$('locate').onclick=()=>{
  if(!operations)return
  const list=operations[editMethod]
  for(let j=1;j<=list.length;j++){
    const next=(editIndex+j)%list.length
    if(changedWinner(list[next]))return showEdit(next)
  }
}
$('sync').onclick=()=>{
  if(!operations||!frames)return
  seek(operations[editMethod][editIndex].step)
  $('compareTiles').scrollIntoView()
}
init().catch(fail)
