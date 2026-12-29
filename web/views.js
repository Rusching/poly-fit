const NAVY = '#172a3a', TEAL = '#008b85', ORANGE = '#f36b27', PURPLE = '#8354bf'

// Per-pixel RGB RMSE, kept on one scale throughout a run.
const stops = [[0,16,30,51], [.1,11,173,167], [.25,255,205,88], [.5,236,73,65]]
const heat = Array.from({length: 501}, (_, i) => {
  const t = i/1000
  const j = stops.findIndex((v,k) => k > 0 && t <= v[0])
  const a = stops[j-1], b = stops[j]
  return [1,2,3].map(k => Math.round(a[k] + (b[k]-a[k]) * (t-a[0])/(b[0]-a[0])))
})
const rgb = c => [0,1,2].map(k => Math.min(255,Math.max(0,Math.round(255*c[k]))))

// Keep the first face's winding for the outward normal (dy,-dx).
export function collectEdges(faces) {
  const edges = new Map()
  faces.forEach((face,i) => {
    let a = face.at(-1)
    for (const b of face) {
      const key = a < b ? a+':'+b : b+':'+a
      if (edges.has(key)) edges.get(key).j = i
      else edges.set(key,{a,b,i,j:-1})
      a = b
    }
  })
  return Array.from(edges.values())
}

// Each scanline interval belongs to the face to the right of the crossing.
// Rasterizing one shared edge once avoids alpha gaps even for concave rings.
export function rasterize(out, edges, points, colors, sx, sy, input = null) {
  const {width:w, height:h, data} = out
  const rows = Array.from({length:h}, () => [])
  for (const {a,b,i,j} of edges) {
    let [x,y] = points[a], [u,v] = points[b]
    const face = y > v ? i : j
    if (face < 0 || y === v) continue
    if (y > v) { [x,u] = [u,x]; [y,v] = [v,y] }
    const end = Math.min(h,Math.ceil(v*sy-.5))
    const dx = (u-x)*sx/((v-y)*sy)
    for (let r=Math.max(0,Math.ceil(y*sy-.5)); r<end; r++) {
      rows[r].push([x*sx+(r+.5-y*sy)*dx,face])
    }
  }
  // Fill large, uniform intervals as packed pixels in the canvas's native byte order.
  const packed = new Uint32Array(data.buffer)
  const palette = input ? colors : Array.from(colors,c =>
    new Uint32Array(new Uint8Array([...rgb(c),255]).buffer)[0])
  for (let r=0; r<h; r++) {
    const row = rows[r].sort((a,b) => a[0]-b[0])
    let start = r*w
    for (let i=0; i<row.length; i++) {
      const end = r*w+(i+1 === row.length ? w : Math.max(0,Math.min(w,Math.ceil(row[i+1][0]-.5))))
      const c = palette[row[i][1]]
      if (!input) packed.fill(c,start,end)
      else for (let pos=4*start; pos<4*end; pos+=4) {
        const dr = input[pos]/255-c[0], dg = input[pos+1]/255-c[1], db = input[pos+2]/255-c[2]
        const p = heat[Math.min(500,Math.round(1000*Math.sqrt((dr*dr+dg*dg+db*db)/3)))]
        data[pos] = p[0]
        data[pos+1] = p[1]
        data[pos+2] = p[2]
        data[pos+3] = 255
      }
      start = end
    }
  }
}

// Compute the difference of squared RGB errors, with symmetric pixel ties.
function pressure(pixels,w,h,x,y,a,b) {
  let sum = 0, count = 0
  for (let r=Math.max(0,Math.ceil(y)-1); r<=Math.min(h-1,Math.floor(y)); r++) {
    for (let c=Math.max(0,Math.ceil(x)-1); c<=Math.min(w-1,Math.floor(x)); c++) {
      const offset = 4*(w*r+c)
      for (let k=0; k<3; k++) {
        const value = pixels[offset+k]/255
        sum += (value-a[k])**2-(value-b[k])**2
      }
      count++
    }
  }
  return count ? sum/count : 0
}

// Limit dense outliers while retaining direction and relative magnitude.
function arrows(ctx, vectors, color, size) {
  const lengths = vectors.map(v => Math.hypot(v[2],v[3])).filter(x => x>1e-15).sort((a,b) => a-b)
  if (!lengths.length) return
  const ref = lengths[Math.floor(.9*lengths.length)]
  ctx.beginPath()
  for (const [x,y,dx,dy] of vectors) {
    const m = Math.hypot(dx,dy)
    const len = size*Math.min(1.4,Math.sqrt(m/ref))
    if (len < size*.16 || m <= 1e-15) continue
    const tx = x+len*dx/m, ty = y+len*dy/m
    const k = Math.min(.37*len,.27*size)/m
    ctx.moveTo(x,y)
    ctx.lineTo(tx,ty)
    ctx.lineTo(tx-k*(dx+.6*dy),ty-k*(dy-.6*dx))
    ctx.moveTo(tx,ty)
    ctx.lineTo(tx-k*(dx-.6*dy),ty-k*(dy+.6*dx))
  }
  ctx.strokeStyle = color
  ctx.stroke()
}

