// Run with the portrait server URL, Repair-Lab.html and its companion Repair-Shadows.csv.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {dirname, resolve} = require('node:path')
const {pathToFileURL} = require('node:url')
const [url, html, csv] = process.argv.slice(2)

function records(file) {
  const [head, ...rows] = readFileSync(file, 'utf8').trim().split(/\r?\n/).map(s => s.split(','))
  return rows.map(values => Object.fromEntries(head.map((key, j) => [key, values[j]])))
}

function references() {
  const cases = new Map()
  for (const row of records(csv)) {
    if (!/^[ABCD]$/.test(row.method)) continue
    const key = [row.start, row.count, row.seed].join('/')
    if (!cases.has(key)) cases.set(key, {})
    cases.get(key)[row.method+row.phase] = row
  }
  assert.equal(cases.size, 20)
  for (const data of cases.values()) assert.equal(Object.keys(data).length, 12)
  return cases
}

async function verify() {
  const browser = await chromium.launch({channel:'chrome', headless:true})
  try {
    const p = await browser.newPage({viewport:{width:1440, height:940}})
    p.setDefaultTimeout(60000)
    const errors = []
    p.on('pageerror', error => errors.push(error.message))
    const text = id => p.textContent('#'+id)
    const value = id => p.inputValue('#'+id)
    const click = id => p.click('#'+id)
    const select = (id, v) => p.selectOption('#'+id, String(v))
    const canvas = (id, i) => p.locator('#'+id+' canvas').nth(i).evaluate(c => c.toDataURL())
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
      assert.match(await text('run'), /继续/)
    }

    // The live first repair and its adopted image must survive pause and resume.
    await p.goto(url)
    await ready()
    assert.match(await text('status'), /本机实验.*384 × 512/)
    assert.ok(await p.isVisible('#empty'))
    await pauseAt(26)
    const stop = +await p.getAttribute('#timeline', 'max')
    await pauseAt(stop+4)
    assert.ok(+await p.getAttribute('#timeline', 'max') > stop)
    await p.locator('#rounds button').first().click()
    const live = await canvas('sequence', 4)
    const liveText = await text('numbers')
    await settings('kind', 'bands')
    assert.match(await text('status'), /256 × 256/)
    assert.ok(await p.isHidden('#legend'))
    const upload = await p.locator('#panels canvas').first().screenshot()
    await select('kind', 'custom')
    await p.setInputFiles('#file', {name:'upload.png', mimeType:'image/png', buffer:upload})
    await ready()
    assert.equal(await p.locator('#region option').count(), 1)
    assert.ok(await p.isHidden('#showLabel'))
    assert.equal(await value('timeline'), '0')

    await p.goto(pathToFileURL(resolve(html)).href)
    await ready()
    assert.match(await text('status'), /离线回放.*200 \/ 200 步/)
    const cases = references()
    const initial = cases.get('1/30/42')
    const trials = records(resolve(dirname(csv), 'Repair-Trials.csv')).filter(row =>
      row.seed === '42' && row.start === '1' && row.count === '30' && row.method === 'CD')
    const first = trials.filter(row => row.step === '26')
    const winner = first.find(row => row.selected === '1')
    assert.equal(winner.mode, 'local')
    const fmt = x => (+x).toFixed(7)
    const checkLoss = async (part, loss) => {
      const label = await text('part'+part+'Text')
      assert.ok(label.endsWith(fmt(loss)), label+' vs '+loss)
    }
    assert.equal(await p.locator('#rounds button').count(), 16)
    await p.locator('#rounds button').first().click()
    assert.equal(await text('numbers'), liveText)
    assert.ok(await canvas('sequence', 4) === live, 'Live and offline first repairs differ')
    assert.equal(await p.locator('#attempt option').count(), first.length)
    assert.equal(await value('attempt'), winner.candidate)
    assert.match(await text('decision'), /原地/)
    await checkLoss(0, winner.before)
    await checkLoss(1, winner.merged)
    await checkLoss(2, winner.new0)
    await checkLoss(3, winner['new'+winner.best])
    await checkLoss(4, winner.after)
    assert.equal(await p.locator('#choices tr').count(), first.length)
    await click('jump')
    assert.equal(await value('timeline'), '26')
    await select('base', 'grid')
    assert.ok(await canvas('panels', 0) === await canvas('panels', 1))
    assert.ok(await canvas('panels', 2) === await canvas('panels', 3))
    assert.ok(await canvas('panels', 0) !== await canvas('panels', 2))
    await select('base', 'visible')

    // Distinguish rejected candidates from an entirely rejected round.
    const other = first.find(row => row.selected === '0')
    await select('attempt', other.candidate)
    assert.ok(await canvas('sequence', 4) === live)
    await select('branch', 'oldTrace')
    await p.locator('#tick').press('Home')
    await checkLoss(3, other.old0)
    await click('trialPlay')
    await p.waitForFunction(() => document.querySelector('#tick').value === '6')
    await checkLoss(3, other.old6)
    await select('branch', 'newTrace')
    await checkLoss(3, other.new6)
    await select('attempt', winner.candidate)
    const locator = () => p.locator('#map').evaluate(c => c.toDataURL())
    const initialLocation = await locator()
    await click('next')
    assert.match(await text('decision'), /跨区/)
    assert.ok(await locator() !== initialLocation, 'Cross-region locator did not change')
    await click('prev')
    assert.equal(await value('attempt'), winner.candidate)
    const rejected = trials.find(row => row.winner === '-1')
    const steps = [...new Set(trials.map(row => row.step))]
    await p.locator('#rounds button').nth(steps.indexOf(rejected.step)).click()
    await click('jump')
    assert.equal(await value('timeline'), rejected.step)
    assert.match(await text('decision'), /未采纳|维持|不采纳|没有候选/)
    assert.ok(await p.isDisabled('#traceNew'))
    await checkLoss(4, rejected.before)
    assert.match(await text('part4Text'), /保持/)
    await select('lane', 1)
    assert.equal(await p.locator('#rounds button').count(), 8)
    await select('lane', 3)
    await p.locator('#rounds button').first().click()
    await click('cycle')
    await p.waitForFunction(() => +document.querySelector('#timeline').value === 39)
    await click('cycle')
    assert.equal(await text('cycle'), '连看纠错')
    await p.locator('#rounds button').first().click()

    // The first segment ends at step 26 even though the replacement reuses both point IDs.
    await click('traceOld')
    const oldLine = await value('line')
    assert.match(await text('story'), /24.*26.*重切/)
    assert.match(await text('life1Text'), /已无延续段/)
    await click('traceNew')
    assert.notEqual(await value('line'), oldLine)
    assert.match(await text('story'), /26/)
    assert.match(await text('life1Text'), /1 段延续/)
    await click('first')
    assert.equal(await value('line'), oldLine)
    await p.locator('#when').press('Home')
    assert.equal(await value('when'), '24')
    await click('track')
    await p.waitForFunction(() => +document.querySelector('#when').value >= 26)
    await click('track')
    assert.equal(await text('track'), '播放沿革')
    await p.locator('#story button.action').first().click()
    assert.match(await text('roundTitle'), /26 步/)
    await select('faces', 2)
    assert.equal(await value('timeline'), '24')
    await select('faces', 17)
    assert.equal(+await value('timeline'), 20+Math.ceil(16*100/29))
    await click('rewind')
    assert.equal(await value('timeline'), '0')
    await click('play')
    await p.waitForFunction(() => +document.querySelector('#timeline').value >= 2)
    await click('play')
    assert.equal(await text('play'), '播放全程')
    await click('final')
    await p.setViewportSize({width:390, height:844})
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    const panels = await p.locator('#sequence article').evaluateAll(nodes =>
      nodes.map(node => node.getBoundingClientRect().toJSON()))
    assert.equal(panels.length, 5)
    assert.ok(panels.every(rect => rect.left >= 0 && rect.right <= 390 && rect.width > 120))
    assert.ok(panels[4].top > panels[3].top && panels[4].width > panels[3].width)
    assert.equal(panels[0].top, panels[1].top)
    assert.equal(panels[2].top, panels[3].top)
    assert.ok(panels[1].top < panels[2].top)
    assert.ok(await p.isVisible('#map'))
    assert.equal(await p.locator('#film canvas').count(), 3)
    await p.setViewportSize({width:1440, height:940})

    // Compare rendered labels with the independent Python metrics at display precision.
    const checkScores = async (rows, phase, prefix='', tolerance=2) => {
      const shown = await p.evaluate(() => [0,1,2,3].map(i => [
        document.getElementById('score'+i).textContent,
        ...[...document.querySelectorAll('#scoreText'+i+' span')].map(s => s.textContent)
      ]))
      for (const [i, [hit, , distance, mse]] of shown.entries()) {
        const r = rows['ABCD'[i]+phase]
        const label = [r.start, r.count, r.seed, r.method, phase, prefix].join('/')
        assert.equal(hit, (+r[prefix+'hit'+tolerance]*100).toFixed(1)+'%', label)
        assert.equal(distance, '均距 '+(+r[prefix+'distance']).toFixed(2)+' px', label)
        assert.equal(mse, 'MSE '+fmt(r.mse), label)
      }
    }
    await select('tol', 4)
    for (const [i, region] of ['eye','nose','cheek','jaw'].entries()) {
      await select('region', i)
      await checkScores(initial, 'final', region+'_', 4)
    }
    await select('tol', 2)
    await select('region', 'face')
    assert.equal(await p.locator('#stats tr.prior').count(), 3)
    await select('stage', 'budget')
    assert.equal(await p.locator('#stats tr.prior').count(), 0)
    await select('scope', 'one')
    await select('stage', 'final')
    for (const [key, rows] of cases) {
      const [start, target, seed] = key.split('/')
      await settings('start', start)
      await settings('count', target)
      await settings('seed', seed)
      const budget = await p.locator('#budget tr').evaluateAll(nodes =>
        nodes.map(row => [...row.cells].map(cell => cell.textContent)))
      assert.equal(budget.length, 4)
      for (const [method, step, count, loss] of budget) {
        const r = rows[method[0]+'budget']
        assert.deepEqual([step,count,loss], [r.step,r.actual,(+r.mse).toFixed(7)], key)
      }
      assert.equal(await p.locator('#faces option').count(), target-start+1)
      for (const [phase, t] of [['target','120'], ['final','200']]) {
        await click(phase)
        assert.equal(await value('timeline'), t)
        assert.equal(await value('faces'), target)
        await checkScores(rows, phase)
      }
    }
    assert.deepEqual(errors, [])
    assert.equal(await text('warning'), '')
    console.log('PASS live/offline repair, candidates, rejection, lineage, playback, upload, narrow layout, 20 cases / 160 scores / 80 budgets')
  } finally {
    await browser.close()
  }
}

verify().catch(error => { console.error(error); process.exitCode = 1 })
