import {inspectMesh} from './inspect.js'
import {encode,sourceCanvas} from './record.js'

{
const $=id=>document.getElementById(id)
const manifest=$('manifest')&&JSON.parse($('manifest').textContent)
const codes=['R1','G1','R2','G2'], labels=['随机 · T1','渐进 · T1','随机 · T1 ＋ 重分配','渐进 · T1 ＋ 重分配']
const fmt=x=>x.toFixed(7), diff=x=>Math.abs(x)<1e-7?x.toExponential(3):x.toFixed(8)
const option=(value,label)=>new Option(label,value)
const warn=message=>{$('warning').hidden=!message;$('warning').textContent=message}
const last=()=>lab.frames.length-1
const color={split:'#ff932b',move:'#db7bff',t1:'#59b9ff'}
let lab, step=0, cut=-1, running=false, busy=false, loading=false, timer, playing='', file
let sample,geometry,measure,bounds,full,path,stroke,outline,paint
const read=id=>+$(id).value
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
async function getRun(kind,target,seed,start){
  if(!manifest)return post('growth/start',{kind,count:target,seed,start,...await picture(kind)})
  const i=manifest.findIndex(r=>r.seed===seed&&r.target===target&&r.start===start)
  if(i<0)throw new Error('未收录该组合')
  const stream=new Blob([unpack($('run'+i).textContent)]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Response(stream).json()
}

// Keep shared frames and rings immutable. A step can contain several independent cuts.
function append(frames){
  for(const row of frames){
    row.forEach((f,i)=>{
      f.faces=lab.frames.at(-1)?.[i].faces||lab.faces[i]
      if(f.events.length)f.faces=f.faces.slice()
      f.events.forEach((e,order)=>{
        e.kind=e.kind||'t1';e.order=order;e.lane=i
        e.ids.forEach((id,j)=>f.faces[id]=e.newFaces[j])
        if(e.kind==='split'){e.number=lab.cuts.length;lab.cuts.push(e)}
        lab.events.push(e)
      })
      const data=new Float32Array(unpack(f.data).buffer),n=2*f.count+2
      if(f.faces.length!==f.count||data.length!==2*n+3*f.count)throw new Error('帧与拓扑计数不符')
      f.points=Array.from({length:n},(_,j)=>data.subarray(j*2,j*2+2))
      f.colors=Array.from({length:f.count},(_,j)=>data.subarray(n*2+j*3,n*2+j*3+3))
      delete f.data
    })
    lab.frames.push(row.length===2?row.concat(row):row)
  }
}
function controls(){
  const computing=busy||running
  for(const id of ['kind','target','start','file','seed'])$(id).disabled=loading||computing
  $('run').disabled=loading||busy&&!running||!lab||last()>=200
  $('run').textContent=running?'暂停计算':lab&&last()?(last()===200?'已完成':'继续计算'):'开始计算'
  for(const id of ['cut','prev','next','cutsPlay','timeline','play','rewind','trialPlay'])$(id).disabled=computing||loading
  $('prev').disabled ||=cut<=0
  $('next').disabled ||=cut>=lab.cuts.length-1
  $('play').textContent=playing==='all'?'暂停回放':'播放全程'
  $('cutsPlay').textContent=playing==='cuts'?'暂停连看':'连看分裂'
  $('trialPlay').disabled ||= !!lab?.cuts[cut]&&!lab.cuts[cut].finalists.some(f=>f.index===read('candidate'))
  $('trialPlay').textContent=playing==='trial'?'暂停试探':'播放试探'
  $('status').textContent=loading?'正在载入…':(manifest?'离线回放':'本机实验')+'　'+(lab?lab.width+' × '+lab.height+'　·　'+(running?'计算中 ':'')+last()+' / 200 步':'')
}
function stop(){
  clearTimeout(timer);playing=''
  if(lab)controls()
}
async function loadRun(){
  if(loading||busy||running)return
  stop();warn('')
  const kind=$('kind').value,target=read('target'),start=read('start'),seed=read('seed')
  $('fileBox').hidden=kind!=='custom'
  if(kind==='custom'&&!file){$('lab').hidden=true;$('run').disabled=true;return}
  loading=true
  const old=lab?.id
  $('lab').inert=true
  if(lab)controls()
  else for(const id of ['kind','target','start','file','seed','run'])$(id).disabled=true
  try{
    if(old)await post('close',{id:old}).catch(()=>{})
    const run=await getRun(kind,target,seed,start)
    lab={...run,input:sourceCanvas(run),frames:[],cuts:[],events:[],kind,target,start,seed}
    ;({sample,geometry,measure,bounds,full,path,stroke,outline,paint}=inspectMesh(lab))
    append(run.frames)
    lab.samples=lab.refs?sample(lab.refs):[]
    const region=$('region').value
    $('region').replaceChildren(option('whole','整张图'))
    if(lab.refs){
      $('region').add(option('face','脸部放大'))
      lab.refs.forEach((r,i)=>$('region').add(option(i,r.name)))
      $('region').value=region||'face'
    }
    if(!lab.refs)$('base').value='grid'
    else if(!manifest&&(!old||$('base').value==='grid'))$('base').value='visible'
    $('showLabel').hidden=$('tol').hidden=$('legend').hidden=!lab.refs
    $('lab').hidden=false
    document.querySelector('h1').textContent=start===1?'从一个面开始':'从 '+start+' 个面开始'
    $('footer').textContent=manifest?' 离线页内含原图及全部实测轨迹。':' 刷新将清除本次计算。'
    step=last();cut=-1
    if(lab.cuts.length)selectCut(0,false)
    drawAll();logs()
  }catch(e){warn(e.message);$('lab').hidden=true;lab=null}
  finally{
    loading=false;$('lab').inert=false
    if(lab)controls()
    else{
      for(const id of ['kind','target','start','file','seed'])$(id).disabled=false
      $('status').textContent='未载入';$('run').disabled=true
    }
  }
}
async function compute(){
  stop()
  if(running){running=false;controls();return}
  running=busy=true;controls();warn('')
  try{
    while(running&&last()<200){
      const res=await post('growth/advance',{id:lab.id,steps:Math.min(4,200-last())})
      const n=lab.cuts.length
      append(res.frames);step=last()
      if(n!==lab.cuts.length)selectCut(lab.cuts.length-1,false)
      drawAll();controls()
    }
  }catch(e){warn(e.message+'。已收到的帧可以回放。请更换实验条件重新初始化。')}
  finally{running=busy=false;logs();controls()}
}

function compare(){
  const t=$('phase').value==='sync'?step:read('phase'),pair=read('pair')
  const row=lab.frames[t],equal=row&&row[pair].count===row[pair+1].count
  $('ready').hidden=!equal;$('wait').hidden=!!equal
  if(!equal){
    $('wait').textContent=row?'第 '+t+' 步，随机 '+row[pair].count+' 面，渐进 '+row[pair+1].count+' 面。面数不同，请查看下方四组过程。':
      '已算到第 '+last()+' 步。请继续计算到第 '+t+' 步，再比较相同面数下的效果。'
    return
  }
  const region=$('region').value,tol=read('tol'),mode=$('base').value
  const local=lab.refs&&lab.refs[region]
  const ref=local?lab.samples.filter(pt=>pt.id===+region):lab.samples
  const box=local?bounds(local.lines.flat(),17,1.45):region==='face'?[83,114,218,202]:full()
  $('same').textContent=row[pair].count+' 面对 '+row[pair].count+' 面　·　第 '+t+' 步　·　种子 '+lab.seed
  const scores=[]
  $('averages').hidden=!manifest||!manifest[0].scores||t!==200&&t!==120
  if(!$('averages').hidden){
    const key=(local?['eye','nose','cheek','jaw'][+region]+'_':'')+'hit'+tol
    const group=manifest.filter(r=>r.start===lab.start)
    const targets=[...new Set(group.map(r=>r.target))].sort((a,b)=>a-b)
    const avg=nums=>(nums.reduce((s,n)=>s+n,0)*100/nums.length).toFixed(1)+'%'
    $('avgtxt').textContent='各目标的种子均值 · '+$('region').selectedOptions[0].text+' · '+tol+' px · 第 '+t+' 步'
    $('means').innerHTML=targets.map(n=>{
      const list=group.filter(r=>r.target===n&&r.scores[t][pair].reached&&r.scores[t][pair+1].reached)
      if(!list.length)return ''
      const a=list.map(r=>r.scores[t][pair][key]),b=list.map(r=>r.scores[t][pair+1][key])
      return '<tr><td>'+n+' 面</td><td>'+codes[pair]+'　'+avg(a)+'</td><td>'+codes[pair+1]+'　'+avg(b)+'</td><td>'+b.filter((v,i)=>v>a[i]).length+' / '+list.length+'</td></tr>'
    }).join('')
  }
  for(const [j,id] of ['random','growing'].entries()){
    const f=row[pair+j],prefix=id[0],{ctx,unit}=paint(id,f,box,mode,1000)
    const points=measure(f,ref,tol),hits=points.filter(p=>p.hit).length
    if($('show').checked){
      for(const p of points){
        ctx.beginPath();ctx.arc(p.x,p.y,unit*2.3,0,2*Math.PI)
        ctx.strokeStyle='#19302f';ctx.lineWidth=unit*.88;ctx.stroke()
        ctx.fillStyle=p.hit?'#13f6aa':'#ff656c';ctx.fill()
      }
    }
    const score=hits/points.length
    scores.push(score)
    const distance=points.reduce((a,p)=>a+p.dist,0)/points.length
    $(prefix+'c').innerHTML='<span>'+codes[pair+j]+'　'+(j?'渐进生长 · '+lab.start+' → '+f.count:'随机初始化 · '+f.count)+' 面</span><strong>'+(points.length?(score*100).toFixed(1)+'%':'')+'</strong>'
    $(prefix+'s').innerHTML=(points.length?'<span>命中 '+hits+' / '+points.length+'</span><span>平均距离 '+distance.toFixed(2)+' px</span>':'')+'<span>全图 MSE '+fmt(f.loss)+'</span>'
  }
  $('explain').textContent='命中需亮度差 ≥ 0.08、距离 ≤ '+tol+' px、方向偏差 ≤ 20°。平均距离只考虑可见边，不限方向。'
  $('caution').textContent=lab.refs?'渐进覆盖率比随机'+(scores[1]>=scores[0]?'高 ':'低 ')+(Math.abs(scores[1]-scores[0])*100).toFixed(1)+' 个百分点。'+
    (local?local.note:'')+'参考线由原图人工标注，只用于评估。'+(t<=120?' 这时两种后续策略还未分叉。':''):
    '当前图像没有对应的阴影标注。可切换原图、网格和重建进行目视比较。'
}

// Undo later operations in the same step. No interpolation between saved trials.
function snapshot(e,after){
  const f=lab.frames[e.step][e.lane],faces=f.faces.slice(),colors=f.colors.slice(),points=f.points.slice()
  for(let j=f.events.length-1;j>=e.order+(after?1:0);j--){
    const edit=f.events[j]
    edit.ids.forEach((id,k)=>{faces[id]=edit.oldFaces[k];colors[id]=edit.before.colors[k]})
    if(edit.kind==='split'){
      faces.pop();colors.pop();points.length-=2
    }else edit.uv.forEach((id,k)=>points[id]=edit.before.xy[k])
  }
  return {faces,points,colors}
}
function selectCut(index,sync=true){
  const e=lab.cuts[index]
  if(!e)return
  cut=index
  $('noCuts').hidden=true;$('cuts').hidden=false
  $('cut').max=lab.cuts.length-1;$('cut').value=cut
  $('number').textContent='第 '+(cut+1)+' / '+lab.cuts.length+' 刀'
  $('cutTitle').textContent=e.ids[1]+' → '+(e.ids[1]+1)+' 面'
  const cuts=lab.frames[e.step][1].events.filter(v=>v.kind==='split')
  $('cutStep').textContent='第 '+e.step+' 步 · 本步第 '+(cuts.indexOf(e)+1)+' / '+cuts.length+' 刀'
  const after=e.newTrace[e.best]
  $('cutInfo').textContent='父面 #'+e.ids[0]+'　→　子面 #'+e.ids[0]+' 与 #'+e.ids[1]+'　·　'+(e.neutral?'零收益补足':'全图 MSE 下降 '+diff(e.before.loss-after.loss))
  $('before').textContent='原 MSE　'+fmt(e.before.loss)
  $('after').textContent='采纳第 '+e.best+' 步　'+fmt(after.loss)
  const sorted=e.candidates.map((c,i)=>i).sort((a,b)=>e.candidates[b][5]-e.candidates[a][5])
  const options=[],rows=[]
  for(const i of sorted){
    const c=e.candidates[i],trial=e.finalists.find(f=>f.index===i)
    const label=i===e.chosen?'已采纳':trial?'已试探':'仅初筛'
    options.push(option(i,'#'+i+'　'+label+'　↓ '+diff(c[5])))
    const gain=trial?diff(e.before.loss-Math.min(...trial.trace.map(v=>v[4]))):'—'
    rows.push('<tr><td><button data-id="'+i+'">#'+i+'</button></td><td>#'+c[0]+'</td><td>'+diff(c[5])+'</td><td>'+gain+'</td><td>'+label+'</td></tr>')
  }
  $('candidate').replaceChildren(...options);$('candidate').value=e.chosen
  $('candRows').innerHTML=rows.join('')
  $('tick').value=e.best
  if(sync){step=e.step;drawAll()}
  paintCut();controls()
}
function paintCut(){
  const e=lab.cuts[cut]
  if(!e)return
  const before=snapshot(e,false),after=snapshot(e,true)
  const chosen=read('candidate'),c=e.candidates[chosen],parent=c[0]
  const final=e.finalists.find(f=>f.index===chosen)
  const k=final?read('tick'):0,xy=final?final.trace[k]:[...c.slice(1,5),e.before.loss-c[5]]
  const mode=$('localMode').value
  const region=id=>before.faces[id].map(i=>before.points[i])
  const area=id=>$('zoom').checked?bounds(region(id),Math.min(15,Math.max(lab.width,lab.height)*.025),1):full()
  const a=area(e.ids[0]),b=area(parent)
  const loc=paint('location',after,full(),'flat',420,.75)
  outline(loc.ctx,region(e.ids[0]),'#ffe176',loc.unit*2.3,true)
  outline(loc.ctx,e.newTrace[e.best].xy,'#13f6aa',4*loc.unit)
  $('position').textContent='采纳后 · '+(e.ids[1]+1)+' 面'
  const panel=(id,frame,box)=>paint(id,frame,box,mode==='mix'?(['trial','options'].includes(id)?'image':'flat'):mode,550,1)
  const parentOutline=(g,id)=>outline(g.ctx,region(id),'#ffe176',g.unit*2.65,true)
  parentOutline(panel('parent',before,a),e.ids[0])
  const candidates=panel('options',before,b)
  parentOutline(candidates,parent)
  const line=r=>[[r[0],r[1]],[r[2],r[3]]]
  const list=e.candidates.filter(entry=>entry[0]===parent)
  for(const v of list)outline(candidates.ctx,line(v.slice(1)),'#b1f6ffde',1.35*candidates.unit)
  outline(candidates.ctx,line(c.slice(1)),'#ff932b',4*candidates.unit)
  $('candidates').textContent='面 #'+parent+' 的 '+list.length+' 条 / 共 '+e.candidates.length+' 条'
  const trial=panel('trial',before,b)
  parentOutline(trial,parent)
  const {ctx,unit}=trial
  ctx.setLineDash([7*unit,6*unit]);stroke(ctx,line(c.slice(1)),'white',unit*2);ctx.setLineDash([])
  if(final)for(let j=0;j<k;j++)stroke(ctx,line(final.trace[j]),'#ffd09380',1.6*unit)
  outline(ctx,line(xy),'#ff932b',4*unit)
  for(const [x,y] of line(xy)){
    ctx.beginPath();ctx.arc(x,y,unit*6,0,2*Math.PI);ctx.fillStyle='white';ctx.fill();ctx.strokeStyle='#173e39';ctx.lineWidth=unit*2;ctx.stroke()
  }
  const end=panel('adopt',after,a)
  parentOutline(end,e.ids[0])
  outline(end.ctx,e.newTrace[e.best].xy,'#13f6aa',4*end.unit)
  $('trialLoss').textContent='#'+chosen+'　MSE '+fmt(xy[4])
  $('trialStep').textContent=final?k+' / 6':'初筛'
  $('tick').disabled=$('trialPlay').disabled=!final
  $('trialNote').textContent='黄线圈出父面，橙线是正在查看的候选，绿线是最终分割。'+(chosen===e.chosen?'当前为已采纳候选。':final?'该候选进入试探，最终未被采纳。':'该候选只做了初筛，没有试探轨迹。')+
    (parent!==e.ids[0]?'中间两幅切换至候选所在的面 #'+parent+'，两端仍显示实际采纳的面。':'')+' 进入试探 '+e.finalists.length+' 条，初筛收益 '+diff(c[5])+'。'
}
function showCandidate(i){
  stop();$('candidate').value=i;$('tick').value=0;paintCut()
}
function eventName(e){return {move:'合并 ＋ 分裂',t1:'T1 换边',split:'生长 · 第 '+(e.number+1)+' 刀'}[e.kind]}
function history(){
  const lane=read('historyLane'),f=lab.frames[step][lane]
  const id=Math.min(read('face')||0,f.count-1)
  if($('face').options.length!==f.count){
    $('face').replaceChildren(...f.faces.map((_,j)=>option(j,'面 #'+j)));$('face').value=id
  }
  // Follow both incoming regions at a merge, before the released ID is reused.
  let ids=new Set([id]),parts=[]
  for(let k=lab.events.length-1;k>=0;k--){
    const e=lab.events[k]
    if(e.step>step||e.lane!==(e.step<=120?1:lane))continue
    const [a,b,,,s]=e.ids
    if(e.kind==='split'&&(ids.has(a)||ids.has(b))){
      ids.delete(b);ids.add(a)
      parts.push('<button data-cut="'+e.number+'">第 '+(e.number+1)+' 刀 · #'+a+' → #'+a+'、#'+b+'</button>')
    }else if(e.kind==='move'){
      const merged=ids.has(a),divided=ids.has(b)||ids.has(s)
      if(divided){ids.delete(b);ids.add(s);parts.push('第 '+e.step+' 步 #'+s+' 分出 #'+b)}
      if(merged){ids.add(b);parts.push('第 '+e.step+' 步 #'+a+' 合并 #'+b)}
    }
  }
  $('history').innerHTML='第 '+step+' 步 · '+codes[lane]+' 面 #'+id+'　源自初始面 #'+[...ids].join('、#')+'。'+parts.reverse().join(' → ')+'　点击刀次可回看分裂。也可点上方 G 组的面追溯来源。'
}
function logs(){
  $('logTitle').textContent='事件记录 · '+lab.events.length+' 次（前 120 步同源操作只列一次）'
  $('events').innerHTML=lab.events.map((e,i)=>'<tr><td><button data-event="'+i+'">'+e.step+' · '+(e.order+1)+'</button></td><td>'+
    (e.step<=120?codes[e.lane][0]+'1 / '+codes[e.lane][0]+'2':codes[e.lane])+'</td><td>'+eventName(e)+'</td><td>'+e.ids.join(' · ')+'</td><td>'+diff(e.before.loss-e.newTrace[e.best].loss)+'</td></tr>').join('')
  const seconds=Math.min(...lab.frames.at(-1).map(f=>f.seconds))
  $('budgetTitle').textContent='取四组当前末帧中最短的 '+seconds.toFixed(3)+' 秒，分别回看预算内的最后一个完整步。含初始化和搜索，不含显示与评估。耗时受机器负载影响。'
  $('budget').innerHTML=codes.map((m,i)=>{
    const t=lab.frames.findLastIndex(row=>row[i].seconds<=seconds)
    const f=lab.frames[t]?.[i]
    return '<tr><td>'+m+'</td>'+(f?[t,f.count,fmt(f.loss),f.dof,f.seconds.toFixed(3)+' s'].map(x=>'<td>'+x+'</td>').join(''):'<td colspan="5">尚未初始化</td>')+'</tr>'
  }).join('')
}
function chart(){
  const canvas=$('curve'),ctx=canvas.getContext('2d')
  ctx.clearRect(0,0,1400,86)
  for(const k of [20,120])stroke(ctx,[[k*7,0],[k*7,86]],'#c3d5cf',2)
  for(const i of [0,1])stroke(ctx,lab.frames.map((row,t)=>[t*7,79-72*row[i].count/lab.target]),i?'#008b78':'#506482',4)
  stroke(ctx,[[step*7,0],[step*7,86]],'#e57539',5)
}
function drawAll(){
  const row=lab.frames[step]
  $('timeline').max=last();$('timeline').value=step
  $('step').textContent='第 '+step+' 步'
  $('stage').textContent=step<=20?'初始优化':step<=120?'渐进生长':'等面精修'
  $('counts').textContent='蓝 · 随机 '+row[0].count+' 面　　绿 · 渐进 '+row[1].count+' 面'
  $('notice').textContent=row[0].count===row[1].count?'当前面数相同':'面数不同，暂不做等面比较'
  $('cuts').hidden=!lab.cuts.length;$('noCuts').hidden=!!lab.cuts.length
  if(!lab.cuts.length)$('cutTitle').textContent=''
  row.forEach((f,i)=>{
    const {ctx,unit}=paint('global'+i,f,full(),$('mode').value,490)
    for(const e of f.events)outline(ctx,e.newTrace[e.best].xy,color[e.kind],3.5*unit)
    $('stat'+i).innerHTML=f.count+' 面　·　'+f.seconds.toFixed(2)+' s<br>MSE '+fmt(f.loss)+'　·　'+f.dof+' 自由度'
  })
  chart();history();compare()
}
function go(t){
  step=t
  const i=lab.cuts.findLastIndex(e=>e.step<=step)
  if(i>=0&&i!==cut)selectCut(i,false)
  drawAll()
}
function play(what){
  if(running||busy||!lab)return
  const pause=playing===what
  stop()
  if(pause)return
  playing=what
  const n=what==='all'?last():what==='cuts'?lab.cuts.length-1:6
  let k=what==='all'?step:what==='cuts'?cut:read('tick')
  if(k>=n)k=0
  function tick(){
    if(what==='all')go(k)
    else if(what==='cuts')selectCut(k)
    else{$('tick').value=k;paintCut()}
    if(k++>=n)stop()
    else timer=setTimeout(tick,what==='all'?read('speed'):what==='trial'?430:Math.max(240,read('speed')*5))
  }
  controls();tick()
}
$('overview').innerHTML=codes.map((code,i)=>'<article><h4>'+code+'　'+labels[i]+'</h4><canvas id="global'+i+'"></canvas><p id="stat'+i+'"></p></article>').join('')
for(const lane of [1,3])$('global'+lane).onclick=ev=>{
  const canvas=ev.target,rect=canvas.getBoundingClientRect(),s=Math.min(rect.width/lab.width,rect.height/lab.height)
  const x=(ev.clientX-rect.left-rect.width/2)/s+lab.width/2,y=(ev.clientY-rect.top-rect.height/2)/s+lab.height/2
  const f=lab.frames[step][lane],ctx=canvas.getContext('2d')
  ctx.save();ctx.resetTransform()
  const i=f.faces.findIndex(ring=>{path(ctx,ring.map(j=>f.points[j]),true);return ctx.isPointInPath(x,y)})
  ctx.restore()
  if(i>=0){stop();$('historyLane').value=lane;$('face').value=i;history()}
}
if(manifest){
  $('kindBox').hidden=true
  for(const field of ['start','target','seed']){
    const s=$(field)
    for(const opt of [...s.options])if(!manifest.some(r=>r[field]===+opt.value))opt.remove()
  }
}else{
  const input=document.createElement('input')
  Object.assign(input,{type:'number',min:0,max:4294967295,value:42,id:'seed'})
  input.style.width='110px';$('seed').replaceWith(input)
  $('run').hidden=false
  if(!location.search.includes('portrait'))$('kind').value='bands'
  window.addEventListener('pagehide',()=>{
    if(lab?.id)fetch('/api/close',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({id:lab.id})}).catch(()=>{})
  })
}
for(const key of ['kind','target','start','seed'])$(key).onchange=loadRun
$('file').onchange=()=>{file=$('file').files[0];loadRun()}
$('run').onclick=compute
for(const key of ['region','tol','pair','phase','base','show'])$(key).onchange=compare
for(const key of ['localMode','zoom'])$(key).onchange=paintCut
for(const key of ['historyLane','face'])$(key).onchange=history
$('tick').oninput=()=>{stop();paintCut()}
$('prev').onclick=()=>{stop();selectCut(cut-1)}
$('next').onclick=()=>{stop();selectCut(cut+1)}
$('cut').oninput=()=>{stop();selectCut(read('cut'))}
$('candidate').onchange=()=>showCandidate(read('candidate'))
$('winner').onclick=()=>{stop();$('candidate').value=lab.cuts[cut].chosen;$('tick').value=lab.cuts[cut].best;paintCut()}
$('play').onclick=()=>play('all')
$('cutsPlay').onclick=()=>play('cuts')
$('trialPlay').onclick=()=>play('trial')
$('rewind').onclick=()=>{stop();go(0)}
$('timeline').oninput=()=>{stop();go(read('timeline'))}
$('mode').onchange=drawAll
$('candRows').onclick=ev=>{if(ev.target.dataset.id)showCandidate(+ev.target.dataset.id)}
$('history').onclick=ev=>{if(ev.target.dataset.cut){stop();selectCut(+ev.target.dataset.cut);$('inspector').scrollIntoView()}}
$('events').onclick=ev=>{
  if(!ev.target.dataset.event)return
  stop()
  const e=lab.events[+ev.target.dataset.event]
  if(e.kind==='split'){selectCut(e.number);$('inspector').scrollIntoView()}
  else{go(e.step);$('all').scrollIntoView()}
}
loadRun()
}