// Synchronized diagnostic views. All public coordinates are working-image pixels.
export class Views {
  constructor(canvases,source,faces) {
    this.canvases = canvases
    this.faces = faces
    this.edges = collectEdges(faces)
    this.source = source
    const {width:w,height:h} = source
    this.w = w
    this.h = h
    this.input = source.getContext('2d').getImageData(0,0,w,h).data
    const s = Math.max(1,960/Math.max(w,h))
    for (const [key,canvas] of Object.entries(canvases)) {
      canvas.width = key === 'error' ? w : Math.max(1,Math.round(s*w))
      canvas.height = key === 'error' ? h : Math.max(1,Math.round(s*h))
    }
    this.preview = new ImageData(canvases.recon.width,canvases.recon.height)
    this.map = new ImageData(w,h)
  }

  // Edges are split at every pixel crossing for the selected vertex's gradient.
  contributions(index,frame) {
    const {points,colors} = frame
    const result = []
    for (const {a,b,i,j} of this.edges) {
      if (j < 0 || (a !== index && b !== index)) continue
      const [x,y] = points[a], dx = points[b][0]-x, dy = points[b][1]-y
      const cuts = [0,1]
      for (const [from,d] of [[x,dx],[y,dy]]) {
        const to = from+d
        for (let k=Math.floor(Math.min(from,to))+1; k<Math.max(from,to); k++) cuts.push((k-from)/d)
      }
      cuts.sort((u,v) => u-v)
      let sum = 0
      for (let k=1; k<cuts.length; k++) {
        const t = (cuts[k]+cuts[k-1])/2
        const dp = pressure(this.input,this.w,this.h,x+t*dx,y+t*dy,colors[i],colors[j])
        sum += dp*(cuts[k]-cuts[k-1])*(index===a ? 1-t : t)
      }
      sum /= 3*this.w*this.h
      result.push({other:index===a?b:a, gx:dy*sum, gy:-dx*sum})
    }
    return result
  }

  // The vertex wins a hit near the perimeter. Otherwise test ring parity.
  hit(x,y,r,frame) {
    const points = frame.points
    let selected = -1, best = r*r
    for (let i=0; i<points.length; i++) {
      const d = (points[i][0]-x)**2+(points[i][1]-y)**2
      if (d<=best) { best = d; selected = i }
    }
    if (selected>=0) return {selected,face:-1}
    const face = this.faces.findIndex(ring => {
      let inside = false, [u,v] = points[ring.at(-1)]
      for (const vertex of ring) {
        const [p,q] = points[vertex]
        if ((v>y)!==(q>y) && x<u+(p-u)*(y-v)/(q-v)) inside = !inside
        u=p
        v=q
      }
      return inside
    })
    return {selected,face}
  }

