import json
import time
import urllib.parse
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CACHE_FILE = BASE_DIR / "durations.json"
CDN_BASE = "https://cdn.coonlink.com/cloud/Grand-Theft-Auto-VI-TV/"
HLS_BASE = CDN_BASE + "hls/"
MANIFEST_URLS = [CDN_BASE + "durations.json", HLS_BASE + "durations.json"]
UA = {"User-Agent": "Mozilla/5.0"}

def load_manifest() -> dict:
    for url in MANIFEST_URLS:
        try:
            req = urllib.request.Request(url, headers=UA)
            raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
            data = json.loads(raw)
            if isinstance(data, dict) and data:
                CACHE_FILE.write_text(raw, encoding="utf-8")
                return data
        except Exception as e:
            print("Manifest failed:", url, e)

    try:
        data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}

def build_tracks() -> list[dict]:
    manifest = load_manifest()
    tracks: list[dict] = []
    for name in sorted(manifest):
        try:
            duration = float(manifest[name].get("duration", 5.0))
        except Exception:
            duration = 5.0
        if duration < 0.1:
            duration = 5.0

        stem = name.rsplit(".", 1)[0]
        tracks.append({"name": name,"url": HLS_BASE + urllib.parse.quote(stem) + "/index.m3u8","mp4": CDN_BASE + urllib.parse.quote(name),"duration": duration})
    return tracks

def get_live_state(tracks: list[dict]) -> dict:
    now = time.time()
    if not tracks:
        return {"tracks": [], "index": -1, "offset": 0.0, "server_time": now}

    total_loop = sum(t["duration"] for t in tracks)
    elapsed = now % total_loop

    acc = 0.0
    for idx, t in enumerate(tracks):
        if acc + t["duration"] > elapsed:
            return {"tracks": tracks, "index": idx,"offset": round(elapsed - acc, 3), "server_time": now}
        acc += t["duration"]
    return {"tracks": tracks, "index": 0, "offset": 0.0, "server_time": now}

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

class TVHandler(SimpleHTTPRequestHandler):
    tracks: list[dict] = []

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/now":
            data = json.dumps(get_live_state(self.tracks)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def log_message(self, format, *args):
        pass
        
if __name__ == "__main__":
    print("Loading clip manifest...")
    tracks = build_tracks()
    TVHandler.tracks = tracks
    print(f"Loaded {len(tracks)} clips into synchronized loop.")

    PORT = 3000
    handler = partial(TVHandler, directory=str(BASE_DIR))
    server = ReusableThreadingHTTPServer(("0.0.0.0", PORT), handler)
    print(f"TV running at http://127.0.0.1:{PORT}")
    server.serve_forever()
