// Event patches use identities immediately before the merge, including for trial states.
export function trial(before, a, k){
  const state=a.trace[k],p=before.points.slice(),c=before.colors.slice(),rings=before.faces.slice()
  a.moved.forEach((v,j)=>p[v]=state.xy[j])
  a.painted.forEach((i,j)=>c[i]=state.colors[j])
  a.ids.forEach((i,j)=>rings[i]=a.newFaces[j])
  const [u,v]=a.uv,b=a.src[1]
  const renumber=i=>i-(i>u)-(i>v)
  c.splice(b,1);rings.splice(b,1)
  return {loss:state.loss,colors:c,points:p.filter((_,i)=>i!==u&&i!==v),
          faces:rings.map(r=>r.map(renumber)),count:c.length}
}

// The forest preserves topological parentage while exchanges keep face IDs.
export class MergeBook {
  constructor(rings){
    this.roots=rings.map((_,i)=>({leaves:[i]}))
    this.events=[]
    this.faces=rings
  }
  append(f){
    let faces=this.faces,order=0
    for(const e of f.events){
      if(e.kind!=='merge'){
        faces=faces.slice()
        e.ids.forEach((id,j)=>faces[id]=e.newFaces[j])
        continue
      }
      const before={...e.before,faces,count:faces.length}
      const a=e.attempts[e.winner]
      const after=a?trial(before,a,a.best):before
      const index=this.events.length
      const record={e,before,after,a,index,order:++order}
      this.events.push(record)
      if(a){
        const [i,j]=a.src,children=[this.roots[i],this.roots[j]]
        this.roots[i]={children,index,leaves:children.flatMap(x=>x.leaves)}
        this.roots.splice(j,1)
        faces=after.faces
      }
    }
    if(faces.length!==f.count)throw Error('回放拓扑与帧内面数不符')
    this.faces=f.faces=faces
  }
}

export function deltaHits(before,after){
  const values=[0,0,0]
  before.forEach((p,j)=>{
    if(p.hit)values[after[j].hit?0:1]++
    else if(after[j].hit)values[2]++
  })
  return values
}
