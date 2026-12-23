'use strict';
let sessions=[],current,notes,draft,selected,sourceInfo,job,loadId=0,healthInfo=null;
const dialogW=$('workbenchDialog'),preview=$('preview'),clip=$('clipPlayer');
const api=id=>'/api/sessions/'+id;
const BUILTIN_IDS=new Set(['demo','demo_8ball','demo_snooker']);

async function request(url,method='GET',body){
 const res=await fetch(url,{method,...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 const data=await res.json();
 if(!res.ok)throw Error(data.error||'读取失败');
 return data;
}
const caption=m=>m.title+' · '+m.rack;
async function refresh(){
 sessions=await request('/api/sessions');
 const names={draft:'草稿',analyzing:'处理中',error:'需检查'};
 $('sessionSelect').replaceChildren(...sessions.map(m=>new Option(caption(m)+(names[m.status]?'　'+names[m.status]:''),m.id)));
 $('sessionSelect').value=current?.id||'demo';
}
function markers(){
 let count=0;
 for(const a of D.shots){
  a.manual=notes.shots[a.id];
  const marked=!!a.manual&&!a.manual.cue_only;
  if(marked)count++;
  $('s'+a.id).classList.toggle('marked',marked);
 }
 $('marked').textContent='已标 '+count+'/'+D.shots.length+' 杆';
}
async function openSession(m,global=false){
 if(m.status!=='ready'){
  $('sessionSelect').value=current?.id||'demo';
  return edit(m);
 }
 const id=++loadId,built=BUILTIN_IDS.has(m.id);
 pauseMedia();
 $('load').hidden=false;$('load').textContent='正在载入本地视频…';
 const [data,annotations,blob]=await Promise.all([request(m.dataUrl),request(m.annotationsUrl),
  m.videoUrl?fetch(m.videoUrl).then(r=>r.ok?r.blob():null).catch(()=>null):Promise.resolve(null)]);
 if(id!==loadId)return;
 ready=false;studio3?.hide();current=m;notes=annotations;data.sourceSession=!built;
 demoMode=!m.videoUrl;demoPlaying=false;demoLastTs=null;
 for(const a of data.shots)a.manual=notes.shots[a.id];
 $('sessionSelect').value=m.id;$('jump').hidden=m.id!=='demo';$('editSession').hidden=built;
 const title=document.querySelector('h1'),parts=m.title.split(/\s+vs\s+/i);
 title.textContent=m.title;
 if(parts.length===2){
  const vs=document.createElement('i');vs.textContent='VS';title.replaceChildren(parts[0],vs,parts[1]);
 }
 const ev=document.querySelector('.event');
 ev.firstChild.textContent=m.event||'Nirvana 台球 · 开源 3D 追踪引擎';
 ev.querySelector('span').textContent=m.date;
 document.querySelector('.match span').textContent=m.rack;
 document.title=caption(m)+' | 逐杆分析';
 const links=document.querySelectorAll('footer a');
 links[0].hidden=true;links[1].hidden=true;links[2].href=m.dataUrl;
 links[1].href='assets/overview.png';
 if(m.overviewUrl?.startsWith('/sessions/'+m.id+'/')){
  links[1].hidden=false;links[1].href=m.overviewUrl;
 }
 document.querySelector('footer span').textContent='CUE-TRACK-3D (MIT) · Powered by Nirvana 台球 · '+(data.height||1080)+'p / 30 fps';
 if(v.src&&v.src.startsWith('blob:'))URL.revokeObjectURL(v.src);
 if(demoMode){
  v.onerror=null;v.onloadeddata=null;v.removeAttribute('src');v.load();
  $('load').hidden=true;
 }else{
  $('load').hidden=false;$('load').textContent='正在载入本地视频…';
  v.onloadeddata=()=>{ready=true;$('load').hidden=true;seek(frame)};
  v.onerror=()=>{$('load').hidden=false;$('load').textContent='视频读取失败，请检查文件'};
  v.src=blob?URL.createObjectURL(blob):m.videoUrl;
 }
 demoRate=parseFloat(document.querySelector('.rates .on').textContent);
 v.defaultPlaybackRate=v.playbackRate=demoRate;
 init(data);markers();
 if(global&&activeView!=='global3')await switch3('global3');
}
function status(msg='',bad=false){
 $('wbStatus').textContent=msg;$('wbStatus').classList.toggle('bad',bad);
}
function guard(fn){
 return async(...args)=>{
  try{await fn(...args)}catch(e){
   if(dialogW.open)status(e.message,true);
   else if(!current){$('load').hidden=false;$('load').textContent='载入失败，请使用 python run.py 启动'}
   else alert(e.message);
  }
 };
}
$('sessionSelect').onchange=guard(()=>openSession(sessions.find(m=>m.id===$('sessionSelect').value)));
async function saveAnnotations(all){
 if(!studio3||!s)return;
 const m=current,annotation=studio3.annotation();
 const body=all?{apply_cue_all:annotation.cue_type}:{shots:{[s.id]:annotation}};
 const controls=[$('saveTip'),$('applyCueAll'),...$('cueTypeGroup').children];
 controls.forEach(b=>b.disabled=true);
 try{
  const data=await request(m.annotationsUrl,'PUT',body);
  if(current!==m)return;
  notes=data;markers();
  if(all){
   for(const a of D.shots)delete a.cueOverride;
   studio3.applySavedCue();
   $('cueHint').textContent='已套用整局 · '+D.shots.length+' 杆';
  }
  studio3.badge();
 }finally{controls.forEach(b=>b.disabled=false)}
}
$('saveTip').onclick=guard(()=>saveAnnotations(false));
$('applyCueAll').onclick=guard(()=>saveAnnotations(true));
$('exportTips').onclick=()=>{
 const link=document.createElement('a');
 link.download=current.id+'_annotations.json';
 link.href=URL.createObjectURL(new Blob([JSON.stringify(notes,null,2)],{type:'application/json'}));
 link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
};
function clock(t,ms=false){
 const ticks=Math.round(t*1000);
 return [Math.floor(ticks/3600000),Math.floor(ticks/60000)%60,Math.floor(ticks/1000)%60].map(pad).join(':')+
  (ms&&ticks%1000?'.'+String(ticks%1000).padStart(3,'0'):'');
}
function seconds(str){
 if(!/^(?:\d+:)?[0-5]?\d:[0-5]?\d(?:\.\d+)?$/.test(str.trim()))return NaN;
 return str.trim().split(':').reduce((a,b)=>60*a+Number(b),0);
}
const selection=()=>[seconds($('startTime').value),seconds($('endTime').value)];
function checkRange(){
 const [a,b]=selection(),n=b-a;
 const ok=sourceInfo&&a>=0&&b<=sourceInfo.duration_sec+.001&&n>=5&&n<=60*+$('limit').value;
 $('selection').textContent=n>=0?'已选 '+clock(n,true):'请检查起止时间';
 $('selection').classList.toggle('bad',!ok);
 $('createClip').disabled=!ok||!!job;
 return ok;
}
for(const k of ['startTime','endTime','limit'])$(k).oninput=checkRange;
for(const [btn,input] of [['setStart','startTime'],['setEnd','endTime']]){
 $(btn).onclick=()=>{$(input).value=clock(preview.currentTime,true);checkRange()};
 $(input).onchange=()=>{const t=seconds($(input).value);if(Number.isFinite(t))preview.currentTime=t};
}
function pick(m){
 sourceInfo=m;
 const playable=m.browser_playable!==false;
 $('formatHint').hidden=playable;
 preview.src='/api/video-stream?path='+encodeURIComponent(m.path);
 $('startTime').value=clock(0);$('endTime').value=clock(Math.min(120,Math.floor(m.duration_sec)));
 $('matchTitle').value=(m.filename.split('_').find(p=>/vs/i.test(p))||m.filename.replace(/\.[^.]+$/i,'')).replace(/\s*vs\s*/i,' vs ');
 $('meta').textContent=m.width+' × '+m.height+'　'+m.fps.toFixed(1)+' fps　 /　'+clock(m.duration_sec)+(m.audio?'':'　(静音)');
 for(const b of $('sourceList').children)b.classList.toggle('chosen',b.title===m.path);
 checkRange();status();
}
function sourceRow(m){
 const b=document.createElement('button'),label=document.createElement('span'),dur=document.createElement('small');
 b.title=m.path;label.textContent=m.filename;dur.textContent=clock(m.duration_sec);
 b.append(label,dur);b.onclick=()=>pick(m);
 return b;
}
function pane(editor){
 for(const id of ['editorPane','saveDraft','analyze','deleteSession'])$(id).hidden=!editor;
 for(const id of ['importPane','createClip'])$(id).hidden=editor;
 $('stepOne').classList.toggle('now',!editor);$('stepTwo').classList.toggle('now',editor);
 dialogW.scrollTop=0;pauseMedia();preview.pause();clip.pause();
 if(!dialogW.open)dialogW.showModal();
 status();
}
async function checkHealth(){
 try{
  healthInfo=await request('/api/health');
  $('ffmpegWarn').hidden=!!healthInfo.ok;
 }catch{
  $('ffmpegWarn').hidden=true;
 }
}
async function openImportModal(){
 if(job){dialogW.showModal();return}
 pane(false);$('createClip').disabled=true;
 await checkHealth();
 const list=await request('/api/sources');
 $('sourceList').replaceChildren(...list.map(sourceRow));
 if(list.length&&!sourceInfo)pick(list[0]);
 else if(!list.length)status('直接拖拽视频到上方虚线框，或点击选择本地视频文件');
 else checkRange();
}
$('exitW').onclick=()=>dialogW.close();
dialogW.onclose=()=>{preview.pause();clip.pause()};
$('openWorkbench').onclick=guard(openImportModal);
$('onboardImport').onclick=guard(openImportModal);
$('onboardClose').onclick=()=>{$('onboardingBar').hidden=true;localStorage.setItem('ct3d_hide_onboard','1')};
if(localStorage.getItem('ct3d_hide_onboard')==='1')$('onboardingBar').hidden=true;

function uploadFile(file){
 if(!file)return;
 return new Promise((resolve,reject)=>{
  const wrap=$('uploadBarWrap'),bar=$('uploadBar'),lbl=$('uploadLabel');
  wrap.hidden=false;bar.value=0;lbl.textContent='正在上传 '+file.name+'… 0%';
  status('正在将视频写入本机 input/ 目录…');
  const xhr=new XMLHttpRequest();
  xhr.open('POST','/api/sources/upload?filename='+encodeURIComponent(file.name));
  xhr.upload.onprogress=e=>{
   if(e.lengthComputable){
    const pct=Math.min(100,Math.round(e.loaded/e.total*100));
    bar.value=pct;
    lbl.textContent='正在上传 '+file.name+'… '+pct+'%';
   }
  };
  xhr.onload=()=>{
   wrap.hidden=true;
   let data={};
   try{data=JSON.parse(xhr.responseText||'{}')}catch{}
   if(xhr.status>=200&&xhr.status<300){
    if(![...$('sourceList').children].some(b=>b.title===data.path))$('sourceList').prepend(sourceRow(data));
    pick(data);
    status('已载入 '+data.filename+'，请确认球类模式后点击「截取并自动检测出杆」');
    resolve(data);
   }else{
    reject(Error(data.error||'上传失败（HTTP '+xhr.status+'）'));
   }
  };
  xhr.onerror=()=>{wrap.hidden=true;reject(Error('上传网络中断，请重试'))};
  xhr.send(file);
 });
}

const dropZone=$('dropZone'),filePicker=$('filePicker');
dropZone.onclick=()=>filePicker.click();
dropZone.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();filePicker.click()}};
filePicker.onchange=guard(async()=>{
 const f=filePicker.files?.[0];
 filePicker.value='';
 if(f)await uploadFile(f);
});
for(const ev of ['dragenter','dragover']){
 dropZone.addEventListener(ev,e=>{e.preventDefault();dropZone.classList.add('dragover')});
 window.addEventListener(ev,e=>{if(e.dataTransfer?.types?.includes('Files'))e.preventDefault()});
}
for(const ev of ['dragleave','drop']){
 dropZone.addEventListener(ev,()=>dropZone.classList.remove('dragover'));
}
window.addEventListener('drop',guard(async e=>{
 if(!e.dataTransfer?.files?.length)return;
 e.preventDefault();
 const f=e.dataTransfer.files[0];
 if(!dialogW.open)await openImportModal();
 else if(!$('importPane').hidden===false)pane(false);
 await uploadFile(f);
}));

