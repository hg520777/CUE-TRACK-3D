'use strict';
const $=id=>document.getElementById(id), v=$('film'), board=$('board'), ink=$('ink'), alt=$('alt');
const icons={down:'m6 9 6 6 6-6',
 video:'M3 5h12v14H3z M15 10l6-4v12l-6-4',top:'M2 5h20v14H2z M6 9h.1M18 15h.1M12 5v14',grid:'M3 3h18v18H3z M9 3v18M15 3v18M3 9h18M3 15h18',
 layers:'m2 8 10-5 10 5-10 5z M2 12l10 5 10-5M2 16l10 5 10-5',book:'M12 6Q6 3 2 5v14q4-2 10 1 6-3 10-1V5Q18 3 12 6v14',
 expand:'M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5',play:'M7 4l13 8-13 8Z',pause:'M6 4h4v16H6z M14 4h4v16h-4z',next:'M5 5l10 7-10 7z M19 5v14',prev:'M19 5 9 12l10 7z M5 5v14',sound:'M3 9h4l5-4v14l-5-4H3z M16 9q3 3 0 6 M19 5q7 7 0 14',mute:'M3 9h4l5-4v14l-5-4H3z M16 9l6 6M22 9l-6 6',loop:'M17 2l4 4-4 4 M21 6H7Q3 6 3 11 M7 22l-4-4 4-4 M3 18h14q4 0 4-5',timeline:'M3 4v16M8 6h13M8 12h8M8 18h11',route:'M3 18 11 5l9 13M5 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0M22 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0',left:'m15 5-7 7 7 7',right:'m9 5 7 7-7 7',close:'M5 5l14 14M19 5 5 19'};
function icon(k){return '<svg width="18" height="18" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" fill="'+(['play','pause'].includes(k)?'currentColor':'none')+'" aria-hidden="true"><path d="'+icons[k]+'"/></svg>'}
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));

const poolColors=['#ffffff','#ffcd36','#4a98ff','#ff515b','#ff86b4','#ff8139','#30d992','#bf7053','#20222a','#ffcd36','#4a98ff','#ff515b','#ff86b4','#ff8139','#30d992','#bf7053'];
const snookerColors={100:'#c81d25',202:'#f3c11d',203:'#0f8a4c',204:'#8c4b22',205:'#1f6fd4',206:'#f289b0',207:'#191b22'};
function ballVisual(n){
 if(n===0)return {color:'#ffffff',stripe:false,numbered:false,snooker:false};
 if(n>=101&&n<=115)return {color:snookerColors[100],stripe:false,numbered:false,snooker:true};
 if(n in snookerColors)return {color:snookerColors[n],stripe:false,numbered:false,snooker:true};
 const c=(D?.clothColor==='blue'&&(n===4||n===12))?'#a845b8':(poolColors[n]||'#cbd5e1');
 return {color:c,stripe:n>=9&&n<=15,numbered:true,snooker:false};
}
const ballColor=n=>ballVisual(n).color;
function ballName(n){
 if(n===0)return '白球';
 if(n>=101&&n<=115)return '红球';
 if(n===202)return '黄球';
 if(n===203)return '绿球';
 if(n===204)return '棕球';
 if(n===205)return '蓝球';
 if(n===206)return '粉球';
 if(n===207)return '黑球';
 if(D?.gameMode==='8ball'&&n===8)return '黑八';
 return n+' 号球';
}
const ballBadge=n=>(n>=101&&n<=115?'红':n===202?'黄':n===203?'绿':n===204?'棕':n===205?'蓝':n===206?'粉':n===207?'黑':String(n));
const modeLabel=m=>m==='snooker'?'斯诺克 12 尺':m==='8ball'?'中式八球':'中式/普尔 9 球';
const tableW=()=>D?.table?.[0]||2540;
const tableH=()=>D?.table?.[1]||1270;

