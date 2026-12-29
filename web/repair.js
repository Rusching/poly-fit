import {sourceCanvas,encode} from './record.js'
import {inspectMesh} from './inspect.js'
import {Lineage,ends} from './lineage.js'

{
const $=id=>document.getElementById(id),num=id=>+$(id).value
const offline=$('data')&&JSON.parse($('data').textContent)
const labels=['不纠错','仅精修','仅生长','两阶段'],code='ABCD'
const fmt=x=>x.toFixed(7),pct=x=>(100*x).toFixed(1)+'%'
const name=m=>m==='local'?'原地重切':'跨区再分配'
const gain=x=>Math.abs(x)<1e-7?x.toExponential(2):x.toFixed(7)
const last=()=>lab.frames.length-1
const opt=(v,s)=>new Option(s,v)
const warn=s=>{$('warning').hidden=!s;$('warning').textContent=s}
const replace=(id,options)=>$(id).replaceChildren(...options)
let lab,view,file,t=0,r=0,selection=0,when=0,loading=false,busy=false,running=false,timer,animation=''
const book=()=>lab.books[num('lane')]
const current=()=>book().rounds[r]
const story=()=>lab.books[num('path')]
const track=()=>story().lines[num('line')]
const title=(s,i)=>'<article><h4 id="'+i+'Head">'+s+'</h4><canvas id="'+i+'"></canvas><p id="'+i+'Text"></p></article>'

$('panels').innerHTML=labels.map((s,i)=>'<article><h3>'+code[i]+'　'+s+'<strong id="score'+i+'"></strong></h3><canvas id="panel'+i+'"></canvas><div class="score" id="scoreText'+i+'"></div></article>').join('')
$('sequence').innerHTML=['撤去旧边','临时合并','初始切割','局部试探','正式结果'].map((s,i)=>title('0'+(i+1)+'　'+s,'part'+i)).join('')
$('film').innerHTML=['出生','所选时刻','最新状态'].map((s,i)=>title(s,'life'+i)).join('')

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

async function getRun(kind,start,count,seed){
  if(!offline)return post('repair/start',{kind,start,count,seed,...await picture(kind)})
  const index=offline.manifest.findIndex(v=>v.seed===seed&&v.start===start&&v.count===count)
  if(index<0)throw Error('没有对应的实验记录')
  const stream=new Blob([unpack($('case'+index).textContent)]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Response(stream).json()
}
function append(rows){
  for(const group of rows){
    const k=lab.frames.length
    const row=group.length===2?[group[0],group[0],group[1],group[1]]:group
    const result=row.map((raw,i)=>{
      const f={...raw},n=f.count*2+2,data=new Float32Array(unpack(f.data).buffer)
      delete f.data
      f.points=Array.from({length:n},(_,j)=>data.subarray(j*2,j*2+2))
      f.colors=Array.from({length:f.count},(_,j)=>data.subarray(2*n+3*j,2*n+3*j+3))
      lab.books[i].update(lab.frames.at(-1)?.[i].faces||lab.faces[i],f,k)
      if(f.faces.length!==f.count||data.length!==n*2+f.count*3)throw Error('帧数据与面数不一致')
      return f
    })
    lab.frames.push(result)
  }
}
function controls(){
  const locked=busy||loading
  for(const id of ['kind','start','count','seed','file'])$(id).disabled=locked
  $('run').disabled=!lab||loading||busy&&!running||last()>=200
  $('run').textContent=running?'暂停计算':!lab||!last()?'开始计算':last()===200?'已完成':'继续计算'
  $('status').textContent=loading?'载入中…':!lab?'未载入':(offline?'离线回放':'本机实验')+'　'+lab.width+' × '+lab.height+'　·　'+(running?'计算中 ':'')+last()+' / 200 步'
  if(!lab)return
  for(const id of ['play','rewind','timeline','faces','target','final','prev','next','cycle','trialPlay','track'])$(id).disabled=locked
  $('target').disabled ||= last()<120
  $('final').disabled ||= last()<200
  $('next').disabled ||= r+1>=book().rounds.length
  $('prev').disabled ||= r===0
  $('cycle').disabled ||= !book().rounds.length
  $('track').disabled ||= !track()
  $('play').textContent=animation==='all'?'暂停回放':'播放全程'
  $('cycle').textContent=animation==='cycle'?'暂停连看':'连看纠错'
  $('trialPlay').textContent=animation==='trial'?'暂停试探':'播放试探'
  $('track').textContent=animation==='track'?'暂停沿革':'播放沿革'
}
function stop(){
  animation='';clearTimeout(timer);controls()
}
function refresh(){
  const counts=new Map()
  lab.frames.forEach((row,k)=>{
    const n=row[0].count
    if(!counts.has(n)&&row.every(f=>f.count===n))counts.set(n,k)
  })
  lab.equal=counts
  replace('faces',[...counts.keys()].map(n=>opt(n,n+' 面')))
  $('timeline').max=last()
  $('target').textContent=last()>=120&&lab.frames[120].some(f=>f.count!==lab.count)?'第 120 步 · 未达标':'刚达标 · 120'
  compare();round();lifeMenu();stats()
}
async function load(){
  if(loading||busy)return
  stop();warn('')
  const kind=$('kind').value,start=num('start'),count=num('count'),seed=num('seed')
  $('fileBox').hidden=kind!=='custom'
  if(kind==='custom'&&!file){$('lab').hidden=true;$('run').disabled=true;return}
  loading=true;controls();$('lab').inert=true
  try{
    if(lab?.id)await post('close',{id:lab.id}).catch(()=>{})
    const run=await getRun(kind,start,count,seed)
    lab={...run,kind,start,count,seed,frames:[],books:run.faces.map(f=>new Lineage(f)),input:sourceCanvas(run)}
    view=inspectMesh(lab)
    lab.ref=lab.refs?view.sample(lab.refs):[]
    append(run.frames)
    const area=$('region').value
    replace('region',[opt('all','整张图')])
    if(lab.refs){
      $('region').add(opt('face','脸部放大'))
      lab.refs.forEach((a,j)=>$('region').add(opt(j,a.name)))
      $('region').value=area||'face'
    }
    $('tol').hidden=$('legend').hidden=$('showLabel').hidden=!lab.refs
    if(!lab.refs)$('base').value='grid'
    $('lab').hidden=false
    t=last();r=selection=0;when=Math.min(26,last())
    $('line').replaceChildren()
    refresh()
  }catch(e){warn(e.message);lab=null;$('lab').hidden=true}
  finally{loading=false;$('lab').inert=false;controls()}
}
async function compute(){
  if(running){running=false;controls();return}
  stop();warn('');running=busy=true;controls()
  try{
    while(running&&last()<200){
      const res=await post('repair/advance',{id:lab.id,steps:Math.min(4,200-last())})
      append(res.frames);t=when=last()
      r=Math.max(0,book().rounds.length-1)
      refresh();controls()
    }
  }catch(e){warn(e.message+'。已接收的帧可继续查看。更换条件可重新初始化。')}
  finally{busy=running=false;controls()}
}

// Draw identical source-coordinate windows for all methods, independent of the active repair.
function compare(){
  const row=lab.frames[t],n=row[0].count,same=row.every(f=>f.count===n)
  const region=$('region').value,area=lab.refs?.[region],tol=num('tol')
  const refs=area?lab.ref.filter(p=>p.id===+region):lab.ref
  const box=area?view.bounds(area.lines.flat(),14,1.06):region==='face'?[82,111,218,207]:view.full()
  $('same').textContent=(same?'四组均为 '+n+' 面':'当前面数不同，暂不比较')+'　·　'+lab.start+' → '+lab.count+'　·　种子 '+lab.seed
  $('step').textContent='第 '+t+' / 200 步';$('timeline').value=t
  $('faces').value=same?n:''
  $('phase').textContent=t<=20?'初始优化':t<=120?'渐进生长':'固定面数精修'
  $('summary').textContent=t<26?'首次纠错前，四路共用轨迹':t<130?'A 与 B 同轨，C 与 D 同轨，精修纠错从第 130 步开始':'各组按预定时机独立优化'
  $('rule').textContent='距离 ≤ '+tol+' px，方向偏差 ≤ 20°，内边亮度差 ≥ 0.08。'+(area?area.note:'人工标注仅作参考。')
  row.forEach((f,i)=>{
    const {ctx,unit}=view.paint('panel'+i,f,box,$('base').value,660)
    const pts=same?view.measure(f,refs,tol):[]
    if($('show').checked)for(const s of pts){
      ctx.beginPath();ctx.arc(s.x,s.y,2.95*unit,0,Math.PI*2)
      ctx.lineWidth=.95*unit;ctx.strokeStyle='#143330';ctx.stroke()
      ctx.fillStyle=s.hit?'#13f6aa':'#ff656c';ctx.fill()
    }
    const hits=pts.filter(p=>p.hit).length
    $('score'+i).textContent=pts.length?pct(hits/pts.length):f.count+' 面'
    const dist=pts.reduce((a,b)=>a+b.dist,0)/pts.length
    $('scoreText'+i).innerHTML=(pts.length?'<span>命中 '+hits+' / '+pts.length+'</span><span>均距 '+dist.toFixed(2)+' px</span>':'')+
      '<span>MSE '+fmt(f.loss)+'</span><span>采纳 '+f.accepted+' / '+f.rounds+'</span>'
  })
}
function stats(){
  const limit=Math.min(...lab.frames.at(-1).map(f=>f.seconds))
  $('budget').innerHTML=labels.map((label,i)=>{
    const k=lab.frames.findLastIndex(row=>row[i].seconds<=limit),f=lab.frames[k]?.[i]
    return '<tr><td>'+code[i]+' · '+label+'</td>'+(f?[k,f.count,fmt(f.loss),f.accepted+' / '+f.rounds,f.seconds.toFixed(3)+' s'].map(x=>'<td>'+x+'</td>').join(''):'<td colspan="5">未完成初始化</td>')+'</tr>'
  }).join('')
  $('budgetNote').textContent='共同预算为四路当前末帧的最短累计耗时 '+limit.toFixed(3)+' 秒，包含初始化、候选搜索与试探，取各自最后一个完整步。受系统负载影响，面数可能不同。'
  if(!offline){$('aggregate').hidden=true;return}
  const phase=$('stage').value,one=$('scope').value==='one'
  const data=offline.scores.filter(s=>+s.start===lab.start&&+s.count===lab.count&&s.phase===phase&&(!one||+s.seed===lab.seed))
  const groups=['A','B','C','D',...(phase==='budget'?[]:['G2','R1','R2'])]
  const old={G2:'旧版生长后重分配',R1:'直接随机 ＋ T1',R2:'直接随机 ＋ T1 与重分配'}
  const rows=groups.map((m,i)=>{
    const values=data.filter(s=>s.method===m&&(phase==='budget'||s.reached))
    if(!values.length)return ''
    const mean=k=>values.reduce((sum,x)=>sum+x[k],0)/values.length
    return '<tr class="'+(i>=4?'prior':'')+'"><td>'+m+' · '+(labels[i]||old[m])+'</td><td>'+values.length+'</td><td>'+mean('actual').toFixed(1)+'</td><td>'+pct(mean('hit2'))+'</td><td>'+pct(mean('hit4'))+'</td><td>'+mean('distance').toFixed(2)+'</td><td>'+fmt(mean('mse'))+'</td><td>'+mean('seconds').toFixed(2)+'</td></tr>'
  }).join('')
  $('stats').innerHTML='<h4>'+lab.start+' → '+lab.count+' 面 · '+(one?'种子 '+lab.seed:'种子 42、0、1、2、3')+' · 四个区域合计</h4><div class="tableBox"><table><thead><tr><th>方法</th><th>样本数</th><th>实际面数</th><th>命中 2 px</th><th>命中 4 px</th><th>均距 px</th><th>全图 MSE</th><th>用时 s</th></tr></thead><tbody>'+rows+'</tbody></table></div><p>'+(phase==='budget'?'每个条件单独匹配计算时间，此时面数可能不同。':'A 与旧 G1 逐帧相同。下方灰字是上一批独立参照，时长仅供参考。')+' 评价只针对这一张照片。均距指最近可见边距离，不要求方向匹配。</p>'
}

// Each repair is last in its step. Undo the winner first so other candidates start identically.
function patch(base,a,faces,state){
  const f={points:base.points.slice(),faces:base.faces.slice(),colors:base.colors.slice(),loss:state.loss}
  a.ids.forEach((id,i)=>{f.faces[id]=faces[i];f.colors[id]=state.colors[i]})
  state.xy.forEach((pt,i)=>f.points[a.uv[i]]=pt)
  return f
}
function traceSet(record,index){
  const e=record.event,actual=lab.frames[record.t][num('lane')],win=e.attempts[e.winner]
  const prev=win?patch(actual,win,win.oldFaces,win.before):actual
  const a=e.attempts[index]
  const before=patch(prev,a,a.oldFaces,a.before)
  return {before,merged:patch(before,a,a.mergedFaces,a.merged),
    first:patch(before,a,a.newFaces,a.newTrace[0]),actual,win,a}
}
function round(){
  const list=book().rounds
  $('records').hidden=!list.length;$('empty').hidden=!!list.length
  if(!list.length){
    $('empty').textContent='该组尚无纠错记录。C、D 的首轮在第 26 步，B 在第 130 步。'
    $('roundTitle').textContent='';controls();return
  }
  r=Math.min(r,list.length-1)
  const record=current(),e=record.event
  $('roundTitle').textContent=code[num('lane')]+' · 第 '+(r+1)+' / '+list.length+' 轮 · 第 '+record.t+' 步 · '+record.count+' 面'
  $('rounds').innerHTML=list.map(({event,t},j)=>{
    const m=event.attempts[event.winner]?.mode
    return '<button data-round="'+j+'" class="'+(m||'reject')+(r===j?' selected':'')+'">'+t+'<small>'+(m?m==='local'?'原地':'跨区':'保留')+'</small></button>'
  }).join('')
  $('decision').textContent=(record.t<=120?'生长期间':'精修期间')+'　·　'+e.reason
  selection=Math.max(0,e.winner)
  $('inspection').hidden=!e.attempts.length
  $('noCandidate').hidden=!!e.attempts.length
  $('noCandidate').textContent='本轮没有进入试探的合法方案，网格保持不变。'
  $('attempt').disabled=!e.attempts.length
  replace('attempt',e.attempts.map((a,i)=>opt(i,'候选 '+(i+1)+' · '+name(a.mode)+(e.winner===i?' ✓ 采纳':''))))
  if(e.attempts.length){
    $('choices').innerHTML=e.attempts.map((a,i)=>{
      const old=Math.min(...a.oldTrace.map(s=>s.loss)),best=a.newTrace[a.best].loss
      return '<tr><td><button data-choice="'+i+'">'+(i+1)+'</button></td><td>'+name(a.mode)+'</td><td>'+a.src.join(' + ')+'</td><td>'+a.target+'</td><td>'+fmt(old)+'</td><td>'+fmt(best)+'</td><td>'+(i===e.winner?'正式采纳':best<old-1e-12?'通过但未胜出':'未通过')+'</td></tr>'
    }).join('')
    choose(selection)
  }
  controls()
}
function choose(i){
  selection=i;$('attempt').value=i
  $('branch').value='newTrace';$('tick').value=current().event.attempts[i].best
  inspect()
}
const red='#ff6267',aqua='#13f5aa',orange='#ffa32b',gold='#ffe878'
function line(g,points,ink,width=4,dashed=false){
  if(!points?.length)return
  const {ctx,unit}=g
  if(dashed)ctx.setLineDash([10*unit,8*unit])
  view.outline(ctx,points,ink,width*unit)
  ctx.setLineDash([])
  if(!dashed)for(const [x,y] of points){
    ctx.beginPath();ctx.arc(x,y,unit*5,0,2*Math.PI);ctx.fillStyle=ink;ctx.fill()
    ctx.lineWidth=1.5*unit;ctx.strokeStyle='#092824';ctx.stroke()
  }
}
function outlineFace(g,f,id){
  if(f.faces[id]?.length)view.outline(g.ctx,f.faces[id].map(j=>f.points[j]),gold,2.3*g.unit,true)
}
function windowFor(frame,id){
  return $('zoom').checked?view.bounds(frame.faces[id].map(j=>frame.points[j]),Math.min(13,lab.width*.035),.85):view.full()
}
function inspect(){
  if(!current()?.event.attempts.length)return
  const record=current(),e=record.event
  const {a,win,actual,before,merged,first}=traceSet(record,selection)
  const branch=$('branch').value,k=num('tick'),old=branch==='oldTrace'
  const trialState=a[branch][k],trial=patch(before,a,old?a.oldFaces:a.newFaces,trialState)
  const src=windowFor(merged,a.src[0]),dest=windowFor(merged,a.target)
  const mode=$('background').value
  const panel=(i,f,box)=>view.paint('part'+i,f,box,mode,490,.80)
  const locator=view.paint('map',before,view.full(),'image',300)
  line(locator,a.before.xy,red,6,true)
  line(locator,a.newTrace[a.best].xy,selection===e.winner?aqua:orange,6)
  const g0=panel(0,before,src)
  line(g0,a.before.xy,red,5)
  const g1=panel(1,merged,src)
  outlineFace(g1,merged,a.src[0]);line(g1,a.before.xy,red,2.4,true)
  const g2=panel(2,first,dest)
  outlineFace(g2,merged,a.target);line(g2,a.newTrace[0].xy,orange)
  const g3=panel(3,trial,old?src:dest)
  line(g3,a[branch][0].xy,'white',2,true)
  line(g3,trialState.xy,old?red:orange)
  // Always show the actual step result, even for a rejected trial of another seam.
  const g4=panel(4,actual,win?windowFor(patch(before,win,win.mergedFaces,win.merged),win.target):src)
  if(win)line(g4,win.newTrace[win.best].xy,aqua,5)
  else line(g4,a.before.xy,red)
  $('part0Text').textContent='面 '+a.src.join(' ＋ ')+' · '+fmt(a.before.loss)
  $('part1Text').textContent=(record.count-1)+' 面 · '+fmt(a.merged.loss)
  $('part2Text').textContent='切面 '+a.target+' · '+fmt(first.loss)
  $('part3Text').textContent=(old?'旧支':'新支')+' '+k+' · '+fmt(trial.loss)
  $('part4Text').textContent=(win?'采纳 '+(e.winner+1):'保持')+' · '+fmt(actual.loss)
  $('trialStep').textContent=k+' / 6'
  const oldBest=Math.min(...a.oldTrace.map(x=>x.loss)),newBest=a.newTrace[a.best].loss
  const stats=[['合并代价',a.merged.loss-a.before.loss],['重切收益',a.merged.loss-newBest],['候选净下降',a.before.loss-newBest],
    ['旧支最优',oldBest],['新支最优',newBest],['实际下降',a.before.loss-actual.loss]]
  $('numbers').innerHTML=stats.map(([key,x])=>'<div>'+key+'<strong>'+gain(x)+'</strong></div>').join('')
  const sources=record.sources[selection].map(id=>book().lines[id].label)
  $('explain').textContent='旧边来源　'+sources.join('、')+'。'+(a.mode==='remote'?'前两幅显示合并区，第三幅显示异地重切区。':'这次在合并区域内重新切割。')+
    (selection===e.winner?'当前候选在第 '+a.best+' 步达到最优并被采纳。':newBest<oldBest-1e-12?'通过门槛，但另一个候选更优。':'未能比旧支最优低超过 10⁻¹²，未采纳。')+
    ' 新旧分支均从第 0 步起比较。临时合并不单独提交。'
  $('traceNew').disabled=!win
  $('traceOld').disabled=!sources.length
  curve(a,k)
}
function curve(a,k){
  const canvas=$('curve'),ctx=canvas.getContext('2d')
  const values=[...a.oldTrace,...a.newTrace].map(v=>v.loss)
  const hi=Math.max(...values),lo=Math.min(...values)
  ctx.clearRect(0,0,780,170);ctx.font='18px Segoe UI';ctx.fillStyle='#4e6963'
  const x=i=>120+i*104,y=v=>16+112*(hi-v)/Math.max(1e-12,hi-lo)
  for(const [level,l] of [[hi,16],[lo,128]]){
    ctx.fillText(fmt(level),8,l+6);view.stroke(ctx,[[115,l],[758,l]],'#d4dfdc',1)
  }
  for(let i=0;i<=6;i++)ctx.fillText(i,x(i)-5,159)
  view.stroke(ctx,[[x(k),9],[x(k),137]],'#94bdb3',2)
  for(const [list,c] of [[a.oldTrace,'#5b6ba2'],[a.newTrace,'#c55220']]){
    const coords=list.map((s,j)=>[x(j),y(s.loss)])
    view.stroke(ctx,coords,c,3)
    coords.forEach(([u,v],j)=>{ctx.beginPath();ctx.arc(u,v,j===k?7:4,0,Math.PI*2);ctx.fillStyle=c;ctx.fill()})
  }
}
function lifeMenu(id){
  const all=story(),prev=track()?.id
  const seq=[...all.splits,...all.lines.filter(l=>!all.splits.includes(l.id)).map(l=>l.id)]
  replace('line',seq.map(i=>opt(i,all.lines[i].label+' · '+all.lines[i].t+' 步')))
  if(seq.length)$('line').value=id??(all.lines[prev]?prev:seq[0])
  $('first').disabled=!all.splits.length
  life()
}
function life(){
  const l=track(),lane=num('path')
  $('film').hidden=$('when').disabled=!l
  if(!l){
    $('story').textContent='当前还没有内边。';$('lifeStep').textContent='';$('description').textContent=''
    controls();return
  }
  when=Math.min(last(),Math.max(when,l.t))
  $('when').min=l.t;$('when').max=last();$('when').value=when
  $('lifeStep').textContent='第 '+when+' 步'
  $('story').innerHTML=l.events.map((x,j)=>'<button class="'+(x.round==null?'':'action ')+(x.t===when?'now':'')+'" data-index="'+j+'">'+x.t+' 步 · '+x.label+(x.round==null?'':' ↗')+'</button>').join('')
  let count=0
  for(const [j,k] of [l.t,when,last()].entries()){
    const f=lab.frames[k][lane],g=view.paint('life'+j,f,view.full(),$('under').checked?'image':'grid',540)
    let n=0,mixed=0
    for(const [key,tags] of f.tags)if(tags.includes(l.id)){
      line(g,ends(key).map(i=>f.points[i]),aqua,4)
      n++;if(tags.length>1)mixed++
    }
    const row=story().rounds.find(x=>x.t===k)
    if(row&&row.event.winner>=0&&row.sources[row.event.winner].includes(l.id)){
      const a=row.event.attempts[row.event.winner]
      line(g,a.before.xy,red,3,true);line(g,a.newTrace[a.best].xy,orange,4)
    }
    $('life'+j+'Head').textContent=['形成','所选时刻','当前末帧'][j]+' · 第 '+k+' 步'
    $('life'+j+'Text').textContent=f.count+' 面 · '+(n?n+' 段延续'+(mixed?'（含接合）':''):'已无延续段')
    if(j===1)count=n
  }
  $('description').textContent=code[lane]+' 组 · '+l.label+'。'+(count?'绿色显示仍可追踪的线段。':'选中步已无这条边的延续段。')+
    ' 发生直接替换时，红色虚线为原边，橙色为新边。点带 ↗ 的节点查看该轮。'
  controls()
}
function focusRound(index,sync=true){
  r=index;round()
  if(sync&&current()){
    t=current().t;compare()
    const source=current().sources[selection]?.[0]
    if(source!=null){
      $('path').value=$('lane').value;when=t;lifeMenu(source)
    }
  }
}
function go(k){
  t=k;compare()
  const index=book().rounds.findLastIndex(v=>v.t<=k)
  if(index>=0&&index!==r)focusRound(index,false)
  if(track()&&k>=track().t){when=k;life()}
}

function animate(kind){
  if(busy||loading)return
  const was=animation===kind
  stop()
  if(was)return
  const a={all:[0,t,last(),120],cycle:[0,r,book().rounds.length-1,1300],trial:[0,num('tick'),6,500],track:[track()?.t,when,last(),130]}[kind]
  let k=a[1]===a[2]?a[0]:a[1]
  animation=kind;controls()
  function next(){
    if(kind==='all')go(k)
    if(kind==='cycle')focusRound(k)
    if(kind==='trial'){$('tick').value=k;inspect()}
    if(kind==='track'){when=k;life()}
    if(k>=a[2])stop()
    else{
      const pause=kind==='track'&&track().events.some(e=>e.t===k)
      k++;timer=setTimeout(next,pause?1000:a[3])
    }
  }
  next()
}
function linkLine(id){
  stop();$('path').value=$('lane').value;when=current().t;lifeMenu(id);$('life').scrollIntoView()
}
if(offline){
  $('kindBox').hidden=true
  for(const key of ['start','count','seed'])for(const o of [...$(key).options])
    if(!offline.manifest.some(m=>m[key]===+o.value))o.remove()
  $('foot').textContent=' 内含原图与实测轨迹，可离线浏览。'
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
for(const key of ['kind','start','count','seed'])$(key).onchange=load
$('file').onchange=()=>{file=$('file').files[0];load()}
$('run').onclick=compute
for(const id of ['base','show','tol','region'])$(id).onchange=compare
for(const id of ['stage','scope'])$(id).onchange=stats
$('play').onclick=()=>animate('all')
$('cycle').onclick=()=>animate('cycle')
$('trialPlay').onclick=()=>animate('trial')
$('track').onclick=()=>animate('track')
$('rewind').onclick=()=>{stop();go(0)}
$('timeline').oninput=()=>{stop();go(num('timeline'))}
$('faces').onchange=()=>{stop();go(lab.equal.get(num('faces')))}
$('target').onclick=()=>{stop();go(120)}
$('final').onclick=()=>{stop();go(200)}
$('lane').onchange=()=>{stop();focusRound(0,false)}
$('prev').onclick=()=>{stop();focusRound(r-1)}
$('next').onclick=()=>{stop();focusRound(r+1)}
$('rounds').onclick=ev=>{
  const b=ev.target.closest('button')
  if(b){stop();focusRound(+b.dataset.round)}
}
$('jump').onclick=()=>{stop();t=current().t;compare();$('compare').scrollIntoView()}
$('choices').onclick=ev=>{
  if(ev.target.dataset.choice!=null){stop();choose(+ev.target.dataset.choice)}
}
$('attempt').onchange=()=>{stop();choose(num('attempt'))}
for(const id of ['branch','zoom','background'])$(id).onchange=inspect
$('tick').oninput=()=>{stop();inspect()}
$('traceOld').onclick=()=>linkLine(current().sources[selection][0])
$('traceNew').onclick=()=>linkLine(current().newID)
$('path').onchange=()=>{stop();when=last();lifeMenu(story().splits[0]??0)}
$('first').onclick=()=>{stop();const l=story().lines[story().splits[0]];when=l.events[1]?.t??l.t;lifeMenu(l.id)}
$('line').onchange=()=>{stop();when=track().events[1]?.t??track().t;life()}
$('under').onchange=life
$('when').oninput=()=>{stop();when=num('when');life()}
$('story').onclick=ev=>{
  const i=ev.target.dataset.index
  if(i==null)return
  stop()
  const e=track().events[+i]
  when=e.t;life()
  if(e.round!=null){
    $('lane').value=$('path').value
    focusRound(e.round,false)
    $('repairs').scrollIntoView()
  }
}
load()
}
