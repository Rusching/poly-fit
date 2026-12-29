// Run with a portrait-enabled lab URL and the standalone comparison file.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const {pathToFileURL} = require('node:url')
const {resolve} = require('node:path')

async function verify(page, address, live) {
  const errors = []
  page.on('pageerror', error=>errors.push(error.message))
  const text = id=>page.textContent('#'+id)
  const click = id=>page.click('#'+id)
  const wait = (id,value)=>page.waitForFunction(([k,v])=>document.getElementById(k).textContent===v,[id,value])
  const plotsEqual = ()=>page.evaluate(()=>document.getElementById('group').toDataURL()===document.getElementById('local').toDataURL())
  const idle = ()=>page.waitForSelector(live?'#run:enabled':'#play:enabled')
  await page.goto(address)
  await idle()
  assert.match(await text('identity'),/人像/)
  if(live) {
    await page.fill('#steps','100')
    await click('init')
    await idle()
  } else {
    assert.equal(await text('old'),'0.010195')
    assert.equal(await text('new'),'0.006914')
    await click('first')
  }
  assert.equal(await plotsEqual(),true)
  assert.equal(await text('change'),'相同')
  if(live){
    await click('run')
    await page.waitForFunction(()=>+document.querySelector('#idx').textContent>=3)
    await click('run')
    await wait('status','已暂停')
    assert.ok(+await text('idx')<100)
    await click('run')
    await wait('status','已完成')
  }else{
    await click('play')
    await page.waitForFunction(()=>+document.querySelector('#idx').textContent>3)
    await click('play')
    await click('last')
  }
  assert.equal(await plotsEqual(),false)
  assert.ok(+await text('new') < +await text('old'))
  await click('first')
  await click('next')
  assert.equal(await text('idx'),'1')
  await click('prev')
  assert.equal(await plotsEqual(),true)
  for(const mode of ['wire','overlay','flat'])await page.click('[data-mode='+mode+']')
  await click('zoom')
  await page.selectOption('#kind','B')
  if(live){
    await page.fill('#steps','500')
    await click('init')
    await idle()
    assert.equal(await plotsEqual(),true)
    await click('run')
    await wait('status','已完成')
  }else await idle()
  await wait('idx','500')
  assert.equal(await text('old'),'0.016136')
  assert.equal(await text('new'),'0.001106')
  await click('truth')
  const result = await page.evaluate(()=>['group','local'].map(id=>document.getElementById(id).toDataURL()))
  if(!live){
    await page.selectOption('#count','2')
    await idle()
    assert.ok(+await text('new')>.08)
    await page.selectOption('#seed','1')
    await idle()
    assert.equal(await text('old'),await text('new'))
    await page.selectOption('#kind','A')
    await idle()
    await page.selectOption('#count','1000')
    await idle()
    await click('first')
    assert.equal(await plotsEqual(),true)
  }
  await page.setViewportSize({width:390,height:844})
  assert.equal(await page.evaluate(()=>document.body.scrollWidth<=window.innerWidth),true)
  assert.deepEqual(errors,[])
  return result
}

async function main(){
  const browser=await chromium.launch({channel:'chrome',headless:true})
  try {
    const results=[]
    for(const live of [true,false]){
      const page=await browser.newPage({viewport:{width:1366,height:810}})
      page.setDefaultTimeout(20000)
      const url=live ? process.argv[2] : pathToFileURL(resolve(process.argv[3])).href
      results.push(await verify(page,url,live))
      await page.close()
    }
    assert.deepEqual(results[0],results[1])
    console.log('Paired comparison passed. Live and offline diagonal renders match exactly.')
  } finally { await browser.close() }
}
main().catch(error=>{console.error(error);process.exitCode=1})
