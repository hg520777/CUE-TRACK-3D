"""Cross-platform local media server and REST API for CUE-TRACK-3D."""
import sys
sys.dont_write_bytecode = True

import argparse
import json
import math
import mimetypes
import os
import re
import shutil
import subprocess
import threading
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from fractions import Fraction
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from cue_track import auto_pipeline as pipeline
from cue_track.auto_pipeline import read, write
from cue_track.game_modes import (
    BROWSER_PLAYABLE_EXTS,
    CLOTH_COLORS,
    GAME_MODES,
    VIDEO_EXTS,
    get_mode,
)

ROOT = Path(__file__).resolve().parents[1]
WEB, STORE, WORK, INPUT_DIR = (ROOT / p for p in ("web", "sessions", ".work", "input"))

MAX_UPLOAD_BYTES = 8 * 1024 * 1024 * 1024  # 8 GB

DEFAULT = dict(
    id="demo",
    title="CUE-TRACK-3D 9球演示",
    rack="4 杆战术示例",
    event="Nirvana 台球 · 开源 3D 追踪引擎",
    date="2026",
    game_mode="9ball",
    cloth_color="green",
    status="ready",
    dataUrl="data/demo_analysis.json",
    videoUrl=None,
    annotationsUrl="/api/sessions/demo/annotations",
)

DEMO_8BALL = dict(
    id="demo_8ball",
    title="CUE-TRACK-3D 中八演示",
    rack="3 杆花色清台 + 黑八",
    event="Nirvana 台球 · 中式八球模式",
    date="2026",
    game_mode="8ball",
    cloth_color="green",
    status="ready",
    dataUrl="data/demo_8ball_analysis.json",
    videoUrl=None,
    annotationsUrl="/api/sessions/demo_8ball/annotations",
)

DEMO_SNOOKER = dict(
    id="demo_snooker",
    title="CUE-TRACK-3D 斯诺克演示",
    rack="3 杆 12 尺台示例",
    event="Nirvana 台球 · 斯诺克模式",
    date="2026",
    game_mode="snooker",
    cloth_color="green",
    status="ready",
    dataUrl="data/demo_snooker_analysis.json",
    videoUrl=None,
    annotationsUrl="/api/sessions/demo_snooker/annotations",
)

BUILTINS = {
    "demo": DEFAULT,
    "demo_8ball": DEMO_8BALL,
    "demo_snooker": DEMO_SNOOKER,
}

CACHE = WORK / "source_meta.json"
metadata = {}
jobs = {}
lock = threading.RLock()
workers = ThreadPoolExecutor(max_workers=1)


def _init_runtime_dirs():
    for p in (STORE, WORK, INPUT_DIR):
        p.mkdir(parents=True, exist_ok=True)
    for k in ("TMP", "TEMP", "TMPDIR", "XDG_CACHE_HOME", "CUDA_CACHE_PATH"):
        os.environ.setdefault(k, str(WORK))
    os.environ["OPENCV_OPENCL_RUNTIME"] = "disabled"


def require(ok, msg="参数不正确"):
    if not ok:
        raise ValueError(msg)


def number(n):
    require(type(n) in (float, int) and math.isfinite(n), "请输入有效数字")
    return n


def _safe_filename(raw_name):
    name = Path(unquote(str(raw_name or "")).replace("\\", "/")).name.strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)
    require(name and name not in (".", ".."), "文件名无效")
    ext = Path(name).suffix.lower()
    allowed_str = " / ".join(sorted(VIDEO_EXTS))
    require(ext in VIDEO_EXTS, f"不支持的视频格式 ({ext or '无后缀'})，支持：{allowed_str}")
    return name


def source(value):
    require(isinstance(value, str) and "\x00" not in value and value.strip(), "请选择有效的本地视频文件")
    p = Path(value.strip()).expanduser().resolve()
    ext = p.suffix.lower()
    require(ext in VIDEO_EXTS and p.is_file(), f"本地视频文件不存在或格式不支持（支持：{' / '.join(sorted(VIDEO_EXTS))}）")
    return p


