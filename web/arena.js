import * as T from './vendor/three/three.module.js';
import { R } from './physics3d.js';

function canvasMap(width, height, draw) {
 const a = document.createElement('canvas'); a.width = width; a.height = height;
 draw(a.getContext('2d'), width, height);
 return new T.CanvasTexture(a);
}
function plane(parent, w, h, y, mat) {
 const o = new T.Mesh(new T.PlaneGeometry(w, h), mat);
 o.rotation.x = -Math.PI / 2; o.position.y = y; parent.add(o); return o;
}

// Shadows stay horizontal regardless of ball spin. Supports a dynamic ball pool
// and table-spec scaling (9-ft pool vs 12-ft snooker).
export function contactShadows(scene, getBalls, getSpec) {
 const map = canvasMap(256, 256, c => {
  const grad = c.createRadialGradient(128, 128, 0, 128, 128, 128);
  for (const [r, a] of [[0, .99], [.12, .95], [.28, .81], [.49, .51], [.68, .26], [.86, .075], [1, 0]])
   grad.addColorStop(r, 'rgba(0,0,0,' + a + ')');
  c.fillStyle = grad; c.fillRect(0, 0, 256, 256);
 });
 const decals = new Map();
 const geo = new T.PlaneGeometry(2.56 * R, 2.56 * R);
 geo.rotateX(-Math.PI / 2);
 function getDecal(key) {
  let d = decals.get(key);
  if (!d) {
   d = new T.Mesh(geo, new T.MeshBasicMaterial({
    map, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -1
   }));
   d.position.y = 0.0004;
   scene.add(d);
   decals.set(key, d);
  }
  return d;
 }
 return () => {
  const list = typeof getBalls === 'function' ? getBalls() : getBalls;
  const spec = typeof getSpec === 'function' ? getSpec() : { L: 2.54, W: 1.27, R };
  const halfL = spec.L / 2, halfW = spec.W / 2, sR = spec.R / R;
  const seen = new Set();
  for (const entry of list) {
   const key = entry.id ?? entry;
   const mesh = entry.mesh ?? entry;
   seen.add(key);
   const o = getDecal(key);
   o.visible = mesh.visible;
   if (!mesh.visible) continue;
   o.scale.setScalar(sR);
   o.position.set(mesh.position.x, 0.0004, mesh.position.z);
   const dx = Math.min(Math.abs(mesh.position.x), Math.abs(Math.abs(mesh.position.x) - halfL));
   o.material.opacity = T.MathUtils.smoothstep(Math.hypot(dx, Math.abs(mesh.position.z) - halfW), 0.044 * sR, 0.091 * sR);
  }
  for (const [k, d] of decals) {
   if (!seen.has(k)) d.visible = false;
  }
 };
}

export function resinWear() {
 const map = canvasMap(1024, 512, (c, w, h) => {
  let seed = 27;
  const random = () => ((seed = Math.imul(seed, 1664525) + 1013904223 >>> 0) / 4294967296);
  c.fillStyle = '#e4e4e4'; c.fillRect(0, 0, w, h);
  for (let i = 0; i < 2800; i++) {
   const x = w * random(), y = h * random();
   c.beginPath(); c.moveTo(x, y); c.lineTo(x + random() * 18 - 9, y + random() * 18 - 9);
   c.strokeStyle = i % 4 ? '#ffffff' : '#777'; c.lineWidth = .23 + random() * .54; c.stroke();
  }
 });
 map.anisotropy = 4;
 return map;
}

