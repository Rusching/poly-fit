// Run with the portrait server URL, Reduce-Lab.html and Reduce-Shadows.csv.
const {chromium} = require('playwright')
const assert = require('node:assert/strict')
const {readFileSync} = require('node:fs')
const {resolve} = require('node:path')
const {pathToFileURL} = require('node:url')
const [url, html, csv] = process.argv.slice(2)
const methods = ['R', 'G', 'M1-80', 'M1-240', 'M2-80', 'M2-240']
const pct = value => (100*value).toFixed(1)+'%'
const mse = value => (+value).toFixed(7)

function records(label) {
  const path = csv.replace(/Shadows\.csv$/, label+'.csv')
  const [head, ...rows] = readFileSync(path, 'utf8').trim().split(/\r?\n/).map(s => s.split(','))
  return rows.map(values => Object.fromEntries(head.map((name, j) => [name, values[j]])))
}

// Follow the retained face ID, accounting for the deletion after every accepted merge.
function originOfFirstMerge(events) {
  const forest = Array.from({length:+events[0].faces_before}, () => [])
  events.forEach((e, index) => {
    if (+e.winner < 0) return
    const [a,b] = e.src.split(' ').map(Number)
    forest[a] = [index, ...forest[a], ...forest[b]]
    forest.splice(b, 1)
  })
  const face = forest.findIndex(history => history.includes(0))
  return {face, history:forest[face]}
}

