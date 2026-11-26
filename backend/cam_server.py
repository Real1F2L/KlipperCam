#!/usr/bin/env python3
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend" / "dist"
PHOTOS = Path(os.getenv("KLIPPERCAM_PHOTOS", "/var/lib/klippercam/photos"))
PASSWORD = os.getenv("KLIPPERCAM_PASSWORD", "")
WIDTH, HEIGHT, FPS = (int(os.getenv(k, v)) for k, v in
                      (("KLIPPERCAM_WIDTH", "640"), ("KLIPPERCAM_HEIGHT", "480"),
                       ("KLIPPERCAM_FPS", "10")))
BOUNDARY = b"klippercam-frame"


class Camera:
    def __init__(self):
        self.lock = threading.Condition()
        self.frame, self.sequence, self.error = None, 0, "Camera starting"
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        binary = shutil.which("rpicam-vid") or shutil.which("libcamera-vid")
        if not binary:
            self.error = "Install rpicam-apps (or libcamera-apps) to use the camera"
            return
        command = [binary, "--timeout", "0", "--codec", "mjpeg", "--width", str(WIDTH),
                   "--height", str(HEIGHT), "--framerate", str(FPS), "--output", "-", "--nopreview"]
        while True:
            try:
                proc = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
                self.error = ""
                data = bytearray()
                while chunk := proc.stdout.read(8192):
                    data.extend(chunk)
                    while True:
                        start = data.find(b"\xff\xd8")
                        end = data.find(b"\xff\xd9", start + 2) if start >= 0 else -1
                        if start < 0:
                            data[:] = data[-1:] if data.endswith(b"\xff") else b""
                            break
                        if end < 0:
                            if start:
                                del data[:start]
                            break
                        frame = bytes(data[start:end + 2])
                        del data[:end + 2]
                        with self.lock:
                            self.frame, self.sequence = frame, self.sequence + 1
                            self.lock.notify_all()
                proc.wait()
                self.error = "Camera process stopped"
            except OSError as exc:
                self.error = str(exc)
            time.sleep(3)

    def latest(self):
        with self.lock:
            return self.frame, self.sequence

    def wait(self, sequence):
        with self.lock:
            self.lock.wait_for(lambda: self.sequence > sequence or not self.thread.is_alive(), timeout=15)
            return self.frame, self.sequence


camera = Camera()
sessions = {}
sessions_lock = threading.Lock()


def valid_session(handler):
    token = handler.cookies().get("klippercam", "")
    with sessions_lock:
        expiry = sessions.get(token, 0)
        if expiry <= time.time():
            sessions.pop(token, None)
            return False
        sessions[token] = time.time() + 43200
        return True


class Handler(http.server.BaseHTTPRequestHandler):
    server_version = "KlipperCam"

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def cookies(self):
        result = {}
        for item in self.headers.get("Cookie", "").split(";"):
            key, _, value = item.strip().partition("=")
            result[key] = value
        return result

    def json(self, data, status=200, headers=None):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def body_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if not 0 <= length <= 4096:
            raise ValueError("Request is too large")
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path == "/api/login":
            return self.json({"error": "Use POST to log in"}, 405)
        if path.startswith("/api/") and not valid_session(self):
            return self.json({"error": "Authentication required"}, 401)
        if path == "/api/status":
            return self.json({"camera": camera.latest()[0] is not None,
                              "error": camera.error, "width": WIDTH, "height": HEIGHT, "fps": FPS})
        if path == "/api/stream":
            return self.stream()
        if path == "/api/photos":
            PHOTOS.mkdir(parents=True, exist_ok=True)
            files = [{"name": p.name, "size": p.stat().st_size}
                     for p in sorted(PHOTOS.glob("*.jpg"), reverse=True) if p.is_file()]
            return self.json(files)
        if path.startswith("/api/photo/") or path.startswith("/api/download/"):
            download = path.startswith("/api/download/")
            name = path.split("/", 3)[-1]
            if not re.fullmatch(r"[A-Za-z0-9_.-]+\.jpg", name):
                return self.json({"error": "Invalid photo name"}, 400)
            photo = PHOTOS / name
            if not photo.is_file():
                return self.json({"error": "Photo not found"}, 404)
            return self.file(photo, "image/jpeg", "attachment" if download else "inline", name)
        if path.startswith("/api/"):
            return self.json({"error": "Not found"}, 404)
        target = (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
        if WEB.resolve() not in target.parents and target != WEB.resolve():
            return self.json({"error": "Not found"}, 404)
        if not target.is_file():
            return self.json({"error": "Build the frontend with npm run build"}, 404)
        return self.file(target, "text/html" if target.suffix == ".html" else
                         "text/javascript" if target.suffix == ".js" else
                         "text/css" if target.suffix == ".css" else "application/octet-stream")

    def stream(self):
        frame, sequence = camera.latest()
        if frame is None:
            return self.json({"error": camera.error or "Waiting for camera"}, 503)
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=klippercam-frame")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            while True:
                frame, sequence = camera.wait(sequence)
                if frame is None:
                    continue
                self.wfile.write(b"--" + BOUNDARY + b"\r\nContent-Type: image/jpeg\r\nContent-Length: " +
                                 str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/login":
            try:
                payload = self.body_json()
                password = payload.get("password", "") if isinstance(payload, dict) else ""
                if not isinstance(password, str) or not hmac.compare_digest(
                        hashlib.sha256(password.encode()).digest(), hashlib.sha256(PASSWORD.encode()).digest()):
                    return self.json({"error": "Incorrect password"}, 401)
            except (ValueError, json.JSONDecodeError):
                return self.json({"error": "Invalid request"}, 400)
            token = secrets.token_urlsafe(32)
            with sessions_lock:
                sessions[token] = time.time() + 43200
            return self.json({"ok": True}, headers={
                "Set-Cookie": f"klippercam={token}; Path=/; Max-Age=43200; HttpOnly; SameSite=Strict"
            })
        if not valid_session(self):
            return self.json({"error": "Authentication required"}, 401)
        if path == "/api/logout":
            with sessions_lock:
                sessions.pop(self.cookies().get("klippercam", ""), None)
            self.send_response(204)
            self.send_header("Set-Cookie", "klippercam=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict")
            self.end_headers()
            return
        if path == "/api/snapshot":
            frame, _ = camera.latest()
            if frame is None:
                return self.json({"error": camera.error or "Camera is not ready"}, 503)
            PHOTOS.mkdir(parents=True, exist_ok=True)
            name = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3) + ".jpg"
            (PHOTOS / name).write_bytes(frame)
            return self.json({"name": name})
        return self.json({"error": "Not found"}, 404)

    def file(self, path, content_type, disposition=None, name=None):
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(size))
        if disposition:
            self.send_header("Content-Disposition", f'{disposition}; filename="{name}"')
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with path.open("rb") as source:
            shutil.copyfileobj(source, self.wfile)


if __name__ == "__main__":
    if not PASSWORD:
        raise SystemExit("Set KLIPPERCAM_PASSWORD before starting KlipperCam")
    PHOTOS.mkdir(parents=True, exist_ok=True)
    server = http.server.ThreadingHTTPServer(("0.0.0.0", int(os.getenv("KLIPPERCAM_PORT", "8080"))), Handler)
    server.daemon_threads = True
    print(f"KlipperCam listening on port {server.server_port}")
    server.serve_forever()
