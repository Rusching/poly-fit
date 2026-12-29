// Node 22. Pass an optional repair archive directory to replay every saved condition.
const assert = require('node:assert/strict')
const {spawnSync} = require('node:child_process')

const cut = (uv, ids, newFaces) => ({kind:'split',uv,ids,newFaces})
const repair = (winner,...attempts) => ({kind:'repair',winner,attempts})
const tags = (frame,key) => frame.tags.get(key).slice().sort((a,b)=>a-b)
const snapshot = f => JSON.stringify([f.faces,[...f.tags],f.accepted,f.rounds])

// Reverse traversal, independent of the renderer's edge collector.
function inner(faces){
  const seen = new Set(), pairs = []
  for(const ring of faces){
    let a = ring.at(-1)
    for(const b of ring){
      if(seen.has(b+':'+a))pairs.push(Math.min(a,b)+':'+Math.max(a,b))
      seen.add(a+':'+b)
      a=b
    }
  }
  return pairs.sort()
}

function replay(Lineage,initial){
  const history = new Lineage(initial)
  let faces = initial
  const frames = []
  function advance(step,count,...events){
    const f = {events,count}
    history.update(faces,f,step)
    assert.equal(f.faces.length,count)
    assert.deepEqual([...f.tags.keys()].sort(),inner(f.faces))
    for(const ids of f.tags.values()){
      assert.ok(ids.length && new Set(ids).size===ids.length)
      for(const id of ids)assert.ok(history.lines[id].t<=step)
    }
    faces=f.faces
    frames.push([f,snapshot(f)])
    return f
  }
  function rewind(){
    for(const [f,old] of frames)assert.equal(snapshot(f),old,'history changed retroactively')
  }
  return {history,advance,rewind}
}

function fixtures(Lineage){
  const start = [[0,1,2,3]]
  const first = cut([4,5],[0,1],[[4,1,2,5],[5,3,0,4]])
  const second = cut([6,7],[0,2,1],[[6,2,5,7],[7,4,1,6],[5,3,0,4,7]])
  const third = cut([8,9],[1,3,2],[[8,0,4,9],[9,7,5,3,8],[7,9,4,1,6]])
  const t1 = {uv:[7,9],ids:[2,3,0,1],newFaces:[[7,4,1,6],[9,5,3,8],[6,2,5,9,7],[8,0,4,7,9]]}
  const recut = {mode:'local',uv:[7,9],ids:[1,0,2,3],
    newFaces:[[7,6,2,5,9],[9,8,0,4,7],[4,1,6,7],[5,3,8,9]]}
  const remote = {mode:'remote',uv:[6,7],ids:[0,2,1],
    newFaces:[[2,5,7,4,1],[7,5,3,6],[6,0,4,7]]}

  // Subdivide one cut twice. Its middle segment is later replaced by T1.
  const {history,advance,rewind} = replay(Lineage,start)
  assert.deepEqual(tags(advance(1,2,first),'4:5'),[0])
  const three = advance(2,3,second)
  assert.deepEqual(tags(three,'4:7'),[0])
  assert.deepEqual(tags(three,'5:7'),[0])
  assert.deepEqual(tags(three,'6:7'),[1])
  const four = advance(3,4,third)
  assert.deepEqual(tags(four,'7:9'),[0])
  assert.deepEqual(history.splits,[0,1,2])
  const exchanged = advance(4,4,t1)
  assert.deepEqual(tags(exchanged,'7:9'),[3])
  assert.deepEqual(tags(exchanged,'4:7'),[0])
  assert.deepEqual(tags(exchanged,'5:9'),[0])
  assert.deepEqual(tags(exchanged,'6:7'),[1])
  assert.deepEqual(tags(exchanged,'8:9'),[2])

  const old = JSON.stringify(history.lines)
  const rejected = advance(5,4,repair(-1,recut))
  assert.equal(rejected.accepted,0)
  assert.deepEqual(rejected.tags,exchanged.tags)
  assert.deepEqual(rejected.faces,exchanged.faces)
  assert.equal(JSON.stringify(history.lines),old)
  assert.deepEqual(history.rounds[0].sources,[[3]])
  assert.equal(history.rounds[0].newID,undefined)

  // Merging the center rejoins each pair of outside arms; re-cutting subdivides both.
  const corrected = advance(6,4,repair(0,recut))
  assert.deepEqual(tags(corrected,'7:9'),[4])
  for(const key of ['4:7','6:7'])assert.deepEqual(tags(corrected,key),[0,1])
  for(const key of ['5:9','8:9'])assert.deepEqual(tags(corrected,key),[0,2])
  assert.deepEqual(history.rounds[1].sources,[[3]])
  assert.equal(history.rounds[1].newID,4)
  assert.equal(history.lines[3].events.at(-1).round,1)
  assert.equal(history.lines[4].events[0].round,1)
  assert.equal(history.lines[0].events.filter(e=>e.t===4).length,3)
  const empty = advance(7,4,repair(-1))
  assert.equal(empty.rounds,3)
  assert.equal(empty.accepted,1)
  assert.deepEqual(history.rounds[2].sources,[])
  rewind()

  // Split and repair on the same step. Reused endpoint IDs must have distinct births.
  const other = replay(Lineage,start)
  other.advance(1,2,first)
  const moved = other.advance(2,3,second,repair(0,remote))
  assert.deepEqual(other.history.splits,[0,1])
  assert.deepEqual(other.history.rounds[0].sources,[[1]])
  assert.deepEqual(tags(moved,'6:7'),[2])
  for(const key of ['4:7','5:7'])assert.deepEqual(tags(moved,key),[0])
  assert.equal(other.history.lines[1].events.length,2)
  assert.equal(other.history.lines[1].events[1].round,0)
  other.rewind()
  assert.deepEqual(start,[[0,1,2,3]])
}

