#!/usr/bin/env python3
"""
Human <-> AI Agent Collaboration Canvas Server for Draw.io

Features:
- Works on BOTH existing `.drawio` files AND brand-new `.drawio` files
  (auto-creates a clean `.drawio` XML skeleton if the target path does not exist).
- If a server is already running on `--port`, invoking `server.py --file <path>`
  automatically retargets the running server to `<path>` via `POST /api/switch-file`
  and pushes the switch live to any open browser tab via SSE!
- Serves the full offline Draw.io static webapp directly out of the installed
  Draw.io desktop app's `app.asar` (macOS/Linux/Windows) with automatic fallback.
- Injects `agent-collab-plugin.js` into `js/PostConfig.js` for live selection,
  mouse coordinates, and comment badge overlays (`mxCellOverlay`).
- Auto-saves every human stroke to disk and watches disk for AI Agent edits.
- Continuously updates `.drawio-live-state.json` next to the active diagram file.
"""

import argparse
import datetime
import hashlib
import http.server
import json
import mimetypes
import os
import queue
import socket
import socketserver
import struct
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLUGIN_JS_FILE = HERE / "agent-collab-plugin.js"
WRAPPER_HTML_FILE = HERE / "index.html"

EMPTY_DRAWIO_TEMPLATE = """<mxfile host="drawio-collab">
  <diagram name="Page-1" id="page-1">
    <mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1169" pageHeight="827" math="0" shadow="0">
      <root>
        <mxCell id="0" />
        <mxCell id="1" parent="0" />
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
"""


