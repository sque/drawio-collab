/**
 * Human <-> AI Agent Collaboration Plugin for Draw.io
 * Automatically injected via PostConfig.js when served from tools/drawio-canvas/server.py
 */
(function() {
  if (typeof App !== 'undefined' && typeof App.initPluginCallback === 'function') {
    App.initPluginCallback();
  }

  if (typeof Draw === 'undefined' || typeof Draw.loadPlugin !== 'function') {
    console.warn('[AgentCollab] Draw.loadPlugin not available');
    return;
  }

  Draw.loadPlugin(function(ui) {
    console.log('[AgentCollab] Plugin initialized', ui);
    var graph = ui.editor.graph;
    var model = graph.getModel();
    var parentWin = window.parent !== window ? window.parent : null;

    function sendToParent(payload) {
      if (parentWin) {
        parentWin.postMessage(JSON.stringify(Object.assign({ source: 'agent-collab-plugin' }, payload)), '*');
      }
    }

    function stripHtml(html) {
      if (!html) return '';
      var tmp = document.createElement('div');
      tmp.innerHTML = String(html).replace(/<br\s*\/?>/gi, ' ').replace(/<\/div>/gi, ' ');
      return (tmp.textContent || tmp.innerText || '').replace(/\s+/g, ' ').trim();
    }

    function serializeCell(cell) {
      if (!cell) return null;
      var geo = cell.getGeometry ? cell.getGeometry() : null;
      var rawVal = model.getValue(cell);
      var label = '';
      if (typeof rawVal === 'string') {
        label = stripHtml(rawVal);
      } else if (rawVal && typeof rawVal.getAttribute === 'function') {
        label = stripHtml(rawVal.getAttribute('label') || '');
      }
      return {
        id: cell.id,
        label: label,
        rawValue: typeof rawVal === 'string' ? rawVal : (rawVal && rawVal.getAttribute ? rawVal.getAttribute('label') : ''),
        vertex: !!cell.vertex,
        edge: !!cell.edge,
        style: cell.style || '',
        geometry: geo ? {
          x: Math.round(geo.x),
          y: Math.round(geo.y),
          width: Math.round(geo.width),
          height: Math.round(geo.height)
        } : null,
        sourceId: (cell.edge && cell.source) ? cell.source.id : null,
        targetId: (cell.edge && cell.target) ? cell.target.id : null
      };
    }

    function getViewportInfo() {
      var tr = graph.view.translate || { x: 0, y: 0 };
      var sc = graph.view.scale || 1;
      var c = graph.container;
      return {
        scale: Math.round(sc * 100) / 100,
        translateX: Math.round(tr.x),
        translateY: Math.round(tr.y),
        scrollLeft: c ? c.scrollLeft : 0,
        scrollTop: c ? c.scrollTop : 0,
        clientWidth: c ? c.clientWidth : 0,
        clientHeight: c ? c.clientHeight : 0
      };
    }

    // 1. Selection Listener
    graph.getSelectionModel().addListener(mxEvent.CHANGE, function() {
      var cells = graph.getSelectionCells() || [];
      var serialized = [];
      for (var i = 0; i < cells.length; i++) {
        var s = serializeCell(cells[i]);
        if (s) serialized.push(s);
      }
      sendToParent({
        event: 'collab_selection',
        selectedCells: serialized,
        viewport: getViewportInfo()
      });
    });

    // 2. Live Mouse Listener (throttled to ~12fps so it's lightweight)
    var lastMouseSend = 0;
    graph.addMouseListener({
      mouseDown: function(sender, me) {},
      mouseMove: function(sender, me) {
        var now = Date.now();
        if (now - lastMouseSend < 80) return;
        lastMouseSend = now;
        var cell = me.getCell();
        sendToParent({
          event: 'collab_cursor',
          x: Math.round(me.getGraphX()),
          y: Math.round(me.getGraphY()),
          hoverCellId: cell ? cell.id : null,
          hoverCellLabel: cell ? serializeCell(cell).label : null,
          viewport: getViewportInfo()
        });
      },
      mouseUp: function(sender, me) {}
    });

    // 3. Comment Badge Overlays & Agent Diff Highlights
    var commentIconSvg = 'data:image/svg+xml;utf8,' + encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22" viewBox="0 0 24 24" fill="#f59e0b" stroke="#78350f" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>' +
      '</svg>'
    );

    var resolvedIconSvg = 'data:image/svg+xml;utf8,' + encodeURIComponent(
      '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="#10b981" stroke="#064e3b" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
      '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"></path>' +
      '</svg>'
    );

    var currentCommentsByCell = {};

    function applyCommentOverlays(commentsByCell) {
      if (commentsByCell) {
        currentCommentsByCell = commentsByCell;
      }
      // Clear previous collab overlays on all cells in model
      var allCells = model.cells || {};
      for (var id in allCells) {
        var c = allCells[id];
        if (!c) continue;
        var overlays = graph.getCellOverlays(c);
        if (overlays) {
          var toRemove = [];
          for (var i = 0; i < overlays.length; i++) {
            if (overlays[i]._isCollabOverlay) {
              toRemove.push(overlays[i]);
            }
          }
          for (var j = 0; j < toRemove.length; j++) {
            graph.removeCellOverlay(c, toRemove[j]);
          }
        }
      }

      // Add overlays for cells with comments
      for (var cellId in currentCommentsByCell) {
        var thread = currentCommentsByCell[cellId];
        if (!thread || !thread.comments || thread.comments.length === 0) continue;
        var targetCell = model.getCell(cellId);
        if (!targetCell) continue;

        var hasOpen = thread.comments.some(function(cm) { return !cm.resolved; });
        var iconUrl = hasOpen ? commentIconSvg : resolvedIconSvg;
        var tooltipText = thread.comments.map(function(cm) {
          return '[' + cm.author + '] ' + cm.text;
        }).join('\n');

        var overlay = new mxCellOverlay(
          new mxImage(iconUrl, 22, 22),
          tooltipText,
          mxConstants.ALIGN_RIGHT,
          mxConstants.ALIGN_TOP,
          new mxPoint(-4, 4),
          'pointer'
        );
        overlay._isCollabOverlay = true;
        (function(cid, tcell) {
          overlay.addListener(mxEvent.CLICK, function() {
            graph.setSelectionCell(tcell);
            sendToParent({
              event: 'collab_focus_comment',
              cellId: cid
            });
          });
        })(cellId, targetCell);

        graph.addCellOverlay(targetCell, overlay);
      }
    }

    // Re-apply comment overlays after model reloads/merges
    model.addListener(mxEvent.CHANGE, function() {
      setTimeout(function() {
        applyCommentOverlays();
        sendAllCellsSnapshot();
      }, 60);
    });

    function sendAllCellsSnapshot() {
      var list = [];
      var allCells = model.cells || {};
      for (var id in allCells) {
        var c = allCells[id];
        if (c && (c.vertex || c.edge) && id !== '0' && id !== '1') {
          var s = serializeCell(c);
          if (s) list.push(s);
        }
      }
      sendToParent({
        event: 'collab_cells_index',
        cells: list
      });
    }

    // Listen for custom collab commands from parent wrapper
    window.addEventListener('message', function(evt) {
      if (!evt.data || typeof evt.data !== 'string') return;
      var msg = null;
      try {
        msg = JSON.parse(evt.data);
      } catch (e) {
        return;
      }
      if (!msg || !msg.collabAction) return;

      if (msg.collabAction === 'setComments') {
        applyCommentOverlays(msg.commentsByCell || {});
      } else if (msg.collabAction === 'selectAndCenterCell') {
        var cell = model.getCell(msg.cellId);
        if (cell) {
          graph.setSelectionCell(cell);
          graph.scrollCellToVisible(cell, true);
        }
      } else if (msg.collabAction === 'highlightCells') {
        var ids = msg.cellIds || [];
        var cellsToFlash = [];
        for (var i = 0; i < ids.length; i++) {
          var c = model.getCell(ids[i]);
          if (c) cellsToFlash.push(c);
        }
        if (cellsToFlash.length > 0) {
          var highlight = new mxCellHighlight(graph, '#10b981', 4);
          highlight.highlight(graph.view.getState(cellsToFlash[0]));
          setTimeout(function() {
            highlight.destroy();
          }, 2200);
        }
      } else if (msg.collabAction === 'getSnapshot') {
        sendAllCellsSnapshot();
      }
    });

    // Notify parent wrapper that plugin is ready
    setTimeout(function() {
      sendToParent({ event: 'collab_plugin_ready' });
      sendAllCellsSnapshot();
    }, 300);
  });
})();