$('probe').onclick=guard(async()=>{
 const m=await request('/api/sources/probe','POST',{path:$('localPath').value.trim().replace(/^"|"$/g,'')});
 if(![...$('sourceList').children].some(b=>b.title===m.path))$('sourceList').prepend(sourceRow(m));
 pick(m);
});
async function run(task,analysis){
 if(job)return;
 job=true;
 $('jobBar').hidden=false;$('jobBar').value=0;
 $('stepThree').classList.toggle('now',analysis);
 for(const id of ['editorPane','importPane','saveDraft','analyze','createClip','deleteSession'])$(id).inert=true;
 try{
  let result=await task();
  await refresh();
  while(result.status==='running'){
   status(result.stage+'　'+result.progress+'%');$('jobBar').value=result.progress;
   await new Promise(r=>setTimeout(r,450));
   result=await request('/api/jobs/'+result.job_id);
  }
  await refresh();
  if(result.status==='error')throw Error(result.error);
  const m=sessions.find(m=>m.id===result.session_id);
  if(!dialogW.open)return;
  if(m.status==='ready'){dialogW.close();await openSession(m,true)}
  else await edit(m);
 }finally{
  job=null;$('jobBar').hidden=true;$('stepThree').classList.remove('now');
  for(const id of ['editorPane','importPane','saveDraft','analyze','createClip','deleteSession'])$(id).inert=false;
  checkRange();
 }
}
$('createClip').onclick=guard(()=>{
 if(!checkRange())return;
 preview.pause();
 const [start_sec,end_sec]=selection();
 return run(()=>request('/api/sessions/clip','POST',{
  source_path:sourceInfo.path,start_sec,end_sec,
  title:$('matchTitle').value.trim(),rack_label:$('rackLabel').value.trim(),
  max_minutes:+$('limit').value,
  game_mode:$('gameMode').value,
  cloth_color:$('clothColor').value
 }),false);
});
$('editSession').onclick=guard(()=>edit(current));
guard(async()=>{await refresh();await openSession(sessions[0],true)})();

