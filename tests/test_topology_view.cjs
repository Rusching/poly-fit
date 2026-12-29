// Run against the portrait-enabled server and the standalone 26-condition archive.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {readFileSync}=require('node:fs');
const {pathToFileURL}=require('node:url');
const {resolve}=require('node:path');
const [url,html,csv]=process.argv.slice(2);

async function verify(){
  const b=await chromium.launch({channel:'chrome',headless:true});
  try{
    const p=await b.newPage({viewport:{width:1440,height:940}});
    const errors=[];
    p.on('pageerror',err=>errors.push(err.message));
    const click=id=>p.click('#'+id);
    const text=id=>p.textContent('#'+id);
    const select=(id,n)=>p.selectOption('#'+id,String(n));
    const waitStatus=s=>p.waitForFunction(t=>document.querySelector('#status').textContent===t,s);
    const same=()=>p.evaluate(()=>new Set([...document.querySelectorAll('button.card canvas')].map(c=>c.toDataURL())).size===1);
    const image=id=>p.locator('#'+id).evaluate(c=>c.toDataURL());
    const compare=async()=>{
      await select('event',10);
      assert.match(await text('when'),/30 步.*3 \/ 3/);
      assert.match(await text('trialLabel'),/暂升/);
      assert.match(await text('change'),/37 \/ 29.*42 \/ 63/);
      assert.equal(await text('gain'),'0.00022682');
      const initial=await image('before'),opened=await image('trial'),final=await image('after');
      assert.notEqual(initial,opened);
      assert.notEqual(opened,final);
      await click('chosen');
      assert.equal(await image('trial'),final);
      await click('oldBest');
      assert.equal(await text('branchLabel'),'旧连接');
      await p.click('#ticks button:first-child');
      assert.equal(await image('trial'),initial);
      await click('prevEvent');
      const loss=(await text('afterLabel')).split(' ')[1];
      await click('nextEvent');
      assert.equal((await text('beforeLabel')).split(' ')[1],loss);
      await click('later');
      assert.match(await text('step'),/40 \//);
      await click('locate');
      assert.match(await text('step'),/30 \//);
      return [initial,opened,final];
    };
    await p.goto(url);
    await waitStatus('实时实验');
    assert.ok(await same());
    await p.check('#stop');
    await click('run');
    await waitStatus('计算已暂停');
    assert.match(await text('step'),/10 \/ 200/);
    assert.equal(await p.locator('#event option').count(),7);
    await p.uncheck('#stop');
    await click('run');await click('run');
    await waitStatus('计算已暂停');
    await click('run');await waitStatus('计算完成');
    const live=await compare();
    await p.setInputFiles('#file',{name:'test.png',mimeType:'image/png',
      buffer:await p.locator('#ref canvas').screenshot()});
    await p.waitForFunction(()=>document.querySelector('#meta').textContent.includes('上传照片'));
    assert.ok(await same());
    await p.goto(pathToFileURL(resolve(html)).href);
    await waitStatus('离线回放');
    assert.deepEqual(await compare(),live);
    await click('home');
    assert.ok(await same());
    await click('next');assert.match(await text('step'),/第 1 \//);
    await click('back');assert.ok(await same());
    await p.check('#stop');await select('speed',30);await click('play');
    await p.waitForFunction(()=>document.querySelector('#play').textContent.includes('回放'));
    assert.match(await text('step'),/第 10 \//);
    await click('trialPlay');
    await p.waitForFunction(()=>document.querySelector('#trialTitle').textContent.includes('1 / 6'));
    await click('trialPlay');
    await click('reel');
    await p.waitForFunction(()=>document.querySelector('#event').value==='1');
    await click('reel');
    await select('lane',0);
    assert.ok(await p.isVisible('#empty'));
    await select('count',240);await waitStatus('离线回放');
    await select('lane',1);await select('event',0);
    assert.match(await text('linkSize'),/0\.0032/);
    const short=await image('before');
    await p.check('#fit');
    assert.notEqual(await image('before'),short);
    await p.uncheck('#fit');
    for(const m of ['line','overlay','flat'])await p.click('[data-mode='+m+']');
    for(const m of ['flat','overlay','regions'])await select('detail',m);
    await p.setViewportSize({width:390,height:844});
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=390));
    await p.setViewportSize({width:1440,height:940});
    const [head,...rows]=readFileSync(csv,'utf8').trim().split(/\r?\n/).map(s=>s.split(','));
    let total=0;
    for(let j=0;j<rows.length;j+=4){
      const [kind,seed,n]=rows[j];
      for(const [id,value] of [['kind',kind],['count',n],['seed',seed]]){
        if(await p.inputValue('#'+id)!==value){await select(id,value);await waitStatus('离线回放')}
      }
      await click('home');assert.ok(await same());
      await click('end');
      const stats=await p.locator('#stats tr').evaluateAll(rows=>rows.map(r=>[...r.cells].map(c=>c.textContent)));
      for(let i=0;i<4;i++){
        const row=key=>rows[j+i][head.indexOf(key)];
        assert.equal(stats[i][2],(+row('loss')).toFixed(7));
        assert.equal(stats[i][6],row('budget_step'));
        assert.equal(stats[i][7],(+row('budget_loss')).toFixed(7));
        await select('lane',i);
        const size=+row('accepted');
        if(!size)assert.ok(await p.isVisible('#empty'));
        else{
          assert.equal(await p.locator('#event option').count(),size);
          total+=size;
        }
      }
    }
    assert.equal(total,1348);
    assert.deepEqual(errors,[]);
    assert.ok(!await p.isVisible('#error'));
    console.log('PASS live/offline event geometry, navigation, pause, upload, narrow layout and all 26 comparisons / '+total+' exchanges');
  }finally{await b.close()}
}

verify().catch(e=>{console.error(e);process.exitCode=1});
