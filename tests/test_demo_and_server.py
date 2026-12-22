"""Integration tests for generated demo data and the local HTTP server."""
import json
import os
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from cue_track import serve
from cue_track.forensic.qa_gates import check_clear_line, check_no_penetration, check_shot_closure

ROOT = Path(__file__).resolve().parents[1]


class TestDemoAndServer(unittest.TestCase):
    def test_demo_analysis_invariants(self):
        path = ROOT / "web" / "data" / "demo_analysis.json"
        self.assertTrue(path.is_file(), "Run python -m cue_track.demo_generator first")
        data = json.loads(path.read_text("utf8"))
        self.assertEqual(len(data["shots"]), 4)
        self.assertEqual(data["table"], [2540.0, 1270.0])
        self.assertTrue(data["demo"])
        for i, shot in enumerate(data["shots"]):
            ok, rep = check_no_penetration(shot["tracks"], radius_mm=data["radius"], tol_mm=0.1)
            self.assertTrue(ok, f"Shot {shot['id']} failed penetration: {rep}")
            cue_xy = shot["tracks"]["0"][0][:2]
            tgt_xy = shot["tracks"][str(shot["target"])][0][:2]
            others = {k: v[0][:2] for k, v in shot["tracks"].items() if k not in ("0", str(shot["target"])) and v[0]}
            self.assertTrue(check_clear_line(cue_xy, tgt_xy, others, radius_mm=data["radius"])[0])
            if i > 0:
                self.assertTrue(check_shot_closure(data["shots"][i - 1]["tracks"], shot["tracks"], tol_mm=0.01)[0])

    def test_server_endpoints(self):
        os.environ["CUE_TRACK_QUIET"] = "1"
        server = serve.create_server("127.0.0.1", 0)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            # 1. Core static & API endpoints return 200
            for url in ("/", "/api/sessions", "/data/demo_analysis.json", "/api/sessions/demo/annotations", "/assets/models/table.glb"):
                with urlopen(base + url, timeout=5) as resp:
                    self.assertEqual(resp.status, 200, url)
                    payload = resp.read()
                    self.assertGreater(len(payload), 0)
                    if url == "/api/sessions":
                        sessions = json.loads(payload)
                        self.assertEqual(sessions[0]["id"], "demo")
                        self.assertIsNone(sessions[0]["videoUrl"])

            # 2. Invalid annotation radius rejected with 400
            bad_req = Request(
                base + "/api/sessions/demo/annotations",
                data=json.dumps({"shots": {"1": {"tip_x": 0.9, "tip_y": 0.0, "speed": 2.0}}}).encode(),
                headers={"Content-Type": "application/json", "Origin": base},
                method="PUT",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 400)

            # 3. Cross-site Origin rejected with 403
            evil_req = Request(base + "/api/sessions", headers={"Origin": "https://evil.example"})
            with self.assertRaises(HTTPError) as ctx:
                urlopen(evil_req, timeout=5)
            self.assertEqual(ctx.exception.code, 403)

            # 4. Unknown asset returns 404
            with self.assertRaises(HTTPError) as ctx:
                urlopen(base + "/does-not-exist.txt", timeout=5)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
