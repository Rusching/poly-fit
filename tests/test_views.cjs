// Browser checks against a known two-tone image, independent of Python.
const {chromium} = require('playwright')
const {readFileSync} = require('node:fs')
const {join} = require('node:path')

async function testViews() {
  const browser = await chromium.launch({channel:'chrome',headless:true})
  try {
    const page = await browser.newPage()
    const source = readFileSync(join(__dirname,'../web/views.js'),'utf8')
    await page.evaluate(async code => {
      const url = URL.createObjectURL(new Blob([code],{type:'text/javascript'}))
      const {Views} = await import(url)
      const assert = (ok,message) => { if (!ok) throw Error(message) }
      const canvas = () => document.createElement('canvas')
      const context = c => c.getContext('2d',{willReadFrequently:true})
      const pixel = (c,x,y) => context(c).getImageData(x,y,1,1).data.join(',')
      const src = canvas()
      src.width = 100
      src.height = 60
      context(src).fillRect(0,0,60,60)
      context(src).fillStyle = 'white'
      context(src).fillRect(60,0,40,60)
      const panels = {original:canvas(),recon:canvas(),mesh:canvas(),error:canvas()}
      for (const panel of Object.values(panels)) {
        panel.style.width = '250px'
        document.body.append(panel)
      }
      const frame = {
        points:[[0,0],[40,0],[100,0],[100,60],[40,60],[0,60]],
        colors:[[0,0,0],[2/3,2/3,2/3]], pins:[4],
        gradient:Array(6).fill([-.01,.01]), delta:Array(6).fill([.01,0])
      }
      const views = new Views(panels,src,[[0,1,4,5],[1,2,3,4]])
      views.render(frame,{selected:-1,face:-1},[frame],0)
      assert(pixel(panels.recon,383,100)==='0,0,0,255','Left color at edge')
      assert(pixel(panels.recon,384,100)==='170,170,170,255','Right color at edge')
      assert(pixel(panels.error,2,8)==='16,30,51,255','Exact match')
      assert(pixel(panels.error,42,8)==='236,73,65,255','High error')
      assert(views.hit(41,1,2,frame).selected===1,'Nearest vertex')
      assert(views.hit(55,21,2,frame).face===1,'Face interior')
      const [g] = views.contributions(1,frame)
      assert(g.other===4 && Math.abs(g.gx+2/900)<1e-12 && g.gy===0,'Endpoint derivative')
      const wire = panels.mesh.toDataURL()
      const opts = {overlay:true,trajectory:true,gradient:true,delta:true,vertices:true,forces:true,selected:1,face:1}
      views.render(frame,opts,Array(101).fill(frame),100)
      assert(panels.mesh.toDataURL()!==wire,'Overlay drawing')
      const image = new Image()
      image.src = views.png(frame)
      await image.decode()
      assert(image.width===100 && image.height===60,'PNG dimensions')
      const dest = canvas()
      context(dest).drawImage(image,0,0)
      assert(pixel(dest,8,8)==='0,0,0,255' && pixel(dest,80,8)==='170,170,170,255','Clean PNG colors')
      const doc = new DOMParser().parseFromString(views.svg(frame),'image/svg+xml')
      const faces = doc.querySelectorAll('polygon')
      assert(faces.length===2 && faces[1].getAttribute('points')==='40,0 100,0 100,60 40,60','SVG coordinates')

      // A U-shaped region intersects one row twice. Reverse edge ownership at a notch.
      const u = new Views(panels,src,[[0,1,2,3,4,5,6,7],[4,3,6,5]])
      const shape = {...frame, points:[[0,0],[100,0],[100,60],[65,60],[65,15],[25,15],[25,60],[0,60]]}
      u.render(shape,{},[shape],0)
      assert(pixel(panels.recon,100,300)==='0,0,0,255','U left')
      assert(pixel(panels.recon,500,300)==='170,170,170,255','U notch')
      assert(pixel(panels.recon,800,300)==='0,0,0,255','U right')
      assert(u.hit(50,50,2,shape).face===1 && u.hit(50,5,2,shape).face===0,'Concave hit')
      const diagonal = {...frame,
        points:frame.points.map(([x,y],i) => new Float64Array([i===4?80:x,y])),
        colors:[new Float64Array([0,0,0]),new Float64Array([1,1,1])]}
      const [a] = views.contributions(1,diagonal), [b] = views.contributions(4,diagonal)
      assert(Math.abs(a.gx+.0025)<1e-12 && Math.abs(a.gy-1/600)<1e-12,
        'Slanted edge partial gradient')
      assert(Math.abs(a.gx+b.gx)<1e-12 && Math.abs(a.gy+b.gy)<1e-12,
        'Opposite rotations cancel translation')
      const tie = {...diagonal,points:frame.points.map(([x,y]) => [x===40?60:x,y])}
      assert(views.contributions(1,tie)[0].gx===0,'Symmetry along pixel seam')
      panels.mesh.style.width = '500px'
      views.render(diagonal,opts,[diagonal],0)
      assert(pixel(panels.recon,500,300)==='0,0,0,255','Scaled slanted reconstruction')
      assert(views.preview.data.every((v,i) => i%4!==3 || v===255),'No transparent seams')
      URL.revokeObjectURL(url)
    },source)
    console.log('Views passed: colors, edges, gradient, heat, overlays, hit, PNG, SVG and concave faces')
  } finally {
    await browser.close()
  }
}

testViews().catch(error => { console.error(error); process.exitCode=1 })