let D,s,frame=0,loop=false,grid=true,overlay=true,full=true,other=false,ready=false;
let demoMode=false,demoPlaying=false,demoRate=1,demoFloat=0,demoLastTs=null;
const pad=n=>String(n).padStart(2,'0');
function time(f,ms=false){return pad(Math.floor(f/1800))+':'+pad(Math.floor(f/30)%60)+(ms?'.'+String(Math.round(f%30/30*1000)).padStart(3,'0'):'')}
const dist=a=>(a.cueDistance/1000).toFixed(2);
function init(d){
 s=null;frame=0;demoFloat=0;demoLastTs=null;
 $('cards').replaceChildren();$('marks').replaceChildren();
 ink.width=d.width||1920;ink.height=d.height||1080;
 D=d;$('duration').textContent=time(D.compact);$('seek').max=Math.max(0,D.compact-1);
 const skipped=d.total?Math.max(0,(1-d.compact/d.total)*100):0;
 $('summary').innerHTML=demoMode
  ?'<div>模式 <b>'+modeLabel(d.gameMode)+'</b></div><div>示例 <b>'+d.shots.length+'</b> 杆 · <b>'+time(d.compact)+'</b></div><div>规格 <b>'+Math.round(tableW())+'×'+Math.round(tableH())+'mm</b></div>'
  :'<div>模式 <b>'+modeLabel(d.gameMode)+'</b> · <b>'+d.shots.length+'</b> 杆</div><div>原片 <b>'+time(d.total)+'</b> → 精简 <b>'+time(d.compact)+'</b></div><div>跳过等待 <b>'+skipped.toFixed(1)+'%</b></div>';
 for(const a of D.shots){
  const b=document.createElement('button');b.className='card';b.id='s'+a.id;
  const tag=demoMode?(a.isBreak?'开球示范':'战术示范'):a.side?'侧机位 → 俯视复原':a.uncertain?'待核对':'俯视实测';
  const title=a.demoLabel||((a.isBreak??a.id===1)?'开球':ballName(a.target));
  b.innerHTML='<div class="head"><strong>'+pad(a.id)+'</strong>'+(a.side?'<em>'+tag+'</em>':tag)+'</div><div class="ball"><i style="--c:'+ballColor(a.target)+'">'+ballBadge(a.target)+'</i>'+title+'<small>'+(a.potted.length?'进 '+a.potted.length+' 球':a.uncertain?'待核对':'未进袋')+'</small></div><div class="times">原片<span>'+time(a.start)+' – '+time(a.end)+'</span></div><div class="times">精简<span>'+time(a.offset)+' – '+time(a.offset+a.frames)+'</span></div><div class="foot">吃库 '+a.rails+' 次<span>母球 '+dist(a)+' m</span></div>';
  b.onclick=()=>seek(a.offset);$('cards').append(b);
  if(d.sourceSession&&!d.calibrated)b.querySelector('.head').lastChild.textContent=a.camera==='side'?'侧视 · 待核对':a.uncertain?'需核对':'自动追踪';
  if(a.offset)$('marks').insertAdjacentHTML('beforeend','<i style="left:'+100*a.offset/d.compact+'%"></i>');
 }
 if(demoMode){ready=true;demoPlaying=false;$('load').hidden=true;alt.hidden=false;playState();}
 paintTable();render(0);studio3?.setSession(D);studio3?.setTheme(D?.clothColor||'green');if(activeView!=='top2')switch3(activeView);
}
function focusCard(){
 if(!s)return;
 const strip=$('cards'),card=$('s'+s.id);
 if(!card)return;
 strip.scrollLeft=Math.max(0,card.offsetLeft-strip.offsetLeft-(strip.clientWidth-card.clientWidth)/2)
}
window.addEventListener('resize',()=>requestAnimationFrame(focusCard));
function activate(a){
 if(s)$('s'+s.id)?.classList.remove('active');
 s=a;const card=$('s'+a.id);card?.classList.add('active');
 focusCard();
 $('back').disabled=a.id===1;$('forward').disabled=a.id===D.shots.length;
 $('count').textContent='第 '+pad(a.id)+' / '+pad(D.shots.length)+' 杆';
 $('mode').textContent=demoMode?'运动学演示':a.side?'侧机位 → 俯视复原':'俯视实测';
 $('legendTarget').style.setProperty('--target',ballColor(a.target));$('legendSide').hidden=!a.side;$('compare').hidden=!a.side;
 other=false;swapView();
 $('metrics').innerHTML=[['击球初速',a.speed.toFixed(2),'m/s'],['母球走位',dist(a),'m'],['母球吃库',a.cueRails,'次'],['进袋数',a.potted.length,'球']].map(([l,n,u])=>'<div><span>'+l+'</span><b>'+n+' <small>'+u+'</small></b></div>').join('');
 $('detail').innerHTML='<b>关键帧</b>';
 const keys=[[a.strikeFrame,'出杆'],...a.events.filter(e=>e.kind==='pot'||e.ball===0).map(e=>[e.frame,e.kind==='pot'?ballName(e.ball)+'进袋':e.kind==='rail'?'母球吃库':'碰 '+ballName(e.other)]),[a.restFrame,'停稳']];
 for(const [f,name] of keys){const b=document.createElement('button');b.innerHTML=name+' <time>'+time((a.sourceFrames?.[f-a.start]??f)+Math.round((D.clip_start_sec||0)*30),true)+'</time>';b.onclick=()=>{pauseMedia();seek(a.offset+f-a.start)};$('detail').append(b)}
}
const base=document.createElement('canvas');base.width=1600;base.height=900;
const xy=p=>[100+p[0]*1400/tableW(),773-p[1]*700/tableH()];
function circ(c,x,y,r,fill,stroke,w=2){
 c.beginPath();c.arc(x,y,r,0,2*Math.PI);if(fill){c.fillStyle=fill;c.fill()}if(stroke){c.strokeStyle=stroke;c.lineWidth=w;c.stroke()}
}
function line(c,a,b,color,w=1){c.beginPath();c.moveTo(...a);c.lineTo(...b);c.strokeStyle=color;c.lineWidth=w;c.stroke()}
function rect(c,x,y,w,h,r,col){c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=col;c.fill()}
function poly(c,pts,col){c.beginPath();pts.forEach(p=>c.lineTo(...p));c.closePath();c.fillStyle=col;c.fill()}
function paintTable(){
 const blue=D?.clothColor==='blue',gray=D?.clothColor==='gray',snk=D?.gameMode==='snooker';
 const c=base.getContext('2d');c.clearRect(0,0,1600,900);
 const grad=(y,h,cols)=>{let g=c.createLinearGradient(0,y,0,y+h);cols.forEach((a,i)=>g.addColorStop(i/(cols.length-1),a));return g};
 rect(c,44,26,1512,811,48,'#050809');rect(c,44,17,1512,812,46,grad(17,812,['#787d80','#373d40','#24292c','#494e50','#242727']));
 rect(c,50,23,1500,800,41,'#222b2b');
 rect(c,75,48,1450,750,30,blue?'#071e30':gray?'#23272b':'#06291f');
 let cloth=c.createRadialGradient(870,355,0,800,427,820);
 if(blue){cloth.addColorStop(0,'#2296d8');cloth.addColorStop(1,'#1368a4');}
 else if(gray){cloth.addColorStop(0,'#7b848c');cloth.addColorStop(1,'#4d545b');}
 else{cloth.addColorStop(0,'#167b5b');cloth.addColorStop(1,'#0b513d');}
 c.fillStyle=cloth;c.fillRect(100,73,1400,700);
 c.save();c.translate(800,423);
 for(let i=0;i<4;i++){
  const long=i%2===0,l=long?700:350,d=long?350:700;
  for(const [a,b] of long?[[-l+27,-26],[26,l-27]]:[[-l+27,l-27]]){
   poly(c,[[a,-d],[b,-d],[b-8,-d-25],[a+8,-d-25]],grad(-d-25,26,blue?['#3fb2ec','#2086c4','#0f5687']:gray?['#8c959d','#656e75','#43494e']:['#318568','#1d684f','#0d493a']));
   line(c,[a,-d],[b,-d],blue?'#083354':gray?'#202428':'#082e24',4);line(c,[a+8,-d-25],[b-8,-d-25],blue?'#71c8f5':gray?'#adb6be':'#579c7e',2)
  }
  for(let j=-l+175;j<l;j+=175)if(j||!long){const y=-d-39;poly(c,[[j,y-4],[j+6,y],[j,y+4],[j-6,y]],'#c9d6ce')}
  c.rotate(Math.PI/2)
 }
 c.restore();
 if(grid){
  c.font='21px Consolas';c.textAlign='center';c.fillStyle=blue?'#bfe6ff':gray?'#e2e8f0':'#9fdbc6';
  for(let i=1;i<20;i++){line(c,[100+i*70,73],[100+i*70,773],i%5?(blue?'#cdeeff26':'#c0efcb26'):(blue?'#cdeeff49':'#c0efcb49'),1.4);if(i%5===0)c.fillText(Math.round(i*tableW()/20),100+i*70,109)}
  for(let j=1;j<10;j++){line(c,[100,73+j*70],[1500,73+j*70],blue?'#d4f0ff2b':'#cff5d92b',1.4);if(j===5)c.fillText(String(Math.round(tableH()/2)),1456,416)}
  c.fillText('mm',160,111)
 }
 const lineCol=blue?'#c5e9ff74':gray?'#e2e8f078':'#bcead374';
 if(snk){
  const [bx]=xy([737,0]),[,cy]=xy([0,tableH()/2]);
  const dr=292*700/tableH();
  line(c,[bx,73],[bx,773],lineCol,2.2);
  c.beginPath();c.arc(bx,cy,dr,Math.PI/2,3*Math.PI/2);c.strokeStyle=lineCol;c.lineWidth=2.2;c.stroke();
  for(const sx of [737,1784.5,2677,3245])circ(c,...xy([sx,tableH()/2]),5,blue?'#ddf4ffb0':'#d6f2dfb0');
 }else{
  line(c,[450,73],[450,773],lineCol,2.2);
  for(const x of [450,800,1150])circ(c,x,423,5,blue?'#ddf4ffb0':'#d6f2dfb0');
 }
 for(const x of [100,800,1500])for(const y of [73,773]){
  let u=x+(x===800?0:x===100?-9:9),w=y+(y===73?-9:9);
  circ(c,u,w,snk?27:34,'#0a1716','#586761',3);circ(c,u,w,snk?21:28,'#040809','#111a18',4)
 }
}
function ball(c,p,n){
 const [x,y]=xy(p),vis=ballVisual(n),r=D?.gameMode==='snooker'?11.5:16;
 c.save();c.shadowColor='#001c16db';c.shadowBlur=8;c.shadowOffsetY=6;
 circ(c,x,y,r,vis.stripe?'#f6f4ec':vis.color);c.shadowColor='transparent';
 if(vis.stripe){c.save();c.beginPath();c.arc(x,y,r,0,2*Math.PI);c.clip();c.fillStyle=vis.color;c.fillRect(x-r,y-r*.55,r*2,r*1.1);c.restore()}
 const g=c.createRadialGradient(x-r*.3,y-r*.4,0,x,y,r);g.addColorStop(0,'#ffffff77');g.addColorStop(.55,'#ffffff00');g.addColorStop(1,'#00000055');circ(c,x,y,r,g);
 if(vis.numbered){circ(c,x,y,r*.62,'#fffff6');c.fillStyle='#0c1114';c.font='bold '+(n>=10?13:16)+'px Arial';c.textAlign='center';c.textBaseline='middle';c.fillText(n,x,y+1)}
 circ(c,x-r*.38,y-r*.6,Math.max(1.8,r*.16),'#ffffffbc');c.restore()
}
function paintVisionFrame(idx,raw){
 const c=alt.getContext('2d'),W=alt.width,H=alt.height;
 c.clearRect(0,0,W,H);
 const bg=c.createRadialGradient(W*0.5,H*0.42,80,W*0.5,H*0.5,W*0.65);
 bg.addColorStop(0,'#0e201d');bg.addColorStop(1,'#070b0f');
 c.fillStyle=bg;c.fillRect(0,0,W,H);
 c.strokeStyle='rgba(92,224,168,0.06)';c.lineWidth=1;
 for(let x=0;x<W;x+=64){c.beginPath();c.moveTo(x,0);c.lineTo(x,H);c.stroke()}
 for(let y=0;y<H;y+=64){c.beginPath();c.moveTo(0,y);c.lineTo(W,y);c.stroke()}

 const sx=W/1920,sy=H/1080;
 const corners=(D.corners||[[410,150],[1510,150],[1690,930],[230,930]]).map(([x,y])=>[x*sx,y*sy]);
 c.save();
 c.beginPath();corners.forEach((p,i)=>i?c.lineTo(...p):c.moveTo(...p));c.closePath();
 c.fillStyle='rgba(16,96,70,0.28)';c.fill();
 c.strokeStyle='#43e59e';c.lineWidth=2.5;c.stroke();

 const cNames=['FL','FR','NR','NL'];
 c.font='bold 18px Consolas,monospace';
 corners.forEach(([x,y],i)=>{
  circ(c,x,y,8,'#43e59e','#071512',2);
  c.fillStyle='#a8ffd6';c.textAlign='left';c.fillText(cNames[i]+' ('+Math.round(x/sx)+','+Math.round(y/sy)+')',x+14,y+6);
 });

 const items=Object.entries(s.tracks);
 for(const [key,path] of items){
  const n=+key;
  if(overlay&&$(n?'object':'cue').checked){
   c.save();c.lineCap='round';
   for(let j=1;j<=idx;j++){
    const a=path[j-1],b=path[j];if(!a||!b)break;
    if(a[2]==null||b[2]==null)continue;
    c.strokeStyle=ballColor(n);c.globalAlpha=Math.max(0.18,1-(idx-j)/65);c.lineWidth=n===0?4:3;
    c.beginPath();c.moveTo(a[2]*sx,a[3]*sy);c.lineTo(b[2]*sx,b[3]*sy);c.stroke();
   }
   c.restore();
  }
 }
 for(const [key,path] of items){
  const n=+key,pt=path[idx],vis=ballVisual(n);
  if(!pt||pt[2]==null)continue;
  const px=pt[2]*sx,py=pt[3]*sy,boxR=D?.gameMode==='snooker'?18:24;
  if(idx>0&&path[idx-1]&&path[idx-1][2]!=null){
   const vx=(pt[2]-path[idx-1][2])*sx*5.5,vy=(pt[3]-path[idx-1][3])*sy*5.5;
   if(Math.hypot(vx,vy)>3){
    c.strokeStyle='#ffcc73';c.lineWidth=3;
    c.beginPath();c.moveTo(px,py);c.lineTo(px+vx,py+vy);c.stroke();
   }
  }
  c.strokeStyle=n===0?'#ffffff':n===s.target?'#ffcd36':'#43e59e';
  c.lineWidth=n===0||n===s.target?2.6:1.8;
  c.strokeRect(px-boxR,py-boxR,boxR*2,boxR*2);
  circ(c,px,py,D?.gameMode==='snooker'?9:11,vis.stripe?'#fff':vis.color,'#0a1312',1.8);
  if(vis.numbered){c.fillStyle='#0a1116';c.font='bold 12px Arial';c.textAlign='center';c.textBaseline='middle';c.fillText(n,px,py+0.5)}
  c.font='14px Consolas,monospace';c.fillStyle='#d9f7ea';c.textAlign='left';c.textBaseline='top';
  c.fillText((n===0?'CUE':ballBadge(n))+' ['+Math.round(pt[0])+','+Math.round(pt[1])+']',px+boxR+6,py-14);
 }
 for(const e of s.events){
  const age=raw-e.frame;if(age<0||age>22)continue;
  const p=s.tracks[e.ball]?.[e.frame-s.start];if(!p||p[2]==null)continue;
  const col=e.kind==='collision'?'#ffcc73':'#73dcdf';
  c.globalAlpha=1-age/23;circ(c,p[2]*sx,p[3]*sy,28+age*2.2,null,col,4);c.globalAlpha=1;
  if(e.kind==='pot'){
   rect(c,p[2]*sx-76,p[3]*sy-96,152,44,10,'#0e1b18eb');
   c.fillStyle='#c1f466';c.font='bold 22px Microsoft YaHei,sans-serif';c.textAlign='center';c.textBaseline='middle';
   c.fillText(ballName(e.ball)+'进袋',p[2]*sx,p[3]*sy-74);
  }
 }
 rect(c,28,24,680,66,12,'rgba(8,18,16,0.84)');
 c.fillStyle='#43e59e';c.font='bold 20px Consolas,monospace';c.textAlign='left';c.textBaseline='top';
 c.fillText(modeLabel(D?.gameMode)+'  ·  SHOT '+pad(s.id)+' / '+pad(D.shots.length)+'  ·  F'+pad(raw),48,38);
 const ai=s.english_inference;
 c.fillStyle='#c9e2d8';c.font='16px Consolas,monospace';
 c.fillText('H_top PnP Ready  |  Inferred: '+(ai?.stroke_label||'—')+'  ('+((ai?.tip_x??0)>=0?'+':'')+(ai?.tip_x??0).toFixed(2)+', '+((ai?.tip_y??0)>=0?'+':'')+(ai?.tip_y??0).toFixed(2)+')',48,64);
 c.fillStyle='rgba(200,235,220,0.55)';c.font='16px Consolas,monospace';c.textAlign='right';
 c.fillText('NIRVANA · CUE-TRACK-3D (MIT)',W-36,H-36);
 c.restore();
}
function stabilized(p,j,idx){
 const key=s.start+j,now=s.start+idx,m=s.geometry.stabilization;
 if(s.geometry.stabilizationType==='imageToReference'){
  const a=m[key],b=m[now];
  if(!a||!b)return p;
  const [u,v]=a.map((row,i)=>row[0]*p[0]+row[1]*p[1]+row[2]-b[i][2]);
  const det=b[0][0]*b[1][1]-b[0][1]*b[1][0];
  return [(u*b[1][1]-v*b[0][1])/det,(v*b[0][0]-u*b[1][0])/det]
 }
 return p;
}
function trail(c,path,n,idx,video,preview){
 const until=preview?path.length-1:idx;let cum=0;
 c.save();c.lineCap='round';c.lineJoin='round';
 for(let j=1;j<=until;j++){
  const a=path[j-1],b=path[j];if(!a||!b)break;
  if(a[0]===b[0]&&a[1]===b[1])continue;
  if(video&&(a[2]==null||b[2]==null))continue;
  let p=video?a.slice(2,4):xy(a),q=video?b.slice(2,4):xy(b);
  if(video&&s.side&&D.calibrated){
   const cut=s.closure?.post;
   if(cut!=null&&((s.start+j<cut)!==(s.start+idx<cut)||s.start+j===cut))continue;
   if(cut==null||s.start+idx<cut){
    if(!s.geometry?.stabilization?.[s.start+idx])continue;
    p=stabilized(p,j-1,idx);q=stabilized(q,j,idx)
   }
  }
  const side=b[4]==='S',gap=b[4]==='I';
  c.setLineDash(side?[16,12]:gap?[5,9]:[]);c.lineDashOffset=cum;
  const col=gap?'#c1f466':(n===8||n===207)?'#bdc2ce':ballColor(n);
  c.globalAlpha=preview?(n===0||n===s.target ? .62 : .38):Math.max(.14,1-(idx-j)/75);
  line(c,p,q,col,video?5:n===0||n===s.target?5:3);cum+=Math.hypot(p[0]-q[0],p[1]-q[1])
 }
 c.restore()
}
function render(f){
 if(!D)return;
 frame=Math.min(D.compact-1,Math.max(0,f));
 const a=D.shots.find(x=>x.offset+x.frames>frame)||D.shots[D.shots.length-1];
 if(s!==a)activate(a);
 const idx=frame-s.offset,raw=s.start+idx;
 $('cam').textContent=demoMode?'CV 顶视模拟视图':other?'2D 俯视复原':(s.camera==='side'?'侧视片段 · 待核对':'俯视主机位');
 const original=(s.sourceFrames?.[idx]??raw)+Math.round((D.clip_start_sec||0)*30);
 if(D.calibrated&&!other)$('cam').textContent=D.scenes.find(([l,h])=>raw>=l&&raw<h)?.[2]==='top'?'俯视主机位':'侧机位原画';
 $('original').textContent=time(original,true);$('frame').textContent='F '+original;$('clock').textContent=time(frame,true);
 $('seek').value=frame;$('seek').style.setProperty('--prog',100*frame/Math.max(1,D.compact-1)+'%');
 const c=board.getContext('2d'),o=ink.getContext('2d');
 c.clearRect(0,0,1600,900);c.drawImage(base,0,0);o.clearRect(0,0,ink.width,ink.height);
 const items=Object.entries(s.tracks);
 for(const [key,path] of items){
  const n=+key;
  if(full)trail(c,path,n,idx,false,true);
  trail(c,path,n,idx,false,false);
  if(!demoMode&&overlay&&$(n?'object':'cue').checked)trail(o,path,n,idx,true,false)
 }
 for(const e of s.events){
  const age=raw-e.frame,pt=xy(e.xy),kind=e.kind;
  if(age<0&&!full)continue;
  if(kind==='rail'){const [x,y]=pt;poly(c,[[x-10,y],[x,y-10],[x+10,y],[x,y+10]],'#73dcdf')}
  if(kind==='collision')circ(c,...pt,23,null,'#ffcc73',4);
  if(age<0||age>22)continue;
  const p=s.tracks[e.ball]?.[e.frame-s.start]?.slice(),col=kind==='collision'?'#ffcc73':'#c1f466';
  if(D.calibrated&&s.side&&p&&p[2]!=null){
   if(s.closure?.post!=null&&e.frame<s.closure.post&&raw>=s.closure.post)p[2]=null;
   else [p[2],p[3]]=stabilized(p.slice(2,4),e.frame-s.start,idx)
  }
  c.globalAlpha=1-age/23;circ(c,...pt,18+age*2,null,col,5);c.globalAlpha=1;
  if(!demoMode&&overlay&&$(kind==='pot'?'pocket':'contact').checked&&p&&p[2]!=null){
   o.globalAlpha=1-age/24;circ(o,p[2],p[3],36+age*2,null,col,5);
   if(kind==='pot'){rect(o,p[2]-92,p[3]-125,184,58,16,'#101719df');o.fillStyle=col;o.textAlign='center';o.font='bold 30px Microsoft YaHei';o.fillText(ballName(e.ball)+'进袋',p[2],p[3]-84)}
   o.globalAlpha=1
  }
 }
 for(const [n,path] of items){if(path[idx])ball(c,path[idx],+n)}
 studio3?.sync(s,idx);
 if(demoMode){
  alt.hidden=false;
  paintVisionFrame(idx,raw);
 }else if(other){
  let z=alt.getContext('2d');z.fillStyle='#0d1217';z.fillRect(0,0,1600,900);z.drawImage(board,0,0)
 }
}
function pauseMedia(){
 if(demoMode){demoPlaying=false;demoLastTs=null;playState();}
 else v.pause();
}
function seek(f){
 if(!D)return;const n=Math.min(D.compact-1,Math.max(0,f));
 demoFloat=n;
 if(!demoMode&&ready)v.currentTime=(n+.15)/30;
 render(n)
}
function toggle(){
 if(!ready)return;
 if(demoMode){
  if(demoPlaying){demoPlaying=false;demoLastTs=null;}
  else{
   if(frame>=D.compact-1){seek(loop?s.offset:0)}
   demoFloat=frame;demoPlaying=true;demoLastTs=null;
  }
  playState();
  return;
 }
 if(v.paused){if(v.ended||frame>=D.compact-1)seek(loop?s.offset:0);v.play().catch(e=>{if(e.name!=='AbortError')console.error(e)})}else v.pause()
}
function frameStep(i){pauseMedia();seek(frame+i)}
function tick(f){
 if(!D||v.seeking||v.paused)return;
 if(loop&&f>=s.offset+s.frames){seek(s.offset);return}
 if(f!==frame)render(f)
}
function watch(_,meta){if(!demoMode)tick(Math.round(meta.mediaTime*30));v.requestVideoFrameCallback(watch)}
function fallback(){if(!demoMode)tick(Math.floor(v.currentTime*30));requestAnimationFrame(fallback)}
if(v.requestVideoFrameCallback)v.requestVideoFrameCallback(watch);else requestAnimationFrame(fallback);
function demoLoop(ts){
 if(demoMode&&demoPlaying&&D){
  if(demoLastTs==null)demoLastTs=ts;
  const dt=Math.min(0.1,(ts-demoLastTs)/1000);demoLastTs=ts;
  demoFloat+=dt*(D.fps||30)*demoRate;
  const limit=loop?(s.offset+s.frames):D.compact;
  if(demoFloat>=limit){
   if(loop){demoFloat=s.offset;}
   else{demoFloat=D.compact-1;demoPlaying=false;demoLastTs=null;playState();}
  }
  const f=Math.floor(demoFloat);
  if(f!==frame)render(f);
 }
 requestAnimationFrame(demoLoop);
}
requestAnimationFrame(demoLoop);
function playState(){
 const paused=demoMode?!demoPlaying:v.paused;
 const name=paused?'播放':'暂停';
 $('play').innerHTML=icon(paused?'play':'pause');
 $('play').setAttribute('aria-label',name)
}
v.onpause=v.onplay=playState;playState();
v.onended=()=>{if(loop){seek(s.offset);v.play()}else render(D.compact-1)};
$('play').onclick=$('screen').onclick=toggle;
$('prev').onclick=()=>frameStep(-1);$('next').onclick=()=>frameStep(1);
$('seek').oninput=e=>seek(+e.target.value);
$('back').onclick=()=>seek(D.shots[s.id-2].offset);$('forward').onclick=()=>seek(D.shots[s.id].offset);
$('jump').onclick=()=>{if(D){switch3('top2');pauseMedia();seek(D.shots[Math.min(3,D.shots.length-1)].offset);if(innerWidth<961)$('screen').scrollIntoView({block:'center'})}};
$('sound').onclick=()=>{v.muted=!v.muted;$('sound').innerHTML=icon(v.muted?'mute':'sound');$('sound').setAttribute('aria-label',v.muted?'取消静音':'静音')};
const player=$('screen').parentElement;
function theatre(on){player.classList.toggle('theatre',on);document.body.style.overflow=on?'hidden':''}
$('expand').onclick=async()=>{
 if(document.fullscreenElement){await document.exitFullscreen();return}
 if(player.classList.contains('theatre')){theatre(false);return}
 try{await player.requestFullscreen()}catch{theatre(true)}
 if(!document.fullscreenElement)theatre(true)
};
document.addEventListener('fullscreenchange',()=>theatre(false));
function pressed(id,state){$(id).setAttribute('aria-pressed',state);render(frame)}
function menu(show){$('options').hidden=!show;$('layers').setAttribute('aria-expanded',show)}
$('layers').onclick=()=>menu($('options').hidden);
document.addEventListener('click',e=>{if(!e.target.closest('.opts'))menu(false)});
$('options').onchange=()=>{overlay=true;pressed('overlay',true)};
$('loop').onclick=()=>pressed('loop',loop=!loop);$('overlay').onclick=()=>pressed('overlay',overlay=!overlay);
$('route').onclick=()=>pressed('route',full=!full);$('grid').onclick=()=>{grid=!grid;paintTable();pressed('grid',grid)};
document.querySelectorAll('.rates button').forEach(b=>b.onclick=()=>{
 const r=parseFloat(b.textContent);demoRate=r;v.playbackRate=r;
 document.querySelector('.rates .on').classList.remove('on');b.classList.add('on')
});
function swapView(){alt.hidden=!(other||demoMode);$('view').textContent=other?'恢复原画对比':'左屏切换为 2D'}
$('view').onclick=()=>{other=!other;swapView();render(frame)};
document.addEventListener('keydown',e=>{
 if($('workbenchDialog').open||e.target.matches('input:not([type=range]),select,textarea'))return;
 if(e.target.closest('#tips,#studio')&&e.code!=='Space')return;
 if(!D||$('dialog').open||e.ctrlKey||e.metaKey||e.altKey)return;
 if(e.key==='Escape'){menu(false);theatre(false)}
 if(e.code==='Space'){e.preventDefault();toggle()}
 if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();frameStep(e.key==='ArrowLeft'?-1:1)}
 if(e.code==='KeyL')$('loop').click()
});
function panel(title,body){pauseMedia();$('dTitle').textContent=title;$('body').innerHTML=body;$('dialog').showModal();$('dialog').scrollTop=0}
$('close').onclick=()=>$('dialog').close();
$('info').onclick=()=>panel('CUE-TRACK-3D · 3 步使用指南与开源说明',
 '<p><strong>① 导入视频（支持直接拖拽）</strong>　点击右上角「导入 / 剪辑本地视频」，或<b>直接把视频拖进网页</b>！支持 <code>MP4 / MOV / MKV / WebM / AVI / M4V / TS / FLV</code>（最大 8GB）。非 MP4 封装无需等待预览，设好起止时间点截取，后台 FFmpeg 会自动转码。</p>'+
 '<p><strong>② 选择球类模式与台呢颜色</strong>　支持 <b>中式/普尔 9 球</b>（<code>2540×1270</code>）、<b>中式八球 / 美式 8 球</b>（全色 1–7 / 黑八 / 花色 9–15）与 <b>斯诺克 12 尺台</b>（<code>3569×1778</code>，15 颗红球 + 6 彩球），并支持 <b>自动 / 绿 / 蓝 / 灰</b> 台呢检测与静音视频纯视觉分杆。</p>'+
 '<p><strong>③ 四角校台 → 一键生成 3D</strong>　拖动绿色圆点精准对准<b>库边内沿四角</b>，确认出杆段落后点击「保存剪辑并一键识别生成 3D」。完成后可切换 2D 俯视、3D 全局与 3D 第一视角，直接点白球或打点盘测试「物理推演对比」。</p>'+
 '<p><strong>内置三模式演示</strong>　顶部下拉框可一键切换 9 球、中八、斯诺克三套纯物理 720 Hz 演示局，按 <b>空格</b> 播放或按 <b>F</b> 触发击打。</p>'+
 '<p><strong>识别不了怎么排查？</strong>　① 确认已安装 FFmpeg 并加入系统 PATH；② 优先使用<b>固定高机位/俯视机位</b>（严重斜拍或镜头频繁摇移需走 <code>cue_track/forensic/</code> 精测）；③ 昏暗/偏色球房请手动选择台呢颜色并重拖四角。</p>');