  // Scale line work in screen pixels, independent of input resolution.
  wire(canvas,frame,opt,history,index,overlay) {
    const {points,colors,pins} = frame
    const ctx = canvas.getContext('2d')
    const {width,height} = canvas.getBoundingClientRect()
    const px = 1/(Math.min(width/this.w,height/this.h)||320/Math.max(this.w,this.h))
    const spacing = Math.sqrt(this.w*this.h/this.faces.length)
    const size = Math.max(.55,Math.min(1,spacing/(21*px)))
    ctx.setTransform(canvas.width/this.w,0,0,canvas.height/this.h,0,0)
    ctx.lineJoin = ctx.lineCap = 'round'
    if (overlay) {
      ctx.drawImage(this.source,0,0,this.w,this.h)
      if (!opt.overlay) return
    } else {
      ctx.fillStyle = '#f7faf8'
      ctx.fillRect(0,0,this.w,this.h)
    }
    if (this.faces[opt.face]) {
      ctx.beginPath()
      for (const v of this.faces[opt.face]) ctx.lineTo(...points[v])
      ctx.closePath()
      ctx.fillStyle = '#ff963942'
      ctx.fill()
      ctx.lineWidth = 3*px
      ctx.strokeStyle = ORANGE
      ctx.stroke()
    }
    ctx.beginPath()
    for (const {a,b} of this.edges) {
      ctx.moveTo(...points[a])
      ctx.lineTo(...points[b])
    }
    ctx.strokeStyle = overlay ? '#111d34b0' : NAVY
    ctx.lineWidth = size*px*(overlay ? 1.7 : 1)
    ctx.stroke()
    if (overlay) {
      ctx.strokeStyle = '#fffef8e6'
      ctx.lineWidth = .85*size*px
      ctx.stroke()
    } else {
      if (opt.trajectory && index > 0) {
        const n = Math.min(index,24)
        const samples = Array.from({length:n+1},(_,i) => history[Math.round(i*index/n)].points)
        ctx.beginPath()
        for (let v=0; v<points.length; v++) {
          ctx.moveTo(...samples[0][v])
          for (let i=1; i<=n; i++) ctx.lineTo(...samples[i][v])
        }
        ctx.strokeStyle = '#d1522177'
        ctx.lineWidth = 1.45*size*px
        ctx.stroke()
      }
      ctx.lineWidth = 1.45*size*px
      const length = Math.min(19*px,spacing*.69)
      if (opt.forces) {
        const forces = []
        for (const {a,b,i,j} of this.edges) {
          if (j<0) continue
          const [x,y] = points[a], dx = points[b][0]-x, dy = points[b][1]-y
          const d = Math.hypot(dx,dy)
          if (d<5*px) continue
          const count = Math.max(1,Math.round(d/(21*px)))
          for (let k=0; k<count; k++) {
            const u = x+dx*(k+.5)/count, v = y+dy*(k+.5)/count
            const p = pressure(this.input,this.w,this.h,u,v,colors[i],colors[j])/d
            forces.push([u,v,-dy*p,dx*p])
          }
        }
        arrows(ctx,forces,PURPLE,length*.72)
      }
      if (opt.gradient) arrows(ctx,Array.from(frame.gradient,([x,y],i)=>[...points[i],-x,-y]),TEAL,length)
      if (opt.delta) arrows(ctx,Array.from(frame.delta,(d,i)=>[...points[i],...d]),ORANGE,length)
      if (opt.vertices) {
        ctx.beginPath()
        const r = 2.15*size*px
        for (const [x,y] of points) {
          ctx.moveTo(x+r,y)
          ctx.arc(x,y,r,0,Math.PI*2)
        }
        ctx.fillStyle = TEAL
        ctx.fill()
        ctx.lineWidth = .8*size*px
        ctx.strokeStyle = '#faffff'
        ctx.stroke()
      }
      for (const pin of pins) {
        const [x,y] = points[pin]
        ctx.fillStyle = NAVY
        ctx.fillRect(x-4*px,y-4*px,8*px,8*px)
        ctx.fillStyle = '#ffcd58'
        ctx.fillRect(x-2*px,y-2*px,4*px,4*px)
      }
    }
    if (points[opt.selected]) {
      ctx.beginPath()
      ctx.arc(...points[opt.selected],5*px,0,Math.PI*2)
      ctx.lineWidth = 4*px
      ctx.strokeStyle = '#fff'
      ctx.stroke()
      ctx.lineWidth = 2.4*px
      ctx.strokeStyle = ORANGE
      ctx.stroke()
    }
  }

  // The heatmap samples centers and is never used for the numerical objective.
  render(frame,options,history,index) {
    const {original,recon,mesh,error} = this.canvases
    this.wire(original,frame,options,history,index,true)
    this.wire(mesh,frame,options,history,index,false)
    rasterize(this.preview,this.edges,frame.points,frame.colors,recon.width/this.w,recon.height/this.h)
    recon.getContext('2d').putImageData(this.preview,0,0)
    rasterize(this.map,this.edges,frame.points,frame.colors,1,1,this.input)
    error.getContext('2d').putImageData(this.map,0,0)
  }

  // Render a clean, opaque supersampled PNG at the working image resolution.
  png(frame) {
    const canvas = document.createElement('canvas')
    const scale = 3
    canvas.width = this.w*scale
    canvas.height = this.h*scale
    const pixels = new ImageData(canvas.width,canvas.height)
    rasterize(pixels,this.edges,frame.points,frame.colors,scale,scale)
    canvas.getContext('2d').putImageData(pixels,0,0)
    const output = document.createElement('canvas')
    output.width = this.w
    output.height = this.h
    const ctx = output.getContext('2d')
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(canvas,0,0,this.w,this.h)
    return output.toDataURL('image/png')
  }

  // Preserve shared coordinates in editable polygons, without guide strokes.
  svg(frame) {
    const {points,colors} = frame
    const polygons = this.faces.map((ring,i) => {
      const pairs = Array.from(ring,id => points[id].join(',')).join(' ')
      return `  <polygon fill="rgb(${rgb(colors[i]).join(',')})" points="${pairs}"/>`
    })
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${this.w}" height="${this.h}" viewBox="0 0 ${this.w} ${this.h}" shape-rendering="crispEdges">\n${polygons.join('\n')}\n</svg>`
  }
}
