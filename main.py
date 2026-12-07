import json
import subprocess
import time
import urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VIDEO_DIR = BASE_DIR / "mp4_out"
CACHE_FILE = BASE_DIR / "durations.json"
START_TIME = time.time()

def probe_duration(path: Path) -> float:
    try:
        out = subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","default=noprint_wrappers=1:nokey=1",str(path),],stderr=subprocess.DEVNULL,text=True,timeout=10).strip()
        val = float(out)
        return val if val > 0.1 else 5.0
    except Exception:
        return 5.0

def build_tracks() -> list[dict]:
    VIDEO_DIR.mkdir(exist_ok=True)
    cache: dict[str, dict] = {}
    if CACHE_FILE.exists():
        try:
            cache = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except Exception:
            cache = {}

    tracks: list[dict] = []
    updated = False

    for p in sorted(VIDEO_DIR.glob("*.mp4")):
        if not p.is_file():
            continue
        stat = p.stat()
        if stat.st_size == 0:
            continue

        cached = cache.get(p.name)
        if cached and cached.get("size") == stat.st_size and cached.get("mtime") == stat.st_mtime:
            duration = float(cached["duration"])
        else:
            duration = probe_duration(p)
            cache[p.name] = {"size": stat.st_size,"mtime": stat.st_mtime,"duration": duration}
            updated = True

        tracks.append({"name": p.name,"url": "/archive/" + urllib.parse.quote(p.name),"duration": duration})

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
            return {"tracks": tracks,"index": idx,"offset": round(elapsed - acc, 3),"server_time": time.time()}
        acc += t["duration"]

    return {"tracks": tracks,"index": 0,"offset": 0.0,"server_time": time.time()}

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

class TVHandler(SimpleHTTPRequestHandler):
    tracks: list[dict] = []

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/now":
            payload = get_live_state(self.tracks)
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        super().do_GET()

    def log_message(self, format, *args):
        pass

if __name__ == "__main__":
    print("Scanning video durations...")
    tracks = build_tracks()
    TVHandler.tracks = tracks
    print(f"Loaded {len(tracks)} clips into synchronized loop.")

    handler = partial(TVHandler, directory=str(BASE_DIR))
    server = ReusableThreadingHTTPServer(("0.0.0.0", 0), handler)
    port = server.server_address[1]
    print(f"TV running at http://127.0.0.1:{port}")
    server.serve_forever()
