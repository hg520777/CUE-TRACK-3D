import * as T from './vendor/three/three.module.js';
import { GLTFLoader } from './vendor/three/GLTFLoader.js';
import { OrbitControls } from './vendor/three/OrbitControls.js';
import { L, W, R, HZ, setTableSpec, getTableSpec, metres, world, worldVector, aim, simulate, spin, rolling } from './physics3d.js';

import { RGBELoader } from './vendor/three/RGBELoader.js';
import { EffectComposer } from './vendor/three/EffectComposer.js';
import { RenderPass } from './vendor/three/RenderPass.js';
import { UnrealBloomPass } from './vendor/three/UnrealBloomPass.js';
import { OutputPass } from './vendor/three/OutputPass.js';
import { venue, contactShadows, resinWear } from './arena.js';

const $ = id => document.getElementById(id);
const V = (...args) => new T.Vector3(...args);
const up = V(0, 1, 0), zAxis = V(0, 0, 1);
const point = (p, h) => V(...world(p, h ?? getTableSpec().R));
const poolPalette = [
 '#efe8d8', '#f6ae02', '#063aa2', '#c20813', '#942375', '#ec4b08', '#007442', '#691719', '#11121a',
 '#f6ae02', '#063aa2', '#c20813', '#942375', '#ec4b08', '#007442', '#691719',
];
const snookerPalette = {
 100: '#ba121a',
 202: '#f2be16',
 203: '#0b7843',
 204: '#7a3f1d',
 205: '#1158b8',
 206: '#ec7ca4',
 207: '#15161c',
};
const clamp = T.MathUtils.clamp, pi = Math.PI;

function circle(c, x, y, r, fill, stroke, width = 2) {
 c.beginPath(); c.arc(x, y, r, 0, 2 * pi);
 if (fill) { c.fillStyle = fill; c.fill(); }
 if (stroke) { c.strokeStyle = stroke; c.lineWidth = width; c.stroke(); }
}

function ballDisplayColor(id) {
 if (id >= 101 && id <= 115) return snookerPalette[100];
 if (id in snookerPalette) return snookerPalette[id];
 return poolPalette[id] || '#c9d2dc';
}

function ballDisplayName(id) {
 if (id === 0) return '白球';
 if (id >= 101 && id <= 115) return '红球';
 if (id === 202) return '黄球';
 if (id === 203) return '绿球';
 if (id === 204) return '棕球';
 if (id === 205) return '蓝球';
 if (id === 206) return '粉球';
 if (id === 207) return '黑球';
 if (id === 8 && currentMode === '8ball') return '黑八';
 return id + ' 号球';
}
let currentMode = '9ball';

function ballMap(id) {
 const a = document.createElement('canvas'); a.width = 1024; a.height = 512;
 const c = a.getContext('2d');
 if (id >= 101 && id <= 115) {
  c.fillStyle = snookerPalette[100]; c.fillRect(0, 0, 1024, 512);
 } else if (id in snookerPalette) {
  c.fillStyle = snookerPalette[id]; c.fillRect(0, 0, 1024, 512);
 } else {
  const isStripe = id >= 9 && id <= 15;
  c.fillStyle = isStripe ? poolPalette[0] : (poolPalette[id] || '#888');
  c.fillRect(0, 0, 1024, 512);
  if (isStripe) { c.fillStyle = poolPalette[id]; c.fillRect(0, 164, 1024, 184); }
  if (id === 0) {
   c.fillStyle = '#da0014';
   for (let x = 0; x <= 1024; x += 256) circle(c, x, 256, 23, c.fillStyle);
   c.fillRect(0, 0, 1024, 23); c.fillRect(0, 489, 1024, 23);
  } else {
   for (const x of [256, 768]) {
    circle(c, x, 256, 72, '#f5eedf');
    c.textAlign = 'center'; c.textBaseline = 'middle'; c.font = 'bold 100px Arial'; c.fillStyle = '#111525';
    c.fillText(String(id), x, 261);
    if (id === 6 || id === 9) c.fillRect(x - 21, 304, 42, 6);
   }
  }
 }
 const map = new T.CanvasTexture(a); map.colorSpace = T.SRGBColorSpace; map.anisotropy = 4; return map;
}

function dial(x, y) {
 const c = $('dial').getContext('2d');
 c.clearRect(0, 0, 520, 520);
 const g = c.createRadialGradient(209, 145, 12, 258, 250, 218);
 g.addColorStop(0, '#fff'); g.addColorStop(.6, '#ebeae2'); g.addColorStop(.86, '#c9d0d0'); g.addColorStop(1, '#77848c');
 circle(c, 260, 260, 210, g, '#334152', 5);
 c.save(); c.clip();
 for (let i = -4; i <= 4; i++) {
  c.strokeStyle = i ? '#40556863' : '#455163'; c.lineWidth = i ? 2 : 3;
  const u = 260 + 42 * i; c.beginPath(); c.moveTo(u, 0); c.lineTo(u, 520); c.moveTo(0, u); c.lineTo(520, u); c.stroke();
 }
 c.setLineDash([12, 9]); circle(c, 260, 260, 136.5, null, '#59606a', 4); c.restore();
 c.fillStyle = '#c9d5e4'; c.font = 'bold 30px Microsoft YaHei'; c.textAlign = 'center'; c.textBaseline = 'middle';
 for (const [s, a, b] of [['高', 260, 24], ['低', 260, 498], ['左', 22, 260], ['右', 498, 260]]) c.fillText(s, a, b);
 c.fillStyle = '#455464'; c.fillText('中', 260, 260);
 const a = 260 + 210 * x, b = 260 - 210 * y;
 circle(c, a, b, 21, '#f54035', '#72201a', 4); circle(c, a, b, 11, null, 'white', 4);
}

function baseOrient(id) {
 if (!id) return new T.Quaternion().setFromEuler(new T.Euler(.54, 1.16, .02));
 return new T.Quaternion().setFromEuler(new T.Euler(
  .38 + .19 * ((id * 5) % 7) / 6,
  ((id * 2.17) % (2 * pi)) - pi,
  .14 * (((id * 3) % 5) - 2)
 ));
}

