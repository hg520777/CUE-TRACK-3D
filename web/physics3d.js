// SI, right handed. +x toward the near end, +y broadcast right, +z up.
// Rotate -90° about X into Three. Directions and angular velocities rotate alike.
export const R=.028575, L=2.54, W=1.27, HZ=120;
export const pockets=[[0,0],[W,0],[L,0],[0,W],[W,W],[L,W]];
const {hypot,abs,min,max,sqrt}=Math;
const unit=([x,y])=>{const l=hypot(x,y)||1;return [x/l,y/l]};
export const metres=p=>[p[0]/1000,p[1]/1000];
export const world=([x,y],h=R)=>[x-L/2,h,W/2-y];
export const worldVector=([x,y,h=0])=>[x,h,-y];
export function aim(s){
 const start=metres(s.tracks[0][0]),target=metres(s.tracks[s.target][0]);
 const toward=(a,b)=>unit([b[0]-a[0],b[1]-a[1]]);
 const pot=s.events?.find(e=>e.kind==='pot'&&e.ball===s.target)?.xy;
 // Without a pot, choose the pocket most closely aligned to the first observed travel.
 const moved=s.tracks[s.target].find(p=>p&&hypot(p[0]/1000-target[0],p[1]/1000-target[1])>.04);
 const ray=moved?toward(target,metres(moved)):toward(start,target);
 function score(p){
  if(pot)return hypot(p[0]-pot[0]/1000,p[1]-pot[1]/1000);
  const u=toward(target,p);
  return 1-u[0]*ray[0]-u[1]*ray[1]+.001*hypot(p[0]-target[0],p[1]-target[1]);
 }
 const pocket=pockets.reduce((a,b)=>score(a)<score(b)?a:b);
 // The pack deflects the first ball on the break.
 const normal=toward(...((s.isBreak??s.id===1)?[start,target]:[target,pocket]));
 const ghost=target.map((v,i)=>v-2*R*normal[i]);
 return {start,target,pocket,ghost,dir:toward(start,ghost)};
}
export function rolling(vx,vy){return [-vy/R,vx/R,0]}
export function spin([dx,dy],speed,x,y){
 const k=2.5*speed/R; // I = 2mR²/5
 // Right = d × up = (dy,-dx,0).  Torque r × d gives
 // (x right + y up) × d = x up + y (-dy,dx,0).
 return [-dy*y*k,dx*y*k,x*k];
}
export function body(id,[x,y]){
 return {id,x,y,vx:0,vy:0,wx:0,wy:0,wz:0,rails:0,down:false};
}
const clamp=(v,b)=>min(b,max(-b,v));
const loss=(v,b)=>v-clamp(v,b);
export function cloth(b,dt){
 const sx=b.vx-b.wy*R,sy=b.vy+b.wx*R,slip=hypot(sx,sy);
 if(slip>1e-6){
  // Contact impulse stops exactly at zero slip, then kinetic friction ceases.
  const k=min(2/7,.205*9.81*dt/slip);
  b.vx-=sx*k;b.vy-=sy*k;
  b.wx-=2.5*sy*k/R;b.wy+=2.5*sx*k/R;
 }else{
  const k=max(0,1-.018*9.81*dt/(hypot(b.vx,b.vy)||1e-12));
  b.vx*=k;b.vy*=k;b.wx=-b.vy/R;b.wy=b.vx/R;
 }
 b.wz=loss(b.wz,10*dt);
}
export function collide(a,b){
 const x=b.x-a.x,y=b.y-a.y,d=hypot(x,y);
 if(d>=2*R||!d)return;
 const nx=x/d,ny=y/d,dep=(2*R-d)*.5;
 a.x-=nx*dep;a.y-=ny*dep;b.x+=nx*dep;b.y+=ny*dep;
 const vx=a.vx-b.vx,vy=a.vy-b.vy,vn=vx*nx+vy*ny;
 if(vn<=0)return;
 const j=.5*(1+.956)*vn;
 const slip=vy*nx-vx*ny+R*(a.wz+b.wz);
 const t=clamp(slip/7,.042*j);
 const ix=j*nx-t*ny,iy=j*ny+t*nx;
 a.vx-=ix;a.vy-=iy;b.vx+=ix;b.vy+=iy;
 a.wz-=2.5*t/R;b.wz-=2.5*t/R;
 // Vertical friction also transfers horizontal spin, the bed constrains lift.
 const vz=R*((a.wx+b.wx)*ny-(a.wy+b.wy)*nx);
 const torque=2.5*clamp(vz/5,sqrt(max(0,(.042*j)**2-t*t)))/R;
 for(const o of [a,b]){o.wx-=torque*ny;o.wy+=torque*nx}
 return true;
}
export function bounce(b,nx,ny,depth){
 b.x+=nx*depth;b.y+=ny*depth;
 const vn=b.vx*nx+b.vy*ny;
 if(vn>=0)return;
 const j=-1.81*vn;
 // Inward n, t = up × n (shooter's right at normal incidence).
 // The rail contact is at -R n, so its slip along t is v·t - R wz.
 const t=clamp(-(b.vy*nx-b.vx*ny-R*b.wz)*2/7,.17*j);
 b.vx+=nx*j-ny*t;b.vy+=ny*j+nx*t;
 b.wz-=2.5*t/R;b.rails++;
}
// Six finite cushion noses with circular jaw contacts, not infinite planes.
const rails=[];
for(const y of [0,W])for(const x of [0,W])rails.push([x+.066,y,x+W-.066,y]);
for(const x of [0,L])rails.push([x,.066,x,W-.066]);
export function boundary(b){
 if(b.x>R&&b.x<L-R&&b.y>R&&b.y<W-R)return;
 for(const [x,y] of pockets){
  if(hypot(b.x-x,b.y-y)<(x===W?.048:.051)){
   b.down=true;b.x=x;b.y=y;return;
  }
 }
 for(const [x,y,u,v] of rails){
  const dx=b.x-max(x,min(u,b.x)),dy=b.y-max(y,min(v,b.y)),d=hypot(dx,dy);
  if(d<R&&d>0)bounce(b,dx/d,dy/d,R-d);
 }
}
export function simulate(s,x,y,speed){
 const balls=Object.entries(s.tracks).map(([id,path])=>body(+id,metres(path[0])));
 const c=balls[0],{dir}=aim(s);
 c.vx=dir[0]*speed;c.vy=dir[1]*speed;
 [c.wx,c.wy,c.wz]=spin(dir,speed,x,y);
 const dt=1/(6*HZ),frames=[],hits=[];
 let struck=false;
 function record(){
  frames.push(balls.map(({x,y,wx,wy,wz,down,rails})=>({x,y,wx,wy,wz,down,rails})));
 }
 record();
 for(let step=1;step<=6*HZ*30;step++){
  for(const b of balls){
   if(b.down)continue;
   if(b===c&&!struck&&!c.rails){
    // Small swerve from elevated cue, decays as the vertical spin dies.
    const a=.00012*b.wz*dt;
    [b.vx,b.vy]=[b.vx+a*b.vy,b.vy-a*b.vx];
   }
   cloth(b,dt);b.x+=dt*b.vx;b.y+=dt*b.vy;boundary(b);
  }
  for(let i=0;i<balls.length;i++)for(let j=i+1;j<balls.length;j++){
   const a=balls[i],b=balls[j];
   if(!a.down&&!b.down&&collide(a,b)&&i===0){
    struck=true;hits.push({id:b.id,time:step*dt,x:c.x,y:c.y});
   }
  }
  if(step%6===0){
   record();
   if(balls.every(b=>b.down||hypot(b.vx,b.vy)<.002&&hypot(b.wx,b.wy)*R<.002))break;
  }
 }
 const end=metres(s.tracks[0].findLast(Boolean)),diff=c.down?null:hypot(c.x-end[0],c.y-end[1]);
 return {balls,frames,hits,diff,rails:c.rails,pot:balls.find(b=>b.id===s.target).down,scratch:c.down};
}