def find_asar_path() -> Path:
    candidates = [
        Path("/Applications/draw.io.app/Contents/Resources/app.asar"),
        Path.home() / "Applications/draw.io.app/Contents/Resources/app.asar",
        Path("/opt/drawio/resources/app.asar"),
        Path("/usr/lib/drawio/resources/app.asar"),
        Path("C:/Program Files/draw.io/resources/app.asar"),
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[0]


class AsarDrawioReader:
    """Reads static files from Draw.io's app.asar bundle in memory."""

    def __init__(self, asar_path: Path):
        self.asar_path = asar_path
        self.lock = threading.Lock()
        with open(self.asar_path, "rb") as f:
            data = f.read(16)
            header_data_size = struct.unpack("<I", data[4:8])[0]
            header_size = struct.unpack("<I", data[12:16])[0]
            header_json = f.read(header_size).decode("utf-8").rstrip("\x00")
            self.header = json.loads(header_json)
            self.base_offset = 8 + header_data_size

        self.webapp_root = (
            self.header["files"]["drawio"]["files"]["src"]["files"]["main"]["files"]["webapp"]
        )

    def read_webapp_file(self, rel_path: str):
        parts = [p for p in rel_path.strip("/").split("/") if p]
        node = self.webapp_root
        for p in parts:
            files = node.get("files")
            if not files or p not in files:
                return None
            node = files[p]

        if "offset" not in node or "size" not in node:
            return None

        offset = self.base_offset + int(node["offset"])
        size = int(node["size"])
        with self.lock:
            with open(self.asar_path, "rb") as f:
                f.seek(offset)
                return f.read(size)


class CollabStateManager:
    def __init__(self, diagram_path: Path):
        self.lock = threading.Lock()
        self.sse_clients = []
        self.diagram_path = None
        self.state_path = None
        self.last_written_hash = ""
        self.state = {}
        self.switch_file(diagram_path, broadcast=False)

    def switch_file(self, diagram_path: Path, broadcast: bool = True):
        diagram_path = diagram_path.resolve()
        diagram_path.parent.mkdir(parents=True, exist_ok=True)
        if not diagram_path.exists() or diagram_path.stat().st_size == 0:
            diagram_path.write_text(EMPTY_DRAWIO_TEMPLATE, encoding="utf-8")

        state_path = diagram_path.parent / ".drawio-live-state.json"

        with self.lock:
            self.diagram_path = diagram_path
            self.state_path = state_path
            xml = self.diagram_path.read_text(encoding="utf-8")
            self.last_written_hash = self._compute_hash(xml)

            existing_comments = {}
            if self.state_path.exists():
                try:
                    existing = json.loads(self.state_path.read_text(encoding="utf-8"))
                    if existing.get("diagramFilePath") == str(self.diagram_path):
                        existing_comments = existing.get("commentsByCell", {})
                except Exception:
                    pass

            self.state = {
                "diagramFile": self.diagram_path.name,
                "diagramFilePath": str(self.diagram_path),
                "stateFilePath": str(self.state_path),
                "updatedAt": self._now_iso(),
                "selectedCells": [],
                "cursor": {"x": None, "y": None, "hoverCellId": None, "hoverCellLabel": None},
                "viewport": {},
                "commentsByCell": existing_comments,
            }
            self._persist_state()

            if broadcast:
                self.broadcast_sse(
                    {
                        "type": "file_changed",
                        "filename": self.diagram_path.name,
                        "xml": xml,
                        "commentsByCell": self.state["commentsByCell"],
                    }
                )

    def _now_iso(self):
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _compute_hash(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def read_diagram_xml(self) -> str:
        if not self.diagram_path.exists():
            return EMPTY_DRAWIO_TEMPLATE
        return self.diagram_path.read_text(encoding="utf-8")

    def save_diagram_xml_from_human(self, xml: str):
        with self.lock:
            h = self._compute_hash(xml)
            self.last_written_hash = h
            self.diagram_path.write_text(xml, encoding="utf-8")

    def update_live_telemetry(self, selected_cells, cursor, viewport):
        with self.lock:
            self.state["selectedCells"] = selected_cells
            self.state["cursor"] = cursor
            self.state["viewport"] = viewport
            self.state["updatedAt"] = self._now_iso()
            self._persist_state()

    def handle_comment_action(self, payload: dict):
        with self.lock:
            action = payload.get("action")
            cell_id = payload.get("cellId") or "__global__"
            comments_map = self.state.setdefault("commentsByCell", {})

            if action == "add":
                thread = comments_map.setdefault(
                    cell_id,
                    {"cellLabel": payload.get("cellLabel", cell_id), "comments": []},
                )
                thread["cellLabel"] = payload.get("cellLabel") or thread.get("cellLabel") or cell_id
                thread["comments"].append(
                    {
                        "id": f"c-{int(time.time() * 1000)}",
                        "author": payload.get("author", "User"),
                        "text": payload.get("text", ""),
                        "timestamp": datetime.datetime.now().strftime("%H:%M:%S"),
                        "resolved": False,
                    }
                )
            elif action == "resolve":
                if cell_id in comments_map:
                    del comments_map[cell_id]

            self.state["updatedAt"] = self._now_iso()
            self._persist_state()
            self.broadcast_sse(
                {
                    "type": "comments_changed",
                    "commentsByCell": self.state["commentsByCell"],
                }
            )
            return self.state["commentsByCell"]

    def _persist_state(self):
        try:
            self.state_path.write_text(
                json.dumps(self.state, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as e:
            print(f"[Warn] Could not persist live state: {e}", file=sys.stderr)

    def broadcast_sse(self, payload: dict):
        dead = []
        for q in list(self.sse_clients):
            try:
                q.put_nowait(payload)
            except Exception:
                dead.append(q)
        for q in dead:
            if q in self.sse_clients:
                self.sse_clients.remove(q)

    def watch_disk_loop(self):
        """Watches active .drawio file and .drawio-live-state.json for external/Agent edits."""
        last_state_mtime = 0
        while True:
            time.sleep(0.35)
            try:
                if self.diagram_path and self.diagram_path.exists():
                    current_xml = self.diagram_path.read_text(encoding="utf-8")
                    current_hash = self._compute_hash(current_xml)
                    with self.lock:
                        if current_hash != self.last_written_hash:
                            self.last_written_hash = current_hash
                            self.broadcast_sse(
                                {
                                    "type": "file_changed",
                                    "filename": self.diagram_path.name,
                                    "xml": current_xml,
                                    "commentsByCell": self.state.get("commentsByCell", {}),
                                }
                            )

                if self.state_path and self.state_path.exists():
                    mtime = self.state_path.stat().st_mtime
                    if mtime > last_state_mtime + 0.05:
                        last_state_mtime = mtime
                        disk_state = json.loads(self.state_path.read_text(encoding="utf-8"))
                        with self.lock:
                            if disk_state.get("commentsByCell") != self.state.get("commentsByCell"):
                                self.state["commentsByCell"] = disk_state.get("commentsByCell", {})
                                self.broadcast_sse(
                                    {
                                        "type": "comments_changed",
                                        "commentsByCell": self.state["commentsByCell"],
                                    }
                                )
            except Exception as e:
                print(f"[Watcher Error] {e}", file=sys.stderr)


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class CanvasRequestHandler(http.server.BaseHTTPRequestHandler):
    asar_reader: AsarDrawioReader = None
    collab_mgr: CollabStateManager = None

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, obj: dict, status: int = 200):
        payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            content = WRAPPER_HTML_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if path == "/api/diagram":
            xml = self.collab_mgr.read_diagram_xml()
            self._send_json(
                {
                    "filename": self.collab_mgr.diagram_path.name,
                    "filePath": str(self.collab_mgr.diagram_path),
                    "statePath": str(self.collab_mgr.state_path),
                    "xml": xml,
                    "commentsByCell": self.collab_mgr.state.get("commentsByCell", {}),
                }
            )
            return

        if path == "/api/state":
            self._send_json(self.collab_mgr.state)
            return

        if path == "/api/events":
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            q = queue.Queue()
            self.collab_mgr.sse_clients.append(q)
            try:
                while True:
                    try:
                        msg = q.get(timeout=15)
                        data = f"data: {json.dumps(msg)}\n\n".encode("utf-8")
                        self.wfile.write(data)
                        self.wfile.flush()
                    except queue.Empty:
                        self.wfile.write(b": keep-alive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                if q in self.collab_mgr.sse_clients:
                    self.collab_mgr.sse_clients.remove(q)
            return

        if path.startswith("/drawio/"):
            rel_path = path[len("/drawio/") :] or "index.html"

            if rel_path == "js/PostConfig.js":
                orig = self.asar_reader.read_webapp_file("js/PostConfig.js") or b""
                plugin_code = PLUGIN_JS_FILE.read_bytes()
                combined = orig + b"\n\n// --- Injected Agent Collaboration Plugin ---\n" + plugin_code
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(combined)))
                self.end_headers()
                self.wfile.write(combined)
                return

            data = self.asar_reader.read_webapp_file(rel_path)
            if data is None:
                self.send_response(404)
                self.end_headers()
                return

            mime, _ = mimetypes.guess_type(rel_path)
            if not mime:
                if rel_path.endswith(".js"):
                    mime = "application/javascript"
                elif rel_path.endswith(".css"):
                    mime = "text/css"
                elif rel_path.endswith(".svg"):
                    mime = "image/svg+xml"
                elif rel_path.endswith(".xml"):
                    mime = "application/xml"
                else:
                    mime = "application/octet-stream"

            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        try:
            data = json.loads(body)
        except Exception:
            data = {}

        if path == "/api/diagram":
            xml = data.get("xml", "")
            if xml:
                self.collab_mgr.save_diagram_xml_from_human(xml)
            self._send_json({"ok": True})
            return

        if path == "/api/state":
            self.collab_mgr.update_live_telemetry(
                data.get("selectedCells", []),
                data.get("cursor", {}),
                data.get("viewport", {}),
            )
            self._send_json({"ok": True})
            return

        if path == "/api/comments":
            comments = self.collab_mgr.handle_comment_action(data)
            self._send_json({"ok": True, "commentsByCell": comments})
            return

        if path == "/api/switch-file":
            new_file = data.get("file")
            if not new_file:
                self._send_json({"ok": False, "error": "Missing file parameter"}, status=400)
                return
            self.collab_mgr.switch_file(Path(new_file))
            self._send_json(
                {
                    "ok": True,
                    "diagramFilePath": str(self.collab_mgr.diagram_path),
                    "stateFilePath": str(self.collab_mgr.state_path),
                }
            )
            return

        self.send_response(404)
        self.end_headers()


def is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def retarget_running_server(port: int, diagram_path: Path) -> bool:
    url = f"http://127.0.0.1:{port}/api/switch-file"
    req = urllib.request.Request(
        url,
        data=json.dumps({"file": str(diagram_path)}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            res = json.loads(resp.read().decode("utf-8"))
            if res.get("ok"):
                print("============================================================")
                print(" Draw.io Collaboration Canvas already running — retargeted!")
                print(f" URL:        http://localhost:{port}")
                print(f" Diagram:    {res.get('diagramFilePath')}")
                print(f" Live State: {res.get('stateFilePath')}")
                print("============================================================")
                return True
    except Exception:
        pass
    return False


def main():
    parser = argparse.ArgumentParser(description="Draw.io Human-Agent Collaboration Canvas Server")
    parser.add_argument("--port", type=int, default=8765, help="Port to listen on (default: 8765)")
    parser.add_argument(
        "--file",
        type=str,
        required=False,
        default="diagram.drawio",
        help="Path to the .drawio file (existing or new) to collaborate on",
    )
    args = parser.parse_args()

    diagram_path = Path(args.file).resolve()

    # If server is already running on this port, retarget it seamlessly
    if is_port_in_use(args.port):
        if retarget_running_server(args.port, diagram_path):
            return

    asar_path = find_asar_path()
    if not asar_path.exists():
        print(f"ERROR: Could not find Draw.io app.asar at {asar_path}", file=sys.stderr)
        sys.exit(1)

    asar_reader = AsarDrawioReader(asar_path)
    collab_mgr = CollabStateManager(diagram_path)

    watcher = threading.Thread(target=collab_mgr.watch_disk_loop, daemon=True)
    watcher.start()

    CanvasRequestHandler.asar_reader = asar_reader
    CanvasRequestHandler.collab_mgr = collab_mgr

    server = ThreadedHTTPServer(("127.0.0.1", args.port), CanvasRequestHandler)
    print("============================================================")
    print(" Draw.io Human <-> AI Collaboration Canvas running!")
    print(f" URL:        http://localhost:{args.port}")
    print(f" Diagram:    {collab_mgr.diagram_path}")
    print(f" Live State: {collab_mgr.state_path}")
    print("============================================================")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
