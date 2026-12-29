// Visualization only. Regions and density colors never enter the optimizer.
export function allocationView({el,surface,segment,dot,path,snapshot,unpack,labelPoint,change,rgbOf}){
  const red='#d83f2a',green='#00825e',ink='#153345';
  const zone={right:[.5,0,.5,1],left:[0,0,.5,1],top:[0,0,1,.5],bottom:[0,.5,1,.5],center:[.25,.25,.5,.5]};
  let lab,step=0,arm=3,event,markers=[],names,methods;

  function bind(keys,labels,switchLane,seek){
    names=labels;methods=keys;
    labels.forEach((name,i)=>{
      const button=document.createElement('button');button.type='button';
      button.textContent=keys[i]+'  '+name;button.onclick=()=>switchLane(i);
      el('arms').append(button);
    });
    for(const id of ['area','paths','mapMode'])el(id).onchange=()=>render(step,arm,event);
    el('flowMap').onclick=ev=>{
      const dist=p=>Math.hypot(ev.offsetX-p.x,ev.offsetY-p.y);
      const hit=markers.slice().reverse().sort((a,b)=>dist(a)-dist(b))[0];
      if(hit&&dist(hit)<14)switchLane(arm,hit.step,'move');
    };
    el('regionCurve').onclick=ev=>{
      const n=(ev.offsetX-6)/(el('regionCurve').clientWidth-12);
      seek(Math.round((lab.frames.length-1)*n));
    };
  }

  function reset(data){
    lab=data;
    el('area').value=lab.kind==='bands'?'right':'center';
    const mesh=unpack(lab.frames[0][0]);
    const edges=mesh.faces.reduce((s,f)=>s+f.length,0);
    const border=mesh.points.filter(([x,y])=>x===0||y===0||x===lab.width||y===lab.height).length;
    el('invariant').textContent=lab.count+' 面　'+mesh.points.length+' 顶点　'+((edges+border)/2)+' 边';
  }

  function controls(i,lock){
    [...el('arms').children].forEach((b,j)=>{b.disabled=lock;b.classList.toggle('on',i===j)});
    el('eventKind').disabled=lock||i!==3;
    el('flowMap').style.cursor=markers.length&&!lock?'pointer':'default';
  }

  function area(poly){
    let sum=0,a=poly.at(-1);
    for(const b of poly){sum+=a[0]*b[1]-a[1]*b[0];a=b}
    return Math.abs(sum)*.5;
  }

  // Signed area after clipping also works with disconnected intersections of a concave face.
  function cut(poly,k,limit,sign){
    if(!poly.length)return poly;
    const out=[];
    let p=poly.at(-1),prev=(p[k]-limit)*sign;
    for(const q of poly){
      const next=(q[k]-limit)*sign;
      if((prev<0)!==(next<0)){
        const t=prev/(prev-next);
        out.push([p[0]+t*(q[0]-p[0]),p[1]+t*(q[1]-p[1])]);
      }
      if(next>=0)out.push(q);
      p=q;prev=next;
    }
    return out;
  }

  function regionCount(f,key){
    if(key==='right')return f.right_count;
    if(key==='left')return lab.count-f.right_count;
    if(f[key]!=null)return f[key];
    const m=unpack(f),[x,y,w,h]=zone[key];
    let total=0;
    for(const ring of m.faces){
      const poly=ring.map(i=>m.points[i]);
      let region=poly;
      if(x)region=cut(region,0,x*lab.width,1);
      if(y)region=cut(region,1,y*lab.height,1);
      if(x+w<1)region=cut(region,0,(x+w)*lab.width,-1);
      if(y+h<1)region=cut(region,1,(y+h)*lab.height,-1);
      total+=Math.min(1,area(region)/Math.max(1e-12,area(poly)));
    }
    return f[key]=total;
  }

  function plot(){
    const key=el('area').value,values=lab.frames.map(group=>regionCount(group[arm],key));
    const start=values[0],now=values[step],end=values.length-1;
    const delta=now-start;
    el('regional').innerHTML=start.toFixed(2)+' → <b>'+now.toFixed(2)+'</b> <span>'+(delta>=0?'+':'')+delta.toFixed(2)+'</span>';
    el('regionEnd').textContent='第 '+end+' 步';
    const {ctx,w,h}=surface(el('regionCurve'));
    const min=Math.min(...values)-.3,max=Math.max(...values)+.3;
    const x=i=>6+(w-12)*i/Math.max(1,end),y=v=>6+(h-12)*(max-v)/(max-min);
    const points=values.map((v,k)=>[x(k),y(v)]);
    const gradient=ctx.createLinearGradient(0,0,0,h);
    gradient.addColorStop(0,'#36b59d48');gradient.addColorStop(1,'#36b59d05');
    path(ctx,[[x(0),h],...points.slice(0,step+1),[x(step),h]],true);ctx.fillStyle=gradient;ctx.fill();
    for(const v of [min,start,max])segment(ctx,[6,y(v)],[w-6,y(v)],'#d3dfe3',1);
    for(const [pts,color] of [[points,'#b0c5cb'],[points.slice(0,step+1),green]]){
      path(ctx,pts);ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke();
    }
    segment(ctx,[x(step),0],[x(step),h],'#35546188',1);
    dot(ctx,points[step],4,green,'white');
  }

  function viewport(id){
    const {ctx,w,h}=surface(el(id));
    const scale=Math.min(w/lab.width,h/lab.height),W=lab.width*scale,H=lab.height*scale;
    const left=(w-W)/2,top=(h-H)/2;
    const pos=([x,y])=>[left+x*scale,top+y*scale];
    return {ctx,W,H,left,top,pos};
  }

  function density(a){
    const fraction=Math.max(0,Math.min(1,(Math.log2(lab.width*lab.height/lab.count/Math.max(1e-12,a))+2.4)/5.4));
    const stops=[[244,241,221],[156,216,196],[34,151,144],[12,63,95]];
    const i=Math.min(2,Math.floor(fraction*3)),t=fraction*3-i;
    return 'rgb('+stops[i].map((a,j)=>Math.round(a*(1-t)+stops[i+1][j]*t)).join(',')+')';
  }

  function grid(id,f,highlight){
    const {ctx,W,H,left,top,pos}=viewport(id);
    const mesh=unpack(f),style=el('mapMode').value;
    if(style==='photo')ctx.drawImage(lab.input,left,top,W,H);
    else{ctx.fillStyle='white';ctx.fillRect(left,top,W,H)}
    const p=mesh.points.map(pos);
    ctx.lineJoin='round';
    for(const ring of mesh.faces){
      path(ctx,ring.map(k=>p[k]),true);
      if(style==='density'){
        ctx.fillStyle=density(area(ring.map(k=>mesh.points[k])));ctx.fill();
      }
      if(style==='photo'){ctx.strokeStyle='#17223180';ctx.lineWidth=2;ctx.stroke()}
      ctx.strokeStyle=style==='photo'?'#9cffee':style==='mesh'?'#183745':'#173b4fad';
      ctx.lineWidth=style==='mesh'?1:.78;ctx.stroke();
    }
    if(highlight){
      const [a,b,,,s]=highlight.ids;
      for(const j of [a,b,s]){
        path(ctx,mesh.faces[j].map(k=>p[k]),true);
        ctx.strokeStyle='white';ctx.lineWidth=3.7;ctx.stroke();
        ctx.strokeStyle=j===a?red:green;ctx.lineWidth=2;ctx.stroke();
      }
    }
    const [x,y,w,h]=zone[el('area').value];
    const box=[left+x*W,top+y*H,w*W,h*H];
    ctx.setLineDash([5,4]);ctx.lineWidth=2.8;ctx.strokeStyle='#172f42aa';ctx.strokeRect(...box);
    ctx.lineWidth=1.5;ctx.strokeStyle='#fff';ctx.strokeRect(...box);
  }

  function midpoint(state){
    const [a,b]=state.xy;
    return [(a[0]+b[0])/2,(a[1]+b[1])/2];
  }

  // Join the two observed edge midpoints. The dashed arrow is a correspondence only.
  function route(ctx,pos,e,active){
    const a=pos(midpoint(e.before)),b=pos(midpoint(e.newTrace[e.best]));
    const dx=b[0]-a[0],dy=b[1]-a[1],theta=Math.atan2(dy,dx);
    ctx.save();
    ctx.globalAlpha=active?1:.67;
    ctx.lineCap='round';ctx.setLineDash(active?[6,5]:[3,4]);
    segment(ctx,a,b,'#fff',active?4:2.6);
    segment(ctx,a,b,active?'#12283a':'#26414c',active?2.2:1.2);
    ctx.setLineDash([]);
    if(Math.hypot(dx,dy)>14){
      ctx.save();ctx.translate(...b);ctx.rotate(theta);
      path(ctx,[[-4,0],[-16,-5.5],[-14,0],[-16,5.5]],true);
      ctx.lineWidth=2;ctx.strokeStyle='white';ctx.stroke();ctx.fillStyle=ink;ctx.fill();
      ctx.restore();
    }
    for(const [q,color] of [[a,red],[b,green]]){
      dot(ctx,q,active?6.3:3.8,color,'white');
      markers.push({x:q[0],y:q[1],step:e.step});
    }
    ctx.restore();
  }

  function flow(moves){
    markers=[];
    const {ctx,pos,W,H,left,top}=viewport('flowMap');
    ctx.drawImage(lab.input,left,top,W,H);
    const style=el('paths').value,latest=moves.at(-1);
    if(!latest||style==='none')return;
    ctx.fillStyle='#ffffff27';ctx.fillRect(left,top,W,H);
    if(style==='all')for(const e of moves.slice(0,-1))route(ctx,pos,e,false);
    if(latest.step===step){
      for(const [state,color] of [[latest.before,red],[latest.newTrace[latest.best],green]]){
        const pts=state.xy.map(pos);
        segment(ctx,...pts,'#fff',5);segment(ctx,...pts,color,3);
      }
    }
    route(ctx,pos,latest,true);
  }

  function render(k,i,e){
    step=k;arm=i;event=e;
    const f=lab.frames[k][i],moves=lab.events[i].filter(t=>t.kind==='move'&&t.step<=k);
    const latest=moves.at(-1);
    el('mapStep').textContent='第 '+k+' 步 / 共 '+lab.steps+' 步';
    el('compareStep').textContent='第 '+k+' 步 · 同步重建';
    el('currentStep').textContent='第 '+k+' 步';
    el('laneName').textContent=methods[i]+'　'+names[i];
    el('moveTotal').textContent=f.move_count;
    el('t1Total').textContent='T1 × '+f.t1_count;
    el('direction').textContent=latest?'最近一次在第 '+latest.step+' 步，面 '+latest.ids[1]+' 在新位置复用':i<2?'本组未启用合并分裂':'尚未接受合并分裂';
    el('densityLegend').style.visibility=el('mapMode').value==='density'?'visible':'hidden';
    const highlight=latest?.step===k&&el('paths').value!=='none'?latest:null;
    el('flowHint').textContent=latest&&el('paths').value!=='none'?'虚线从合并区指向分裂区。点击红点或绿点查看该次操作。'+
      (highlight?'当前网格勾出本步合并面与两个子面。':''):'已用固定的面数和顶点数优化整张图。';
    el('guard').textContent='MSE '+f.loss.toFixed(7)+'　·　累计计算 '+f.seconds.toFixed(2)+' s';
    grid('initialMap',lab.frames[0][i]);grid('currentMap',f,highlight);flow(moves);plot();
  }

  function prepare(e,k,i){
    const moved=e?.kind==='move';
    el('relocation').hidden=el('account').hidden=!moved;
    el('eventBody').classList.toggle('moving',moved);
    el('trialValue').textContent='';
    if(!e){
      const type=el('eventKind').value==='move'?'合并分裂':'T1 换边';
      el('empty').textContent=!i?'A 组只移动顶点。选择 D、E 或 F 查看拓扑操作。':
        '截至第 '+k+' 步，本组还没有接受过'+type+'。'+(lab.events[i].length?'可选择其他记录或向后播放。':'每 10 步搜索一轮。');
    }
  }

  // Both sides of a comparison use a single crop that contains the true pre/post polygons.
  function bounds(mesh,ids,states,canvas){
    const all=states.flatMap(s=>s.xy);
    if(!el('fit').checked)for(const id of ids)for(const v of mesh.faces[id])all.push(mesh.points[v]);
    const [X,Y]=[0,1].map(k=>all.map(q=>q[k]));
    const x=Math.min(...X),y=Math.min(...Y),u=Math.max(...X),v=Math.max(...Y);
    const aspect=canvas.clientWidth/canvas.clientHeight;
    const H=Math.max(.05,v-y,(u-x)/aspect)*(el('fit').checked?1.9:1.16),W=H*aspect;
    const fit=(a,b,size,side)=>size>side?(side-size)/2:Math.min(Math.max(0,(a+b-size)/2),side-size);
    return [fit(x,u,W,lab.width),fit(y,v,H,lab.height),W,H];
  }

  function local(id,mesh,crop,ids,fills,state,line){
    const {ctx,w,h}=surface(el(id)),[x,y,W,H]=crop,style=el('detail').value;
    const pos=([a,b])=>[(a-x)*w/W,(b-y)*h/H];
    const p=mesh.points.map(pos);
    const ends=state?state.xy.map(pos):[];
    ctx.lineJoin='round';
    if(style==='overlay')ctx.drawImage(lab.input,x,y,W,H,0,0,w,h);
    const shapes=mesh.faces.map(r=>r.map(j=>p[j]));
    shapes.forEach((poly,i)=>{
      if(poly.every(q=>q[0]<0)||poly.every(q=>q[1]<0)||poly.every(q=>q[0]>w)||poly.every(q=>q[1]>h))return;
      const j=ids.indexOf(i);
      if(style!=='overlay'){
        path(ctx,poly,true);
        ctx.fillStyle=style==='flat'?'rgb('+rgbOf(mesh.colors[i])+')':j<0?'#e6ecee':fills[j];
        ctx.fill();ctx.strokeStyle=ctx.fillStyle;ctx.lineWidth=1;ctx.stroke();
      }
      if(style==='regions'){
        path(ctx,poly,true);ctx.strokeStyle='#8194a0aa';ctx.lineWidth=.95;ctx.stroke();
      }
    });
    for(const i of ids){
      path(ctx,shapes[i],true);
      if(style!=='regions'){ctx.strokeStyle='#142b39b0';ctx.lineWidth=3.5;ctx.stroke()}
      ctx.strokeStyle=style==='regions'?ink:'white';ctx.lineWidth=1.4;ctx.stroke();
    }
    if(state){
      ctx.lineCap='round';
      segment(ctx,...ends,'white',6);segment(ctx,...ends,line,3.4);
      ends.forEach(q=>dot(ctx,q,4.1,line,'white'));
    }
    const taken=[];
    ctx.textAlign='center';ctx.textBaseline='middle';ctx.font='bold 12px Segoe UI, sans-serif';
    for(const i of ids){
      const at=labelPoint(shapes[i],w,h,ends,taken);
      if(!at)continue;
      taken.push(at);
      const [a,b,anchor]=at;
      if(anchor){
        segment(ctx,[a,b],anchor,'white',3);
        segment(ctx,[a,b],anchor,ink,1.3);
      }
      ctx.beginPath();ctx.roundRect(a-14,b-10,28,20,5);ctx.fillStyle=ink;ctx.fill();
      ctx.strokeStyle='white';ctx.lineWidth=1;ctx.stroke();
      ctx.fillStyle='white';ctx.fillText(i,a,b);
    }
  }

  function inspectMove(e,t,old,tick){
    const [a,b,,,s]=e.ids,z=e.newTrace[e.best];
    const src=[a,b],dst=[s,b];
    const warm=['#f8c992','#ee856a'],cold=['#8ed7c5','#31a991'];
    const before=snapshot(e,e.before,true),after=snapshot(e,z,false);
    const source=bounds(before,src,e.oldTrace,el('sourceBefore'));
    const target=bounds(before,[s],e.newTrace,el('targetBefore'));
    local('sourceBefore',before,source,src,warm,e.before,red);
    local('sourceAfter',after,source,[a],warm);
    local('targetBefore',before,target,[s],cold);
    local('targetTrial',snapshot(e,t,old),old?source:target,old?src:dst,old?warm:cold,t,old?red:green);
    local('targetAfter',after,target,dst,cold,z,green);
    el('ab').textContent=a+' + '+b;
    el('merged').textContent='保留 '+a;
    el('parent').textContent='面 '+s;
    el('children').textContent=s+' + '+b;
    el('change').innerHTML='<b class="worse">合并 '+a+'、'+b+'</b>　→　<b class="better">分裂 '+s+'，复用 '+b+'</b>';
    el('linkSize').textContent='顶点 '+e.uv.join('、')+' 随边复用';
    el('trialStep').textContent='第 '+tick+' / 6 步';
    el('moveStage').textContent=old?'旧结构试探':tick?'切割线试探':'初始切割';
    el('cost').textContent=change(e.mergeCost);
    el('benefit').textContent=change(e.splitGain);
    el('trialValue').textContent=(old?'旧结构':'新结构')+'第 '+tick+' 步 MSE '+t.loss.toFixed(9);
    el('trialValue').className=t.loss>e.before.loss?'worse':'better';
    el('decision').textContent='操作前 '+e.before.loss.toFixed(9)+'，第 '+e.best+' 步采纳 '+z.loss.toFixed(9)+'。'+
      (e.newTrace[0].loss>e.before.loss?'初始切割暂时增大误差。':'');
    el('note').textContent='两处同时生效。净下降 = 分裂收益 − 合并代价，合并时邻面轮廓也会改变。'+
      (e.mergeCost<0?'此处合并本身也降低了误差。':'')+
      '数字为面编号。第 0 步为试探起点，下划线为分支最优。'+
      (el('detail').value==='regions'?'暖色和绿色用于区分两处区域，可切换到真实均色。':'');
  }

  return {bind,reset,controls,render,prepare,inspectMove};
}
