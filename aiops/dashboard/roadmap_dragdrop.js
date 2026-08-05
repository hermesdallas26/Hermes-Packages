/**
 * roadmap_dragdrop.js — Drag-and-Drop for Roadmap Page
 *
 * HTML5 Drag and Drop API (desktop) + Touch events (mobile).
 * Three drop zone types: completed grid, priority lanes (p1/p2/p3), discontinued zone.
 * Persists changes to roadmap.json via PUT /api/roadmap.
 *
 * Part of PROJ-PARK-2026-07-19-0004 (E3: Roadmap Drag-and-Drop)
 */

(function () {
  'use strict';

  /* ─── State ─────────────────────────────────────────────────── */

  let draggedProjectId = null;
  let draggedSourceZone = null;
  let draggedElement = null;
  let isDragging = false;

  // Touch drag state
  let touchClone = null;
  let touchTargetZone = null;
  let touchStartY = 0;
  let touchStartX = 0;
  let touchCardRect = null;

  // Debounce for polling during drag
  let dragActive = false;

  /* ─── Zone Detection ────────────────────────────────────────── */

  const BASE_ZONE_SELECTORS = {
    completed: '#completed-grid',
    discontinued: '#discontinued-zone',
  };

  // Build dynamic lane selectors from the DOM
  function getLaneZoneSelectors() {
    var selectors = {};
    // Copy static zones
    for (var key in BASE_ZONE_SELECTORS) {
      if (BASE_ZONE_SELECTORS.hasOwnProperty(key)) {
        selectors[key] = BASE_ZONE_SELECTORS[key];
      }
    }
    // Find all dynamic lane elements
    var lanes = document.querySelectorAll('#priority-lanes .lane[id^="lane-"]');
    lanes.forEach(function (lane) {
      var priority = lane.getAttribute('data-priority');
      if (priority) {
        selectors[priority] = '#' + lane.id;
      }
    });
    return selectors;
  }

  function getDropZone(element) {
    if (!element) return null;
    // Walk up the DOM to find a known zone
    var el = element;
    while (el && el !== document.body) {
      if (el.id === 'completed-grid') return 'completed';
      if (el.id === 'discontinued-zone') return 'discontinued';
      // Check for data-priority attribute (dynamic lane detection)
      var priority = el.getAttribute && el.getAttribute('data-priority');
      if (priority) return priority;
      el = el.parentElement;
    }
    return null;
  }

  function getDropZoneName(zone) {
    if (zone === 'completed') return 'Completed Projects';
    if (zone === 'discontinued') return 'Discontinued';
    // Try to get lane name from data
    var data = window.__roadmapData;
    if (data && data.priorities) {
      for (var i = 0; i < data.priorities.length; i++) {
        if (data.priorities[i].id === zone) {
          return data.priorities[i].name || ('Priority ' + zone.toUpperCase());
        }
      }
    }
    return zone;
  }

  /* ─── Data Helpers ──────────────────────────────────────────── */

  function buildProjectLookup(data) {
    const lookup = {};
    (data.completed_projects || []).forEach(function (p) {
      lookup[p.project_id] = p;
    });
    (data.discontinued || []).forEach(function (p) {
      lookup[p.project_id] = p;
    });
    return lookup;
  }

  function getProjectInData(data, projectId) {
    const lookup = buildProjectLookup(data);
    return lookup[projectId] || null;
  }

  function getCurrentZone(data, projectId) {
    if ((data.completed_projects || []).some(function (p) { return p.project_id === projectId; })) {
      return 'completed';
    }
    for (var i = 0; i < (data.priorities || []).length; i++) {
      var prio = data.priorities[i];
      if ((prio.project_ids || []).indexOf(projectId) !== -1) return prio.id;
    }
    if ((data.discontinued || []).some(function (p) { return p.project_id === projectId; })) {
      return 'discontinued';
    }
    return null;
  }

  function removeFromSource(data, projectId) {
    var zone = getCurrentZone(data, projectId);
    if (!zone) return false;
    if (zone === 'completed') {
      data.completed_projects = (data.completed_projects || []).filter(function (p) { return p.project_id !== projectId; });
    } else if (zone === 'discontinued') {
      data.discontinued = (data.discontinued || []).filter(function (p) { return p.project_id !== projectId; });
    } else {
      // Priority lane — only store project_id
      for (var i = 0; i < (data.priorities || []).length; i++) {
        var prio = data.priorities[i];
        if (prio.id === zone) {
          prio.project_ids = (prio.project_ids || []).filter(function (id) { return id !== projectId; });
          break;
        }
      }
    }
    return true;
  }

  function addToZone(data, projectId, targetZone) {
    var project = getProjectInData(data, projectId);
    if (!project) return false;

    if (targetZone === 'completed') {
      data.completed_projects = data.completed_projects || [];
      if (!data.completed_projects.some(function (p) { return p.project_id === projectId; })) {
        // Insert at beginning (newest first)
        data.completed_projects.unshift(project);
      }
    } else if (targetZone === 'discontinued') {
      data.discontinued = data.discontinued || [];
      if (!data.discontinued.some(function (p) { return p.project_id === projectId; })) {
        data.discontinued.push(project);
      }
    } else {
      // Priority lane
      for (var i = 0; i < (data.priorities || []).length; i++) {
        var prio = data.priorities[i];
        if (prio.id === targetZone) {
          prio.project_ids = prio.project_ids || [];
          if (prio.project_ids.indexOf(projectId) === -1) {
            prio.project_ids.push(projectId);
          }
          break;
        }
      }
    }
    return true;
  }

  /* ─── Save to API ───────────────────────────────────────────── */

  function saveRoadmap(data) {
    var ts = new Date().toISOString().replace('Z', 'Z');
    data.generated_at = ts;
    // Read the save token from the meta tag injected by the server
    var tokenMeta = document.querySelector('meta[name="roadmap-token"]');
    var token = tokenMeta ? tokenMeta.getAttribute('content') : '';
    return fetch('/api/roadmap', {
      method: 'PUT',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-Roadmap-Token': token
      },
      body: JSON.stringify(data),
    }).then(function (r) {
      if (r.redirected || (r.status >= 300 && r.status < 400)) {
        throw new Error('Save failed: auth redirect (session expired?)');
      }
      if (!r.ok) throw new Error('Save failed: HTTP ' + r.status);
      return r.json();
    });
  }

  /* ─── Toast Notification ────────────────────────────────────── */

  function showToast(msg, type) {
    type = type || 'success';
    var toast = document.getElementById('roadmap-toast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'roadmap-toast';
      document.body.appendChild(toast);

      // Inject toast styles
      var style = document.getElementById('roadmap-toast-style');
      if (!style) {
        style = document.createElement('style');
        style.id = 'roadmap-toast-style';
        style.textContent =
          '#roadmap-toast {' +
          '  position: fixed; bottom: 24px; left: 50%; transform: translateX(-50%);' +
          '  background: #238636; color: #fff; padding: 8px 20px; border-radius: 8px;' +
          '  font-size: 14px; font-weight: 600; z-index: 9999;' +
          '  opacity: 0; transition: opacity 0.3s ease, transform 0.3s ease;' +
          '  transform: translateX(-50%) translateY(10px);' +
          '  pointer-events: none; white-space: nowrap;' +
          '  box-shadow: 0 4px 12px rgba(0,0,0,0.3);' +
          '}' +
          '#roadmap-toast.visible { opacity: 1; transform: translateX(-50%) translateY(0); }' +
          '#roadmap-toast.error { background: #da3633; }' +
          '#roadmap-toast.info { background: #1f6feb; }';
        document.head.appendChild(style);
      }
    }
    toast.textContent = msg;
    toast.className = 'visible';
    if (type === 'error') toast.classList.add('error');
    else if (type === 'info') toast.classList.add('info');
    clearTimeout(toast._hideTimer);
    toast._hideTimer = setTimeout(function () {
      toast.classList.remove('visible', 'error', 'info');
    }, 2000);
  }

  /* ─── Drop Handler ──────────────────────────────────────────── */

  function handleDrop(projectId, targetZone) {
    var data = window.__roadmapData;
    if (!data) {
      showToast('⚠️ No roadmap data loaded', 'error');
      return;
    }

    var sourceZone = getCurrentZone(data, projectId);
    if (!sourceZone) {
      showToast('⚠️ Unknown project source', 'error');
      return;
    }
    if (sourceZone === targetZone) {
      return; // No-op: same zone
    }

    var project = getProjectInData(data, projectId);
    if (!project) {
      showToast('⚠️ Project data not found', 'error');
      return;
    }

    // Remove from source
    removeFromSource(data, projectId);

    // Add to target
    addToZone(data, projectId, targetZone);

    // Update timestamp
    data.generated_at = new Date().toISOString().replace('Z', 'Z');

    // Store old poll state and stop polling during render
    var wasPolling = typeof stopPolling !== 'undefined';
    if (wasPolling) stopPolling();

    // Re-render
    renderRoadmap(data);

    // Re-init DnD on new cards
    initDragDrop();

    // Save to API — do NOT restart polling until save succeeds.
    // Restarting polling before the save completes causes a race where
    // the next poll fetches stale data and overwrites the user's drag.
    saveRoadmap(data)
      .then(function () {
        showToast('✅ Moved to ' + getDropZoneName(targetZone));
        // Only restart polling after a successful save
        if (wasPolling) startPolling();
      })
      .catch(function (err) {
        console.error('Save failed:', err);
        showToast('❌ Save failed — reloading from server', 'error');
        // On failure, fetch fresh data from server to restore true state
        if (typeof fetchRoadmap === 'function') {
          fetchRoadmap();
        }
        if (wasPolling) startPolling();
      });
  }

  /* ─── HTML5 Drag and Drop (Desktop) ─────────────────────────── */

  function initDragDrop() {
    // Remove old listeners by cloning — handled by event delegation

    // ── dragstart ──
    document.querySelectorAll('.project-card, .lane-card, .discontinued-item').forEach(function (card) {
      card.setAttribute('draggable', 'true');
    });
  }

  // Event delegation for drag events on known containers
  function setupDnDDelegation() {
    var containers = document.querySelectorAll('#completed-grid, #priority-lanes, #discontinued-zone');
    containers.forEach(function (container) {
      // Use capturing phase to handle dynamic elements
      container.addEventListener('dragstart', onDragStart, false);
      container.addEventListener('dragend', onDragEnd, false);
    });

    // Drop zone listeners
    var zones = document.querySelectorAll('#completed-grid, #discontinued-zone');
    // Add all dynamic lane zones
    var laneZones = document.querySelectorAll('#priority-lanes .lane[id^="lane-"]');
    laneZones.forEach(function (lz) { zones = [].concat(Array.from(zones), [lz]); });
    zones.forEach(function (zone) {
      zone.addEventListener('dragover', onDragOver, false);
      zone.addEventListener('dragenter', onDragEnter, false);
      zone.addEventListener('dragleave', onDragLeave, false);
      zone.addEventListener('drop', onDrop, false);
    });
  }

  function findDraggableCard(el) {
    while (el && el !== document.body) {
      if (el.classList && (el.classList.contains('project-card') || el.classList.contains('lane-card') || el.classList.contains('discontinued-item'))) {
        return el;
      }
      el = el.parentElement;
    }
    return null;
  }

  function onDragStart(e) {
    var card = findDraggableCard(e.target);
    if (!card) return;
    var projectId = card.getAttribute('data-id');
    if (!projectId) return;

    dragActive = true;
    draggedProjectId = projectId;
    draggedElement = card;
    draggedSourceZone = getDropZone(card);

    e.dataTransfer.setData('text/plain', projectId);
    e.dataTransfer.effectAllowed = 'move';

    // Visual: make card semi-transparent
    card.classList.add('roadmap-dragging');

    // Create placeholder visual
    var rect = card.getBoundingClientRect();
    card.style.opacity = '0.4';
  }

  function onDragEnd(e) {
    dragActive = false;
    var card = findDraggableCard(e.target) || draggedElement;
    if (card) {
      card.classList.remove('roadmap-dragging');
      card.style.opacity = '';
    }

    // Remove all drag-over highlights
    document.querySelectorAll('.drag-over').forEach(function (el) {
      el.classList.remove('drag-over');
    });

    draggedProjectId = null;
    draggedElement = null;
    draggedSourceZone = null;
  }

  function onDragOver(e) {
    e.preventDefault();
    e.dataTransfer.dropEffect = 'move';
  }

  function onDragEnter(e) {
    e.preventDefault();
    var zone = getDropZone(e.target);
    if (!zone) return;
    // Find the zone element
    var selectors = getLaneZoneSelectors();
    var zoneEl = document.querySelector(selectors[zone]);
    if (zoneEl && zone !== draggedSourceZone) {
      zoneEl.classList.add('drag-over');
    }
  }

  function onDragLeave(e) {
    var zone = getDropZone(e.target);
    if (!zone) return;
    // Only remove if we're actually leaving the zone (not entering a child)
    var related = e.relatedTarget;
    if (related) {
      var relatedZone = getDropZone(related);
      if (relatedZone === zone) return;
    }
    var selectors = getLaneZoneSelectors();
    var zoneEl = document.querySelector(selectors[zone]);
    if (zoneEl) zoneEl.classList.remove('drag-over');
  }

  function onDrop(e) {
    e.preventDefault();
    var projectId = e.dataTransfer.getData('text/plain');
    if (!projectId) return;

    var zone = getDropZone(e.target);
    if (!zone) return;

    // Remove highlight
    var selectors = getLaneZoneSelectors();
    var zoneEl = document.querySelector(selectors[zone]);
    if (zoneEl) zoneEl.classList.remove('drag-over');

    if (zone === draggedSourceZone) {
      // Snap back: same zone
      if (draggedElement) draggedElement.style.opacity = '';
      return;
    }

    handleDrop(projectId, zone);
  }

  /* ─── Touch Events (Mobile) ─────────────────────────────────── */

  function setupTouchDrag() {
    document.addEventListener('touchstart', onTouchStart, { passive: true });
    document.addEventListener('touchmove', onTouchMove, { passive: false });
    document.addEventListener('touchend', onTouchEnd, { passive: true });
    document.addEventListener('touchcancel', onTouchCancel, { passive: true });
  }

  function findDraggableCardFromPoint(x, y) {
    var el = document.elementFromPoint(x, y);
    return findDraggableCard(el);
  }

  function onTouchStart(e) {
    // Ignore if already dragging
    if (touchClone) return;

    var touch = e.touches[0];
    if (!touch) return;

    var card = findDraggableCardFromPoint(touch.clientX, touch.clientY);
    if (!card) return;

    var projectId = card.getAttribute('data-id');
    if (!projectId) return;

    e.preventDefault(); // Prevent scrolling while starting drag

    dragActive = true;
    touchedCard = card;
    draggedProjectId = projectId;
    draggedElement = card;
    draggedSourceZone = getDropZone(card);

    // Record card position for clone
    var rect = card.getBoundingClientRect();
    touchCardRect = rect;
    touchStartX = touch.clientX;
    touchStartY = touch.clientY;

    // Create floating clone
    touchClone = card.cloneNode(true);
    touchClone.classList.add('roadmap-touch-clone');
    touchClone.style.position = 'fixed';
    touchClone.style.width = rect.width + 'px';
    touchClone.style.left = rect.left + 'px';
    touchClone.style.top = rect.top + 'px';
    touchClone.style.pointerEvents = 'none';
    touchClone.style.zIndex = '9999';
    touchClone.style.opacity = '0.9';
    touchClone.style.transform = 'scale(1.05) rotate(1deg)';
    touchClone.style.boxShadow = '0 8px 24px rgba(0,0,0,0.5)';
    touchClone.style.transition = 'none';
    document.body.appendChild(touchClone);

    // Make original card semi-transparent
    card.style.opacity = '0.3';
    card.classList.add('roadmap-dragging');
  }

  var touchedCard = null;

  function onTouchMove(e) {
    if (!touchClone) return;
    e.preventDefault();

    var touch = e.touches[0];
    if (!touch) return;

    // Move the clone
    var dx = touch.clientX - touchStartX;
    var dy = touch.clientY - touchStartY;
    var rect = touchCardRect;
    touchClone.style.left = (rect.left + dx) + 'px';
    touchClone.style.top = (rect.top + dy) + 'px';

    // Detect which zone is under the touch point
    var el = document.elementFromPoint(touch.clientX, touch.clientY);
    var zone = getDropZone(el);

    // Remove previous zone highlight
    if (touchTargetZone && touchTargetZone !== zone) {
      var selectors = getLaneZoneSelectors();
      var prevZoneEl = document.querySelector(selectors[touchTargetZone]);
      if (prevZoneEl) prevZoneEl.classList.remove('drag-over');
    }

    // Highlight current zone
    if (zone && zone !== draggedSourceZone) {
      var selectors = getLaneZoneSelectors();
      var zoneEl = document.querySelector(selectors[zone]);
      if (zoneEl) zoneEl.classList.add('drag-over');
      touchTargetZone = zone;
    } else {
      touchTargetZone = null;
    }
  }

  function onTouchEnd(e) {
    if (!touchClone) return;

    // Remove clone
    if (touchClone.parentNode) touchClone.parentNode.removeChild(touchClone);
    touchClone = null;

    // Restore original card
    if (touchedCard) {
      touchedCard.style.opacity = '';
      touchedCard.classList.remove('roadmap-dragging');
    }

    // Remove all highlights
    document.querySelectorAll('.drag-over').forEach(function (el) {
      el.classList.remove('drag-over');
    });

    // Handle drop if we have a valid target
    if (touchTargetZone && draggedProjectId) {
      if (touchTargetZone !== draggedSourceZone) {
        handleDrop(draggedProjectId, touchTargetZone);
      }
    }

    // Clean up
    touchTargetZone = null;
    touchedCard = null;
    draggedProjectId = null;
    draggedElement = null;
    draggedSourceZone = null;
    dragActive = false;
  }

  function onTouchCancel(e) {
    if (touchClone) {
      if (touchClone.parentNode) touchClone.parentNode.removeChild(touchClone);
      touchClone = null;
    }
    if (touchedCard) {
      touchedCard.style.opacity = '';
      touchedCard.classList.remove('roadmap-dragging');
    }
    document.querySelectorAll('.drag-over').forEach(function (el) {
      el.classList.remove('drag-over');
    });
    touchTargetZone = null;
    touchedCard = null;
    draggedProjectId = null;
    draggedElement = null;
    draggedSourceZone = null;
    dragActive = false;
  }

  /* ─── Init ───────────────────────────────────────────────────── */

  function init() {
    // Set up DnD on existing cards
    initDragDrop();

    // Set up event delegation for dynamic cards
    setupDnDDelegation();

    // Set up touch events
    setupTouchDrag();

    // Set up MutationObserver to re-init DnD on cards added by polling
    var observer = new MutationObserver(function (mutations) {
      var needsReInit = false;
      mutations.forEach(function (m) {
        if (m.addedNodes.length > 0 && !dragActive) {
          m.addedNodes.forEach(function (node) {
            if (node.nodeType === 1 && (node.classList.contains('project-card') || node.classList.contains('lane-card') || node.classList.contains('discontinued-item'))) {
              node.setAttribute('draggable', 'true');
            }
          });
        }
      });
    });

    // Observe the main rendering containers
    var containers = document.querySelectorAll('#completed-grid, #priority-lanes, #discontinued-zone');
    containers.forEach(function (c) {
      observer.observe(c, { childList: true, subtree: true });
    });
  }

  // Wait for DOM and roadmap data to be ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      // Wait a tick for roadmap data to render
      setTimeout(init, 100);
    });
  } else {
    setTimeout(init, 100);
  }

  // Also expose re-init for when roadmap is re-rendered
  window.__reInitDragDrop = function () {
    initDragDrop();
    setupDnDDelegation();
  };

  // Hook into the render function to re-init after render
  var origRender = window.renderRoadmap;
  if (origRender) {
    window.renderRoadmap = function (data) {
      origRender(data);
      setTimeout(function () {
        initDragDrop();
        setupDnDDelegation();
      }, 50);
    };
  }

  console.log('[RoadmapDragDrop] Initialized — DnD and touch events ready');
})();