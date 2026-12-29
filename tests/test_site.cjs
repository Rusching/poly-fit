// Exercise a subdirectory-only static host, then optionally the single-file build.
const {chromium}=require('playwright')
const assert=require('node:assert/strict')
const {resolve,extname,sep}=require('node:path')
const {readFile}=require('node:fs/promises')
const {pathToFileURL}=require('node:url')
const {createServer}=require('node:http')

const site=process.argv[3]?resolve(process.argv[3]):resolve(__dirname,'../site')
const project='https://github.com/Rusching/poly-fit'
const publicSite='https://rusching.github.io/poly-fit/'
const mime={'.js':'text/javascript','.html':'text/html','.css':'text/css','.svg':'image/svg+xml','.json':'application/json','.png':'image/png'}
const server=createServer(async(req,res)=>{
  try{
    assert.ok(req.url.startsWith('/poly-fit/'))
    const file=resolve(site,req.url.slice(10)||'index.html')
    assert.ok(file.startsWith(site+sep))
    const contents=await readFile(file)
    res.writeHead(200,{'Content-Type':mime[extname(file)]||'application/octet-stream'}).end(contents)
  }catch{res.writeHead(404).end()}
})

async function review(browser,url,all){
  const page=await browser.newPage({reducedMotion:'reduce',viewport:{width:1440,height:810}})
  const errors=[],requested=[]
  page.on('request',r=>{
    if(r.url().startsWith('http'))requested.push(r.url())
  })
  page.on('pageerror',e=>errors.push(e.message))
  page.on('requestfailed',r=>errors.push(r.url().slice(0,70)))
  page.on('response',r=>{if(!r.ok())errors.push(r.url().slice(0,70))})
  page.setDefaultTimeout(20000)
  await page.goto(url)
  const wait=()=>page.waitForFunction(()=>document.querySelectorAll('#compareTiles canvas').length===4 &&
    !document.querySelector('#time').disabled && !document.querySelector('#playerStatus').textContent)
  await wait()
  const featured=await page.locator('#sets').isVisible()
  const first=featured?'demo-red':'collins'
  assert.equal(await page.inputValue('#subjectSelect'),first)
  assert.equal(await page.locator('#heroPhoto').getAttribute('fetchpriority'),'high')
  assert.ok(await page.locator('#heroPhoto').evaluate(img=>img.complete&&img.naturalWidth===512))
  assert.equal(await page.locator('#divider').inputValue(),featured?'68':'45')
  assert.equal(await page.locator('#featuredCredit').isVisible(),featured)
  assert.equal(await page.locator('#scope option').count(),13)
  assert.equal(await page.locator('link[rel=canonical]').getAttribute('href'),publicSite)
  assert.equal(await page.locator('meta[property="og:image"]').getAttribute('content'),publicSite+'gallery/demo-red.png')
  assert.equal(await page.locator('header .repo').getAttribute('href'),project)
  assert.equal(await page.locator('#run .sourceLink').getAttribute('href'),project+'#readme')
  assert.match(await page.innerText('footer'),/Rusching · v0\.1\.0/)
  assert.ok(await page.evaluate(()=>[...document.querySelectorAll('nav a')].every(a=>document.querySelector(a.hash))))
  if(all){
    assert.ok(requested.every(src=>src.startsWith(url)))
    assert.deepEqual(requested.filter(src=>src.endsWith('.pf')),[url+'data/'+first+'.pf'])
    assert.deepEqual([...new Set(requested.filter(src=>src.includes('/gallery/')))],[url+'gallery/'+first+'.png'])
  }else assert.deepEqual(requested,[])
  assert.equal(await page.locator('#film button').count(),12)
  assert.equal(await page.locator('#scores tr').count(),6)
  assert.equal(await page.locator('.local').first().getAttribute('href'),'#run')
  await page.click('#grow')
  await page.waitForFunction(()=>+document.querySelector('#heroTime').value>1&&+document.querySelector('#heroTime').value<200)
  await page.click('#heroPlay')
  await page.click('#galleryMode [data-key=R]')
  await page.locator('#galleryTiles canvas').nth(1).click()
  assert.ok(await page.locator('#detail').isVisible())
  await page.click('#dismiss')
  const visited=new Set()
  for(const group of featured?['featured','study']:['study']){
    if(featured)await page.click('#sets [data-key="'+group+'"]')
    await wait()
    const ids=await page.locator('#film button').evaluateAll(els=>els.map(e=>e.dataset.key))
    assert.equal(ids.length,12)
    assert.equal(ids[0],group==='featured'?'demo-red':'collins')
    await page.locator('#film').scrollIntoViewIfNeeded()
    await page.waitForFunction(()=>Array.from(document.querySelectorAll('#film img')).every(i=>i.complete&&i.naturalWidth>0))
    for(const id of all?ids:[ids[0],ids.at(-1)]){
      await page.click('#film [data-key="'+id+'"]')
      await wait()
      visited.add(id)
      assert.equal(await page.inputValue('#subjectSelect'),id)
      assert.equal(await page.locator('#refs').isVisible(),group==='study')
      await page.locator('#eventPanel summary').click()
      await page.waitForSelector('#editPair canvas')
      await page.click('#editMethod [data-key=G]')
      assert.equal(await page.locator('#editTime').getAttribute('max'),'29')
      await page.click('#forwardEdit')
      assert.ok((await page.innerText('#editHeading')).includes('2'))
      await page.click('#editMethod [data-key="M2-240"]')
      assert.equal(await page.locator('#editTime').getAttribute('max'),'210')
      if(await page.isEnabled('#locate'))await page.click('#locate')
      assert.equal(await page.locator('#choices div').count(),3)
      await page.click('#sync')
      assert.ok(+await page.inputValue('#time')>=21)
      await page.locator('#eventPanel summary').click()
      await page.click('[data-t="0"]')
      const counts=()=>page.locator('#compareTiles figcaption span').allTextContents()
      assert.deepEqual((await counts()).slice(1),['30 faces','1 face','240 faces'])
      await page.click('[data-t="120"]')
      assert.deepEqual((await counts()).slice(1),['30 faces','30 faces','30 faces'])
      await page.click('#next');assert.equal(await page.inputValue('#time'),'121')
      await page.click('#prev')
    }
  }
  assert.equal(visited.size,(featured?2:1)*(all?12:2))
  for(const mode of ['grid','overlay','error','flat'])await page.click('#layers [data-key="'+mode+'"]')
  await page.check('#refs');await page.click('#zoom');await page.click('#play')
  await page.waitForFunction(()=>+document.querySelector('#time').value>121)
  await page.click('#play')
  await page.click('#sizes [data-key="80"]')
  assert.equal(await page.locator('#scores tr').count(),2)
  await page.click('#arch');await wait()
  assert.equal(await page.inputValue('#scope'),'arch')
  for(let i=0;i<6;i++){
    await page.selectOption('#fixture',String(i))
    assert.equal(await page.locator('#synthetic canvas').count(),3)
    assert.ok(!(await page.innerText('#synthetic')).includes('NaN'))
  }
  if(featured){
    await page.click('#sets [data-key="featured"]')
    await wait()
    assert.equal(await page.isChecked('#refs'),false)
    assert.equal(await page.locator('#refs').isVisible(),false)
    assert.equal(await page.inputValue('#scope'),'arch')
  }
  for(const width of [1440,1024,768,393,360,320]){
    await page.setViewportSize({width,height:840})
    assert.ok(await page.evaluate(()=>document.body.scrollWidth<=innerWidth),'Horizontal overflow '+width)
  }
  await page.click('nav a[href="#compare"]')
  assert.equal(new URL(page.url()).hash,'#compare')
  await page.click('header .local')
  assert.equal(new URL(page.url()).hash,'#run')
  if(!all)assert.deepEqual(requested,[])
  assert.deepEqual(errors,[])
  assert.ok(await page.locator('#notice').isHidden())
  await page.close()
  console.log((all?'Subdirectory':'Standalone')+' / '+(featured?'Featured + Study':'Study')+
    ' / '+visited.size+' replays, 6 fixtures and 6 widths passed')
}
async function missingAsset(browser,url){
  const page=await browser.newPage({reducedMotion:'reduce'})
  await page.route('**/data/*.pf',r=>r.fulfill({status:404}))
  await page.goto(url)
  await page.waitForSelector('#notice')
  assert.match(await page.innerText('#notice'),/Could not load data\/[^/]+\.pf/)
  await page.waitForSelector('#synthetic canvas')
  await page.unroute('**/data/*.pf')
  await page.locator('#film .active').click()
  await page.waitForFunction(()=>!document.querySelector('#time').disabled)
  assert.ok(await page.locator('#notice').isHidden())
  await page.close()
  console.log('Missing replay warning, independent shape data and retry passed')
}
async function main(){
  await new Promise(ok=>server.listen(0,'127.0.0.1',ok))
  const browser=await chromium.launch({channel:'chrome',headless:true})
  try{
    const url='http://127.0.0.1:'+server.address().port+'/poly-fit/'
    await review(browser,url,true)
    await missingAsset(browser,url)
    if(process.argv[2])await review(browser,pathToFileURL(resolve(process.argv[2])).href,false)
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>server.close())