$('explain').onclick=()=>{
 const q=s.closure,g=s.geometry;
 if(D.calibrated&&q&&g){
  const end=q.post==null?'白球停点和停稳时间由末段运动估算。':'切回俯视 F'+Number(q.post)+' 后继续测量至停稳。';
  return panel('侧机位复原 · 第 '+s.id+' 杆','<p>俯视锚点 F'+Number(q.pre)+'。用袋口、静止球和库边标定侧机位，修正镜头移动。撞后白球重投影均方根误差约 '+Number(g.cueFitRmsePx)+' px。</p><p>估计切角 '+Number(g.cutAngle)+'°。'+end+'打点和旋转均为估计值。</p>')
 }
 panel('侧机位复原原理 · 第 '+s.id+' 杆','<p>侧机位复原通过 <code>cue_track/forensic/camera_pnp.py</code> 的 3D 库鼻 + 静止球锚点 SQPnP 联合平差，将倾斜视角重新投影至球心高度平面。</p>');
};

let studio3, loading3, activeView='top2';
for(const b of $('cueTypeGroup').querySelectorAll('button')){
 b.onclick=()=>studio3?.selectCue(b.dataset.cue);
}
const demoControls={
 isDemo:()=>demoMode,
 isPlaying:()=>demoPlaying,
 playDemo:()=>{if(demoMode){demoFloat=frame;demoPlaying=true;demoLastTs=null;playState();}},
 pauseDemo:()=>{if(demoMode){demoPlaying=false;demoLastTs=null;playState();}},
};
async function switch3(id){
 const show=id!=='top2';
 activeView=id;
 document.querySelectorAll('#views button').forEach(b=>b.setAttribute('aria-pressed',b.id===id));
 document.querySelector('.panes').classList.toggle('has3',show);
 $('tips').hidden=$('studio').hidden=!show;
 if(!show){studio3?.hide();return}
 if(!D){$('loading').textContent='比赛数据载入中…';return}
 try{
  loading3??=import('./scene3d.js').then(m=>m.createStudio(v,seek,demoControls));
  studio3=await loading3;
  studio3.setSession(D);
  studio3.setTheme(D?.clothColor||'green');
  if(activeView===id)studio3.show(id,s,frame-s.offset);
 }catch(err){
  $('loading').hidden=false;
  $('loading').textContent='无法载入 3D。请启用硬件加速后刷新，或切回 2D 俯视。';
  console.error(err)
 }
}
for(const b of document.querySelectorAll('#views button'))b.onclick=()=>switch3(b.id);