def probe(p):
    stat = p.stat()
    key = str(p)
    sig = [stat.st_size, stat.st_mtime_ns]
    with lock:
        if metadata.get(key, {}).get("sig") == sig:
            return metadata[key]["info"]
    ffprobe = shutil.which("ffprobe")
    require(ffprobe is not None, "未检测到 ffprobe/FFmpeg，请先安装 FFmpeg 并加入系统 PATH")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_format", "-show_streams", "-of", "json", key],
        capture_output=True,
        timeout=40,
    )
    require(not result.returncode, "无法读取视频信息，请确认文件未损坏且已安装 FFmpeg/ffprobe")
    d = json.loads(result.stdout)
    v = next(
        (s for s in d["streams"] if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    require(v, "未找到视频轨")
    rate = v.get("avg_frame_rate", "0/0")
    if rate == "0/0":
        rate = v.get("r_frame_rate", "30/1")
    duration = float(d["format"].get("duration") or v.get("duration") or 0.0)
    require(duration > 0, "无法解析视频时长，请尝试先转为 MP4")
    ext = p.suffix.lower()
    info = dict(
        filename=p.name,
        path=key,
        size_mb=round(sig[0] / 1048576, 2),
        duration_sec=duration,
        width=int(v["width"]),
        height=int(v["height"]),
        fps=round(float(Fraction(rate if rate != "0/0" else "30/1")), 3),
        audio=any(s["codec_type"] == "audio" for s in d["streams"]),
        browser_playable=ext in BROWSER_PLAYABLE_EXTS,
        ext=ext,
    )
    with lock:
        metadata[key] = dict(sig=sig, info=info)
        write(CACHE, metadata)
    return info


def session(sid):
    if sid in BUILTINS:
        return BUILTINS[sid]
    p = STORE / sid
    if not re.fullmatch("[a-f0-9]{16}", sid) or not (p / "session.json").is_file():
        raise FileNotFoundError
    return read(p / "session.json")


def start_job(s, clip=False):
    sid, jid = s["id"], uuid.uuid4().hex
    folder = STORE / sid
    s.update(status="analyzing", job_id=jid, error=None)
    write(folder / "session.json", s)
    job = jobs[jid] = dict(job_id=jid, session_id=sid, status="running", stage="等待处理", progress=0, error=None)

    def progress(n, stage):
        job.update(progress=int(n), stage=stage)

    def work():
        try:
            (pipeline.prepare if clip else pipeline.analyze)(folder, s, progress)
            with lock:
                s.update(status="draft" if clip else "ready")
                write(folder / "session.json", s)
                job.update(status="done", progress=100, stage="完成")
        except Exception as e:
            import traceback

            traceback.print_exc()
            with lock:
                s.update(status="error", error=str(e))
                write(folder / "session.json", s)
                job.update(status="error", error=str(e), stage="处理失败")

    workers.submit(work)
    return job.copy()


def _normalize_cloth(val):
    c = str(val or "auto").strip().lower()
    return c if c in CLOTH_COLORS else "auto"


def create(b):
    start, end, limit = number(b["start_sec"]), number(b["end_sec"]), number(b.get("max_minutes", 20))
    require(
        0 < limit <= 30 and 5 <= end - start <= min(1800, 60 * limit),
        f"截取时长至少 5 秒，当前上限 {min(limit, 30):g} 分钟，最多 30 分钟",
    )
    m = probe(source(b["source_path"]))
    require(0 <= start and end <= m["duration_sec"] + 0.01, "请在视频时长内截取")
    mode = get_mode(b.get("game_mode", "9ball"))["id"]
    cloth = _normalize_cloth(b.get("cloth_color", "auto"))
    sid = uuid.uuid4().hex[:16]
    url = "/sessions/" + sid + "/"
    date = re.match(r"(\d{4})(\d\d)(\d\d)", m["filename"])
    s = dict(
        id=sid,
        title=str(b.get("title") or m["filename"])[:120],
        rack=str(b.get("rack_label") or "第 1 局")[:40],
        date=".".join(date.groups()) if date else datetime.now().strftime("%Y.%m.%d"),
        game_mode=mode,
        cloth_color=cloth,
        source_path=m["path"],
        audio=m["audio"],
        clip_start_sec=start,
        clip_end_sec=end,
        duration_sec=round(end - start, 6),
        max_minutes=limit,
        dataUrl=url + "analysis_data.json",
        videoUrl=url + "shots_compact.mp4",
        annotationsUrl="/api/sessions/" + sid + "/annotations",
        clip=url + "clip.mp4",
        calib_frame=url + "calib_frame.jpg",
    )
    (STORE / sid).mkdir(parents=True, exist_ok=True)
    return start_job(s, True)


def validate_segments(items, duration):
    require(isinstance(items, list) and len(items) <= 1000, "杆数过多")
    seen = set()
    out = []
    for i, a in enumerate(items, 1):
        lo, hi = number(a["start_sec"]), number(a["end_sec"])
        require(0 <= lo < hi <= duration + 0.0001 and hi - lo >= 0.2, "请检查入点和出点，每段至少 0.2 秒")
        strike = min(hi, max(lo, number(a.get("strike_sec", lo))))
        rest = min(hi, max(strike, number(a.get("rest_sec", hi))))
        ident = a.get("id", i)
        require(type(ident) == int and ident > 0 and ident not in seen, "每杆编号须唯一")
        seen.add(ident)
        out.append(
            dict(
                id=ident,
                start_sec=lo,
                end_sec=hi,
                strike_sec=strike,
                rest_sec=rest,
                enabled=bool(a.get("enabled", True)),
                label=str(a.get("label", f"第 {i} 杆"))[:60],
                camera="side" if a.get("camera") == "side" else "overhead",
                thumb=str(a.get("thumb", "")),
            )
        )
    return sorted(out, key=lambda a: a["start_sec"])


def annotations(s, b):
    sid = s["id"]
    is_builtin = sid in BUILTINS
    if is_builtin:
        fname = "user_annotations.json" if sid == "demo" else f"user_annotations_{sid}.json"
        p = WEB / "data" / fname
    else:
        p = STORE / sid / "annotations.json"
    default_cue = get_mode(s.get("game_mode", "9ball"))["default_cue"]
    data = read(p, dict(session_id=sid, updated_at=None, shots={}))
    for a in data["shots"].values():
        a.setdefault("cue_type", default_cue)
    if b is not None:
        require(s["status"] == "ready", "分析完成后才能保存标注")
        now = datetime.now().isoformat(timespec="seconds")
        shots_path = WEB / s["dataUrl"] if is_builtin else STORE / sid / "analysis_data.json"
        shots = read(shots_path)["shots"]
        count = len(shots)
        if "apply_cue_all" in b:
            cue = b["apply_cue_all"]
            require(cue in ("big", "small"), "球杆类型无效")
            for shot in shots:
                ai = shot["english_inference"]
                a = data["shots"].setdefault(
                    str(shot["id"]),
                    dict(
                        tip_x=ai["tip_x"],
                        tip_y=ai["tip_y"],
                        speed=shot["speed"],
                        stroke_label=ai["stroke_label"],
                        note="",
                        cue_only=True,
                    ),
                )
                a.update(cue_type=cue, saved_at=now)
        else:
            require(isinstance(b.get("shots"), dict))
        for k, a in b.get("shots", {}).items():
            require(k.isdecimal() and 1 <= int(k) <= count, "杆号无效")
            x, y, v = (number(a[key]) for key in ("tip_x", "tip_y", "speed"))
            require(math.hypot(x, y) <= 0.650001 and 0.3 <= v <= 12, "打点或力度超出范围")
            cue = a.get("cue_type", data["shots"].get(str(int(k)), {}).get("cue_type", default_cue))
            require(cue in ("big", "small"), "球杆类型无效")
            data["shots"][str(int(k))] = dict(
                cue_type=cue,
                tip_x=x,
                tip_y=y,
                speed=v,
                stroke_label=str(a.get("stroke_label", ""))[:80],
                note=str(a.get("note", ""))[:2000],
                saved_at=now,
            )
        data["updated_at"] = now
        write(p, data)
    return data


def _source_dirs():
    dirs = [INPUT_DIR]
    env_dir = os.environ.get("CUE_TRACK_INPUT_DIR", "").strip()
    if env_dir:
        extra = Path(env_dir).expanduser()
        if extra.is_dir():
            dirs.append(extra)
    return dirs


def _builtin_sessions():
    out = [DEFAULT]
    for bid in ("demo_8ball", "demo_snooker"):
        item = BUILTINS[bid]
        if (WEB / item["dataUrl"]).is_file():
            out.append(item)
    return out


def api(method, path, b):
    if method == "GET" and path == "/api/health":
        ff = shutil.which("ffmpeg")
        fp = shutil.which("ffprobe")
        return dict(
            ok=bool(ff and fp),
            ffmpeg=ff is not None,
            ffprobe=fp is not None,
            input_dir=str(INPUT_DIR),
            video_exts=sorted(VIDEO_EXTS),
            modes=[dict(id=m["id"], label=m["label"], default_cue=m["default_cue"]) for m in GAME_MODES.values()],
        )
    if method == "GET" and path == "/api/sources":
        result = []
        seen_paths = set()
        for base in _source_dirs():
            for p in sorted(base.iterdir()):
                if not p.is_file() or p.suffix.lower() not in VIDEO_EXTS:
                    continue
                resolved = str(p.resolve())
                if resolved in seen_paths:
                    continue
                seen_paths.add(resolved)
                try:
                    result.append(probe(p.resolve()))
                except (ValueError, OSError, KeyError, subprocess.SubprocessError, ZeroDivisionError):
                    continue
        return result
    if method == "POST" and path == "/api/sources/probe":
        return probe(source(b.get("path", b.get("source_path"))))
    if method == "POST" and path == "/api/sessions/clip":
        return create(b)
    with lock:
        if method == "GET" and path == "/api/sessions":
            return _builtin_sessions() + [
                session(p.parent.name)
                for p in sorted(STORE.glob("*/session.json"), key=lambda p: -p.stat().st_mtime)
                if re.fullmatch("[a-f0-9]{16}", p.parent.name)
            ]
        if method == "GET" and path.startswith("/api/jobs/") and path[10:] in jobs:
            return jobs[path[10:]].copy()
        match = re.fullmatch(r"/api/sessions/([a-z0-9_]+)(?:/(draft|analyze|annotations))?", path)
        if not match:
            raise FileNotFoundError
        sid, action = match.groups()
        s = session(sid)
        folder = STORE / sid
        if action == "annotations" and method in ("GET", "PUT"):
            return annotations(s, b if method == "PUT" else None)
        require(sid not in BUILTINS, "内置演示不可删除或剪辑")
        require(s["status"] != "analyzing", "正在处理，请稍后再试")
        if method == "DELETE" and not action:
            shutil.rmtree(folder)
            return dict(deleted=sid)
        if action == "draft" and method in ("GET", "PUT"):
            segments = read(folder / "segments.json", [])
            if method == "PUT":
                segments = validate_segments(b.get("segments", segments), s["duration_sec"])
                s["corners"] = pipeline.validate_corners(b.get("corners", s["corners"]), s)
                cuts = b.get("cuts", s.get("cuts", []))
                require(isinstance(cuts, list) and len(cuts) <= 500, "删除区间过多")
                for c in cuts:
                    require(0 <= number(c["start_sec"]) < number(c["end_sec"]) <= s["duration_sec"] + 0.0001, "删除区间无效")
                updates = dict(cuts=cuts, status="draft")
                if "game_mode" in b:
                    updates["game_mode"] = get_mode(b["game_mode"])["id"]
                if "cloth_color" in b:
                    cc = _normalize_cloth(b["cloth_color"])
                    updates["cloth_color"] = cc
                    if cc in ("green", "blue", "gray"):
                        updates["clothColor"] = cc
                s.update(**updates)
                write(folder / "segments.json", segments)
                write(folder / "session.json", s)
            return dict(s, session=s, segments=segments)
        if action == "analyze" and method == "POST":
            require(pipeline.plan(folder, s), "请保留至少一杆，检查删除区间")
            return start_job(s)
        raise FileNotFoundError


def ranges(value, size):
    if not value or not value.startswith("bytes="):
        return None
    parts = value[6:].split(",")
    if len(parts) > 32:
        return []
    result = []
    for part in parts:
        m = re.fullmatch(r"(\d*)-(\d*)", part.strip())
        if not m or not any(m.groups()):
            return []
        a, b = m.groups()
        lo = int(a) if a else max(0, size - int(b))
        hi = min(size - 1, int(b)) if a and b else size - 1
        if lo <= hi:
            result.append((lo, hi))
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        if os.environ.get("CUE_TRACK_QUIET") == "1":
            return
        super().log_message(format, *args)

    def reply(self, status, data):
        raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def handle_upload(self, url):
        qs = parse_qs(url.query)
        raw_name = (qs.get("filename") or [self.headers.get("X-Filename", "")])[0]
        safe_name = _safe_filename(raw_name)
        size = int(self.headers.get("Content-Length", "0") or 0)
        require(0 < size <= MAX_UPLOAD_BYTES, f"视频大小无效或超过 {MAX_UPLOAD_BYTES // (1024**3)} GB 上限")
        INPUT_DIR.mkdir(parents=True, exist_ok=True)
        dest = INPUT_DIR / safe_name
        if dest.exists():
            stem, ext = dest.stem, dest.suffix
            dest = INPUT_DIR / f"{stem}_{uuid.uuid4().hex[:6]}{ext}"
        tmp = dest.with_name(f".upload_{uuid.uuid4().hex}.tmp")
        remaining = size
        try:
            with tmp.open("wb") as out:
                while remaining > 0:
                    chunk = self.rfile.read(min(remaining, 256 * 1024))
                    if not chunk:
                        raise ValueError("上传中断，请重试")
                    out.write(chunk)
                    remaining -= len(chunk)
            tmp.replace(dest)
            info = probe(dest)
            return self.reply(200, info)
        except Exception:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
            raise

    def media(self, p):
        if not p.is_file():
            raise FileNotFoundError
        mime = (
            {
                ".js": "text/javascript",
                ".mjs": "text/javascript",
                ".mp4": "video/mp4",
                ".m4v": "video/mp4",
                ".mov": "video/quicktime",
                ".webm": "video/webm",
                ".mkv": "video/x-matroska",
                ".avi": "video/x-msvideo",
                ".ts": "video/mp2t",
                ".flv": "video/x-flv",
                ".glb": "model/gltf-binary",
            }.get(p.suffix.lower())
            or mimetypes.guess_type(str(p))[0]
            or "application/octet-stream"
        )
        with p.open("rb") as f:
            st = os.fstat(f.fileno())
            n = st.st_size
            tag = f'"{n}-{st.st_mtime_ns}"'
            parts = ranges(self.headers.get("Range"), n) if self.headers.get("If-Range", tag) == tag else None
            self.send_response(416 if parts == [] else 206 if parts else 200)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("ETag", tag)
            self.send_header("Cache-Control", "no-cache")
            if parts == []:
                self.send_header("Content-Range", f"bytes */{n}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            multi = parts and len(parts) > 1
            boundary = uuid.uuid4().hex

            def head(a, b):
                return f"--{boundary}\r\nContent-Type: {mime}\r\nContent-Range: bytes {a}-{b}/{n}\r\n\r\n".encode()

            tail = f"--{boundary}--\r\n".encode()
            if multi:
                headers = [head(a, b) for a, b in parts]
                mime = "multipart/byteranges; boundary=" + boundary
                length = sum(len(h) + b - a + 3 for h, (a, b) in zip(headers, parts)) + len(tail)
            elif parts:
                a, b = parts[0]
                self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
                length = b - a + 1
            else:
                length = n
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(length))
            self.end_headers()
            if self.command == "HEAD":
                return
            for i, (a, b) in enumerate(parts or [(0, n - 1)]):
                if multi:
                    self.wfile.write(headers[i])
                f.seek(a)
                left = b - a + 1
                while left:
                    buf = f.read(min(left, 256 * 1024))
                    if not buf:
                        return
                    self.wfile.write(buf)
                    left -= len(buf)
                if multi:
                    self.wfile.write(b"\r\n")
            if multi:
                self.wfile.write(tail)

    def handle_request(self):
        host = self.headers.get("Host", "")
        allowed = (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")
        if (
            host not in allowed
            or self.headers.get("Origin", "http://" + host) != "http://" + host
            or self.headers.get("Sec-Fetch-Site") == "cross-site"
        ):
            return self.reply(403, dict(error="仅限本地访问"))
        try:
            url = urlsplit(self.path)
            path = unquote(url.path)
            get = self.command in ("GET", "HEAD")
            if get and path == "/api/video-stream":
                return self.media(source(parse_qs(url.query).get("path", [""])[0]))
            if self.command == "POST" and path == "/api/sources/upload":
                return self.handle_upload(url)
            if path.startswith("/api/"):
                size = int(self.headers.get("Content-Length", 0))
                require(0 <= size <= 2000000, "请求过大")
                body = json.loads(self.rfile.read(size)) if size else {}
                require(isinstance(body, dict))
                return self.reply(200, api("GET" if get else self.command, path, body))
            if not get or "\\" in path or ":" in path:
                raise FileNotFoundError
            base = STORE if path.startswith("/sessions/") else WEB
            rel = path[10:] if base == STORE else path.lstrip("/") or "index.html"
            p = (base / rel).resolve()
            if not p.is_relative_to(base.resolve()):
                raise FileNotFoundError
            self.media(p)
        except ConnectionError:
            pass
        except FileNotFoundError:
            self.reply(404, dict(error="文件、任务或比赛不存在"))
        except (KeyError, ValueError, TypeError, IndexError, AttributeError, OverflowError, ZeroDivisionError) as e:
            self.reply(400, dict(error=str(e) if type(e) == ValueError else "请检查请求参数"))
        except Exception as e:
            self.reply(500, dict(error="处理失败：" + str(e)))

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = handle_request


def open_studio(url):
    if sys.platform == "win32":
        browser = next(
            (
                Path(p)
                for p in (
                    shutil.which("chrome"),
                    shutil.which("msedge"),
                    os.path.join(os.environ.get("ProgramFiles", ""), "Google", "Chrome", "Application", "chrome.exe"),
                    os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft", "Edge", "Application", "msedge.exe"),
                )
                if p and Path(p).is_file()
            ),
            None,
        )
        if browser is not None:
            profile = WORK / "studio_browser"
            preferences = profile / "Default/Preferences"
            preferences.parent.mkdir(parents=True, exist_ok=True)
            exports = ROOT / "exports"
            exports.mkdir(exist_ok=True)
            if not preferences.exists():
                write(preferences, dict(download=dict(default_directory=str(exports), prompt_for_download=False)))
            subprocess.Popen(
                [
                    str(browser),
                    "--user-data-dir=" + str(profile),
                    "--disk-cache-dir=" + str(WORK / "studio_cache"),
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-crash-reporter",
                    "--disable-breakpad",
                    "--disable-background-networking",
                    url,
                ]
            )
            return
    webbrowser.open(url)


def create_server(host="127.0.0.1", port=8765):
    _init_runtime_dirs()
    global metadata
    metadata = read(CACHE, {})
    if port == 0:
        return ThreadingHTTPServer((host, 0), Handler)
    for candidate in range(port, port + 100):
        try:
            return ThreadingHTTPServer((host, candidate), Handler)
        except OSError:
            continue
    raise SystemExit("没有可用的本地端口")


def main(argv=None):
    parser = argparse.ArgumentParser(description="CUE-TRACK-3D local tracking & 3D studio server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Starting port (default: 8765)")
    parser.add_argument("--no-browser", "--test", dest="no_browser", action="store_true", help="Do not auto-open browser")
    args = parser.parse_args(argv)

    os.chdir(ROOT)
    server = create_server(args.host, args.port)
    for p in STORE.glob("*/session.json"):
        if not re.fullmatch("[a-f0-9]{16}", p.parent.name):
            continue
        s = read(p)
        if s.get("status") == "analyzing" and s.get("job_id") not in jobs:
            s.update(status="error", error="上次任务中断，请重新处理")
            write(p, s)
    url = f"http://{args.host}:{server.server_port}/"
    print("CUE-TRACK-3D Local server:", url, flush=True)
    if not args.no_browser:
        open_studio(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        workers.shutdown()


if __name__ == "__main__":
    main()