export function rotate(q, w, dt) {
 const axis = V(...worldVector(w)), theta = axis.length() * dt;
 if (theta) q.premultiply(new T.Quaternion().setFromAxisAngle(axis.normalize(), theta)).normalize();
 return q;
}

function recorded(s, starts, x, y, speed) {
 const times = {}, omega = spin(aim(s).dir, speed, x, y), j = s.strikeFrame - s.start;
 for (const [id, path] of Object.entries(s.tracks)) {
  const q = (starts?.[+id] ?? baseOrient(+id)).clone();
  times[id] = path.map((p, i) => {
   const sample = { q: q.clone() };
   const next = path[i + 1];
   if (p && next) {
    const w = rolling(.03 * (next[0] - p[0]), .03 * (next[1] - p[1]));
    if (+id === 0 && i + 1 >= j) {
     const mix = Math.exp(-(i + 1 - j) / 10);
     w[0] += (omega[0] - w[0]) * mix; w[1] += (omega[1] - w[1]) * mix;
     w[2] = omega[2] * Math.exp(-(i + 1 - j) / 46);
    }
    sample.w = w;
    rotate(q, w, 1 / 30);
   }
   return sample;
  });
 }
 return times;
}

function compute(s, starts, x, y, speed) {
 const result = simulate(s, x, y, speed);
 const q = result.balls.map(b => (starts?.[b.id] ?? baseOrient(b.id)).clone());
 for (const frame of result.frames) frame.forEach((b, i) => {
  b.q = q[i].clone(); rotate(q[i], [b.wx, b.wy, b.wz], 1 / HZ);
 });
 return result;
}

function strikeAudio(ctx, power) {
 if (!ctx) return;
 const buf = ctx.createBuffer(1, ctx.sampleRate * .09, ctx.sampleRate), a = buf.getChannelData(0);
 for (let i = 0; i < a.length; i++) {
  const t = i / ctx.sampleRate;
  a[i] = Math.min(1, .24 + power * .1) * ((Math.random() - .5) * Math.exp(-t * 360) +
   .45 * Math.sin(2 * pi * 1020 * t) * Math.exp(-t * 120) + .22 * Math.sin(2 * pi * 384 * t) * Math.exp(-t * 64));
 }
 const src = ctx.createBufferSource(); src.buffer = buf; src.connect(ctx.destination); src.start();
}

