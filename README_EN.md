<div align="center">

# CUE-TRACK-3D

**Deterministic Overhead Billiards Tracking Engine · Interactive Three.js 3D Studio · Multi-Camera Forensic PnP Toolkit**

Open-sourced by **Nirvana Billiards (`Nirvana 台球`)** under the **MIT License** — free for players, coaches, and computer-vision builders worldwide.

[中文文档](README.md) · [Architecture](docs/ARCHITECTURE.md) · [AI Agent Forensic Playbook](docs/AGENT_FORENSIC_PLAYBOOK.md) · [MIT License](LICENSE)

</div>

---

## Two-Layer Design (Honest by Default)

1. **Deterministic Overhead Engine (`cue_track/auto_pipeline.py` + `infer_english.py` + `web/`)**
   - Zero neural-network weights, zero cloud LLM API keys, CPU-only out of the box.
   - Green/blue cloth segmentation & Huber rail-seam calibration, audio-impulse + motion shot segmentation, Hungarian multi-ball tracking, `enforce_clear_line` anti-false-snooker constraint, and geometric tip-offset estimation.
2. **Forensic Math Probes + AI Agent Workflow (`cue_track/forensic/` + `docs/AGENT_FORENSIC_PLAYBOOK.md`)**
   - For tough broadcast footage (side-camera cuts, referee occlusions, 25→30 fps telecine duplicates), pair our reusable 3D cushion-nose PnP (`H_NOSE = 36.5 mm`), sub-pixel radial gradient fitter, IRLS smoother, and hard QA gates with your AI coding assistant (Codex, Claude Code, Antigravity, or Cursor).

## Quick Start (3 Steps)

```bash
git clone https://github.com/hg520777/CUE-TRACK-3D.git
cd CUE-TRACK-3D
pip install -r requirements.txt
python run.py
```

Open `http://127.0.0.1:8765/` and switch between **three built-in 720 Hz rigid-body demos** from the top dropdown:
- **9-Ball** (`2540 × 1270 mm`, 4 shots)
- **Chinese / American 8-Ball** (`2540 × 1270 mm`, solids/stripes/8-ball, 3 shots)
- **Snooker (12 ft)** (`3569 × 1778 mm`, `R = 26.25 mm`, 15 reds + 6 colors, 3 shots)

### Importing Your Own Videos
1. Click **Import / Edit Local Video**, or **drag & drop any video directly onto the browser window**.
   - Supported containers: `MP4 / MOV / MKV / WebM / AVI / M4V / TS / FLV` (streamed locally to `input/`, up to `8 GB`).
   - Non-live containers (`.mkv/.avi/.ts/.flv`) are automatically transcoded by FFmpeg during clipping.
2. Select **Game Mode** (`9ball` / `8ball` / `snooker`) and **Cloth Color** (`auto` / `green` / `blue` / `gray`). Both horizontal wide overhead and vertical TV overhead tables are supported automatically, and silent/BGM clips fall back to visual-motion shot detection.
3. Drag the 4 corner handles onto the inner cushion rails and click **Save & Generate 3D**.

## Open-Core Scope

- **Open-Source (MIT)**: Core tracking engine, English inference, forensic math library, cross-platform local server, interactive Three.js 3D studio, and the 9 procedurally generated runtime 3D assets (`table.glb`, `cue.glb`, `cue_small.glb`, felt/carpet PBR maps, studio HDRIs).
- **Private Studio**: Nirvana's internal Blender Cycles OptiX 9:16 cinema rendering, voiceover mixing, and editorial video pipeline remains closed-source.

## Tests

```bash
python -m unittest discover -s tests -v
node tests/test_physics.mjs
```

## License

Released under the [MIT License](LICENSE). Vendored Three.js modules in `web/vendor/three/` remain under the [Three.js MIT License](web/vendor/three/LICENSE-THREE.txt).
