import {sourceCanvas,encode} from './record.js'
import {inspectMesh} from './inspect.js'
import {MergeBook,trial,deltaHits} from './merge.js'

{
const $=id=>document.getElementById(id),num=id=>+$(id).value
const offline=$('data')&&JSON.parse($('data').textContent)
const code=['R','G','M1-80','M1-240','M2-80','M2-240']
const labels=['随机 30','生长 1 → 30','M1 · 80 → 30','M1 · 240 → 30','M2 · 80 → 30','M2 · 240 → 30']
const fmt=x=>x.toFixed(7),pct=x=>(100*x).toFixed(1)+'%'
const diff=x=>(x>0?'+':'')+(Math.abs(x)<1e-6?x.toExponential(2):x.toFixed(7))
const warn=s=>{$('warning').hidden=!s;$('warning').textContent=s}
const swatch=(c,s)=>'<span class="dot" style="background:'+c+'"></span>'+s
const colors=['#a9b4b7','#469fff','#ff5863','#28ed9b']
const key=swatch(colors[3],'保留')+swatch(colors[2],'丢失')+swatch(colors[1],'新增')+swatch(colors[0],'均未命中')
const opt=(v,s)=>new Option(s,v)
const cols=values=>'<tr>'+values.map(x=>'<td>'+x+'</td>').join('')+'</tr>'
let lab,view,file,t=0,r=0,choice=0,loading=false,busy=false,running=false,timer,animation=''
const last=()=>lab.frames.length-1
const book=()=>lab.books[num('lane')]
const rounds=()=>book().events
const current=()=>rounds()[r]
const preview=(id,label)=>'<article><h4 id="'+id+'Title">'+label+'</h4><canvas id="'+id+'"></canvas><p id="'+id+'Note"></p></article>'
$('panels').innerHTML=[0,2,3,1,4,5].map(i=>'<article class="'+(i<2?'control':i<4?'m1':'m2')+'"><h3>'+labels[i]+'<small id="count'+i+'"></small><strong id="score'+i+'"></strong></h3><canvas id="panel'+i+'"></canvas><div class="score" id="info'+i+'"></div></article>').join('')
$('sequence').innerHTML=preview('map','原图位置')+['合并前','直接合并','局部试探','实际采纳'].map((s,i)=>preview('part'+i,'0'+(i+1)+'　'+s)).join('')
$('deltaKey').innerHTML=$('lifeKey').innerHTML=key
$('path').replaceChildren(...labels.map((l,i)=>opt(i,l)))
$('path').value='5'

function unpack(s){
  const raw=atob(s),bytes=new Uint8Array(raw.length)
  for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i)
  return bytes
}
async function post(route,params){
  const response=await fetch('/api/'+route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(params)})
  const message=await response.json()
  if(!response.ok)throw new Error(message.error||'请求失败')
  return message
}
async function picture(kind){
  if(kind==='bands')return {}
  const blob=kind==='custom'?file:await (await fetch('/api/sample')).blob()
  if(!blob)throw new Error('请先选择图片')
  const img=await createImageBitmap(blob)
  const s=Math.min(1,512/Math.max(img.width,img.height))
  const c=document.createElement('canvas'),ctx=c.getContext('2d')
  const width=c.width=Math.round(img.width*s),height=c.height=Math.round(img.height*s)
  if(Math.min(width,height)<2){img.close();throw new Error('图片过窄')}
  ctx.fillStyle='white';ctx.fillRect(0,0,width,height)
  ctx.imageSmoothingQuality='high';ctx.drawImage(img,0,0,width,height);img.close()
  const pixels=ctx.getImageData(0,0,width,height).data,data=new Uint8Array(width*height*3)
  for(let j=0,i=0;i<pixels.length;i+=4)for(let k=0;k<3;k++)data[j++]=pixels[i+k]
  return {width,height,rgb:encode(data)}
}


