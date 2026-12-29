// Run from the repository root with node tests/test_studio.cjs and local Chrome.
const assert = require('node:assert/strict')
const {spawn} = require('node:child_process')
const {readFile, unlink} = require('node:fs/promises')
const {tmpdir} = require('node:os')
const {randomUUID} = require('node:crypto')
const {resolve} = require('node:path')
const {pathToFileURL} = require('node:url')
const {chromium} = require('playwright')

// The ephemeral loopback port isolates this run from open interactive sessions.
function localServer() {
  const child = spawn(process.env.PYTHON || 'python', ['server.py', '--studio', '--no-browser'], {
    cwd: resolve(__dirname, '..'), windowsHide: true, stdio: ['ignore', 'pipe', 'inherit'],
    env: {...process.env, OPENBLAS_NUM_THREADS: '1', PYTHONDONTWRITEBYTECODE: '1'}
  })
  const ready = new Promise((fulfill, reject) => {
    const timer = setTimeout(() => reject(Error('Local server did not start')), 60000)
    child.once('error', err => { clearTimeout(timer); reject(err) })
    child.once('exit', code => { clearTimeout(timer); reject(Error('Server exit ' + code)) })
    let output = ''
    child.stdout.on('data', bytes => {
      output += bytes
      const address = output.match(/http:\/\/127\.0\.0\.1:\d+\/studio\.html/)
      if (address) { clearTimeout(timer); fulfill(address[0]) }
    })
  })
  return {child, ready}
}

