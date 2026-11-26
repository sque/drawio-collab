#!/usr/bin/env bash
set -euo pipefail

PLUGIN_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Installing drawio-collab plugin..."

# 1. Install into Antigravity / Gemini Global Plugins (~/.gemini/config/plugins/drawio-collab)
GEMINI_PLUGINS_DIR="${HOME}/.gemini/config/plugins"
mkdir -p "${GEMINI_PLUGINS_DIR}"
rm -rf "${GEMINI_PLUGINS_DIR}/drawio-collab"
cp -R "${PLUGIN_DIR}" "${GEMINI_PLUGINS_DIR}/drawio-collab"
echo "  ✓ Installed Antigravity/Gemini plugin -> ${GEMINI_PLUGINS_DIR}/drawio-collab"

# 2. Install into Claude Code Global Skills (~/.claude/skills/drawio-canvas)
CLAUDE_SKILLS_DIR="${HOME}/.claude/skills"
mkdir -p "${CLAUDE_SKILLS_DIR}"
rm -rf "${CLAUDE_SKILLS_DIR}/drawio-canvas"
cp -R "${PLUGIN_DIR}/skills/drawio-canvas" "${CLAUDE_SKILLS_DIR}/drawio-canvas"
echo "  ✓ Installed Claude Code global skill  -> ${CLAUDE_SKILLS_DIR}/drawio-canvas"

echo ""
echo "Done! You can also add this repo as a Claude Code Marketplace plugin via:"
echo "  /plugin marketplace add ${PLUGIN_DIR}"
echo "  /plugin install drawio-collab@drawio-collab-marketplace"
