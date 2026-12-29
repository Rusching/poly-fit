import {collectEdges} from './views.js'

// One undirected segment may be descended from two arms after a junction is removed.
export function segment(a,b){return a<b?a+':'+b:b+':'+a}
export function ends(key){return key.split(':').map(Number)}

export class Lineage {
  constructor(faces){
    this.lines=[]
    this.splits=[]
    this.rounds=[]
    this.map=new Map()
    this.accepted=0
    for(const e of collectEdges(faces)){
      if(e.j>=0)this.birth(e.a,e.b,0,'初始内边 '+(this.lines.length+1))
    }
  }
  birth(u,v,t,label){
    const id=this.lines.length
    this.lines.push({id,t,label,events:[{t,label:'形成'}]})
    this.map.set(segment(u,v),[id])
    return id
  }
  mark(ids,t,label,round){
    for(const id of ids)this.lines[id].events.push({t,label,round})
  }
  // Carry an existing host through the insertion of an extra junction.
  divide(edit,t,round){
    const [u,v]=edit.uv
    for(const tip of [u,v]){
      const neighbors=new Set()
      for(const f of edit.newFaces){
        const i=f.indexOf(tip)
        if(i>=0){
          neighbors.add(f[(i+1)%f.length])
          neighbors.add(f[(i+f.length-1)%f.length])
        }
      }
      neighbors.delete(u);neighbors.delete(v)
      if(neighbors.size!==2)throw Error('新增端点的宿主边不完整')
      const [x,y]=neighbors,key=segment(x,y)
      if(!this.map.has(key))continue
      const tags=this.map.get(key)
      this.map.delete(key)
      this.map.set(segment(x,tip),tags);this.map.set(segment(tip,y),tags)
      this.mark(tags,t,'被新端点细分',round)
    }
  }
  merge(a,t,round){
    const [u,v]=a.uv,key=segment(u,v)
    const source=this.map.get(key)
    this.map.delete(key)
    this.mark(source,t,a.mode==='local'?'一段被原地重切':'一段被移往异区',round)
    for(const tip of [u,v]){
      const arms=[]
      for(const [k,ids] of this.map){
        const points=ends(k)
        if(points.includes(tip)){
          arms.push({x:points.find(x=>x!==tip),ids})
          this.map.delete(k)
        }
      }
      if(!arms.length)continue
      if(arms.length!==2)throw Error('合并时外臂数量不符')
      const tags=[...new Set(arms.flatMap(x=>x.ids))]
      this.map.set(segment(arms[0].x,arms[1].x),tags)
      this.mark(tags,t,'移除接点并接合外臂',round)
    }
  }
  exchange(e,t){
    const [u,v]=e.uv,key=segment(u,v)
    this.mark(this.map.get(key),t,'一段因 T1 换边退出')
    this.map.delete(key)
    const after=new Set(collectEdges(e.newFaces).map(edge=>segment(edge.a,edge.b)))
    for(const [k,tags] of [...this.map]){
      const pair=ends(k)
      if(after.has(k)||!pair.includes(u)&&!pair.includes(v))continue
      const moved=pair.map(x=>x===u?v:x===v?u:x)
      const next=segment(...moved)
      if(!after.has(next))throw Error('换边后的外臂不完整')
      this.map.delete(k);this.map.set(next,tags)
      this.mark(tags,t,'T1 调整端点')
    }
    this.birth(u,v,t,'T1 新边 · 第 '+t+' 步')
  }
  // Repair always follows this step's growth. Rejected candidates leave all labels intact.
  update(previous,frame,t){
    const mesh=frame.faces=frame.events.length?previous.slice():previous
    if(frame.events.length)this.map=new Map(this.map)
    for(const e of frame.events){
      let edit=e
      if(e.kind==='repair'){
        const round=this.rounds.length
        const sources=e.attempts.map(a=>this.map.get(segment(...a.uv)))
        const row={event:e,t,round,sources,count:frame.count}
        this.rounds.push(row)
        if(e.winner<0)continue
        this.accepted++
        edit=e.attempts[e.winner]
        this.merge(edit,t,round)
        this.divide(edit,t,round)
        row.newID=this.birth(...edit.uv,t,'纠错新边 · 第 '+t+' 步')
        this.lines[row.newID].events[0].round=round
      }else if(e.kind==='split'){
        this.divide(e,t)
        this.splits.push(this.birth(...e.uv,t,'第 '+(this.splits.length+1)+' 刀'))
      }else this.exchange(e,t)
      edit.ids.forEach((id,i)=>mesh[id]=edit.newFaces[i])
    }
    if(frame.events.length){
      const inner=collectEdges(mesh).filter(e=>e.j>=0)
      if(inner.length!==this.map.size||inner.some(e=>!this.map.has(segment(e.a,e.b))))throw Error('内边追踪与实际网格不匹配')
    }
    frame.tags=this.map
    frame.accepted=this.accepted
    frame.rounds=this.rounds.length
  }
}
