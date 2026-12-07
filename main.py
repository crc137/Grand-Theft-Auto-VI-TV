import json
import re
import subprocess
import time
import urllib.parse
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
CACHE_FILE = BASE_DIR / "durations.json"
LIST_FILE = BASE_DIR / "clips.txt"
CDN_BASE = "https://cdn.coonlink.com/cloud/Grand-Theft-Auto-VI-TV/"
USE_AUTOINDEX = False
START_TIME = time.time()
UA = {"User-Agent": "Mozilla/5.0"}

def list_remote_names() -> list[str]:
    if USE_AUTOINDEX:
        req = urllib.request.Request(CDN_BASE, headers=UA)
        html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore")
        names = re.findall(r'href="([^"?#/][^"]*?\.mp4)"', html, flags=re.I)
        return sorted({urllib.parse.unquote(n) for n in names})
    if LIST_FILE.exists():
        return sorted(
            l.strip() for l in LIST_FILE.read_text(encoding="utf-8").splitlines()
            if l.strip().lower().endswith(".mp4")
        )
    return []

def probe_duration(url: str) -> float:
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error",
             "-user_agent", UA["User-Agent"],
             "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", url],
            stderr=subprocess.DEVNULL, text=True, timeout=30,
        ).strip()
        val = float(out)
        return val if val > 0.1 else 5.0
    except Exception:
        return 5.0

def build_tracks() -> list[dict]:
    cache: dict[str, dict] = {}
    if CACHE_FILE.exists():
        try:
            cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    tracks: list[dict] = []
    updated = False

    for name in list_remote_names():
        url = CDN_BASE + urllib.parse.quote(name)
        cached = cache.get(name)
        if cached:
            duration = float(cached["duration"])
        else:
            duration = probe_duration(url)
            cache[name] = {"duration": duration}
            updated = True
        tracks.append({"name": name, "url": url, "duration": duration})

    if updated:
        CACHE_FILE.write_text(json.dumps(cache, indent=2), encoding="utf-8")
    return tracks

def get_live_state(tracks: list[dict]) -> dict:
    if not tracks:
        return {"tracks": [], "index": -1, "offset": 0.0, "server_time": time.time()}

    total_loop = sum(t["duration"] for t in tracks)
    elapsed = (time.time() - START_TIME) % total_loop

    acc = 0.0
    for idx, t in enumerate(tracks):
        if acc + t["duration"] > elapsed:
            return {"tracks": tracks, "index": idx,
                    "offset": round(elapsed - acc, 3), "server_time": time.time()}
        acc += t["duration"]
    return {"tracks": tracks, "index": 0, "offset": 0.0, "server_time": time.time()}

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
    print("Scanning remote video durations...")
    tracks = build_tracks()
    TVHandler.tracks = tracks
    print(f"Loaded {len(tracks)} clips into synchronized loop.")

    handler = partial(TVHandler, directory=str(BASE_DIR))
    server = ReusableThreadingHTTPServer(("0.0.0.0", 0), handler)
    print(f"TV running at http://127.0.0.1:{server.server_address[1]}")
    server.serve_forever()