async function verify() {
  const scores = records('Shadows')
  const events = records('Events').filter(e => e.seed === '42' && e.method === 'M2-240')
  const trials = records('Candidates').filter(e => e.seed === '42' && e.method === 'M2-240'
    && e.step === events[0].step && e.order === events[0].order)
  assert.equal(scores.length, 120)
  assert.equal(events.length, 210)
  assert.equal(trials.length, 3)
  const ref = (seed, method, phase) => scores.find(r =>
    r.seed === seed && r.method === method && r.phase === phase)
  const browser = await chromium.launch({channel:'chrome', headless:true})
  try {
    const p = await browser.newPage({viewport:{width:1440, height:940}})
    p.setDefaultTimeout(90000)
    const errors = []
    p.on('pageerror', error => errors.push(error.message))
    const text = id => p.textContent('#'+id)
    const value = id => p.inputValue('#'+id)
    const click = id => p.click('#'+id)
    const select = (id, v) => p.selectOption('#'+id, String(v))
    const canvas = id => p.locator('#'+id).evaluate(c => c.toDataURL())
    const table = id => p.locator('#'+id+' tr').evaluateAll(nodes =>
      nodes.map(row => [...row.cells].map(c => c.textContent.trim())))
    const ready = async () => {
      await p.waitForFunction(() => {
        const lab = document.querySelector('#lab')
        return document.querySelector('#warning').textContent ||
          (!lab.hidden && !lab.inert && !document.querySelector('#seed').disabled)
      })
      assert.equal(await text('warning'), '')
      assert.ok(await p.isVisible('#lab'))
    }
    const pauseAt = async n => {
      await click('run')
      await p.waitForFunction(n => +document.querySelector('#timeline').max >= n, n)
      await click('run')
      await ready()
      assert.match(await text('run'), /继续/)
    }
    const checkScores = async (seed, phase, prefix='', tolerance=2) => {
      const shown = await p.evaluate(() => Array.from({length:6}, (_,i) => [
        document.getElementById('score'+i).textContent,
        document.getElementById('count'+i).textContent,
        ...[...document.querySelectorAll('#info'+i+' span')].map(s => s.textContent)
      ]))
      for (const [i, method] of methods.entries()) {
        const r = ref(seed, method, phase)
        const label = [seed, method, phase, prefix, tolerance].join('/')
        const [hit, count, , loss, dof] = shown[i]
        assert.equal(hit, pct(r[prefix+'hit'+tolerance]), label)
        assert.equal(count, r.actual+' 面', label)
        assert.equal(loss, 'MSE '+mse(r.mse), label)
        assert.equal(dof, '自由度 '+r.dof, label)
      }
    }
    const checkMerge = async i => {
      const row = events[i]
      assert.equal(+await value('which'), i)
      assert.equal(await text('roundTitle'), '第 '+row.step+' 步 · 步内第 '+row.order+' 次')
      assert.ok((await text('part0Note')).endsWith('MSE '+mse(row.before)))
      assert.ok((await text('part3Note')).endsWith('MSE '+mse(row.after)))
      const delta = '保留 '+row.held+'，丢失 '+row.lost+'，新增 '+row.gained
      assert.ok((await text('decision')).includes(delta), delta)
    }

    // Check that a resumed live run retains the same mesh as the offline prefix.
    await p.goto(url)
    await ready()
    assert.equal(await value('seed'), '42')
    assert.equal(await p.locator('#panels canvas').count(), 6)
    assert.ok(await p.isVisible('#empty'))
    await pauseAt(22)
    const stop = +await p.getAttribute('#timeline', 'max')
    await pauseAt(stop+4)
    assert.ok(+await p.getAttribute('#timeline', 'max') > stop)
    await click('warm')
    await checkScores('42', 'warm')
    assert.ok(await canvas('panel2') === await canvas('panel4'))
    assert.ok(await canvas('panel3') === await canvas('panel5'))
    const warm = await canvas('panel5')
    await select('kind', 'bands')
    await ready()
    assert.equal(await value('timeline'), '0')
    assert.ok(await p.isHidden('#legend'))
    assert.ok(await p.isHidden('#life'))
    const upload = await p.locator('#panels canvas').first().screenshot()
    await select('kind', 'custom')
    await p.waitForSelector('#file:enabled')
    await p.setInputFiles('#file', {name:'sample.png', mimeType:'image/png', buffer:upload})
    await ready()
    assert.equal(await value('timeline'), '0')
    assert.ok(await p.isHidden('#legend'))

    await p.goto(pathToFileURL(resolve(html)).href)
    await ready()
    await click('warm')
    assert.ok(await canvas('panel5') === warm, 'Live and offline warm frames differ')
    await select('lane', 5)
    await p.locator('#which').press('Home')
    await checkMerge(0)
    assert.equal(+await p.getAttribute('#which', 'max'), events.length-1)
    assert.equal(await p.locator('#choices tr').count(), trials.length)
    assert.equal(await value('tick'), events[0].best)
    await select('zoom', 'full')
    const committed = await canvas('part3')
    const other = trials.find(row => row.selected === '0')
    await p.locator('#choices tr').nth(+other.candidate).locator('button').click()
    assert.equal(await value('tick'), other.best)
    await p.locator('#tick').press('Home')
    const direct = await canvas('part2')
    assert.ok((await text('part2Note')).endsWith('MSE '+mse(other.trial0)))
    await click('trialPlay')
    await p.waitForFunction(() => document.querySelector('#tick').value === '6')
    assert.ok((await text('part2Note')).endsWith('MSE '+mse(other.trial6)))
    assert.ok(await canvas('part2') !== direct, 'No visible trial update')
    assert.ok(await canvas('part3') === committed, 'Preview modified the actual result')

    // Both first merges occur on step 21. The second starts from the first result.
    await click('next')
    await checkMerge(1)
    assert.equal(await value('tick'), events[1].best)
    await click('jump')
    assert.equal(await value('timeline'), events[1].step)
    assert.equal(events[1].step, events[0].step)
    assert.equal(events[1].before, events[0].after)
    await click('prev')
    assert.ok(await canvas('part3') === committed)
    await click('lost')
    const loss = events.findIndex((e,i) => i > 0 && +e.lost > 0)
    await checkMerge(loss)
    await click('jump')
    assert.equal(await value('timeline'), events[loss].step)
    await click('most')
    assert.equal(+events[+await value('which')].lost, Math.max(...events.map(e => +e.lost)))
    assert.match(await text('missing'), /44 点中，27 点没有内边同时满足距离和方向，17 点仍有匹配内边/)
    assert.match(await text('breakdown'), /下颌.*42 失/)
    await click('sync')
    assert.ok(await p.isVisible('#history'))
    assert.equal(await value('path'), '5')
    const {face, history} = originOfFirstMerge(events)
    await select('face', face)
    const tree = p.locator('#tree button')
    assert.deepEqual(await tree.evaluateAll(nodes => nodes.map(n => +n.dataset.round)), history)
    await tree.first().click()
    await checkMerge(history[0])
    await select('lane', 2)
    assert.equal(await p.getAttribute('#which', 'max'), '49')
    assert.ok(await p.isHidden('#trial'))
    await select('lane', 5)

    // Check actual browser layout, including the full-width overview above two pairs.
    await p.setViewportSize({width:390, height:844})
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    const tops = await p.locator('#sequence article').evaluateAll(nodes =>
      nodes.map(node => node.getBoundingClientRect().top))
    assert.equal(tops.length, 5)
    assert.ok(tops[0] < tops[1] && tops[1] === tops[2] && tops[2] < tops[3] && tops[3] === tops[4])
    await p.setViewportSize({width:1440, height:940})

    // Compare both the visible per-mesh scores and the per-seed results table.
    await click('final')
    await select('tol', 4)
    for (const [i, region] of ['eye','nose','cheek','jaw'].entries()) {
      await select('region', i)
      await checkScores('42', 'final', region+'_', 4)
    }
    await select('region', 'face')
    await select('tol', 2)
    await select('scope', 'one')
    for (const seed of ['42','0','1','2','3']) {
      if (await value('seed') !== seed) {
        await select('seed', seed)
        await ready()
      }
      for (const [phase,t] of [['warm','20'], ['target','120'], ['final','200']]) {
        await click(phase)
        assert.equal(await value('timeline'), t)
        await checkScores(seed, phase)
        if (phase === 'warm') continue
        await select('phase', phase)
        const measured = await table('numbers')
        for (const [i, method] of methods.entries()) {
          const r = ref(seed, method, phase)
          assert.deepEqual(measured[i], [
            method, pct(r.hit2), pct(r.hit4), (+r.distance).toFixed(2)+' px',
            ...['eye','nose','cheek','jaw'].map(region => pct(r[region+'_hit2'])),
            r.retention ? pct(r.retention) : '—', (+r.dof).toFixed(1), mse(r.mse),
            (+r.seconds).toFixed(2)+' s'
          ], [seed,method,phase].join('/'))
        }
      }
      const budget = await table('budget')
      assert.equal(budget.length, 6)
      for (const [i, method] of methods.entries()) {
        const r = ref(seed, method, 'budget')
        assert.deepEqual(budget[i], [method, r.step, r.actual, mse(r.mse),
          pct(r.hit2), (+r.seconds).toFixed(3)+' s'], seed+'/'+method)
      }
    }
    assert.equal(await text('warning'), '')
    assert.deepEqual(errors, [])
    console.log('PASS live/offline reduction, merge trials, losses, ancestry, upload, narrow layout, 5 seeds / 90 scores / 30 budgets')
  } finally {
    await browser.close()
  }
}

verify().catch(error => { console.error(error); process.exitCode = 1 })