export async function createStudio(video, seek, demoControls = null) {
 const canvas = $('arena'), stage = $('stage');
 const renderer = new T.WebGLRenderer({ canvas, powerPreference: 'high-performance' });
 renderer.setPixelRatio(clamp(devicePixelRatio, 1.35, 1.65));
 renderer.toneMapping = T.ACESFilmicToneMapping; renderer.toneMappingExposure = .91;
 renderer.shadowMap.enabled = true; renderer.shadowMap.type = T.PCFSoftShadowMap;
 const scene = new T.Scene(), cam = new T.PerspectiveCamera(35, 1, .004, 36);
 const target = new T.WebGLRenderTarget(1, 1, { type: T.HalfFloatType, samples: 4 });
 const composer = new EffectComposer(renderer, target);
 composer.addPass(new RenderPass(scene, cam));
 composer.addPass(new UnrealBloomPass(new T.Vector2(1, 1), .17, .35, 1.15));
 const output = new OutputPass();
 output.material.fragmentShader = output.material.fragmentShader.replace('// tone mapping', `
   vec2 p=vUv*2.-1.;
   gl_FragColor.rgb*=1.-.105*smoothstep(.27,1.95,dot(p,p));`);
 composer.addPass(output);
 const loader = new GLTFLoader(), tl = new T.TextureLoader();
 const [table, stick, smallStick, hdr, frameHDR, norm, rough, nap, carpet] = await Promise.all([
  ...['table', 'cue', 'cue_small'].map(f => loader.loadAsync('assets/models/' + f + '.glb')),
  ...['arena_env', 'arena_frame'].map(f => new RGBELoader().loadAsync('assets/env/' + f + '.hdr')),
  ...['cloth_weave_normal', 'cloth_weave_roughness', 'cloth_nap', 'carpet'].map(f => tl.loadAsync('assets/models/' + f + '.png'))
 ]);
 const pm = new T.PMREMGenerator(renderer);
 const env = pm.fromEquirectangular(hdr).texture;
 const frameEnv = pm.fromEquirectangular(frameHDR).texture;
 scene.environment = frameEnv; scene.environmentIntensity = .44;
 frameHDR.dispose(); pm.dispose(); hdr.dispose();
 const updateVenue = venue(scene, carpet);
 let feltMat, hemiLight;
 const feltUniforms = { nap: { value: nap }, uClothMode: { value: 0 } };
 for (const tex of [norm, rough, nap]) {
  tex.wrapS = tex.wrapT = T.RepeatWrapping; tex.repeat.set(25, 14.4);
  tex.flipY = false; tex.anisotropy = 8;
 }
 table.scene.traverse(o => {
  if (!o.isMesh) return;
  o.receiveShadow = true;
  const m = o.material;
  if (m.name.startsWith('Champagne')) { m.envMap = frameEnv; m.envMapIntensity = .86; m.emissive.set(0x241e17); }
  if (m.name === 'Piano lacquer') { m.envMap = frameEnv; m.envMapIntensity = .35; m.emissive.set(0x101115); }
  if (m.name === 'Powder coated steel') m.emissive.set(0x17191b);
  if (m.name.startsWith('Tournament')) {
   m.map.anisotropy = 8;
   const felt = new T.MeshPhysicalMaterial({
    map: m.map, normalMap: norm, normalScale: new T.Vector2(.32, -.32),
    color: new T.Color(1.28, 1.16, .91), roughnessMap: rough, roughness: .88, metalness: 0,
    specularIntensity: .2, sheen: .55, sheenRoughness: .78,
    sheenColor: 0x064724, envMap: env, envMapIntensity: .24
   });
   feltMat = felt;
   felt.onBeforeCompile = shader => {
    shader.uniforms.nap = feltUniforms.nap;
    shader.uniforms.uClothMode = feltUniforms.uClothMode;
    shader.fragmentShader = 'uniform sampler2D nap;\nuniform float uClothMode;\n' + shader.fragmentShader.replace('#include <map_fragment>', `
     #include <map_fragment>
     if(uClothMode>=0.5 && uClothMode<1.5){
      float luma=dot(diffuseColor.rgb,vec3(0.2126,0.7152,0.0722));
      float shade=clamp(luma/0.085,0.0,2.2);
      float chalk=smoothstep(0.06,0.22,(diffuseColor.r+diffuseColor.b)*0.5-0.55*diffuseColor.g);
      vec3 blueBase=mix(vec3(0.015,0.245,0.580)*shade,vec3(0.70,0.84,0.94)*clamp(shade,0.6,1.3),chalk*0.55);
      diffuseColor.rgb=blueBase*(.70+.576*texture2D(nap,vNormalMapUv).r);
     }else if(uClothMode>=1.5){
      float luma=dot(diffuseColor.rgb,vec3(0.2126,0.7152,0.0722));
      float shade=clamp(luma/0.085,0.0,2.0);
      diffuseColor.rgb=vec3(0.22,0.25,0.27)*shade*(.70+.576*texture2D(nap,vNormalMapUv).r);
     }else{
      diffuseColor.rgb*=.70+.576*texture2D(nap,vNormalMapUv).r;
     }`);
   };
   o.material = felt;
  }
 });

 function prepareCue(model, diameter) {
  model.traverse(o => {
   if (!o.isMesh) return;
   o.castShadow = true;
   const m = o.material;
   if (m.map) m.map.anisotropy = 8;
   if (m.name === 'Chalk') m.color.set(0x398eda);
   if (m.name === 'Maple') m.userData.originalColor ??= m.color.clone();
   if (m.name.startsWith('Brass')) { m.envMap = frameEnv; m.envMapIntensity = 1.15; }
  });
  model.visible = false;
  scene.add(model);
  const apex = model.getObjectByName('Apex'), cap = apex.geometry.attributes.position;
  return { model, diameter, apex, cap, baseCap: cap.array.slice(), lastContact: '' };
 }
 scene.add(table.scene);
 const cues = { big: prepareCue(stick.scene, 12.2), small: prepareCue(smallStick.scene, 9.8) };
 let cueType = 'big', cue = cues.big.model;
 const sun = new T.SpotLight(0xfff5e7, 15.4, 12, .85, .52, 2);
 sun.position.set(.03, 2.55, .07); sun.castShadow = true;
 sun.shadow.mapSize.set(2048, 2048); sun.shadow.normalBias = .00026; sun.shadow.bias = -.000032;
 sun.shadow.intensity = .63;
 Object.assign(sun.shadow.camera, { near: .75, far: 5.5 });
 hemiLight = new T.HemisphereLight(0xe6eeff, 0xa9bd9d, .42);
 scene.add(sun, sun.target, hemiLight);

 const sphere = new T.SphereGeometry(R, 112, 80), wear = resinWear();
 const matCache = new Map();
 const ballPool = new Map();
 function makeBallMat(key, mapId) {
  let mat = matCache.get(key);
  if (mat) return mat;
  mat = new T.MeshPhysicalMaterial({
   map: ballMap(mapId), roughness: .055, roughnessMap: wear,
   clearcoat: 1, clearcoatRoughness: .02, clearcoatRoughnessMap: wear, envMap: env, envMapIntensity: 1.55
  });
  mat.onBeforeCompile = shader => {
   const light = T.ShaderChunk.lights_physical_pars_fragment
    .replace('float dotNL = saturate( dot( geometryNormal, directLight.direction ) );', `
      float cosine=dot(geometryNormal,directLight.direction);
      float dotNL=0.5*(cosine+sqrt(cosine*cosine+.14));`)
    .replace('clearcoatSpecularDirect += ccIrradiance', 'clearcoatSpecularDirect += 0.0 * ccIrradiance')
    .replace('reflectedLight.directSpecular += irradiance', 'reflectedLight.directSpecular += 0.0 * irradiance');
   shader.fragmentShader = shader.fragmentShader.replace('#include <lights_physical_pars_fragment>', light);
   shader.fragmentShader = shader.fragmentShader.replace('#include <lights_fragment_maps>',
    T.ShaderChunk.lights_fragment_maps.replace('getIBLIrradiance( geometryNormal )', '0.45 * getIBLIrradiance( geometryNormal )'));
   shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
    float heightR=1.+dot(normal,viewMatrix[1].xyz);
    outgoingLight*=mix(.12,1.,smoothstep(0.,.38,heightR));
    #include <opaque_fragment>`);
  };
  matCache.set(key, mat);
  return mat;
 }
 function getBall(id) {
  const n = +id;
  let b = ballPool.get(n);
  if (!b) {
   const isRed = n >= 101 && n <= 115;
   const key = isRed ? 'snk_red' : 'ball_' + n;
   const mapId = isRed ? 101 : n;
   b = new T.Mesh(sphere, makeBallMat(key, mapId));
   b.castShadow = true;
   b.visible = false;
   b.scale.setScalar(getTableSpec().R / R);
   scene.add(b);
   ballPool.set(n, b);
  }
  return b;
 }
 // Warm up cue ball
 getBall(0);

 const updateShadows = contactShadows(
  scene,
  () => Array.from(ballPool.entries()).map(([id, mesh]) => ({ id, mesh })),
  getTableSpec
 );

 const reticle = new T.MeshBasicMaterial({ color: 0xff6a42, transparent: true, opacity: .64, depthWrite: false });
 const marker = new T.Mesh(new T.TorusGeometry(.00725, .000145, 8, 96), reticle);
 const dot = new T.Mesh(new T.CircleGeometry(.00036, 20), reticle);
 dot.position.z = .00096; marker.add(dot); scene.add(marker);
 const ghost = new T.Mesh(sphere, new T.MeshBasicMaterial({ color: 0xddffff, transparent: true, opacity: .023, depthWrite: false }));
 const guides = new T.Group(), paths = new T.Group(), prediction = new T.Group();
 scene.add(ghost, guides, paths, prediction);

 function clear(group) {
  for (const child of group.children) { child.geometry.dispose(); child.material.dispose(); }
  group.clear();
 }
 function tube(group, pts, color, r, alpha = 1, halo = false) {
  if (pts.length < 2) return;
  const curve = new T.CurvePath();
  for (let i = 1; i < pts.length; i++) if (pts[i].distanceToSquared(pts[i - 1]) > 1e-10)
   curve.add(new T.LineCurve3(pts[i - 1], pts[i]));
  if (!curve.curves.length) return;
  const count = Math.max(8, curve.curves.length * 2);
  const geo = new T.TubeGeometry(curve, count, r, 6, false);
  const mat = new T.MeshBasicMaterial({
   color, toneMapped: false, transparent: true, opacity: alpha, depthWrite: false,
   blending: halo ? T.AdditiveBlending : T.NormalBlending
  });
  if (group === guides) {
   const uv = geo.getAttribute('uv'), colors = [];
   for (let i = 0; i < uv.count; i++) colors.push(1, 1, 1, 1 - .89 * uv.getX(i));
   geo.setAttribute('color', new T.Float32BufferAttribute(colors, 4)); mat.vertexColors = true;
  }
  group.add(new T.Mesh(geo, mat));
  if (!halo && alpha > .62) tube(group, pts, color, r * 2.15, .05, true);
 }

 const orbit = new OrbitControls(cam, canvas);
 orbit.minDistance = .12; orbit.maxDistance = 12; orbit.maxPolarAngle = pi * .485; orbit.enablePan = false;
 let visible = false, first = false, follow = false, what = false, shot, idx = 0, layout, dir, right, back;
 let x = 0, y = 0, speed = 0, trackQ, run, action, ctxAudio, preview, simTime = 0, internal = false;
 let sessionShots = null, sessionDefaultCue = 'big', shotStarts = new Map();

 function ensureStartQ(targetShot) {
  if (!shotStarts.size && sessionShots) {
   let cur = {};
   for (const item of sessionShots) {
    const starts = {};
    for (const id of Object.keys(item.tracks)) starts[id] = (cur[id] ?? baseOrient(+id)).clone();
    shotStarts.set(item.id, starts);
    const sv = item.manual, ai = item.english_inference;
    const rec = recorded(item, starts, sv?.tip_x ?? ai.tip_x, sv?.tip_y ?? ai.tip_y, sv?.speed ?? item.speed);
    cur = {};
    for (const [id, samples] of Object.entries(rec)) {
     const last = samples.at(-1);
     if (last) cur[id] = last.q.clone();
    }
   }
  }
  return shotStarts.get(targetShot?.id) || {};
 }

 let animHandle, clean = false, renderedFrames = 0;
 renderer.info.autoReset = false;
 $('clean3').onclick = () => {
  clean = !clean; $('clean3').setAttribute('aria-pressed', clean);
  $('hud').hidden = clean;
 };
 let pitch = .153, range = .5, yaw = 0, transition, drag;
 const reduce = matchMedia('(prefers-reduced-motion: reduce)');
 const overviewFov = () => T.MathUtils.radToDeg(2 * Math.atan(Math.max(.114, .188 / cam.aspect)));

 function resize() {
  if (!visible) return;
  const { clientWidth: w, clientHeight: h } = stage;
  if (!w || !h) return;
  cam.aspect = w / h;
  if (!first && !follow && !transition) cam.fov = overviewFov();
  cam.updateProjectionMatrix(); renderer.setSize(w, h, false); composer.setSize(w, h);
 }
 new ResizeObserver(resize).observe(stage);

 function viewGoal() {
  const spec = getTableSpec();
  const tScale = Math.max(1, spec.L / L);
  const center = getBall(0);
  const base = follow ? center.position : point(layout.start);
  const axis = back.clone().applyAxisAngle(up, yaw);
  if (first) return [
   base.clone().addScaledVector(axis, range).addScaledVector(up, pitch),
   base.clone().addScaledVector(axis, -.19 * range),
   range < .3 ? 32 : 35
  ];
  if (follow) return [base.clone().add(V(.72 * tScale, .55 * tScale, 0)), base.clone(), 35];
  return [V(5.73 * tScale, 2.25 * tScale, 0), V(.295 * tScale, 0, 0), overviewFov()];
 }

 function moveCamera() {
  transition = { time: performance.now(), from: cam.position.clone(), at: orbit.target.clone(), fov: cam.fov };
 }
 function updateCamera(now) {
  if (transition || first || follow) {
   const [pos, at, fov] = viewGoal();
   let t = 1;
   if (transition && !reduce.matches) t = 1 - Math.pow(1 - clamp((now - transition.time) / 460, 0, 1), 3);
   if (t < 1) {
    cam.position.lerpVectors(transition.from, pos, t);
    orbit.target.lerpVectors(transition.at, at, t);
    cam.fov = T.MathUtils.lerp(transition.fov, fov, t);
   } else { transition = null; cam.position.copy(pos); orbit.target.copy(at); cam.fov = fov; }
   cam.updateProjectionMatrix(); cam.lookAt(orbit.target);
  }
  orbit.enabled = !first && !transition && !follow && !drag;
 }

 function cameraReset(close = false) {
  const elev = Number(shot?.manual?.cue_elevation_deg ?? shot?.cue_elevation_deg ?? 0);
  follow = false;
  if (first && elev >= 25) { pitch = close ? .085 : .235; range = close ? .23 : .56; }
  else { pitch = close ? .062 : .153; range = close ? .206 : .5; }
  yaw = 0;
  $('follow3').setAttribute('aria-pressed', 'false');
  $('reset3').textContent = first ? '重置第一视角' : '重置视角';
  $('hint').textContent = first ? '拖动微调 · 点击白球标点' : '拖动旋转 · 滚轮缩放';
  moveCamera();
 }

 const livePaths = new T.Group();
 scene.add(livePaths);

 function drawRoutes() {
  clear(livePaths); clear(paths); clear(guides); clear(prediction);
  const spec = getTableSpec();
  const sR = spec.R / R;
  ghost.scale.setScalar(sR);
  ghost.position.copy(point(layout.ghost));
  tube(guides, [point(layout.start), ghost.position], 0xd5fffc, .00036 * sR, .67);
  tube(guides, [point(layout.target), point(layout.pocket)], 0xfedf75, .00064 * sR, .73);
  for (const [key, path] of Object.entries(shot.tracks)) {
   const n = +key, main = n === shot.target;
   if (n && !main && what) continue;
   const pts = path.filter(Boolean).map(p => point(metres(p), n ? .008 : .012));
   const col = ballDisplayColor(n);
   const hex = n === 0 ? 0xffffff : new T.Color(col).getHex();
   tube(paths, pts, hex, n && !main ? .0018 : .003, n ? (main ? .82 : .46) : what ? .66 : .72);
   const from = livePaths.children.length;
   tube(livePaths, pts, hex, .0041, .94);
   const lengths = [0];
   for (let i = 1; i < pts.length; i++) lengths.push(lengths.at(-1) + pts[i].distanceTo(pts[i - 1]));
   for (const o of livePaths.children.slice(from)) o.userData.lengths = lengths;
  }
  $('objKey').style.setProperty('--key', ballDisplayColor(shot.target));
  $('objKey').textContent = ballDisplayName(shot.target);
  $('simKey').hidden = !what;
 }

 function isDemo() { return !!demoControls?.isDemo?.(); }
 function mediaPaused() { return isDemo() ? !demoControls.isPlaying() : video.paused; }
 function readyPose() { return !run && idx < shot.strikeFrame - shot.start; }
 function canShoot() { return !action && (what || isDemo() || video.readyState >= 1); }

 function redrawDial() {
  dial(x, y);
  const format = n => (n > 0 ? '+' : '') + n.toFixed(2) + 'R';
  const vertical = y < -.06 ? '低杆' : y > .06 ? '高杆' : '中杆', side = x < 0 ? '左塞' : '右塞';
  $('english').textContent = (Math.abs(y) >= .45 ? '强力' : '') + vertical + (Math.abs(x) >= .02 ? ' · ' + (Math.abs(x) < .18 ? '微' : '') + side : '');
  $('offsets').textContent = vertical + ' ' + format(y) + ' / ' + (x ? side : '无塞') + ' ' + format(x);
  $('speed3').textContent = speed.toFixed(2) + ' m/s';
  badge();
 }

 function defaultCue(s) {
  const hint = s.cue_type_hint;
  if (s.manual?.cue_type) return s.manual.cue_type;
  if (hint?.source === 'visual' && ['big', 'small'].includes(hint.type) && hint.confidence >= .72) return hint.type;
  return sessionDefaultCue || 'big';
 }

 function activateCue(type) {
  const wasVisible = cue.visible;
  cue.visible = false;
  cueType = type; cue = cues[type].model; cue.visible = wasVisible;
  const scale = cues[type].diameter / cues.big.diameter;
  marker.scale.set(scale, scale, 1);
  for (const b of $('cueTypeGroup').children) b.setAttribute('aria-pressed', b.dataset.cue === type);
  const hint = shot.cue_type_hint;
  $('cueHint').textContent = hint?.source === 'visual' && ['big', 'small'].includes(hint.type) && Number.isFinite(hint.tip_mm_est)
   ? '画面辅助检测：' + (hint.type === 'small' ? '小头杆' : '大头杆') + ' (估 ~' + hint.tip_mm_est.toFixed(1) + 'mm)'
   : 'Ø' + cues[type].diameter + 'mm · 可手动切换';
 }

 function selectCue(type) {
  if (!shot) return;
  edit(); shot.cueOverride = type; activateCue(type); poseCue(0); badge();
 }

 function badge() {
  const m = shot?.manual, b = $('tipBadge');
  if (!shot) return;
  const same = m && cueType === defaultCue(shot) && Math.hypot(x - m.tip_x, y - m.tip_y) < 1e-6 && speed === m.speed && $('shotNote').value === m.note;
  b.textContent = same ? (m.cue_only ? '球杆已保存' : '已人工保存') : m || cueType !== defaultCue(shot) ? '修改未保存' : 'AI 反推默认';
  b.classList.toggle('saved', !!same);
 }
 $('shotNote').oninput = badge;

 function setTip(a, b) {
  const k = .65 / Math.max(.65, Math.hypot(a, b)); x = a * k; y = b * k;
  redrawDial(); preview = null;
  if (what && !run) stats();
 }

 function setup(s) {
  shot = s; layout = aim(s); dir = V(...worldVector(layout.dir)); right = dir.clone().cross(up); back = dir.clone().negate();
  activateCue(s.cueOverride ?? defaultCue(s));
  cues.big.model.traverse(o => {
   const m = o.material;
   if (m?.name === 'Maple') {
    m.color.copy(m.userData.originalColor);
    if (s.cue_finish === 'black') m.color.multiplyScalar(.018);
   }
  });
  const saved = s.manual;
  speed = saved?.speed ?? s.speed; $('power').value = speed;
  $('shotNote').value = saved?.note || '';
  const ai = s.english_inference;
  $('estimate').textContent = 'AI 反推 · ' + ai.stroke_label + '　置信度 ' + Math.round(100 * ai.confidence) + '%';
  $('reason').textContent = ai.reasoning;
  $('sceneName').textContent = String(s.id).padStart(2, '0') + ' 杆  /  ' + ballDisplayName(s.target);
  setTip(saved?.tip_x ?? ai.tip_x, saved?.tip_y ?? ai.tip_y);
  trackQ = recorded(s, ensureStartQ(s), x, y, speed);
  drawRoutes(); if (first) cameraReset();
 }

 function sync(s, i) {
  if (!visible) return;
  if (!internal && (run || action) && (s !== shot || action?.stage !== 'live' || i < idx)) cancel();
  if (s !== shot) setup(s);
  idx = i;
  if (action?.stage === 'live' && idx >= s.restFrame - s.start) {
   if (isDemo()) demoControls.pauseDemo?.(); else video.pause();
   action = null;
  }
 }

 function reset() {
  cancel();
  if (isDemo()) demoControls.pauseDemo?.(); else video.pause();
  internal = true; seek(shot.offset); internal = false;
 }
 function cancel() {
  action = null; run = null; simTime = 0; clear(prediction);
  if (what) stats();
 }

 function stats() {
  $('compare3').hidden = !what;
  if (!what) return;
  if (!run) { $('compare3').textContent = '击打后显示停点差、母球吃库次数与目标球进袋结果。'; return; }
  const frame = run.frames[Math.min(Math.floor(simTime * HZ), run.frames.length - 1)];
  const cIdx = run.balls.findIndex(b => b.id === 0);
  const tIdx = run.balls.findIndex(b => b.id === shot.target);
  const pot = tIdx >= 0 ? frame[tIdx].down : false;
  const final = frame === run.frames.at(-1);
  const values = [
   [final ? '停点差' : '预计停点差', run.scratch ? '母球落袋' : run.diff.toFixed(3) + ' m'],
   ['吃库 · 推演 / 实测', frame[Math.max(0, cIdx)].rails + ' / ' + shot.cueRails],
   [ballDisplayName(shot.target), pot ? '已进袋' : final ? '未进袋' : '推演中']
  ];
  const html = values.map(([key, val]) => '<span>' + key + '<b>' + val + '</b></span>').join('');
  if ($('compare3').innerHTML !== html) $('compare3').innerHTML = html;
 }

 function shoot() {
  if (!visible || !canShoot()) return;
  cancel();
  if (isDemo()) demoControls.pauseDemo?.(); else video.pause();
  ctxAudio ??= new AudioContext(); ctxAudio.resume();
  const starts = ensureStartQ(shot);
  if (what) preview = compute(shot, starts, x, y, speed);
  else trackQ = recorded(shot, starts, x, y, speed);
  internal = true; seek(shot.offset + shot.strikeFrame - shot.start - 1); internal = false;
  action = { time: performance.now(), stage: 'warm' };
 }

 function contact(now) {
  strikeAudio(ctxAudio, speed);
  action = { stage: what ? 'sim' : 'live', time: now };
  if (what) {
   run = preview;
   run.lengths = [0];
   const cIdx = Math.max(0, run.balls.findIndex(b => b.id === 0));
   for (let i = 1; i < run.frames.length; i++) {
    const a = run.frames[i - 1][cIdx], b = run.frames[i][cIdx];
    run.lengths.push(run.lengths[i - 1] + Math.hypot(b.x - a.x, b.y - a.y));
   }
   const pts = run.frames.map(f => point([f[cIdx].x, f[cIdx].y], .019));
   tube(prediction, pts, 0x57f7ff, .004, .97);
  } else if (isDemo()) {
   demoControls.playDemo?.();
  } else {
   video.play().catch(e => { if (e.name !== 'AbortError') $('phase').textContent = '点击视频继续'; });
  }
 }

 function renderBalls() {
  const sR = getTableSpec().R / R;
  for (const o of ballPool.values()) { o.visible = false; o.scale.setScalar(sR); }
  if (run) {
   const f = Math.min(simTime * HZ, run.frames.length - 1), i = Math.floor(f);
   const a = run.frames[i], b = run.frames[Math.min(i + 1, run.frames.length - 1)];
   run.balls.forEach(({ id }, j) => {
    const o = getBall(id), p = a[j], q = b[j];
    o.visible = !p.down;
    if (!o.visible) return;
    o.position.copy(point([p.x, p.y])).lerp(point([q.x, q.y]), f - i);
    o.quaternion.copy(p.q);
    if (a !== b) rotate(o.quaternion, [p.wx, p.wy, p.wz], (f - i) / HZ);
   });
   for (const o of prediction.children) {
    const part = run.lengths[i] / (run.lengths.at(-1) || 1);
    o.geometry.setDrawRange(0, Math.floor(o.geometry.index.count * part / 3) * 3);
   }
   stats(); return;
  }
  const t = isDemo() || video.paused || video.seeking || action?.stage === 'warm'
   ? 0 : clamp(video.currentTime * 30 - shot.offset - idx, 0, 1);
  for (const [key, path] of Object.entries(shot.tracks)) {
   const n = +key, p = path?.[idx];
   if (!p) continue;
   const o = getBall(n);
   o.visible = true;
   const sample = trackQ[key]?.[idx];
   o.position.copy(point(metres(p)));
   if (sample) {
    o.quaternion.copy(sample.q);
    if (t && path[idx + 1]) {
     o.position.lerp(point(metres(path[idx + 1])), t);
     rotate(o.quaternion, sample.w, t / 30);
    }
   }
  }
 }

 function poseCue(pull) {
  const { L: curL, W: curW, R: curR } = getTableSpec();
  const active = cues[cueType], { apex, cap, baseCap } = active;
  const radial = back.clone().multiplyScalar(Math.sqrt(1 - x * x - y * y)).addScaledVector(right, x).addScaledVector(up, y);
  const touch = point(layout.start).addScaledVector(radial, curR);
  const edge = (u, v, h) => Math.abs(v) < 1e-7 ? Infinity : (Math.sign(v) * h - u) / v;
  const distance = Math.max(0, Math.min(edge(touch.x, back.x, curL / 2), edge(touch.z, back.z, curW / 2)));
  const dNose = Math.max(.025, distance), dRail = Math.max(.065, distance + .055);
  const autoRise = Math.min(.28, Math.max(.048 - .028 * y, (.0415 - touch.y) / dNose, (.0535 + .006 * dRail - touch.y) / dRail));
  const elevDeg = Number(shot?.manual?.cue_elevation_deg ?? shot?.cue_elevation_deg ?? 0);
  const rise = elevDeg > 0 ? Math.max(autoRise, Math.tan(elevDeg * pi / 180)) : autoRise;
  const axis = back.clone().addScaledVector(up, rise).normalize();
  if (pull < 0) pull = Math.max(pull, (.0065 - touch.y) / Math.max(.01, axis.y));
  cue.quaternion.setFromUnitVectors(zAxis, axis);
  cue.position.copy(touch).addScaledVector(axis, pull);
  marker.position.copy(touch).addScaledVector(radial, -.00087 * marker.scale.x ** 2);
  marker.quaternion.setFromUnitVectors(zAxis, radial);
  const contactKey = [shot.id, ...layout.dir, x, y, curR].join(',');
  if (active.lastContact !== contactKey) {
   active.lastContact = contactKey;
   const local = radial.clone().applyQuaternion(cue.quaternion.clone().invert()).multiplyScalar(curR);
   for (let i = 0; i < cap.count; i++) {
    const a = V().fromArray(baseCap, i * 3).add(local);
    if (a.length() < curR) a.setLength(curR);
    a.sub(local); cap.setXYZ(i, a.x, a.y, a.z);
   }
   cap.needsUpdate = true; apex.geometry.computeVertexNormals();
  }
 }

 function animate(now) {
  if (!visible) return;
  let pull = 0;
  if (action?.stage === 'warm') {
   const t = (now - action.time) / 1000;
   if (t < .48) pull = .069 * Math.sin(pi * t / .48) ** 2;
   else if (t < .86) pull = .158 * (1 - Math.cos(pi * (t - .48) / .38)) / 2;
   else if (t < .99) pull = .158;
   else {
    const u = clamp((t - .99) / (.045 + .11 / (1 + speed)), 0, 1);
    pull = .158 * (1 - u * u);
    if (u >= 1) contact(now);
   }
  }
  const elapsed = action ? (now - action.time) / 1000 : Infinity;
  if (action?.stage === 'sim') {
   simTime = elapsed;
   if (simTime * HZ >= run.frames.length - 1) action = null;
  }
  renderBalls();
  const aiming = readyPose(), through = action && action.stage !== 'warm' && elapsed < .27;
  if (through) {
   const center = getBall(0);
   const clearance = Math.max(0, center.position.clone().sub(point(layout.start)).dot(dir) - .001);
   pull = -Math.min(clearance, .094 * (1 - Math.exp(-elapsed * 27)), (getTableSpec().R * (1 + y) - .0062) / (.048 - .028 * y));
  }
  cue.visible = aiming || !!through;
  updateShadows();
  prediction.visible = !clean; marker.visible = !clean && aiming && !through;
  guides.visible = ghost.visible = !clean && aiming && !through;
  paths.visible = !clean && (!first || !aiming);
  if ($('traceKey').hidden === paths.visible) $('traceKey').hidden = !paths.visible;
  livePaths.visible = !clean && !run && !aiming;
  if (livePaths.visible) for (const o of livePaths.children) {
   const lengths = o.userData.lengths;
   const portion = (lengths[idx] ?? lengths.at(-1)) / (lengths.at(-1) || 1);
   o.geometry.setDrawRange(0, Math.floor(o.geometry.index.count * portion / 3) * 3);
  }
  if (cue.visible) poseCue(pull);
  const status = action?.stage === 'warm' ? '运杆中' : run ? (action ? '推演中' : '推演完成') : !mediaPaused() ? '比赛回放' : aiming ? '瞄准中' : '已暂停';
  if ($('phase').textContent !== status) $('phase').textContent = status;
  $('shoot').disabled = !canShoot();
  updateCamera(now);
  updateVenue(cam);
  const lift = first || follow ? 0 : .16 * (1 - T.MathUtils.smoothstep(cam.position.y, .12, .82))
   * T.MathUtils.smoothstep(cam.position.length(), 3.4, 4.8);
  if (lift) cam.setViewOffset(cam.aspect, 1, 0, -lift, cam.aspect, 1);
  else if (cam.view?.enabled) cam.clearViewOffset();
  renderer.info.reset(); composer.render(); renderedFrames++;
  animHandle = requestAnimationFrame(animate);
 }

 function edit() {
  if (action || run || !readyPose() || !mediaPaused()) reset();
 }
 function press(e) {
  const rect = canvas.getBoundingClientRect();
  const ray = new T.Raycaster();
  ray.setFromCamera({ x: 2 * (e.clientX - rect.left) / rect.width - 1, y: 1 - 2 * (e.clientY - rect.top) / rect.height }, cam);
  const center = getBall(0);
  const p = ray.intersectObject(center, false)[0]?.point;
  if (!p) return false;
  const normal = p.sub(center.position).normalize();
  if (normal.dot(back) <= 0) return false;
  setTip(normal.dot(right), normal.y); return true;
 }
 canvas.addEventListener('pointerdown', e => {
  if (e.button !== 0) return;
  const tip = readyPose() && mediaPaused() && !action && press(e);
  if (tip || first) {
   orbit.enabled = false; drag = { tip, x: e.clientX, y: e.clientY }; canvas.setPointerCapture(e.pointerId);
  }
 }, true);
 canvas.addEventListener('pointermove', e => {
  if (!drag) return;
  if (drag.tip) press(e);
  else {
   yaw = clamp(yaw - (e.clientX - drag.x) * .004, -.85, .85);
   pitch = clamp(pitch + (e.clientY - drag.y) * .001, .035, .62);
   drag.x = e.clientX; drag.y = e.clientY;
  }
 });
 canvas.onlostpointercapture = () => drag = null;
 canvas.addEventListener('wheel', e => {
  if (!first) return;
  e.preventDefault(); range = clamp(range * Math.exp(e.deltaY * .001), .16, 1.2);
 }, { passive: false });
 canvas.onkeydown = e => {
  if (e.key.startsWith('Arrow')) {
   e.preventDefault();
   if (first) {
    pitch = clamp(pitch + ({ ArrowUp: .02, ArrowDown: -.02 }[e.key] || 0), .035, .62);
    yaw = clamp(yaw + ({ ArrowLeft: -.04, ArrowRight: .04 }[e.key] || 0), -.85, .85);
   } else {
    const v = cam.position.clone().sub(orbit.target);
    const a = new T.Spherical().setFromVector3(v);
    a.theta += ({ ArrowLeft: -.08, ArrowRight: .08 }[e.key] || 0);
    a.phi = clamp(a.phi + ({ ArrowUp: -.08, ArrowDown: .08 }[e.key] || 0), .05, 1.51);
    cam.position.setFromSpherical(a).add(orbit.target); orbit.update();
   }
  }
 };
 function diskInput(e) {
  const rect = $('dial').getBoundingClientRect();
  setTip((520 * (e.clientX - rect.left) / rect.width - 260) / 210, (260 - 520 * (e.clientY - rect.top) / rect.height) / 210);
 }
 $('dial').onpointerdown = e => { edit(); $('dial').setPointerCapture(e.pointerId); diskInput(e); };
 $('dial').onpointermove = e => { if ($('dial').hasPointerCapture(e.pointerId)) diskInput(e); };
 $('dial').onkeydown = e => {
  if (e.key === 'Home') $('center').click();
  if (!e.key.startsWith('Arrow')) return;
  e.preventDefault(); edit();
  setTip(x + ({ ArrowLeft: -.025, ArrowRight: .025 }[e.key] || 0), y + ({ ArrowDown: -.025, ArrowUp: .025 }[e.key] || 0));
 };
 $('fill').onclick = () => { edit(); const a = shot.english_inference; speed = shot.speed; $('power').value = speed; setTip(a.tip_x, a.tip_y); };
 $('center').onclick = () => { edit(); setTip(0, 0); };
 $('power').oninput = e => { edit(); speed = +e.target.value; redrawDial(); };
 $('reset3').onclick = () => cameraReset();
 $('zoom3').onclick = () => { if (!first) $('first3').click(); requestAnimationFrame(() => cameraReset(true)); };
 $('follow3').onclick = () => { follow = !follow; $('follow3').setAttribute('aria-pressed', follow); moveCamera(); };
 $('shoot').onclick = shoot; $('restart3').onclick = reset;
 document.addEventListener('keydown', e => {
  if (visible && !$('workbenchDialog').open && !e.target.matches('input:not([type=range]),select,textarea') && e.code === 'KeyF' && !e.repeat && !e.ctrlKey && !e.metaKey && !e.altKey && !$('dialog').open) { e.preventDefault(); shoot(); }
 });
 for (const id of ['predict3', 'replay3']) $(id).onclick = () => {
  what = id === 'predict3'; reset(); drawRoutes(); stats();
  $('predict3').setAttribute('aria-pressed', what); $('replay3').setAttribute('aria-pressed', !what);
 };
 video.addEventListener('play', () => { if (visible && (run || action?.stage === 'warm')) cancel(); });
 video.addEventListener('play', () => {
  if (visible && !action && shot) trackQ = recorded(shot, ensureStartQ(shot), x, y, speed);
 });
 $('loading').hidden = true;

 return {
  sync, badge, selectCue,
  setSession(input) {
   const isObj = input && !Array.isArray(input);
   const shots = isObj ? input.shots : input;
   if (isObj) {
    currentMode = input.gameMode || '9ball';
    sessionDefaultCue = input.defaultCue || (currentMode === '9ball' ? 'big' : 'small');
    const spec = setTableSpec(input.table, input.radius);
    const sx = spec.L / L, sz = spec.W / W;
    table.scene.scale.set(sx, 1, sz);
    updateVenue.setScale?.(sx, sz);
    sun.position.set(.03 * sx, 2.55 * Math.max(1, sx * 0.92), .07 * sz);
    sun.shadow.camera.far = 5.5 * Math.max(1, sx);
    sun.shadow.camera.updateProjectionMatrix();
    ghost.scale.setScalar(spec.R / R);
   }
   if (shots !== sessionShots) { sessionShots = shots || null; shotStarts.clear(); shot = null; }
  },
  setTheme(theme) {
   const val = theme === 'blue' ? 1 : theme === 'gray' ? 2 : 0;
   feltUniforms.uClothMode.value = val;
   if (feltMat) {
    if (val === 1) { feltMat.color.setRGB(1, 1, 1); feltMat.sheenColor.setHex(0x1e88e5); }
    else if (val === 2) { feltMat.color.setRGB(1, 1, 1); feltMat.sheenColor.setHex(0x525d66); }
    else { feltMat.color.setRGB(1.28, 1.16, .91); feltMat.sheenColor.setHex(0x064724); }
   }
   if (hemiLight) hemiLight.groundColor.setHex(val === 1 ? 0x7eb8dc : val === 2 ? 0x9aa6b0 : 0xa9bd9d);
  },
  applySavedCue() { if (shot) activateCue(defaultCue(shot)); },
  annotation() {
   const elev = Number(shot?.manual?.cue_elevation_deg ?? shot?.cue_elevation_deg ?? 0);
   return { cue_type: cueType, tip_x: x, tip_y: y, speed, stroke_label: $('english').textContent, note: $('shotNote').value, ...(elev > 0 ? { cue_elevation_deg: elev } : {}) };
  },
  show(id, s, i) {
   const start = !visible; visible = true; first = id === 'first3'; resize();
   if (start || s !== shot) sync(s, i);
   if (start) {
    transition = null; updateCamera(performance.now());
    animHandle = requestAnimationFrame(animate);
   }
   cameraReset();
   if (start) transition.time -= 460;
  },
  hide() { visible = false; cancelAnimationFrame(animHandle); cancel(); shot = null; orbit.enabled = false; },
  inspect() {
   const rect = canvas.getBoundingClientRect();
   const center = getBall(0);
   const screen = o => {
    const p = o.position.clone().project(cam);
    return [rect.left + (1 + p.x) * rect.width / 2, rect.top + (1 - p.y) * rect.height / 2];
   };
   return {
    shot: shot?.id, x, y, cueType, tipDiameterMM: cues[cueType].diameter,
    mode: first ? 'first' : 'global', gameMode: currentMode,
    contact: cue.position.distanceTo(center.position) - getTableSpec().R,
    ball: screen(center), tip: cue.visible ? screen(cue) : null,
    ballCount: Array.from(ballPool.values()).filter(b => b.visible).length,
    shootDisabled: $('shoot').disabled,
    clean, renderedFrames, fov: cam.fov, samples: composer.readBuffer.samples,
    renderer: renderer.info.render.calls, ready: readyPose(), simTime
   };
  }
 };
}
