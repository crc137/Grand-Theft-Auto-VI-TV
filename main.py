import json
import urllib.parse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VIDEO_DIR = BASE_DIR / "mp4_out"
PORT = 3000

class TVHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/playlist":
            files = sorted(
                p.name
                for p in VIDEO_DIR.glob("*.mp4")
                if p.is_file() and p.stat().st_size > 0
            )
            payload = [
                {
                    "name": name,
                    "url": "/mp4_out/" + urllib.parse.quote(name),
                }
                for name in files
            ]
            data = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        super().do_GET()

class ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

if __name__ == "__main__":
    VIDEO_DIR.mkdir(exist_ok=True)
    handler = partial(TVHandler, directory=str(BASE_DIR))
    server = ReusableThreadingHTTPServer(("127.0.0.1", 0), handler)
    actual_port = server.server_address[1]
    print(f"TV Broadcast running at http://127.0.0.1:{actual_port}")
    server.serve_forever()