export function venue(scene, carpet) {
 scene.background = new T.Color(0x080c10);
 scene.fog = new T.FogExp2(0x0d1116, .048);
 carpet.colorSpace = T.SRGBColorSpace;
 carpet.wrapS = carpet.wrapT = T.RepeatWrapping; carpet.repeat.set(24, 24); carpet.anisotropy = 8;
 const floor = plane(scene, 30, 30, -.746, new T.MeshStandardMaterial({ map: carpet, roughness: .96, color: 0xbac2cc }));
 floor.receiveShadow = true;
 const shade = canvasMap(1024, 768, c => {
  for (const [blur, opacity, x, y, w, h] of [[53, .73, 182, 191, 660, 386], [26, .76, 220, 215, 584, 338],
  [6, .96, 224, 219, 135, 330], [6, .96, 665, 219, 135, 330]]) {
   c.filter = 'blur(' + blur + 'px)'; c.fillStyle = 'rgba(0,0,0,' + opacity + ')'; c.fillRect(x, y, w, h);
  }
 });
 const plinthShadow = plane(scene, 4, 3, -.745, new T.MeshBasicMaterial({ map: shade, transparent: true, depthWrite: false }));
 const metal = new T.MeshStandardMaterial({ color: 0x25282b, roughness: .36, metalness: .73, emissive: 0x15181c });
 const boards = canvasMap(1024, 256, c => {
  const g = c.createLinearGradient(0, 0, 0, 256);
  g.addColorStop(0, '#243d37'); g.addColorStop(.65, '#0f211f'); g.addColorStop(1, '#0a1315');
  c.fillStyle = g; c.fillRect(0, 0, 1024, 256);
  c.fillStyle = '#ceb580'; c.fillRect(0, 18, 1024, 1);
  for (let j = 0; j < 9; j++) {
   c.fillStyle = '#abc8a009'; c.beginPath(); c.moveTo(j * 136 - 110, 218);
   c.lineTo(j * 136, 65); c.lineTo(j * 136 + 52, 65); c.lineTo(j * 136 - 58, 218); c.fill();
  }
  c.font = '600 26px Arial'; c.textAlign = 'center'; c.fillStyle = '#aaac94';
  c.fillText('N I R V A N A   ·   C U E - T R A C K - 3 D', 512, 137);
 });
 boards.colorSpace = T.SRGBColorSpace; boards.wrapS = T.RepeatWrapping; boards.repeat.x = 2;
 const panel = new T.MeshBasicMaterial({ map: boards });
 const trim = new T.MeshStandardMaterial({ color: 0x998568, emissive: 0x4b3a23, metalness: .73, roughness: .33 });
 const strip = new T.MeshBasicMaterial({ color: new T.Color(2.65, 2.38, 2.06) });
 const channel = new T.MeshStandardMaterial({ color: 0x343638, metalness: .88, roughness: .25, emissive: 0x292b2c });
 const lamp = new T.Group(); scene.add(lamp);
 const cube = new T.BoxGeometry();
 function block(parent, m, x, y, z, w, h, d) {
  const o = new T.Mesh(cube, m); o.scale.set(w, h, d); o.position.set(x, y, z); parent.add(o);
 }
 for (const sign of [-1, 1]) {
  const z = sign * .337;
  block(lamp, metal, 0, 1.555, z, 2.505, .101, .212);
  block(lamp, strip, 0, 1.5, z, 2.44, .012, .149);
  block(lamp, channel, 0, 1.529, z + .107, 2.49, .006, .003);
  block(lamp, channel, 0, 1.529, z - .107, 2.49, .006, .003);
  for (let i = -4; i <= 4; i++) block(lamp, metal, i * .274, 1.493, z, .004, .002, .15);
  block(lamp, metal, sign * .78, 1.614, 0, .047, .038, .84);
  for (const x of [-.78, .78]) block(lamp, metal, x, 2.9, z, .007, 2.58, .007);
 }
 const wash = canvasMap(512, 512, c => {
  c.fillStyle = '#0b0f14'; c.fillRect(0, 0, 512, 512);
  const g = c.createRadialGradient(256, 170, 2, 256, 170, 244);
  g.addColorStop(0, '#47565b'); g.addColorStop(.23, '#29373b'); g.addColorStop(1, '#0c1117');
  c.fillStyle = g; c.fillRect(0, 168, 512, 344);
  c.fillStyle = '#82745b'; c.fillRect(202, 167, 108, 3);
  c.fillStyle = '#0003';
  for (let j = 0; j < 512; j += 8) c.fillRect(j, 0, 2, 512);
 });
 wash.colorSpace = T.SRGBColorSpace; wash.wrapS = T.RepeatWrapping; wash.repeat.x = 6;
 const wall = new T.MeshBasicMaterial({ map: wash });
 const barriers = [];
 for (let i = 0; i < 4; i++) {
  const side = new T.Group(); side.rotation.y = i * Math.PI / 2; scene.add(side);
  const d = i % 2 ? 5.6 : 4.6, w = i % 2 ? 9.2 : 11.2;
  const backdrop = new T.Group(); backdrop.rotation.y = side.rotation.y; scene.add(backdrop);
  block(backdrop, wall, 0, 1.4, -12.5, 26, 6.2, .12);
  const axis = new T.Vector3(0, 0, -1).applyEuler(side.rotation);
  barriers.push({ side, d, backdrop, bd: 12.2, axis });
  block(side, panel, 0, -.21, -d, w, 1.07, .08);
  block(side, metal, 0, .33, -d, w, .047, .101);
  block(side, trim, 0, .267, -d + .044, w, .009, .005);
  block(side, metal, 0, -.705, -d, w, .082, .115);
  for (let j = -3; j <= 3; j++) block(side, metal, w * j / 7, -.21, -d + .045, .021, 1.07, .012);
 }
 function update(camera) {
  for (const { side, d, backdrop, bd, axis } of barriers) {
   const proj = camera.position.dot(axis);
   side.visible = proj < d - .12;
   backdrop.visible = proj < bd;
  }
  lamp.visible = camera.position.y < 1.47;
 }
 update.setScale = (sx, sz) => {
  lamp.scale.set(sx, 1, sz);
  plinthShadow.scale.set(sx, sz, 1);
 };
 return update;
}
