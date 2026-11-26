---
name: drawio-canvas
description: >-
  Live bidirectional Human-Agent collaboration canvas for Draw.io (.drawio) diagrams.
  Activate whenever the user says to fire up, open, start, or collaborate on a Draw.io
  diagram (whether an existing .drawio file or a brand-new diagram), asks what they
  currently have selected or hovered on the canvas, or exchanges pinned cell comments.
---

# Draw.io Live Collaboration Canvas (`drawio-canvas`)

You have a live, bidirectional Draw.io browser canvas that lets you and the user co-edit `.drawio` diagrams in real time, see the user's exact selected shapes and mouse coordinates, and exchange pinned comment threads with visual badges directly on shapes.

**CRITICAL PRINCIPLE:** YOU (the agent) are responsible for launching or retargeting the canvas server automatically whenever the user asks to collaborate on an existing `.drawio` file or start a new one. Never tell the user to run `server.py` themselves.

---

## 1. Firing Up Collaboration (Existing or Brand-New `.drawio` File)

When the user asks to collaborate on an existing `.drawio` file OR start a new diagram (e.g., *"fire up collab on `architecture.drawio`"*, *"let's draw a new diagram together"*):

1. **Resolve the target `.drawio` file path:**
   - If the user named an existing file, resolve its absolute path.
   - If the user wants a **new diagram** (or named a file that doesn't exist yet), choose the appropriate `.drawio` path in the workspace (e.g., `/path/to/workspace/<name>.drawio`).
   - If the user asked for an initial architecture/diagram on the new file, you may either write the initial `<mxfile>` XML first or let `server.py` auto-create a clean blank `.drawio` file and then populate it.

2. **Launch (or automatically retarget) the background canvas server:**
   Run `server.py` located in this skill's `scripts/` directory (`<SKILL_DIR>/scripts/server.py`) as a background/daemon command:
   ```bash
   python3 "<SKILL_DIR>/scripts/server.py" --file "/absolute/path/to/target.drawio" --port 8765
   ```
   - **Smart behavior built into `server.py`:**
     - If `/absolute/path/to/target.drawio` does not exist yet, `server.py` automatically creates a valid blank `.drawio` XML skeleton on disk.
     - If the server is **already running** on port `8765`, running that command automatically calls `POST /api/switch-file` on the running server, switches it to the new file, and pushes the new diagram live to the user's open browser tab via SSE!
     - If the server is not running yet, start it in the background (in Antigravity: `IsDaemon: true`; in Claude Code: `run_in_background: true` or `nohup ... >/tmp/drawio-collab.log 2>&1 &`).

3. **Give the user the clickable canvas URL:**
   Tell the user the live canvas is ready at **[http://localhost:8765](http://localhost:8765)**.

---

## 2. Seeing What the User Selected, Pointed At, or Commented On

Whenever the user is viewing `http://localhost:8765` and says things like:
- *"What can you see?"* / *"Look at what I selected"*
- *"Break this box into two"* / *"Connect this to X"*
- *"Check my comment"* / *"Answer the note I pinned"*

**Immediately read `<diagram-directory>/.drawio-live-state.json`** (or run `curl -s http://localhost:8765/api/state`). It contains real-time telemetry streamed from the browser's `mxGraph` engine:

- `selectedCells`: Array of currently selected shapes/edges with:
  - `id`: Exact `mxCell` ID in the `.drawio` XML
  - `label` & `rawValue`: Text label
  - `geometry`: `{ x, y, width, height }`
  - `style`: Full Draw.io semicolon style string
  - `sourceId` / `targetId`: Connected vertices (if it's an edge)
- `cursor`: `{ x, y, hoverCellId, hoverCellLabel }` — exact canvas coordinates of the user's mouse cursor.
- `viewport`: `{ scale, translateX, translateY }` — current zoom level and pan offset.
- `commentsByCell`: Map of `{ "<cellId>": { "cellLabel": "...", "comments": [ { "id", "author", "text", "timestamp", "resolved" } ] } }`.

---

## 3. Co-Editing the Diagram & Replying to Pinned Comments

1. **Live Diagram Edits (Agent -> Browser Canvas):**
   - Simply edit the `.drawio` XML file on disk using your normal file-editing tool (`edit_file` / `write_file`).
   - Do **not** restart the server. The server's file watcher detects your edit within `350ms` and pushes a Server-Sent Event (`SSE`) that hot-reloads the user's Draw.io canvas in place.
   - And whenever the user draws, moves, or edits shapes in the browser, Draw.io's `autosave` immediately writes their changes back to the `.drawio` file on disk. Always read the `.drawio` file fresh before editing if the user has been drawing.

2. **Replying to or Pinning Comments on Shapes:**
   - Every thread in `commentsByCell` renders a clickable speech-bubble badge (`mxCellOverlay`) directly on the top-right corner of that shape on the Draw.io canvas, plus a thread card in the right-hand collaboration sidebar.
   - To add a comment or reply to the user's comment on a shape (`<CELL_ID>`), either edit `commentsByCell` inside `.drawio-live-state.json` directly OR call the server API:
     ```bash
     curl -s -X POST http://localhost:8765/api/comments \
       -H "Content-Type: application/json" \
       -d '{"action":"add","cellId":"<CELL_ID>","cellLabel":"<CELL_LABEL>","author":"Agent","text":"Your reply here"}'
     ```
   - The user's browser sidebar and canvas badge update immediately via SSE.
