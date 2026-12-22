import assert from 'node:assert/strict';
import fs from 'node:fs';
import {R,W,L,pockets,world,worldVector,metres,simulate,body,boundary,bounce,collide,spin,rolling,aim} from '../web/physics3d.js';
import {Quaternion,Vector3} from '../web/vendor/three/three.module.js';
import {rotate} from '../web/scene3d.js';

const d = JSON.parse(fs.readFileSync('web/data/demo_analysis.json', 'utf8'));

// Sanity check aim() pocket selection and edge handling
const miss = {id:2, tracks:{0:[[400,635]], 1:[[1270,635],[1270,720],null]}, target:1, events:[]};
assert.deepEqual(aim(miss).pocket, [W, W]);
miss.tracks[1] = [[1270,635]];
assert.ok(aim(miss).dir.every(Number.isFinite));

function glb(name) {
  const buf = fs.readFileSync('web/assets/models/' + name + '.glb');
  const len = buf.readUInt32LE(12);
  const {nodes, meshes, bufferViews, accessors} = JSON.parse(buf.subarray(20, 20 + len));
  const data = 20 + len + 8;
  return pattern => nodes.filter(n => pattern.test(n.name)).map(n => {
    const a = accessors[meshes[n.mesh].primitives[0].attributes.POSITION];
    const view = bufferViews[a.bufferView];
    assert.equal(a.componentType, 5126);
    assert(!n.rotation && !n.matrix && !n.scale);
    return Array.from({length: a.count}, (_, i) =>
      [0, 1, 2].map(j => buf.readFloatLE(data + (view.byteOffset || 0) + (a.byteOffset || 0) + i * (view.byteStride || 12) + 4 * j) + (n.translation?.[j] || 0))
    );
  });
}

const table = glb('table');
const cue = glb('cue');
const slate = table(/^Worsted/)[0];
const close = (a, b, epsilon = 1e-6) => assert(Math.abs(a - b) < epsilon, `${a} vs ${b}`);
const vector = v => new Vector3(...worldVector(v));
const up = new Vector3(0, 1, 0);

assert(vector([1, 0]).cross(vector([0, 1])).equals(up));

for (const [dx, dy] of [[-1, 0], [1, 0], [0, -1], [0, 1], [0.6, 0.8]]) {
  const forward = vector([dx, dy]);
  const right = forward.clone().cross(up);
  const roll = vector(rolling(dx, dy));
  close(roll.clone().cross(up).multiplyScalar(R).dot(forward), 1);
  for (const sign of [-1, 1]) {
    const w = spin([dx, dy], 4.73, sign * 0.41, 0);
    const rear = forward.clone().negate();
    const q = rotate(new Quaternion(), w, 1 / 120);
    assert(Math.abs(w[2]) / 30 > Math.PI);
    assert(rear.applyQuaternion(q).dot(right) * sign > 0.9);
    const follow = spin([dx, dy], 4.73, 0, sign * 0.54);
    assert(up.clone().applyQuaternion(rotate(new Quaternion(), follow, 1 / 120)).dot(forward) * sign > 0.9);
    const c = body(0, [0, 0]);
    const o = body(1, [dx * 0.05, dy * 0.05]);
    c.vx = dx * 2; c.vy = dy * 2; c.wz = w[2];
    assert(collide(c, o));
    assert(vector([o.vx, o.vy]).dot(right) * sign < 0);
    assert(o.wz * sign < 0);
    c.vx = dx * 2; c.vy = dy * 2; c.wz = w[2];
    bounce(c, -dx, -dy, 0);
    assert(vector([c.vx, c.vy]).dot(right) * sign > 0);
  }
}

const tips = cue(/^Apex/)[0];
assert(tips.some(p => p.every(n => n === 0)));
const shaft = cue(/.*/).flat().map(p => p[2]);
close(Math.min(...shaft), 0);
close(Math.max(...shaft), 1.47);

const rings = table(/^Leather throat/);
assert.equal(rings.length, 6);
for (const pocket of pockets) {
  const [x, , z] = world(pocket);
  const isMid = pocket[0] === W;
  const cx = isMid ? x : x + Math.sign(x) * 0.031;
  const cz = z + Math.sign(z) * (isMid ? 0.049 : 0.038);
  const error = Math.min(...rings.map(pts => {
    const midpoint = i => (Math.max(...pts.map(p => p[i])) + Math.min(...pts.map(p => p[i]))) / 2;
    return Math.hypot(cx - midpoint(0), cz - midpoint(2));
  }));
  close(error, 0);
  const b = body(1, pocket);
  boundary(b);
  assert(b.down);
  assert(slate.some(p => Math.abs(p[1]) < 1e-7 && Math.abs(Math.hypot(p[0] - cx, p[2] - cz) - (isMid ? 0.051 : 0.053)) < 1e-6));
}

const codes = {TL:[0,0], ML:[W,0], BL:[L,0], TR:[0,W], MR:[W,W], BR:[L,W]};
let count = 0;
for (const s of d.shots) {
  for (const path of Object.values(s.tracks)) {
    for (const p of path) {
      if (p) {
        const [x, h, z] = world(metres(p));
        count++;
        close(x * 1000 + 1270, p[0]);
        close(635 - z * 1000, p[1]);
        close(h * 1000, d.radius);
      }
    }
  }
  for (const e of s.events.filter(e => e.kind === 'pot')) {
    const near = pockets.toSorted((a, b) =>
      Math.hypot(a[0] * 1000 - e.xy[0], a[1] * 1000 - e.xy[1]) -
      Math.hypot(b[0] * 1000 - e.xy[0], b[1] * 1000 - e.xy[1])
    )[0];
    assert.deepEqual(near, codes[e.other]);
    if (e.ball === s.target) assert.deepEqual(aim(s).pocket, near);
  }
  const ai = s.english_inference;
  if (ai.cushion_deflection_deg !== null) {
    assert.equal(Math.sign(ai.tip_x), Math.sign(ai.cushion_deflection_deg));
  } else {
    assert.equal(ai.tip_x, 0);
  }
  assert(Math.hypot(ai.tip_x, ai.tip_y) <= 0.65 && Math.abs(ai.tip_y) <= 0.6 && Math.abs(ai.tip_x) <= 0.55);
  const sim = simulate(s, ai.tip_x, ai.tip_y, s.speed);
  assert.ok(sim.frames.length > 0);
}
console.log(`PASS test_physics.mjs (${d.shots.length} shots, ${count} samples verified)`);