async function getRun(kind,seed){
  if(!offline)return post('reduce/start',{kind,seed,...await picture(kind)})
  const stream=new Blob([unpack($('case'+seed).textContent)]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Response(stream).json()
}

// Formal frames are step ends. Each book independently stores every within-step state.
function append(rows){
  for(const row of rows){
    for(const [i,f] of row.entries()){
      const n=f.count*2+2,data=new Float64Array(unpack(f.data).buffer)
      delete f.data
      if(data.length!==n*2+f.count*3)throw Error('回放数据长度不符')
      f.points=Array.from({length:n},(_,j)=>data.subarray(j*2,j*2+2))
      f.colors=Array.from({length:f.count},(_,j)=>data.subarray(2*n+3*j,2*n+3*j+3))
      lab.books[i].append(f)
    }
    lab.frames.push(row)
  }
}
function controls(){
  const locked=busy||loading
  for(const id of ['kind','seed','file'])$(id).disabled=locked
  $('run').disabled=!lab||loading||busy&&!running||last()>=200
  $('run').textContent=running?'暂停计算':!lab||!last()?'开始计算':last()===200?'已完成':'继续计算'
  $('status').textContent=loading?'载入中…':!lab?'未载入':(offline?'离线回放':'本机实验')+'　'+lab.width+' × '+lab.height+'　·　'+(running?'计算中 ':'')+last()+' / 200 步'
  if(!lab)return
  for(const id of ['play','timeline','which','prev','next','cycle','trialPlay','lost','gained','most','jump'])$(id).disabled=locked
  for(const [id,k] of [['warm',20],['target',120],['final',200]]){
    $(id).disabled=locked||last()<k
    $(id).classList.toggle('active',t===k)
  }
  $('play').disabled ||= !last()
  $('next').disabled ||= r+1>=rounds().length
  $('prev').disabled ||= r===0
  $('cycle').disabled ||= !rounds().length
  $('play').textContent=animation==='all'?'暂停回放':'播放全程'
  $('cycle').textContent=animation==='merge'?'暂停连看':'连续播放'
  $('trialPlay').textContent=animation==='trial'?'暂停试探':'播放试探'
}
function stop(){
  animation='';clearTimeout(timer);controls()
}
async function load(){
  if(loading||busy)return
  stop();warn('')
  const kind=$('kind').value,seed=num('seed')
  $('fileBox').hidden=kind!=='custom'
  loading=true;controls();$('lab').inert=true
  try{
    if(lab?.id)await post('close',{id:lab.id}).catch(()=>{})
    lab=null;$('lab').hidden=true
    if(kind==='custom'&&!file)return
    const run=await getRun(kind,seed)
    lab={...run,kind,seed,frames:[],books:run.faces.map(f=>new MergeBook(f)),input:sourceCanvas(run)}
    view=inspectMesh(lab)
    lab.ref=lab.refs?view.sample(lab.refs):[]
    append(run.frames)
    const area=$('region').value
    $('region').replaceChildren(opt('all','整张图'))
    if(lab.refs){
      $('region').add(opt('face','脸部放大'))
      lab.refs.forEach((a,j)=>$('region').add(opt(j,a.name)))
      $('region').value=area||'face'
    }
    for(const id of ['tol','legend','marks','changes','deltaKey','search'])$(id).hidden=!lab.refs
    for(const item of $('zoom').options)item.disabled=!lab.refs&&['face','change'].includes(item.value)
    if(!lab.refs){$('base').value='grid';$('zoom').value='local'}
    $('lab').hidden=false
    t=last();r=choice=0
    refresh(true)
  }catch(e){warn(e.message);lab=null;$('lab').hidden=true;console.error(e)}
  finally{loading=false;$('lab').inert=false;controls()}
}
async function compute(){
  if(running){running=false;controls();return}
  stop();warn('');running=busy=true;controls()
  try{
    while(running&&last()<200){
      const res=await post('reduce/advance',{id:lab.id,steps:Math.min(2,200-last())})
      append(res.frames);t=last()
      r=Math.max(0,rounds().length-1)
      refresh();controls()
    }
  }catch(e){warn(e.message+'。可回看已接收的帧，或换条件重新开始。')}
  finally{busy=running=false;controls()}
}

function marks(f,tol=2){
  const id='samples'+tol
  return f[id]??=view.measure(f,lab.ref,tol)
}
function ink(ctx,s,pts,baseline){
  for(const [j,p] of pts.entries()){
    const status=baseline?2*baseline[j].hit+Number(p.hit):p.hit?3:0
    ctx.beginPath();ctx.arc(p.x,p.y,s*(status?2.7:2.15),0,Math.PI*2)
    ctx.lineWidth=s*.95;ctx.strokeStyle='#142326';ctx.stroke()
    ctx.fillStyle=colors[status];ctx.fill()
  }
}
const faceBox=()=>[88,127,192,203]
const portraitBox=()=>[45,127,278,203]
function compare(){
  const row=lab.frames[t],same=row.every(f=>f.count===30)
  const region=$('region').value,area=lab.refs?.[region],tol=num('tol')
  const box=area?view.bounds(area.lines.flat(),13,1.3):region==='face'?portraitBox():view.full()
  const change=$('marks').value==='delta'&&t>=20
  $('same').textContent=(same?'六组均为 30 面':t<120?'面数不同 · 观察过程':'部分组未达标')+' · 种子 '+lab.seed
  $('step').textContent='第 '+t+' / 200 步';$('timeline').value=t
  $('key').innerHTML=change?'相对第 20 步　'+key:swatch(colors[3],'命中')+swatch(colors[0],'未命中')
  $('key').hidden=$('marks').value==='none'
  $('rule').textContent='内边亮度差 ≥ 0.08　·　距离 ≤ '+tol+' px　·　方向差 ≤ 20°'
  row.forEach((f,i)=>{
    const {ctx,unit}=view.paint('panel'+i,f,box,$('base').value,550)
    const points=frame=>area?marks(frame,tol).filter(s=>s.id===+region):marks(frame,tol)
    const pts=points(f),base=change?points(lab.frames[20][i]):null
    if($('marks').value!=='none')ink(ctx,unit,pts,base)
    const hits=pts.filter(p=>p.hit).length
    $('score'+i).textContent=pts.length?pct(hits/pts.length):f.count+' 面'
    $('count'+i).textContent=pts.length?f.count+' 面':''
    const info=[f.count+' 面','MSE '+fmt(f.loss),'自由度 '+f.dof,f.seconds.toFixed(2)+' s']
    if(pts.length){
      info[0]=hits+' / '+pts.length+' 点'
      if(change){
        const [held,lost,gained]=deltaHits(base,pts)
        info[0]=held+' 留 · '+lost+' 失 · '+gained+' 新'
      }
    }
    $('info'+i).innerHTML=info.map(x=>'<span>'+x+'</span>').join('')
  })
}

// Each bar compares the committed candidate with this event's own starting mesh.
function counters(item){
  return item.e.change??=deltaHits(marks(item.before),marks(item.after))
}
function strip(){
  if(!lab.refs)return
  const c=$('strip'),ctx=c.getContext('2d'),records=rounds(),w=c.width/records.length
  const peak=Math.max(1,...records.flatMap(e=>counters(e).slice(1)))
  ctx.fillStyle='#f1f6f4';ctx.fillRect(0,0,c.width,c.height)
  ctx.fillStyle='#c6d8d0';ctx.fillRect(0,54,c.width,2)
  records.forEach((item,i)=>{
    const [,lost,gained]=counters(item),x=i*w
    if(i===r){ctx.fillStyle='#ffdf83';ctx.fillRect(x,0,w,110)}
    ctx.fillStyle=colors[1];ctx.fillRect(x,54,w*.92,-50*gained/peak)
    ctx.fillStyle=colors[2];ctx.fillRect(x,56,w*.92,50*lost/peak)
  })
  $('barNote').textContent='种子 '+lab.seed+'　·　每列一次合并，点击跳转。蓝柱向上为新增，红柱向下为丢失，黄色为当前。最高柱 '+peak+' 点。'
}
function frameOutline(id,f,box,a,before,reference,mode){
  const {ctx,unit}=view.paint(id,f,box,mode,530,1)
  const ids=a.ids.map(i=>before?i:i-(i>a.src[1]))
  for(let j=0;j<ids.length;j++){
    if(!before&&j===1)continue
    const ring=f.faces[ids[j]].map(v=>f.points[v])
    if(j>=2)ctx.setLineDash([5*unit,5*unit])
    view.outline(ctx,ring,j<2?'#ffe484':'#f7f4d8',unit*(j<2?1.9:1.12),true)
    ctx.setLineDash([])
  }
  if(before){
    const edge=a.uv.map(v=>f.points[v])
    view.outline(ctx,edge,'#ff782a',unit*4.2)
    for(const [x,y] of edge){
      ctx.beginPath();ctx.arc(x,y,5*unit,0,Math.PI*2)
      ctx.strokeStyle='#452d22';ctx.lineWidth=2*unit;ctx.stroke()
      ctx.fillStyle='#ff782a';ctx.fill()
    }
  }
  const pts=marks(f)
  ink(ctx,unit,pts,reference)
  const change=reference?deltaHits(reference,pts):null
  const line=!pts.length?'':!change?'命中 '+pts.filter(p=>p.hit).length+' 点':
             '留 '+change[0]+'　失 '+change[1]+'　新 '+change[2]
  $(id+'Note').innerHTML=line+(line?'<br>':'')+'MSE '+fmt(f.loss)
}
function curve(a,k){
  const c=$('curve'),ctx=c.getContext('2d'),values=a.trace.map(s=>s.loss)
  const hi=Math.max(...values),span=hi-Math.min(...values)||1
  const coords=values.map((v,i)=>[24+132*i,20+(hi-v)/span*98])
  ctx.clearRect(0,0,c.width,c.height);view.stroke(ctx,coords,'#287674',4)
  coords.forEach(([x,y],j)=>{
    ctx.beginPath();ctx.arc(x,y,j===k?11:7,0,Math.PI*2)
    ctx.fillStyle=j===a.best?'#e78232':'#287674';ctx.fill()
    if(j===k){ctx.strokeStyle='#1d3332';ctx.lineWidth=3;ctx.stroke()}
  })
  $('trialLabel').textContent='第 '+k+' / 6 步'
  $('trialNote').textContent='本候选 MSE '+fmt(values[k])+'　·　橙点为最优步 '+a.best+'　·　纵轴随候选缩放'
}
// Test the same distance and direction again with the contrast filter lifted.
function explain(item){
  if(!lab.refs)return
  const {before,after}=item,old=marks(before),now=marks(after)
  const lost=old.filter((p,j)=>p.hit&&!now[j].hit)
  const all={...after,visible:after.edges.filter(e=>e.j>=0)}
  const dim=lost.length?view.measure(all,lost,2).filter(p=>p.hit).length:0
  const cells=lab.refs.map((region,i)=>{
    const keep=p=>p.id===i
    const [held,missing,newCount]=deltaHits(old.filter(keep),now.filter(keep))
    return '<span><b>'+region.name+'</b>　'+held+' 留　'+missing+' 失　'+newCount+' 新</span>'
  })
  $('breakdown').innerHTML=cells.join('')
  $('missing').textContent=lost.length?'丢失的 '+lost.length+' 点中，'+(lost.length-dim)+' 点没有内边同时满足距离和方向，'+dim+' 点仍有匹配内边但亮度差低于 0.08。':old.some(p=>p.hit)?'这次合并保留了全部已命中的参考点。':'合并前没有命中的参考点。'
}
function inspect(){
  const item=current()
  if(!item?.a)return
  const {before,after,e,a}=item,b=e.attempts[choice],k=num('tick')
  const direct=trial(before,b,0),temp=trial(before,b,k),ref=marks(before),result=marks(after)
  const edges=a.uv.map(i=>before.points[i])
  const selected=new Set([...a.src,...b.src])
  const area=[...selected].flatMap(i=>before.faces[i].map(v=>before.points[v]))
  const changes=ref.filter((p,j)=>p.hit!==result[j].hit).map(p=>[p.x,p.y])
  const local=view.bounds([...area,...changes],12,1)
  const box={local,change:changes.length?view.bounds(changes,25,1):local,full:view.full(),face:faceBox()}[$('zoom').value]
  const mode=$('under').value
  const {ctx,unit}=view.paint('map',before,view.full(),'image',400)
  const [x,y,w,h]=box
  ctx.strokeStyle='#fff194';ctx.lineWidth=unit*3;ctx.strokeRect(x,y,w,h)
  view.outline(ctx,edges,'#ff782a',unit*4)
  ink(ctx,unit,result,ref)
  $('mapNote').textContent=lab.refs?'全图 · 实际去留':'全图 · 采纳位置'
  $('part0Title').textContent=choice===e.winner?'01　合并前':'01　合并前 · 候选 '+(choice+1)
  $('part1Title').textContent='02　直接合并 · 候选 '+(choice+1)
  $('part2Title').textContent=b.trace.length>1?'03　试探第 '+k+' 步':'03　合并后原图叠边'
  $('part3Title').textContent='04　采纳 · 候选 '+(e.winner+1)
  frameOutline('part0',before,box,b,true,null,mode)
  frameOutline('part1',direct,box,b,false,ref,mode)
  frameOutline('part2',temp,box,b,false,ref,b.trace.length>1?mode:'visible')
  frameOutline('part3',after,box,a,false,ref,mode)
  const [held,lost,gained]=counters(item)
  const effect=lab.refs?'　·　保留 '+held+'，丢失 '+lost+'，新增 '+gained:''
  $('decision').textContent=before.count+' → '+after.count+' 面'+effect+'　·　ΔMSE '+diff(after.loss-before.loss)
  $('trial').hidden=b.trace.length===1
  if(b.trace.length>1)curve(b,k)
}
function choose(index){
  choice=index
  const {e,before}=current()
  $('choices').innerHTML=e.attempts.map((a,i)=>'<tr class="'+(i===index?'selected':'')+'"><td><button data-choice="'+i+'">查看 '+(i+1)+'</button></td><td>'+a.src.join(' + ')+'</td><td>'+diff(a.trace[0].loss-before.loss)+'</td><td>'+a.best+'</td><td>'+diff(a.trace[a.best].loss-before.loss)+'</td><td>'+(i===e.winner?'采纳':'未选')+'</td></tr>').join('')
  $('tick').value=e.attempts[index].best
  inspect()
}
function showEvent(index,link=true){
  r=index
  const item=current()
  $('empty').hidden=!!item;$('event').hidden=!item
  $('roundTitle').textContent=item?'第 '+item.e.step+' 步 · 步内第 '+item.order+' 次':''
  if(!item){controls();return}
  $('which').max=rounds().length-1;$('which').value=r
  $('position').textContent='第 '+(r+1)+' / '+rounds().length+' 次'
  for(const id of ['sequence','trials','deltaKey'])$(id).hidden=!item.a||id==='deltaKey'&&!lab.refs
  $('explanation').hidden=!item.a||!lab.refs
  if(item.a){choose(item.e.winner);explain(item)}
  else $('decision').textContent='本次未合并 · '+item.e.reason
  strip()
  if(link){t=item.e.step;compare();historyMap()}
  controls()
}
function findEvent(mode){
  const list=rounds(),field=mode==='gained'?2:1
  const best=list.reduce((a,b)=>counters(a)[field]>=counters(b)[field]?a:b)
  if(!counters(best)[field]){$('barNote').textContent='本路径目前没有对应的命中变化。';return}
  const event=mode==='most'?best:[...list.slice(r+1),...list.slice(0,r+1)].find(x=>counters(x)[field])
  $('zoom').value='change';showEvent(event.index)
}

// A column is a complete global step. Frame sorting never depends on shadow scores.
function historyMap(){
  $('life').hidden=!lab.refs||last()<20
  if($('life').hidden)return
  const i=num('path'),c=$('history'),ctx=c.getContext('2d'),ref=marks(lab.frames[20][i])
  const H=510,x=136,y=20,w=2170/181,h=H/ref.length
  ctx.fillStyle='#f4f7f4';ctx.fillRect(0,0,c.width,c.height)
  ctx.fillStyle='#e3eae6';ctx.fillRect(x,y,2170,H)
  for(let k=20;k<=last();k++){
    const pts=marks(lab.frames[k][i])
    for(let j=0;j<pts.length;j++){
      const key=2*ref[j].hit+Number(pts[j].hit)
      ctx.fillStyle=['#344846','#469fff','#ff6870','#28df9f'][key]
      ctx.fillRect(Math.round(x+(k-20)*w),Math.round(y+j*h),Math.ceil(w),Math.round(y+(j+1)*h)-Math.round(y+j*h))
    }
  }
  ctx.fillStyle='#314742';ctx.font='600 28px "Microsoft YaHei",sans-serif'
  for(const [j,region] of lab.refs.entries()){
    const group=ref.filter(p=>p.id===j),top=y+ref.indexOf(group[0])*h
    ctx.fillText(region.name,24,top+group.length*h/2+9)
    ctx.fillStyle='#f4f7f4';ctx.fillRect(x,top-1,2170,2);ctx.fillStyle='#314742'
  }
  for(const k of [20,40,60,80,100,120,140,160,180,200]){
    const left=x+(k-20)*w
    ctx.fillText(k,left-23,575)
    if(k===120){ctx.fillStyle='#ffffffac';ctx.fillRect(left,y,2,H);ctx.fillStyle='#314742'}
  }
  if(t>=20){ctx.strokeStyle='#ffdf64';ctx.lineWidth=4;ctx.strokeRect(x+(t-20)*w,y-3,w,H+6)}
  $('lifeKey').innerHTML=key.replace(colors[0],'#344846')
  $('readout').textContent=''
  $('lifeLabel').textContent=labels[i]+' · 对照第 20 步'
  if(t<20){$('retention').textContent='第 20 步起统计';return}
  const [held,lost,gained]=deltaHits(ref,marks(lab.frames[t][i]))
  $('retention').textContent='第 '+t+' 步　保留 '+held+' / '+(held+lost)+'　'+(held+lost?pct(held/(held+lost)):'无初始命中')+'　·　新增 '+gained
}

function treeMenu(){
  const roots=book().roots
  $('treePath').textContent=labels[num('lane')]
  $('face').replaceChildren(...roots.map((n,i)=>opt(i,'面 '+i+' · '+n.leaves.length+' 个来源')))
  $('face').value=roots.indexOf(roots.reduce((a,b)=>a.leaves.length>=b.leaves.length?a:b))
  tree()
}
function tree(){
  const index=num('face'),root=book().roots[index],path=num('lane')
  const paint=(id,f,ids)=>{
    const {ctx,unit}=view.paint(id,f,view.full(),'grid',480)
    for(const i of ids){
      const ring=f.faces[i].map(v=>f.points[v])
      view.outline(ctx,ring,'#ffe27a',2.2*unit,true)
      ctx.fillStyle='#ffbd3542';ctx.fill()
    }
  }
  paint('seedMap',lab.frames[0][path],root.leaves)
  paint('endMap',lab.frames.at(-1)[path],[index])
  $('endTitle').textContent='第 '+last()+' 步 · 面 '+index
  $('ancestor').textContent=root.leaves.length+' 个初始面　/　'+(root.leaves.length-1)+' 次合并'
  function branch(node){
    if(!node.children)return '<small>初始面 '+node.leaves[0]+'</small>'
    const event=rounds()[node.index]
    return '<button data-round="'+node.index+'">↗ #'+(node.index+1)+' · 第 '+event.e.step+' 步 · Δ '+diff(event.after.loss-event.before.loss)+'</button><ul>'+node.children.map(c=>'<li>'+branch(c)+'</li>').join('')+'</ul>'
  }
  $('tree').innerHTML=branch(root)
}

function stats(){
  const budget=Math.min(...lab.frames.at(-1).map(f=>f.seconds))
  $('budgetLabel').textContent='种子 '+lab.seed+' · '+budget.toFixed(3)+' 秒预算'
  $('budget').innerHTML=code.map((name,i)=>{
    const k=lab.frames.findLastIndex(row=>row[i].seconds<=budget),f=lab.frames[k]?.[i]
    if(!f)return cols([name,'未初始化','—','—','—','—'])
    const hits=lab.refs?pct(marks(f).filter(p=>p.hit).length/lab.ref.length):'—'
    return cols([name,k,f.count,fmt(f.loss),hits,f.seconds.toFixed(3)+' s'])
  }).join('')
  $('aggregate').hidden=!offline
  if(!offline)return
  const group=offline.scores.filter(x=>x.phase===$('phase').value&&x.reached&&($('scope').value==='all'||x.seed===lab.seed))
  $('sample').textContent='30 面 · '+group.length+' 条轨迹'
  const mean=(rows,key)=>{
    const values=rows.map(x=>x[key]).filter(Number.isFinite)
    return values.reduce((a,b)=>a+b,0)/values.length
  }
  const rows=code.map(name=>group.filter(x=>x.method===name))
  const best=Math.max(...rows.filter(x=>x.length).map(row=>mean(row,'hit2')))
  $('numbers').innerHTML=rows.map((data,j)=>{
    if(!data.length)return '<tr><td>'+code[j]+'</td><td colspan="11">未达标</td></tr>'
    const cell=(key,fn=pct)=>Number.isFinite(mean(data,key))?fn(mean(data,key)):'—'
    const line=cols([code[j],cell('hit2'),cell('hit4'),cell('distance',v=>v.toFixed(2)+' px'),
      ...['eye','nose','cheek','jaw'].map(x=>cell(x+'_hit2')),cell('retention'),
      cell('dof',v=>v.toFixed(1)),cell('mse',fmt),cell('seconds',v=>v.toFixed(2)+' s')])
    return mean(data,'hit2')===best?line.replace('</td><td>','</td><td class="peak">'):line
  }).join('')
}
function refresh(initial=false){
  $('timeline').max=last()
  if(initial&&lab.refs&&rounds().length){
    r=rounds().reduce((a,b)=>counters(a)[1]>=counters(b)[1]?a:b).index
  }
  compare();showEvent(r,false);historyMap();treeMenu();stats()
}
function go(step){
  t=step
  const index=rounds().findLastIndex(x=>x.e.step<=step)
  if(index>=0&&index!==r)showEvent(index,false)
  compare();historyMap();controls()
}
function animate(mode){
  if(mode===animation){stop();return}
  stop();animation=mode
  const loop=()=>{
    if(mode==='all')go(t>=last()?0:t+1)
    if(mode==='merge')showEvent((r+1)%rounds().length)
    if(mode==='trial'){$('tick').value=(num('tick')+1)%7;inspect()}
    if(mode==='all'&&t===last()||mode==='merge'&&r===rounds().length-1||mode==='trial'&&num('tick')===6){
      stop();return
    }
    timer=setTimeout(loop,mode==='all'?100:mode==='merge'?570:470)
  }
  if(mode==='trial')$('tick').value=6
  controls();loop()
}

if(offline){
  $('kindBox').hidden=true
  $('seed').replaceChildren(...offline.seeds.map(s=>opt(s,s)))
  $('foot').textContent=' 内含原图与全部轨迹，可离线浏览。'
}else{
  const s=document.createElement('input')
  Object.assign(s,{type:'number',id:'seed',min:0,max:4294967295,value:42});s.style.width='110px'
  $('seed').replaceWith(s);$('run').hidden=false
  if(!location.search.includes('portrait'))$('kind').value='bands'
  $('foot').textContent=' 刷新或切换条件会清除本次实时记录。'
  window.addEventListener('pagehide',()=>{
    if(lab?.id)fetch('/api/close',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({id:lab.id})}).catch(()=>{})
  })
}
for(const key of ['kind','seed'])$(key).onchange=load
$('file').onchange=()=>{file=$('file').files[0];load()}
$('run').onclick=compute
for(const id of ['base','marks','tol','region'])$(id).onchange=compare
for(const id of ['phase','scope'])$(id).onchange=stats
for(const [id,mode] of [['play','all'],['cycle','merge'],['trialPlay','trial']])$(id).onclick=()=>animate(mode)
for(const [id,step] of [['warm',20],['target',120],['final',200]])$(id).onclick=()=>{stop();go(step)}
$('timeline').oninput=()=>{stop();go(num('timeline'))}
$('lane').onchange=()=>{
  stop();$('path').value=$('lane').value
  showEvent(0,false);treeMenu();historyMap()
}
$('prev').onclick=()=>{stop();showEvent(r-1)}
$('next').onclick=()=>{stop();showEvent(r+1)}
$('which').oninput=()=>{stop();showEvent(num('which'))}
$('strip').onclick=e=>{stop();showEvent(Math.min(rounds().length-1,Math.floor(e.offsetX/$('strip').clientWidth*rounds().length)))}
for(const id of ['most','lost','gained'])$(id).onclick=()=>{stop();findEvent(id)}
$('jump').onclick=()=>{stop();t=current().e.step;compare();historyMap();controls();$('compare').scrollIntoView()}
$('choices').onclick=e=>{if(e.target.dataset.choice!=null){stop();choose(+e.target.dataset.choice)}}
$('tick').oninput=()=>{stop();inspect()}
for(const id of ['zoom','under'])$(id).onchange=inspect
$('path').onchange=historyMap
$('sync').onclick=()=>{$('path').value=$('lane').value;historyMap()}
function chartStep(e){
  return Math.max(20,Math.min(last(),20+Math.floor((e.offsetX/$('history').clientWidth*2340-136)/2170*181)))
}
$('history').onmousemove=e=>{
  const k=chartStep(e),i=num('path'),j=Math.floor((e.offsetY/$('history').clientHeight*598-20)/510*lab.ref.length)
  const p=marks(lab.frames[k][i])[j]
  $('readout').textContent=p?'第 '+k+' 步 · '+lab.refs[p.id].name+' · 点 '+j+'　'+(p.hit?'命中':'未命中')+'　最近可见边 '+p.dist.toFixed(2)+' px':''
}
$('history').onclick=e=>{stop();go(chartStep(e));$('compare').scrollIntoView()}
$('face').onchange=tree
$('endMap').onclick=e=>{
  const c=$('endMap'),f=lab.frames.at(-1)[num('lane')],s=Math.min(c.clientWidth/lab.width,c.clientHeight/lab.height)
  const x=(e.offsetX-c.clientWidth/2)/s+lab.width/2,y=(e.offsetY-c.clientHeight/2)/s+lab.height/2
  const ctx=c.getContext('2d')
  const i=f.faces.findIndex(ring=>{
    view.path(ctx,ring.map(j=>f.points[j]),true)
    const pt=ctx.getTransform().transformPoint({x,y})
    return ctx.isPointInPath(pt.x,pt.y)
  })
  if(i>=0){$('face').value=i;tree()}
}
$('tree').onclick=e=>{
  if(e.target.dataset.round==null)return
  stop();showEvent(+e.target.dataset.round);$('merges').scrollIntoView()
}
load()
}
