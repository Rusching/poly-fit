// Run against the sample-enabled server and the 20-condition self-contained replay.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {pathToFileURL}=require('node:url');
const {resolve}=require('node:path');
const [url,html,csv]=process.argv.slice(2);

async function verify(){
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try{
    const p=await browser.newPage({viewport:{width:1440,height:940}});
    const errors=[];
    p.on('pageerror',err=>errors.push(err.message));
    const click=id=>p.click('#'+id);
    const text=id=>p.textContent('#'+id);
    const select=(id,value)=>p.selectOption('#'+id,String(value));
    const wait=s=>p.waitForFunction(t=>document.querySelector('#status').textContent===t,s);
    const image=id=>p.locator('#'+id).evaluate(c=>c.toDataURL());
    const same=()=>p.evaluate(()=>new Set([...document.querySelectorAll('button.card canvas')].map(c=>c.toDataURL())).size===1);
    const inspect=async()=>{
      await select('event',5);
      assert.match(await text('when'),/60 步.*2 \/ 2/);
      assert.match(await text('change'),/42、6.*18.*复用 6/);
      assert.equal(await text('moveTotal'),'6');
      assert.ok(+await text('cost')<0);
      assert.ok(Math.abs(+await text('benefit')-Number(await text('cost'))-Number(await text('gain')))<2e-8);
      const ids=['sourceBefore','sourceAfter','targetBefore','targetTrial','targetAfter'];
      const rendered=await Promise.all(ids.map(image));
      assert.equal(new Set(rendered).size,5);
      await click('chosen');
      assert.equal(await image('targetTrial'),rendered[4]);
      await click('oldBest');
      await p.click('#ticks button:first-child');
      assert.equal(await image('targetTrial'),rendered[0]);
      await select('eventKind','t1');
      assert.match(await text('when'),/60 步.*1 \/ 2/);
      assert.ok(await p.isVisible('#before'));
      const loss=(await text('afterLabel')).split(' ')[1];
      await select('eventKind','move');
      assert.ok((await text('decision')).includes(loss));
      await click('later');
      assert.equal(await text('moveTotal'),'7');
      await click('locate');
      assert.equal(await text('moveTotal'),'6');
      return rendered;
    };
    await p.goto(url);
    await wait('实时实验');
    assert.ok(await same());
    assert.match(await text('invariant'),/80 面.*162 顶点.*241 边/);
    await p.check('#stop');await click('run');
    await wait('计算已暂停');
    assert.equal(await text('moveTotal'),'1');
    await p.uncheck('#stop');await click('run');await click('run');await wait('计算已暂停');
    await click('run');await wait('计算完成');
    const live=await inspect();
    await p.setInputFiles('#file',{name:'input.png',mimeType:'image/png',buffer:await p.locator('#initialMap').screenshot()});
    await p.waitForFunction(()=>document.querySelector('#meta').textContent.includes('上传照片'));
    assert.ok(await same());
    await p.goto(pathToFileURL(resolve(html)).href);await wait('离线回放');
    assert.deepEqual(await inspect(),live);
    await click('home');
    assert.ok(await same());
    assert.equal(await text('moveTotal'),'0');
    assert.ok(await p.isVisible('#empty'));
    const empty=await image('flowMap');
    await p.check('#stop');await select('speed',30);await click('restart');
    await p.waitForFunction(()=>document.querySelector('#play').textContent.includes('回放'));
    assert.equal(await text('moveTotal'),'1');
    await click('end');
    const cumulative=await image('flowMap');
    await select('paths','one');
    assert.notEqual(await image('flowMap'),cumulative);
    await select('paths','none');
    assert.equal(await image('flowMap'),empty);
    await select('paths','all');await click('home');
    assert.equal(await image('flowMap'),empty);
    await select('event',0);
    await click('trialPlay');
    await p.waitForFunction(()=>document.querySelector('#trialStep').textContent.includes('1 / 6'));
    await click('trialPlay');await click('reel');
    await p.waitForFunction(()=>document.querySelector('#event').value==='1');
    await click('reel');
    await select('event',8);
    assert.match(await text('decision'),/暂时增大/);
    await click('prevEvent');await click('nextEvent');
    assert.equal(await p.inputValue('#event'),'8');
    for(const value of ['photo','mesh','density'])await select('mapMode',value);
    for(const value of ['overlay','flat','regions'])await select('detail',value);
    await p.check('#fit');await p.uncheck('#fit');
    await p.setViewportSize({width:390,height:844});
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=390));
    const boxes=await p.locator('.operation article').evaluateAll(nodes=>nodes.map(n=>n.getBoundingClientRect().top));
    assert.equal(boxes[0],boxes[1]);assert.equal(boxes[2],boxes[4]);
    await p.setViewportSize({width:1440,height:940});
    const [head,...rows]=readFileSync(csv,'utf8').trim().split(/\r?\n/).map(s=>s.split(','));
    let moves=0,t1=0;
    for(let j=0;j<rows.length;j+=4){
      const [kind,seed,n]=rows[j];
      for(const [id,value] of [['kind',kind],['count',n],['seed',seed]]){
        if(await p.inputValue('#'+id)!==value){await select(id,value);await wait('离线回放')}
      }
      await click('home');assert.ok(await same());
      await click('end');await select('area','right');
      const stats=await p.locator('#stats tr').evaluateAll(rs=>rs.map(r=>[...r.cells].map(c=>c.textContent)));
      for(let i=0;i<4;i++){
        const row=k=>rows[j+i][head.indexOf(k)];
        assert.equal(stats[i][2],(+row('loss')).toFixed(7));
        assert.equal(stats[i][6],row('budget_step'));
        assert.equal(stats[i][7],(+row('budget_loss')).toFixed(7));
        await select('lane',i);
        assert.equal(await text('moveTotal'),row('move_count'));
        assert.equal(await p.textContent('#regional b'),(+row('right_count')).toFixed(2));
        assert.match(await text('invariant'),new RegExp(n+' 面.*'+row('vertices')+' 顶点'));
        for(const [key,value] of [['move',row('move_count')],['t1',row('t1_count')]]){
          if(!+value)continue;
          if(i===3)await select('eventKind',key);
          assert.equal(await p.locator('#event option:enabled').count(),+value);
          if(key==='move')moves+=+value;else t1+=+value;
        }
      }
    }
    assert.equal(moves,589);assert.equal(t1,1146);
    assert.deepEqual(errors,[]);
    assert.ok(!await p.isVisible('#error'));
    console.log('PASS live and offline views, 20 comparisons, '+moves+' relocations and '+t1+' T1s');
  }finally{await browser.close()}
}
verify().catch(e=>{console.error(e);process.exitCode=1});