async function testStudio() {
  const server = localServer()
  const offline = resolve(tmpdir(), 'replay-'+randomUUID()+'.html')
  let browser
  try {
    const url = await server.ready
    browser = await chromium.launch({channel:'chrome', headless:true, timeout:90000})
    const context = await browser.newContext({viewport:{width:1440, height:980},acceptDownloads:true})
    context.setDefaultTimeout(45000)
    const errors = []
    context.on('page', tab => tab.on('pageerror', err => errors.push(err.message)))
    context.on('response', r => {
      if (r.status() >= 400 && !r.url().endsWith('favicon.ico')) errors.push(r.status() + ' ' + r.url())
    })
    const page = await context.newPage()
    const click = id => page.click('#'+id)
    const ready = () => page.waitForFunction(() => document.querySelector('#one:enabled') &&
      document.querySelector('#canvases figure span') && document.querySelector('#canvases canvas'))
    const status = text => page.waitForFunction(t =>
      document.querySelector('#status').textContent.includes(t), text)
    const seek = () => page.inputValue('#seek').then(Number)
    const counts = () => page.locator('#canvases figure:not(:first-child) span')
      .allTextContents().then(labels => labels.map(s => parseInt(s, 10)))
    const fingerprints = () => page.locator('#canvases canvas').evaluateAll(canvases =>
      canvases.map(c => c.toDataURL().length))
    const download = async id => {
      const [file] = await Promise.all([page.waitForEvent('download'), click(id)])
      assert.equal(await file.failure(), null)
      return file
    }

    console.log('Local server and Chrome ready')
    await page.goto(url+'?image=collins')
    await ready()
    assert.equal(await page.inputValue('#sample'), 'collins')
    assert.deepEqual(await counts(), [1])
    const starts = []
    page.on('request', req => {
      if (req.url().endsWith('/api/fit/start')) starts.push(req.postDataJSON())
    })
    await page.fill('#count', '6')
    await page.fill('#steps', '48')
    assert.ok(await page.isDisabled('#one'))
    const upload = resolve(__dirname, '../site/gallery/synthetic/offset.png')
    await page.setInputFiles('#file', upload)
    await ready()
    assert.equal(await page.inputValue('#sample'), 'custom')
    assert.match(await page.textContent('#canvases figure:first-child'), /256 × 256/)
    assert.equal(starts.at(-1).method, 'growth')
    assert.equal(Buffer.from(starts.at(-1).rgb,'base64').length, 256 * 256 * 3)
    await click('one')
    await ready()
    assert.equal(await seek(), 1)
    await click('run')
    await status('计算中')
    await click('run')
    await status('已暂停')
    await ready()
    const paused = await seek()
    assert.ok(paused > 1 && paused < 48, 'Pause before completion')
    await click('run')
    await status('优化完成')
    assert.equal(await seek(), 48)
    assert.deepEqual(await counts(), [6])
    await click('play')
    await page.waitForFunction(() => +document.querySelector('#seek').value < 48)
    await click('play')
    await page.locator('#seek').press('Home')
    assert.equal(await seek(), 0)
    assert.deepEqual(await counts(), [1])
    await page.locator('#seek').press('End')
    assert.equal(await seek(), 48)
    console.log('Upload, step, pause, resume and seek verified')

    const png = await readFile(await (await download('png')).path())
    assert.equal(png.toString('hex',0,8), '89504e470d0a1a0a')
    assert.equal(png.readUInt32BE(16), 256)
    assert.equal(png.readUInt32BE(20), 256)
    const svg = await readFile(await (await download('svg')).path(), 'utf8')
    assert.match(svg, /viewBox="0 0 256 256"/)
    assert.equal([...svg.matchAll(/<polygon /g)].length, 6)
    for (const [type, data] of [['png',png], ['svg+xml',Buffer.from(svg)]]) {
      const dimensions = await page.evaluate(async src => {
        const img = new Image()
        img.src = src
        await img.decode()
        const canvas = document.createElement('canvas')
        canvas.width = canvas.height = 256
        const ctx = canvas.getContext('2d')
        ctx.drawImage(img, 0, 0, 256, 256)
        const corner = (x,y) => ctx.getImageData(x,y,1,1).data.slice(0,3).toString()
        return [img.naturalWidth > 0, img.naturalHeight > 0, corner(8,8) !== corner(248,248)]
      }, 'data:image/'+type+';base64,'+data.toString('base64'))
      assert.deepEqual(dimensions, [true,true,true])
    }
    const saved = await download('html')
    const replay = await context.newPage()
    await saved.saveAs(offline)
    await replay.goto(pathToFileURL(offline).href)
    assert.match(await replay.textContent('output'), /Step 0 \/ 48 · 1 face/)
    await replay.click('#mesh')
    await replay.click('#play')
    await replay.waitForFunction(() => document.querySelector('output').value.includes('Step 48 / 48'))
    assert.match(await replay.textContent('output'), /6 faces · RGB MSE/)
    await replay.close()
    console.log('PNG, SVG and offline HTML verified')

    await page.fill('#steps', '10')
    await page.selectOption('#method', 'reduction')
    await page.fill('#initial','')
    await page.locator('#initial').pressSequentially('10')
    assert.equal(await page.inputValue('#initial'), '10')
    await page.selectOption('#rule', 'M1')
    await click('compare')
    await ready()
    assert.deepEqual(starts.slice(-3).map(x => x.method), ['random','growth','reduction'])
    assert.equal(new Set(starts.slice(-3).map(x => x.rgb)).size, 1)
    assert.deepEqual(await counts(), [6,1,10])
    await click('run')
    await status('优化完成')
    assert.deepEqual(await counts(), [6,6,6])
    assert.equal(await seek(), 10)
    const plain = await fingerprints()
    await page.locator('#canvases canvas').first().click()
    const zoom = await fingerprints()
    assert.ok(zoom.every((n,i) => n !== plain[i]))
    await click('unzoom')
    assert.deepEqual(await fingerprints(), plain)
    for (const layer of ['grid','photo','error']) {
      await page.selectOption('#layer', layer)
      const values = await fingerprints()
      assert.equal(values[0], plain[0])
      assert.ok(values.slice(1).every((n,i) => n !== plain[i+1]))
    }
    await page.selectOption('#lane','2')
    await page.locator('#seek').press('Home')
    const initial = await readFile(await (await download('svg')).path(), 'utf8')
    assert.equal([...initial.matchAll(/<polygon /g)].length, 10)
    console.log('Three paths, shared layers, zoom and selected-lane export verified')

    await page.fill('#count','240')
    await page.locator('#count').blur()
    assert.equal(await page.inputValue('#initial'),'480')
    await page.fill('#initial','50')
    await click('reset')
    assert.ok((await page.textContent('#status')).includes('合并起点'))
    assert.equal(await page.locator('#canvases figure').count(),4)
    await page.fill('#count','6')
    await page.fill('#initial','10')
    await click('inspect')
    const routes = page.locator('#inspector .routes a')
    const assets = ['reduce','growth','topology','allocation','repair','pair']
    assert.equal(await routes.count(), assets.length)
    for (const name of assets) {
      const path = name+'.html'
      const tab = await context.newPage()
      const href = await page.locator('#inspector a[href="'+path+'"]').getAttribute('href')
      const response = await tab.goto(new URL(href, url).href)
      assert.equal(response.status(), 200)
      await tab.waitForSelector('#run:enabled')
      if (name === 'reduce' || name === 'growth') {
        await tab.selectOption('#labNav select', 'fox')
        await tab.waitForFunction(() => document.getElementById('kind').value==='custom' &&
          document.getElementById('status').textContent.includes('512') && !document.getElementById('run').disabled)
      }
      if (name === 'topology') {
        await tab.selectOption('#kind', 'four')
        await tab.waitForSelector('#run:enabled')
        await tab.check('#stop')
        await tab.click('#run')
        await tab.waitForFunction(() => document.querySelector('#event option'))
        await tab.click('#chosen')
        await tab.click('#oldBest')
        assert.equal(await tab.textContent('#branchLabel'), '旧连接')
      }
      await tab.close()
      console.log('Inspector', name, 'verified')
    }
    await click('single')
    await ready()
    await page.click('a[href="index.html"]')
    await page.waitForSelector('#export:enabled')
    await click('step')
    await page.waitForFunction(() => document.querySelector('#iteration').textContent === '1')
    assert.ok(await page.locator('#mesh').isVisible())
    assert.deepEqual(errors, [])
    console.log('Fixed editor and studio transitions verified')
  } finally {
    server.child.kill()
    if (browser) await browser.close()
    await unlink(offline).catch(err => { if (err.code !== 'ENOENT') throw err })
  }
}

testStudio().catch(err => {console.error(err); process.exitCode = 1})
