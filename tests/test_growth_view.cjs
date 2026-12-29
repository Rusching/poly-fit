// Run against the portrait-enabled server, Growth-Lab.html and Growth-Shadows.csv.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {pathToFileURL} = require('node:url')
const {resolve} = require('node:path')
const [url, html, csv] = process.argv.slice(2)

function references() {
  const [head, ...rows] = readFileSync(csv, 'utf8').trim().split(/\r?\n/).map(s => s.split(','))
  const cases = new Map()
  for (const values of rows) {
    const row = Object.fromEntries(head.map((name, j) => [name, values[j]]))
    const key = [row.start, row.count, row.seed].join('/')
    if (!cases.has(key)) cases.set(key, {})
    cases.get(key)[row.method + row.phase] = row
  }
  assert.equal(cases.size, 30)
  return cases
}

async function verify() {
  const browser = await chromium.launch({channel:'chrome', headless:true})
  try {
    const p = await browser.newPage({viewport:{width:1440, height:940}})
    const errors = []
    p.on('pageerror', err => errors.push(err.message))
    const text = id => p.textContent('#'+id)
    const value = id => p.inputValue('#'+id)
    const click = id => p.click('#'+id)
    const select = (id, v) => p.selectOption('#'+id, String(v))
    const image = id => p.locator('#'+id).evaluate(c => c.toDataURL())
    const ready = async () => {
      await p.waitForFunction(() => !document.querySelector('#start').disabled)
      assert.equal(await text('warning'), '')
      assert.ok(await p.isVisible('#lab'))
    }
    const settings = async (id, v) => {
      if (await value(id) !== v) {
        await select(id, v)
        await ready()
      }
    }
    const pauseAt = async n => {
      await click('run')
      await p.waitForFunction(n => +document.querySelector('#timeline').max >= n, n)
      await click('run')
      await ready()
      assert.equal(await text('run'), '继续计算')
    }

    // Pause live growth after several cuts, then check that resuming retains them.
    await p.goto(url)
    await ready()
    assert.match(await text('status'), /本机实验.*384 × 512/)
    assert.match(await text('stat1'), /^1 面.*0 自由度/)
    assert.ok(await p.isVisible('#noCuts'))
    await pauseAt(24)
    const stop = +await value('timeline')
    await pauseAt(stop+4)
    assert.ok(+await value('timeline') > stop)
    await p.locator('#cut').press('Home')
    assert.match(await text('cutStep'), /21 步.*1 \/ 2 刀/)
    const live = await image('adopt')
    const liveLoss = await text('after')
    await settings('kind', 'bands')
    assert.match(await text('status'), /256 × 256/)
    assert.equal(await p.locator('#region option').count(), 1)
    assert.ok(await p.isHidden('#legend'))
    const upload = await p.locator('#global0').screenshot()
    await select('kind', 'custom')
    await p.setInputFiles('#file', {name:'upload.png', mimeType:'image/png', buffer:upload})
    await ready()
    assert.equal(await p.locator('#region option').count(), 1)
    assert.ok(await p.isHidden('#showLabel'))
    assert.equal(await value('timeline'), '0')

    await p.goto(pathToFileURL(resolve(html)).href)
    await ready()
    assert.match(await text('status'), /离线回放.*200 \/ 200 步/)
    assert.equal(await text('after'), liveLoss)
    assert.ok(await image('adopt') === live, 'Live and offline first cuts differ')
    assert.equal(await text('cutTitle'), '1 → 2 面')
    assert.equal(await p.locator('#candRows tr').count(), 16)
    assert.equal(await p.locator('#candidate option').count(), 16)
    const winner = await value('candidate')
    const options = await p.locator('#candidate option').evaluateAll(nodes =>
      nodes.map(o => ({id:o.value, label:o.textContent})))
    assert.equal(options.filter(o => o.label.includes('已试探')).length, 2)
    await select('candidate', options.find(o => o.label.includes('仅初筛')).id)
    assert.equal(await text('trialStep'), '初筛')
    assert.ok(await p.isDisabled('#trialPlay'))
    await select('candidate', options.find(o => o.label.includes('已试探')).id)
    assert.match(await text('trialNote'), /未被采纳/)
    const first = await image('trial')
    await click('trialPlay')
    await p.waitForFunction(() => document.querySelector('#tick').value === '6')
    assert.ok(await image('trial') !== first)
    assert.ok(await image('adopt') === live)
    await click('winner')
    assert.equal(await value('candidate'), winner)
    assert.ok((await text('trialLoss')).endsWith(liveLoss.slice(-9)))
    await click('next')
    assert.equal(await text('cutTitle'), '2 → 3 面')
    assert.match(await text('cutStep'), /21 步.*2 \/ 2 刀/)
    assert.ok((await text('before')).endsWith(liveLoss.slice(-9)))
    assert.ok(await image('adopt') !== live)
    await click('prev')
    assert.ok(await image('adopt') === live)

    // Link a child back to its exact cut, then follow the global and cut timelines.
    await click('global3')
    assert.equal(await value('historyLane'), '3')
    await select('face', 2)
    assert.match(await text('history'), /G2 面 #2.*源自初始面 #0/)
    await p.click('#history button[data-cut="1"]')
    assert.equal(await value('cut'), '1')
    await select('speed', 45)
    await click('cutsPlay')
    await p.waitForFunction(() => +document.querySelector('#cut').value > 1)
    await click('cutsPlay')
    assert.equal(await text('cutsPlay'), '连看分裂')
    await select('phase', 'sync')
    assert.match(await text('wait'), /面数不同/)
    await click('rewind')
    assert.equal(await value('timeline'), '0')
    assert.equal(await p.locator('#face option').count(), 1)
    await click('play')
    await p.waitForFunction(() => +document.querySelector('#timeline').value >= 2)
    await click('play')
    assert.equal(await text('play'), '播放全程')
    await p.locator('#timeline').press('End')
    assert.ok(await p.isVisible('#ready'))
    await select('phase', '200')
    await p.setViewportSize({width:390, height:844})
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    const tops = await p.locator('#sequence article').evaluateAll(nodes =>
      nodes.map(n => n.getBoundingClientRect().top))
    assert.equal(tops.length, 5)
    assert.ok(tops[0] < tops[1] && tops[1] === tops[2] && tops[2] < tops[3] && tops[3] === tops[4])
    assert.ok(await p.isVisible('#location'))
    assert.equal(await p.locator('#means tr').count(), 3)
    assert.match(await text('means'), /240 面.*35\.8%.*49\.2%.*5 \/ 5/)
    await p.setViewportSize({width:1440, height:940})

    const cases = references()
    const checkScores = async (rows, pair, phase, prefix='', tolerance=2) => {
      const scores = await p.locator('.twins article').evaluateAll(nodes => nodes.map(article => ({
        label:article.querySelector('h3 span').textContent,
        hit:article.querySelector('strong').textContent,
        detail:[...article.querySelectorAll('.score span')].map(s => s.textContent)
      })))
      assert.equal(scores.length, 2)
      for (const [i, score] of scores.entries()) {
        const method = (i ? 'G' : 'R') + (pair === 0 ? '1' : '2')
        const r = rows[method + phase]
        const label = [r.start, r.count, r.seed, method, phase, prefix].join('/')
        assert.ok(score.label.startsWith(method), label)
        assert.equal(score.hit, (+r[prefix+'hit'+tolerance]*100).toFixed(1)+'%', label)
        assert.equal(score.detail[1], '平均距离 '+(+r[prefix+'distance']).toFixed(2)+' px', label)
        assert.equal(score.detail[2], '全图 MSE '+(+r.mse).toFixed(7), label)
      }
    }
    const initial = cases.get('1/240/42')
    await select('tol', 4)
    for (const [i, region] of ['eye','nose','cheek','jaw'].entries()) {
      await select('region', i)
      await checkScores(initial, 0, 'final', region+'_', 4)
    }
    await select('tol', 2)
    await select('region', 'face')

    // Check both branches at first attainment and after refinement, plus the time budget.
    for (const [key, rows] of cases) {
      const [start, target, seed] = key.split('/')
      await settings('start', start)
      await settings('target', target)
      await settings('seed', seed)
      assert.ok(await p.isVisible('#ready'), key)
      assert.equal(+await p.getAttribute('#cut', 'max')+1, target-start, key)
      const budget = await p.locator('#budget tr').evaluateAll(nodes =>
        nodes.map(row => [...row.cells].map(cell => cell.textContent)))
      assert.equal(budget.length, 4)
      for (const [method, t, count, mse] of budget) {
        const ref = rows[method+'budget']
        assert.deepEqual([t, count, mse], [ref.step, ref.actual, (+ref.mse).toFixed(7)], key)
      }
      for (const pair of [0, 2]) {
        await select('pair', pair)
        for (const [phase, t] of [['target',120], ['final',200]]) {
          await select('phase', t)
          assert.match(await text('same'), new RegExp(target+' 面对 '+target+' 面.*第 '+t+' 步.*种子 '+seed+'$'))
          await checkScores(rows, pair, phase)
        }
      }
    }
    assert.deepEqual(errors, [])
    assert.equal(await text('warning'), '')
    console.log('PASS live/offline growth, trials, history, upload, narrow layout, 30 cases / 240 scores / 120 budgets')
  } finally {
    await browser.close()
  }
}

verify().catch(error => { console.error(error); process.exitCode = 1 })