function archives(Lineage,directory){
  // Stream only topology and expected counts; no working images or output files.
  const script = String.raw`
import json, sys
from pathlib import Path
import numpy as np
for p in sorted(Path(sys.argv[1]).glob('*.npz')):
    with np.load(p, allow_pickle=False) as f:
        records = json.loads(f['events'].item())
        for lane in records:
            for e in lane:
                if e.get('kind') == 'repair':
                    e['attempts'] = [{k:a[k] for k in ('mode','uv','ids','newFaces')} for a in e['attempts']]
                else:
                    for key in list(e):
                        if key not in ('kind','step','uv','ids','newFaces'):
                            del e[key]
        print(json.dumps([p.name, json.loads(f['faces'].item()), records, f['counts'].tolist(),
                          (f['local_count']+f['remote_count']).tolist(), f['repair_rounds'].tolist(),
                          (f['t1_count']+f['split_count']).tolist()], separators=(',',':')))
`
  const result = spawnSync('python',['-B','-c',script,directory],{encoding:'utf8',maxBuffer:64*1024*1024})
  assert.equal(result.status,0,result.stderr||result.error?.message)
  const files = result.stdout.trim().split(/\r?\n/).filter(Boolean)
  assert.ok(files.length,'no archives found')
  let checked=0
  for(const row of files){
    const [file,faces,lanes,counts,accepted,rounds,births] = JSON.parse(row)
    lanes.forEach((records,lane)=>{
      const start = inner(faces[lane]).length
      const {history,advance,rewind} = replay(Lineage,faces[lane])
      let j=0
      for(const [t,count] of counts[lane].entries()){
        const batch=[]
        while(j<records.length && records[j].step===t)batch.push(records[j++])
        try{
          const f=advance(t,count,...batch)
          assert.equal(f.accepted,accepted[lane][t])
          assert.equal(f.rounds,rounds[lane][t])
          assert.equal(history.lines.length,start+births[lane][t]+f.accepted)
          checked++
        }catch(error){
          throw new Error(file+' lane '+lane+' step '+t,{cause:error})
        }
      }
      assert.equal(j,records.length)
      for(const {event,sources,newID,t} of history.rounds){
        for(const group of sources){
          assert.ok(group?.length)
          assert.ok(group.every(id=>history.lines[id].t<=t))
        }
        if(event.winner<0)assert.equal(newID,undefined)
        else{
          assert.ok(!sources[event.winner].includes(newID))
          assert.equal(history.lines[newID].t,t)
        }
      }
      rewind()
    })
  }
  console.log('PASS',files.length,'archives,',checked,'frame histories including shared prefixes')
}

async function main(){
  const {Lineage} = await import('../web/lineage.js')
  fixtures(Lineage)
  console.log('PASS split, T1, rejoined arms, recuts, rejection, remote transfer and ID reuse')
  if(process.argv[2])archives(Lineage,process.argv[2])
}

main().catch(e=>{console.error(e);process.exitCode=1})
