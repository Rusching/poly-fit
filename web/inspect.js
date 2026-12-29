import {collectEdges,rasterize} from './views.js'

// Share exactly the same projected geometry and reference metric in both experiments.
export function inspectMesh(lab){
  const $=id=>document.getElementById(id)
  // Reference evaluation is independent of mesh creation and optimization.
  function sample(regions){
    const out=[]
    regions.forEach((r,id)=>r.lines.forEach(line=>{
      for(let i=1;i<line.length;i++){
        const [x,y]=line[i-1],dx=line[i][0]-x,dy=line[i][1]-y
        const len=Math.hypot(dx,dy),n=Math.ceil(len)
        for(let j=0;j<n;j++)out.push({x:x+dx*(j+.5)/n,y:y+dy*(j+.5)/n,u:dx/len,v:dy/len,id})
      }
    }))
    return out
  }
  function geometry(f){
    if(f.edges)return
    f.edges=collectEdges(f.faces)
    const y=f.colors.map(c=>.299*c[0]+.587*c[1]+.114*c[2])
    f.visible=f.edges.filter(e=>e.j>=0&&Math.abs(y[e.i]-y[e.j])>=.08)
  }
  function measure(f,ref,tol){
    geometry(f)
    const edges=f.visible.map(({a,b})=>{
      const [x,y]=f.points[a],dx=f.points[b][0]-x,dy=f.points[b][1]-y,d=Math.hypot(dx,dy)
      return {x,y,u:dx/d,v:dy/d,d}
    })
    return ref.map(pt=>{
      let dist=Math.hypot(lab.width,lab.height),hit=false
      for(const e of edges){
        const dx=pt.x-e.x,dy=pt.y-e.y,t=Math.max(0,Math.min(e.d,dx*e.u+dy*e.v))
        const r=Math.hypot(dx-e.u*t,dy-e.v*t)
        dist=Math.min(dist,r)
        if(r<=tol+1e-12&&Math.abs(pt.u*e.u+pt.v*e.v)>=Math.cos(Math.PI/9)-1e-12)hit=true
      }
      return {...pt,dist,hit}
    })
  }
  function bounds(points,margin,aspect){
    const x=points.map(p=>p[0]),y=points.map(p=>p[1])
    const l=Math.min(...x),r=Math.max(...x),t=Math.min(...y),b=Math.max(...y)
    let w=r-l+2*margin,h=b-t+2*margin
    w=Math.min(lab.width,Math.max(w,h*aspect));h=Math.min(lab.height,Math.max(h,w/aspect))
    return [Math.max(0,Math.min(lab.width-w,(l+r-w)/2)),Math.max(0,Math.min(lab.height-h,(b+t-h)/2)),w,h]
  }
  const full=()=>[0,0,lab.width,lab.height]
  function path(ctx,points,closed=false){
    ctx.beginPath()
    points.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y))
    if(closed)ctx.closePath()
  }
  function stroke(ctx,points,ink,width,closed=false){
    path(ctx,points,closed);ctx.strokeStyle=ink;ctx.lineWidth=width;ctx.stroke()
  }
  function outline(ctx,points,ink,width,closed=false){
    stroke(ctx,points,'#001815c9',width*2,closed);stroke(ctx,points,ink,width,closed)
  }
  function paint(id,f,box,mode,size=740,aspect=0){
    geometry(f)
    const canvas=$(id),[x,y,w,h]=box
    const ratio=aspect||w/h
    canvas.width=Math.max(1,Math.round(size*Math.min(1,2/Math.max(1,1/ratio))))
    canvas.height=Math.max(1,Math.round(canvas.width/ratio));size=canvas.width
    const ctx=canvas.getContext('2d'),s=Math.min(size/w,canvas.height/h)
    const ox=(size-w*s)/2,oy=(canvas.height-h*s)/2
    ctx.fillStyle='#172928';ctx.fillRect(0,0,size,canvas.height)
    ctx.setTransform(s,0,0,s,ox-x*s,oy-y*s);ctx.lineJoin='round';ctx.lineCap='round'
    const unit=size/500/s
    if(mode==='image'||mode==='visible')ctx.drawImage(lab.input,0,0)
    else{
      const pixels=ctx.createImageData(size,canvas.height)
      const offset=f.points.map(p=>[p[0]-x+ox/s,p[1]-y+oy/s])
      rasterize(pixels,f.edges,offset,f.colors,s,s)
      ctx.putImageData(pixels,0,0)
      ctx.fillStyle='#172928'
      if(x===0&&ox>0)ctx.fillRect(-ox/s,0,ox/s,lab.height)
      if(x+w>=lab.width&&ox>0)ctx.fillRect(lab.width,0,ox/s,lab.height)
    }
    if(mode==='grid'||mode==='visible'){
      const visible=mode==='visible'
      for(const {a,b,j} of visible?f.visible:f.edges){
        if(j<0)continue
        const segment=[f.points[a],f.points[b]]
        if(visible)outline(ctx,segment,'#ffffffed',unit*1.08)
        else stroke(ctx,segment,'#172e2b9c',unit*.92)
      }
    }
    return {ctx,unit}
  }
  return {sample,geometry,measure,bounds,full,path,stroke,outline,paint}
}
