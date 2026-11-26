# Draw.io Human ↔ AI Agent Collaboration Canvas (`drawio-collab`)

A live, bidirectional collaboration canvas that lets humans and AI coding agents (**Claude Code**, **Antigravity / Gemini**, etc.) co-design and iterate on **Draw.io (`.drawio`)** diagrams together in real time inside the browser.

---

## ✨ What It Solves

Normally, working on `.drawio` diagrams with an AI agent is clunky:
- You have to keep the Draw.io desktop app open and manually save/reload on every change.
- The agent has no idea **which shape you are pointing at** or **currently have selected** unless you describe it in prose.
- There is no native cell-level comment thread with visual badges where you and the agent can exchange notes pinned to specific boxes.

`drawio-collab` bridges the full offline Draw.io editor with a lightweight Python server and an injected `mxGraph` plugin (`agent-collab-plugin.js`):

1. **Full Draw.io Editor in Your Browser (`http://localhost:8765`):**
   - Streams the offline Draw.io static webapp directly from your installed Draw.io desktop app's `app.asar` bundle in memory (**zero 70 MB file duplication**, 100% offline stencils & icons).
2. **Instant Bidirectional Sync (Zero Manual Save/Reload):**
   - Every stroke, drag, or edit you make in the browser auto-saves straight to your `.drawio` file on disk.
   - Whenever the AI agent edits the `.drawio` XML on disk, the server's file watcher pushes a Server-Sent Event (`SSE`) that **hot-reloads the canvas in place (`<350ms`)** without losing your zoom or viewport position.
3. **Live Selection & Mouse Cursor Telemetry (`.drawio-live-state.json`):**
   - Hooks directly into Draw.io's underlying `ui.editor.graph` (`mxGraph` engine) to stream your selected cell IDs, labels, `(x, y, width, height)` geometry, zoom level, and live cursor `(x, y)` coordinates to `.drawio-live-state.json`.
   - You can literally click a box and tell your agent: *"Break this box into three services"* or *"Connect this to the database"* — and the agent immediately sees what you have selected.
4. **Pinned Shape Comments & Visual Canvas Badges (`mxCellOverlay`):**
   - Select any box and leave a comment in the right-hand collaboration panel.
   - A clickable speech-bubble badge (`mxCellOverlay`) appears directly on the top-right corner of that shape on the Draw.io canvas.
   - Clicking any comment thread in the sidebar automatically pans, scrolls, and selects that shape on the canvas. Both you and the AI agent can reply to or resolve threads live.

---

## 🚀 Installation

This repository is packaged as a **dual-format plugin & skill** supporting both **Claude Code** and **Google Antigravity / Gemini**.

### Option 1: One-Line Local Install (Claude Code + Antigravity / Gemini)

```bash
git clone https://github.com/sque/drawio-collab.git
cd drawio-collab
./install.sh
```

This installs:
- **Antigravity / Gemini Plugin:** `~/.gemini/config/plugins/drawio-collab`
- **Claude Code Global Skill:** `~/.claude/skills/drawio-canvas`

### Option 2: Claude Code Plugin Marketplace

Inside Claude Code, add this repository as a marketplace and install the plugin:

```text
/plugin marketplace add sque/drawio-collab
/plugin install drawio-collab@drawio-collab-marketplace
```

---

## 💬 How to Use It (From Your AI Agent)

You never need to start the server manually. Once installed, just talk to your agent naturally:

- **Collaborate on an existing `.drawio` file:**
  > *"Fire up the Draw.io collaboration canvas on `architecture.drawio`."*
- **Start a brand-new `.drawio` diagram from scratch:**
  > *"Start a new Draw.io collab diagram at `system-design.drawio` and sketch a 3-tier architecture."*
- **Point, select, and comment:**
  >Click any shape in your browser at `http://localhost:8765` (or pin a comment to it) and ask:
  > *"What do I have selected right now? Answer the comment I pinned on it."*

---

## 🏗️ Repository Structure

```text
drawio-collab/
├── plugin.json                              # Antigravity / Gemini plugin manifest
├── .claude-plugin/
│   ├── plugin.json                          # Claude Code plugin manifest
│   └── marketplace.json                     # Claude Code marketplace catalog
├── assets/
│   └── logo.svg                             # Plugin icon
├── install.sh                               # Installer for Claude Code & Antigravity/Gemini
└── skills/
    └── drawio-canvas/
        ├── SKILL.md                         # Agent instructions for launching & collaborating
        └── scripts/
            ├── server.py                    # Zero-copy app.asar reader, SSE watcher & REST bridge
            ├── agent-collab-plugin.js       # Injected Draw.io mxGraph plugin (selection, cursor, badges)
            └── index.html                   # Split-screen collaboration UI & comment inspector
```

---

## 📋 Requirements

- **Python 3.8+** (uses only the Python standard library — zero `pip` dependencies!)
- **Draw.io Desktop App** installed in standard application paths:
  - macOS: `/Applications/draw.io.app` or `~/Applications/draw.io.app`
  - Linux: `/opt/drawio` or `/usr/lib/drawio`
  - Windows: `C:\Program Files\draw.io`

---

## 📄 License

MIT