const handles=['远左 F-L','远右 F-R','近右 N-R','近左 N-L'].map((name,i)=>{
 const b=document.createElement('button');b.className='handle h'+i;b.textContent=name;b.setAttribute('aria-label',name);
 $('calibration').append(b);
 b.onpointerdown=e=>{e.preventDefault();b.setPointerCapture(e.pointerId)};
 b.onpointermove=e=>{
  if(!b.hasPointerCapture(e.pointerId))return;
  const r=$('calFrame').getBoundingClientRect();
  const limit=x=>Math.max(0,Math.min(1,x));
  draft.corners[i]=[limit((e.clientX-r.x)/r.width)*draft.width,limit((e.clientY-r.y)/r.height)*draft.height];
  drawCorners();
 };
 b.onkeydown=e=>{
  const delta={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
  if(delta){e.preventDefault();draft.corners[i]=draft.corners[i].map((x,j)=>Math.max(0,Math.min(j?draft.height:draft.width,x+delta[j])));drawCorners()}
 };
 return b;
});
function drawCorners(){
 const {width,height,corners}=draft;
 $('edges').setAttribute('viewBox','0 0 '+width+' '+height);
 $('edges').querySelector('polygon').setAttribute('points',corners.map(p=>p.join(',')).join(' '));
 corners.forEach(([x,y],i)=>Object.assign(handles[i].style,{left:x/width*100+'%',top:y/height*100+'%'}));
}
$('resetCal').onclick=()=>{draft.corners=structuredClone(draft.session.corners);drawCorners()};
async function edit(m){
 if(m.status==='analyzing'){
  if(!dialogW.open)dialogW.showModal();
  if(!job)return run(()=>request('/api/jobs/'+m.job_id),false);
  return;
 }
 draft=await request(api(m.id)+'/draft');
 pane(true);draft.cuts??=[];
 $('editTitle').textContent=caption(draft);
 $('editGameMode').value=draft.game_mode||'9ball';
 $('editClothColor').value=draft.cloth_color||draft.clothColor||'auto';
 if(!draft.corners){
  $('editorPane').hidden=$('saveDraft').hidden=$('analyze').hidden=true;
  status(m.error||'截取中断，请重新导入',true);return;
 }
 clip.src=draft.clip;
 $('calFrame').src=draft.calib_frame;
 $('calibration').style.aspectRatio=draft.width+'/'+draft.height;
 drawCorners();
 for(const id of ['cutLo','cutHi'])$(id).value='';
 selectSegment(draft.segments[0]);
 status(draft.warning||draft.error||'',!!draft.error);
}
function selectSegment(a){
 selected=a;clip.pause();clip.currentTime=a?.start_sec||0;drawSegments();
}
function drawSegments(){
 const bar=$('trackBar'),list=$('segList'),duration=draft.duration_sec;
 bar.replaceChildren();list.replaceChildren();
 const frames=new Uint8Array(Math.round(duration*30));
 function block(a,cut=false){
  const b=document.createElement('button');
  b.className=cut?'cut':(!a.enabled?'off':a===selected?'picked':'');
  b.style.left=100*a.start_sec/duration+'%';b.style.width=100*(a.end_sec-a.start_sec)/duration+'%';
  b.title=(cut?'已删除':a.label)+' '+clock(a.start_sec)+' – '+clock(a.end_sec);
  b.onclick=()=>{if(cut)clip.currentTime=a.start_sec;else selectSegment(a)};
  if(cut||a.enabled)frames.fill(cut?0:1,Math.round(a.start_sec*30),Math.round(a.end_sec*30));
  bar.append(b);
 }
 draft.segments.sort((a,b)=>a.start_sec-b.start_sec);
 for(const a of draft.segments){
  block(a);
  const b=document.createElement('button'),label=document.createElement('b'),range=document.createElement('span'),meta=document.createElement('small');
  if(a.thumb?.startsWith('/sessions/'+draft.id+'/thumb_')){
   const img=document.createElement('img');img.src=a.thumb;img.alt='';b.append(img);
  }
  label.textContent=a.label;range.textContent=clock(a.start_sec)+' – '+clock(a.end_sec);
  meta.textContent=!a.enabled?'已删除':a.camera==='side'?'侧视':(a.end_sec-a.start_sec).toFixed(1)+' 秒';
  b.classList.toggle('chosen',a===selected);b.classList.toggle('disabled',!a.enabled);
  b.append(label,range,meta);b.onclick=()=>selectSegment(a);list.append(b);
 }
 for(const c of draft.cuts)block(c,true);
 bar.append(document.createElement('i'));updateCursor();
 const kept=frames.reduce((a,b)=>a+b,0)/30;
 $('keepTime').textContent='保留 '+clock(kept)+'　跳过 '+clock(duration-kept);
 $('shotTotal').textContent='启用 '+draft.segments.filter(a=>a.enabled).length+' / '+draft.segments.length+' 杆';
 $('toggleSeg').textContent=selected?.enabled?'删除此杆':'恢复此杆';
 $('undoCut').disabled=!draft.cuts.length;
 $('analyze').disabled=!kept;
 for(const id of ['toggleSeg','trimIn','trimOut','trimStrike'])$(id).disabled=!selected;
}
function updateCursor(){
 if(!draft)return;
 $('clipTime').textContent=clock(clip.currentTime,true)+' / '+clock(draft.duration_sec);
 const mark=$('trackBar').querySelector('i');
 if(mark)mark.style.left=100*clip.currentTime/draft.duration_sec+'%';
}
clip.ontimeupdate=updateCursor;
$('trackBar').onclick=e=>{
 if(e.target===$('trackBar'))clip.currentTime=draft.duration_sec*e.offsetX/e.target.clientWidth;
};
$('toggleSeg').onclick=()=>{selected.enabled=!selected.enabled;drawSegments()};
$('trimIn').onclick=()=>trim('start_sec');
$('trimOut').onclick=()=>trim('end_sec');
$('trimStrike').onclick=()=>trim('strike_sec');
function trim(k){
 const a={...selected,[k]:clip.currentTime};
 if(a.end_sec-a.start_sec<.2||a.strike_sec<a.start_sec||a.strike_sec>a.end_sec)return status('请确保出杆位于入点和出点之间',true);
 Object.assign(selected,a);status('已调整至 '+clock(clip.currentTime,true));drawSegments();
}
$('newSeg').onclick=()=>{
 const t=clip.currentTime,id=Math.max(0,...draft.segments.map(a=>a.id))+1;
 const a={id,label:'新增 '+id,start_sec:Math.min(t,draft.duration_sec-.2),end_sec:Math.min(draft.duration_sec,t+10),
  strike_sec:Math.min(draft.duration_sec,t+5),enabled:true,camera:'overhead'};
 draft.segments.push(a);selectSegment(a);
 $('segList').querySelector('.chosen').scrollIntoView({block:'nearest'});
};
$('cutFrom').onclick=()=>$('cutLo').value=clock(clip.currentTime,true);
$('cutTo').onclick=()=>$('cutHi').value=clock(clip.currentTime,true);
$('cutApply').onclick=()=>{
 const a=seconds($('cutLo').value),b=seconds($('cutHi').value);
 if(!(0<=a&&a<b&&b<=draft.duration_sec+.001))return status('请按时:分:秒输入有效删除区间',true);
 draft.cuts.push({start_sec:a,end_sec:Math.min(draft.duration_sec,b)});drawSegments();status('已划选删除，原片保持完整');
};
$('undoCut').onclick=()=>{draft.cuts.pop();status();drawSegments()};
async function save(){
 clip.pause();
 const {id,segments,corners,cuts}=draft;
 const game_mode=$('editGameMode').value;
 const cloth_color=$('editClothColor').value;
 await request(api(id)+'/draft','PUT',{segments,corners,cuts,game_mode,cloth_color});
 await refresh();status('剪辑草稿已保存');
}
$('saveDraft').onclick=guard(save);
$('analyze').onclick=guard(()=>run(async()=>{
 await save();
 if(current.id===draft.id)await openSession(sessions.find(m=>m.id==='demo'));
 return request(api(draft.id)+'/analyze','POST',{});
},true));
$('deleteSession').onclick=guard(async()=>{
 if(!confirm('确定删除「'+caption(draft)+'」及本局标注？原始视频将保留。'))return;
 clip.removeAttribute('src');clip.load();
 if(current.id===draft.id)await openSession(sessions.find(m=>m.id==='demo'));
 await request(api(draft.id),'DELETE');dialogW.close();await refresh();
});
