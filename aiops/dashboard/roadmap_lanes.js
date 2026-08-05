/**
 * roadmap_lanes.js — Priority Lane Management for Roadmap Page
 *
 * Features:
 * 1. Add/Edit/Rename Priority Lanes — inline title editing, add/delete lanes
 * 2. Lane Summary — editable descriptions with inline edit
 * 3. Roadmap Overview Toggle — compact list view vs normal card view
 * 4. Correlation Indicators (🔗) — shared pattern_type or related projects
 * 5. Discontinued Section — collapse/expand toggle
 *
 * Part of PROJ-PARK-2026-07-19-0004 (E4: Priority Lane Management)
 */

(function () {
  'use strict';

  /* ─── Lane Colors ──────────────────────────────────────────── */

  const LANE_COLORS = {
    p1: { border: '#238636', header: '#3fb950', badgeBg: '#23863633', badgeColor: '#3fb950', badgeBorder: '#23863655' },
    p2: { border: '#d29922', header: '#e3b341', badgeBg: '#d2992233', badgeColor: '#e3b341', badgeBorder: '#d2992255' },
    p3: { border: '#1f6feb', header: '#58a6ff', badgeBg: '#1f6feb33', badgeColor: '#58a6ff', badgeBorder: '#1f6feb55' },
  };

  const CYCLE_COLORS = [
    { border: '#bc8cff', header: '#d2a8ff', badgeBg: '#bc8cff33', badgeColor: '#d2a8ff', badgeBorder: '#bc8cff55' },
    { border: '#79c0ff', header: '#a5d6ff', badgeBg: '#79c0ff33', badgeColor: '#a5d6ff', badgeBorder: '#79c0ff55' },
    { border: '#56d364', header: '#7ee787', badgeBg: '#56d36433', badgeColor: '#7ee787', badgeBorder: '#56d36455' },
    { border: '#ffa657', header: '#ffc680', badgeBg: '#ffa65733', badgeColor: '#ffa657', badgeBorder: '#ffa65755' },
    { border: '#f778ba', header: '#f9a8d4', badgeBg: '#f778ba33', badgeColor: '#f778ba', badgeBorder: '#f778ba55' },
    { border: '#ff7b72', header: '#ffa198', badgeBg: '#ff7b7233', badgeColor: '#ff7b72', badgeBorder: '#ff7b7255' },
  ];

  function getLaneColor(laneId) {
    if (LANE_COLORS[laneId]) return LANE_COLORS[laneId];
    // Cycle through additional colors for dynamic lanes
    const idx = Object.keys(LANE_COLORS).length;
    const cycleIdx = (parseInt(laneId.replace('p', '')) - 1 - idx) % CYCLE_COLORS.length;
    return CYCLE_COLORS[cycleIdx] || CYCLE_COLORS[0];
  }

  /* ─── State ────────────────────────────────────────────────── */

  let overviewActive = false;
  let discontinuedExpanded = false;
  let editingLaneId = null; // Currently being edited (title or description)

  /* ─── Persistence ──────────────────────────────────────────── */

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

  function showToast(msg, type) {
    type = type || 'success';
    var toast = document.getElementById('roadmap-toast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'roadmap-toast';
      document.body.appendChild(toast);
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
    }, 2500);
  }

  /* ─── Correlation Detection ────────────────────────────────── */

  /**
   * Check if a project is related to any other project in priority lanes.
   * Correlation rules:
   * 1. Same pattern_type → linked
   * 2. Project description mentions another project's ID or name
   */
  function hasCorrelation(projectId, priorities, allProjects) {
    var project = null;
    // Find the project in allProjects or in priority lane project_ids
    var lookup = {};
    if (allProjects) {
      allProjects.forEach(function (p) { lookup[p.project_id] = p; });
    }

    project = lookup[projectId];
    if (!project) return false;

    var myPattern = (project.pattern_type || '').toLowerCase();
    var myDesc = (project.description || '').toLowerCase();

    for (var pi = 0; pi < priorities.length; pi++) {
      var prio = priorities[pi];
      var ids = prio.project_ids || [];
      for (var ii = 0; ii < ids.length; ii++) {
        var pid = ids[ii];
        if (pid === projectId) continue;
        var other = lookup[pid];
        if (!other) continue;

        // Rule 1: Same pattern_type
        var otherPattern = (other.pattern_type || '').toLowerCase();
        if (myPattern && otherPattern && myPattern === otherPattern && myPattern !== 'unknown' && myPattern !== '') {
          return true;
        }

        // Rule 2: Description mentions each other
        var otherDesc = (other.description || '').toLowerCase();
        if (myDesc && otherDesc) {
          if (myDesc.indexOf(pid.toLowerCase()) !== -1 || otherDesc.indexOf(projectId.toLowerCase()) !== -1) {
            return true;
          }
        }
      }
    }

    return false;
  }

  /**
   * Check if a project in a priority lane has any correlation.
   * Uses the global __roadmapData.
   */
  function projectHasCorrelation(projectId) {
    var data = window.__roadmapData;
    if (!data || !data.priorities) return false;

    var allProjects = data.completed_projects || [];
    // Add discontinued projects to lookup
    var rd = window.__roadmapData;
    if (rd && rd.discontinued) {
      allProjects = allProjects.concat(rd.discontinued);
    }

    return hasCorrelation(projectId, data.priorities, allProjects);
  }

  /* ─── Dynamic Lane Rendering ───────────────────────────────── */

  /**
   * Override renderPriorityLanes to dynamically build lane elements from data.
   * Called after the original renderPriorityLanes runs.
   */

  /* ─── Project Summary Popup ──────────────────────────────────── */
  function showProjectPopup(pid, proj, color) {
    // Remove any existing popup
    var existing = document.getElementById('project-popup-overlay');
    if (existing) existing.remove();

    var overlay = document.createElement('div');
    overlay.id = 'project-popup-overlay';
    overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;background:rgba(0,0,0,0.7);z-index:1000;display:flex;align-items:center;justify-content:center;padding:1rem;';

    overlay.addEventListener('click', function(e) {
      if (e.target === overlay) overlay.remove();
    });

    var card = document.createElement('div');
    card.style.cssText = 'background:#161b22;border:1px solid ' + (color ? color.border : '#30363d') + ';border-radius:12px;padding:1.5rem;max-width:400px;width:100%;box-shadow:0 8px 24px rgba(0,0,0,0.6);position:relative;';

    var closeBtn = document.createElement('span');
    closeBtn.innerHTML = '&times;';
    closeBtn.style.cssText = 'position:absolute;top:0.5rem;right:0.75rem;font-size:1.5rem;color:#8b949e;cursor:pointer;line-height:1;';
    closeBtn.addEventListener('click', function() { overlay.remove(); });
    card.appendChild(closeBtn);

    var title = document.createElement('div');
    title.style.cssText = 'font-size:1.1rem;color:#e6edf3;font-weight:600;margin-bottom:0.5rem;padding-right:1.5rem;';
    title.textContent = proj.project_name || pid;
    card.appendChild(title);

    var idRow = document.createElement('div');
    idRow.style.cssText = 'font-size:0.75rem;color:#8b949e;font-family:monospace;margin-bottom:0.75rem;';
    idRow.textContent = pid;
    card.appendChild(idRow);

    if (proj.description) {
      var desc = document.createElement('div');
      desc.style.cssText = 'font-size:0.9rem;color:#c9d1d9;margin-bottom:0.75rem;line-height:1.4;';
      desc.textContent = proj.description;
      card.appendChild(desc);
    }

    var meta = document.createElement('div');
    meta.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:0.75rem;margin-bottom:0.75rem;';

    function metaItem(label, value, valColor) {
      var item = document.createElement('div');
      var lbl = document.createElement('div');
      lbl.style.cssText = 'font-size:0.7rem;color:#8b949e;text-transform:uppercase;letter-spacing:0.05em;';
      lbl.textContent = label;
      item.appendChild(lbl);
      var val = document.createElement('div');
      val.style.cssText = 'font-size:0.85rem;color:' + (valColor || '#c9d1d9') + ';font-weight:600;';
      val.textContent = value;
      item.appendChild(val);
      return item;
    }

    if (proj.pattern_type) meta.appendChild(metaItem('Type', proj.pattern_type, color ? color.header : '#58a6ff'));
    if (proj.epic_count !== undefined) meta.appendChild(metaItem('Epics', String(proj.epic_count)));
    if (proj.completed_date) meta.appendChild(metaItem('Completed', proj.completed_date));
    if (proj.priority) meta.appendChild(metaItem('Priority', proj.priority));
    card.appendChild(meta);

    var actions = document.createElement('div');
    actions.style.cssText = 'display:flex;gap:0.5rem;margin-top:1rem;';

    var viewBtn = document.createElement('a');
    viewBtn.href = '/pipeline';
    viewBtn.style.cssText = 'flex:1;text-align:center;padding:0.6rem;background:#238636;color:#fff;border-radius:6px;text-decoration:none;font-size:0.85rem;font-weight:600;';
    viewBtn.textContent = 'View in Pipeline';
    actions.appendChild(viewBtn);

    var closeBtn2 = document.createElement('button');
    closeBtn2.style.cssText = 'flex:1;padding:0.6rem;background:#21262d;color:#c9d1d9;border:1px solid #30363d;border-radius:6px;font-size:0.85rem;font-weight:600;cursor:pointer;';
    closeBtn2.textContent = 'Close';
    closeBtn2.addEventListener('click', function() { overlay.remove(); });
    actions.appendChild(closeBtn2);

    card.appendChild(actions);

    overlay.appendChild(card);
    document.body.appendChild(overlay);

    document.addEventListener('keydown', function escHandler(e) {
      if (e.key === 'Escape') {
        overlay.remove();
        document.removeEventListener('keydown', escHandler);
      }
    });
  }

  function renderLaneManagement(priorities, allProjects) {
    var container = document.getElementById('priority-lanes');
    if (!container) return;

    // Build project lookup
    var lookup = {};
    if (allProjects) {
      allProjects.forEach(function (p) { lookup[p.project_id] = p; });
    }
    var rd = window.__roadmapData;
    if (rd && rd.discontinued) {
      rd.discontinued.forEach(function (p) { lookup[p.project_id] = p; });
    }

    // Clear container and rebuild all lane elements dynamically
    container.innerHTML = '';

    priorities.forEach(function (prio, index) {
      var laneId = prio.id;
      var color = getLaneColor(laneId);
      var projectIds = prio.project_ids || [];
      var count = projectIds.length;

      var lane = document.createElement('div');
      lane.className = 'lane lane-' + laneId;
      lane.id = 'lane-' + laneId;
      lane.setAttribute('data-priority', laneId);
      lane.setAttribute('data-lane-index', index);
      lane.style.borderColor = color.border;

      // Check if overview mode
      var isOverview = overviewActive;

      // Lane header
      var header = document.createElement('div');
      header.className = 'lane-header';
      header.style.color = color.header;

      // Lane color dot
      var dot = document.createElement('span');
      dot.style.cssText = 'display:inline-block;width:10px;height:10px;border-radius:50%;background:' + color.header + ';flex-shrink:0;';
      header.appendChild(dot);

      // Lane title (editable)
      var titleSpan = document.createElement('span');
      titleSpan.className = 'lane-title-text';
      titleSpan.textContent = prio.name || ('Priority ' + laneId.toUpperCase());
      titleSpan.style.cursor = 'pointer';
      titleSpan.style.borderBottom = '1px dashed transparent';
      titleSpan.addEventListener('click', function (e) {
        e.stopPropagation();
        startEditTitle(prio, titleSpan);
      });
      titleSpan.addEventListener('mouseenter', function () {
        this.style.borderBottomColor = color.header;
      });
      titleSpan.addEventListener('mouseleave', function () {
        if (!editingLaneId) this.style.borderBottomColor = 'transparent';
      });
      header.appendChild(titleSpan);

      // Project count badge
      var countSpan = document.createElement('span');
      countSpan.className = 'lane-count';
      countSpan.textContent = count + ' project' + (count !== 1 ? 's' : '');
      countSpan.style.background = color.badgeBg;
      countSpan.style.color = color.badgeColor;
      countSpan.style.border = '1px solid ' + color.badgeBorder;
      header.appendChild(countSpan);

      // Description (editable)
      var descSpan = document.createElement('span');
      descSpan.className = 'lane-desc';
      descSpan.textContent = prio.description || '';
      descSpan.style.cursor = 'pointer';
      descSpan.style.borderBottom = '1px dashed transparent';
      descSpan.addEventListener('click', function (e) {
        e.stopPropagation();
        startEditDescription(prio, descSpan);
      });
      descSpan.addEventListener('mouseenter', function () {
        this.style.borderBottomColor = '#8b949e';
      });
      descSpan.addEventListener('mouseleave', function () {
        if (!editingLaneId) this.style.borderBottomColor = 'transparent';
      });
      header.appendChild(descSpan);

      // Delete lane button
      var delBtn = document.createElement('button');
      delBtn.className = 'lane-delete-btn';
      delBtn.textContent = '\u00d7'; // ×
      delBtn.title = 'Delete this lane';
      delBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        deleteLane(prio);
      });
      header.appendChild(delBtn);

      lane.appendChild(header);

      if (isOverview) {
        // ── Overview Mode ──
        var overviewRow = document.createElement('div');
        overviewRow.className = 'lane-overview-row';

        if (count === 0) {
          overviewRow.textContent = '(no projects)';
          overviewRow.style.cssText = 'color:#484f58;font-style:italic;font-size:0.85rem;padding:0.5rem 0;';
        } else {
          var names = projectIds.map(function (pid) {
            var proj = lookup[pid] || { project_name: pid };
            return proj.project_name || pid;
          });
          var label = 'Priority ' + laneId.toUpperCase().replace('P', '') + ' \u2014 ' + count + ' project' + (count !== 1 ? 's' : '') + ': ';
          overviewRow.innerHTML = '<span style="color:' + color.header + ';font-weight:600;font-size:0.85rem;">' + escapeHtml(label) + '</span>' +
            '<span style="color:#8b949e;font-size:0.85rem;">' + escapeHtml(names.join(', ')) + '</span>';
        }
        lane.appendChild(overviewRow);
      } else {
        // ── Normal Card View ──

        // Placeholder
        var placeholder = document.createElement('div');
        placeholder.className = 'lane-placeholder';
        placeholder.id = 'lane-' + laneId + '-empty';
        placeholder.textContent = 'Drag projects here';
        if (count > 0) placeholder.style.display = 'none';
        lane.appendChild(placeholder);

        // Items container
        var itemsDiv = document.createElement('div');
        itemsDiv.id = 'lane-' + laneId + '-items';

        if (count > 0) {
          var prioLabel = laneId.toUpperCase();

          var list = document.createElement('ul');
          list.className = 'lane-project-list';
          list.style.cssText = 'list-style:none;padding:0;margin:0.5rem 0;';

          projectIds.forEach(function (pid) {
            var proj = lookup[pid] || { project_id: pid, project_name: pid };
            var listItem = document.createElement('li');
            listItem.className = 'lane-project-item';
            listItem.setAttribute('data-id', pid);
            listItem.draggable = true;
            listItem.style.cssText = 'padding:0.5rem 0.75rem;margin-bottom:0.4rem;cursor:pointer;border-radius:6px;border:1px solid #30363d;background:#0d1117;display:flex;align-items:center;gap:0.5rem;transition:border-color 0.15s,background 0.15s;';

            // Bullet dot (color-coded by lane)
            var bullet = document.createElement('span');
            bullet.style.cssText = 'display:inline-block;width:8px;height:8px;border-radius:50%;background:' + color.header + ';flex-shrink:0;';
            listItem.appendChild(bullet);

            // Correlation indicator
            var hasLink = projectHasCorrelation(pid);
            if (hasLink) {
              var linkIcon = document.createElement('span');
              linkIcon.className = 'correlation-link';
              linkIcon.textContent = '\ud83d\udd17';
              linkIcon.title = 'Related to another project';
              linkIcon.style.cssText = 'font-size:0.8rem;flex-shrink:0;';
              listItem.appendChild(linkIcon);
            }

            // Project name (clickable)
            var nameSpan = document.createElement('span');
            nameSpan.className = 'lane-project-name';
            nameSpan.textContent = proj.project_name || pid;
            nameSpan.style.cssText = 'font-size:0.9rem;color:#c9d1d9;font-weight:500;flex:1;';
            listItem.appendChild(nameSpan);

            // Click handler — show project summary popup
            listItem.addEventListener('click', function(e) {
              if (e.target.draggable && e.target === listItem) return; // ignore drag-initiated clicks
              showProjectPopup(pid, proj, color);
            });

            // Drag handle (the whole item is draggable)
            listItem.addEventListener('mouseenter', function() {
              this.style.borderColor = '#8b949e';
              this.style.background = '#161b22';
            });
            listItem.addEventListener('mouseleave', function() {
              this.style.borderColor = '#30363d';
              this.style.background = '#0d1117';
            });

            list.appendChild(listItem);
          });

          itemsDiv.appendChild(list);
        }

        lane.appendChild(itemsDiv);
      }

      container.appendChild(lane);
    });

    // Add the "+" button lane
    var addLaneDiv = document.createElement('div');
    addLaneDiv.className = 'lane add-lane-btn-container';
    addLaneDiv.style.cssText = 'border:2px dashed #30363d;border-radius:10px;padding:1rem;display:flex;align-items:center;justify-content:center;min-height:60px;cursor:pointer;transition:border-color 0.2s,background 0.2s;';
    addLaneDiv.addEventListener('mouseenter', function () { this.style.borderColor = '#58a6ff'; this.style.background = '#1f6feb11'; });
    addLaneDiv.addEventListener('mouseleave', function () { this.style.borderColor = '#30363d'; this.style.background = 'transparent'; });
    addLaneDiv.addEventListener('click', addNewLane);

    var addBtn = document.createElement('span');
    addBtn.textContent = '+ Add Priority Lane';
    addBtn.style.cssText = 'color:#8b949e;font-size:0.9rem;font-weight:600;';
    addLaneDiv.appendChild(addBtn);
    container.appendChild(addLaneDiv);

    // Update priority total badge
    updatePriorityTotal();
  }

  /* ─── Inline Title Editing ─────────────────────────────────── */

  function startEditTitle(prio, titleSpan) {
    if (editingLaneId) return;
    editingLaneId = prio.id;

    var input = document.createElement('input');
    input.type = 'text';
    input.className = 'lane-title-input';
    input.value = prio.name || '';
    input.style.cssText = 'background:#0d1117;border:1px solid #58a6ff;border-radius:4px;color:#e6edf3;font-size:0.95rem;font-weight:600;padding:2px 6px;outline:none;width:200px;';

    titleSpan.parentNode.replaceChild(input, titleSpan);
    input.focus();
    input.select();

    function saveTitle() {
      var newName = input.value.trim();
      if (newName && newName !== prio.name) {
        prio.name = newName;
        persistAndRefresh();
      } else {
        // Re-render without saving
        refreshLaneRender();
      }
      editingLaneId = null;
    }

    input.addEventListener('blur', saveTitle);
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { input.blur(); }
      if (e.key === 'Escape') { refreshLaneRender(); editingLaneId = null; }
    });
  }

  /* ─── Inline Description Editing ───────────────────────────── */

  function startEditDescription(prio, descSpan) {
    if (editingLaneId) return;
    editingLaneId = prio.id;

    var input = document.createElement('input');
    input.type = 'text';
    input.className = 'lane-desc-input';
    input.value = prio.description || '';
    input.style.cssText = 'background:#0d1117;border:1px solid #8b949e;border-radius:4px;color:#8b949e;font-size:0.78rem;padding:2px 6px;outline:none;width:180px;';

    descSpan.parentNode.replaceChild(input, descSpan);
    input.focus();
    input.select();

    function saveDesc() {
      var newDesc = input.value.trim();
      if (newDesc !== (prio.description || '')) {
        prio.description = newDesc || '';
        persistAndRefresh();
      } else {
        refreshLaneRender();
      }
      editingLaneId = null;
    }

    input.addEventListener('blur', saveDesc);
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { input.blur(); }
      if (e.key === 'Escape') { refreshLaneRender(); editingLaneId = null; }
    });
  }

  /* ─── Add New Lane ─────────────────────────────────────────── */

  function addNewLane() {
    var data = window.__roadmapData;
    if (!data || !data.priorities) {
      showToast('No roadmap data loaded', 'error');
      return;
    }

    // Find the next available id
    var existingIds = data.priorities.map(function (p) { return p.id; });
    var nextNum = 1;
    while (existingIds.indexOf('p' + nextNum) !== -1) { nextNum++; }
    var newId = 'p' + nextNum;

    data.priorities.push({
      id: newId,
      name: 'New Priority',
      description: '',
      project_ids: [],
    });

    persistAndRefresh();
    showToast('Added new lane: ' + newId.toUpperCase());
  }

  /* ─── Delete Lane ──────────────────────────────────────────── */

  function deleteLane(prio) {
    var data = window.__roadmapData;
    if (!data || !data.priorities) return;

    var projectIds = prio.project_ids || [];
    if (projectIds.length > 0) {
      if (!confirm('Delete "' + (prio.name || prio.id) + '" and return its ' + projectIds.length + ' project(s) to Completed?')) {
        return;
      }
    }

    // Remove lane from priorities
    data.priorities = data.priorities.filter(function (p) { return p.id !== prio.id; });

    // Return projects to completed
    var completedProjects = data.completed_projects || [];
    projectIds.forEach(function (pid) {
      // Try to find the project in the full project lookup
      var lookup = {};
      (data.completed_projects || []).forEach(function (p) { lookup[p.project_id] = p; });
      (data.discontinued || []).forEach(function (p) { lookup[p.project_id] = p; });

      var proj = lookup[pid];
      if (proj && !completedProjects.some(function (p) { return p.project_id === pid; })) {
        completedProjects.unshift(proj);
      }
    });
    data.completed_projects = completedProjects;

    persistAndRefresh();
    showToast('Deleted lane: ' + (prio.name || prio.id));
  }

  /* ─── Overview Toggle ──────────────────────────────────────── */

  function toggleOverview() {
    overviewActive = !overviewActive;
    var btn = document.getElementById('overview-toggle');
    if (btn) {
      btn.textContent = overviewActive ? '▣ Cards' : '☰ Overview';
      btn.classList.toggle('active', overviewActive);
    }
    refreshLaneRender();
  }

  /* ─── Discontinued Collapse/Expand ─────────────────────────── */

  function toggleDiscontinued() {
    discontinuedExpanded = !discontinuedExpanded;
    var items = document.getElementById('disc-items');
    var toggleBtn = document.getElementById('disc-toggle-btn');
    var zone = document.getElementById('discontinued-zone');

    if (items) items.style.display = discontinuedExpanded ? '' : 'none';
    if (toggleBtn) toggleBtn.textContent = discontinuedExpanded ? '▲ Hide' : '▼ Show all';
    if (zone) {
      zone.style.minHeight = discontinuedExpanded ? '' : '60px';
    }
  }

  /* ─── Refresh Helpers ──────────────────────────────────────── */

  function refreshLaneRender() {
    var data = window.__roadmapData;
    if (!data) return;

    var completedProjects = data.completed_projects || [];
    var priorities = data.priorities || [];

    // Re-render priority lanes
    renderLaneManagement(priorities, completedProjects);

    // Re-init DnD on new cards
    if (window.__reInitDragDrop) {
      window.__reInitDragDrop();
    }

    // Update summary bar counts
    var p1Count = (priorities.find(function (p) { return p.id === 'p1'; }) || { project_ids: [] }).project_ids.length;
    var p2Count = (priorities.find(function (p) { return p.id === 'p2'; }) || { project_ids: [] }).project_ids.length;
    var p3Count = (priorities.find(function (p) { return p.id === 'p3'; }) || { project_ids: [] }).project_ids.length;
    var totalPrio = 0;
    priorities.forEach(function (p) { totalPrio += (p.project_ids || []).length; });

    document.getElementById('summary-p1').textContent = p1Count;
    document.getElementById('summary-p2').textContent = p2Count;
    document.getElementById('summary-p3').textContent = p3Count;
    document.getElementById('priority-total').textContent = totalPrio;
  }

  function persistAndRefresh() {
    var data = window.__roadmapData;
    if (!data) return;

    saveRoadmap(data)
      .then(function () {
        refreshLaneRender();
      })
      .catch(function (err) {
        console.error('Save failed:', err);
        showToast('❌ Save failed', 'error');
      });
  }

  function updatePriorityTotal() {
    var data = window.__roadmapData;
    if (!data || !data.priorities) return;
    var total = 0;
    data.priorities.forEach(function (p) { total += (p.project_ids || []).length; });
    var badge = document.getElementById('priority-total');
    if (badge) badge.textContent = total;
  }

  /* ─── CSS Injection ────────────────────────────────────────── */

  function injectStyles() {
    if (document.getElementById('roadmap-lanes-style')) return;

    var style = document.createElement('style');
    style.id = 'roadmap-lanes-style';
    style.textContent = `

      /* ── Overview Toggle ── */
      .overview-toggle-btn {
        background: transparent;
        border: 1px solid #30363d;
        color: #8b949e;
        padding: 0.35rem 0.8rem;
        border-radius: 6px;
        cursor: pointer;
        font-size: 0.8rem;
        font-weight: 600;
        transition: all 0.15s;
        margin-left: auto;
      }
      .overview-toggle-btn:hover {
        border-color: #58a6ff;
        color: #58a6ff;
      }
      .overview-toggle-btn.active {
        background: #1f6feb22;
        border-color: #58a6ff;
        color: #58a6ff;
      }

      /* ── Lane Delete Button ── */
      .lane-delete-btn {
        background: transparent;
        border: none;
        color: #484f58;
        font-size: 1.1rem;
        cursor: pointer;
        padding: 0 4px;
        margin-left: auto;
        line-height: 1;
        transition: color 0.15s;
        border-radius: 4px;
      }
      .lane-delete-btn:hover {
        color: #f85149;
        background: #da363322;
      }

      /* ── Overview Row ── */
      .lane-overview-row {
        padding: 0.5rem 0;
        line-height: 1.5;
      }

      /* ── Correlation Link ── */
      .correlation-link {
        font-size: 0.85rem;
        cursor: default;
        flex-shrink: 0;
        margin-right: 0.2rem;
      }

      /* ── Discontinued Toggle ── */
      .disc-toggle-btn {
        background: transparent;
        border: 1px solid #30363d;
        color: #8b949e;
        padding: 0.2rem 0.6rem;
        border-radius: 6px;
        cursor: pointer;
        font-size: 0.75rem;
        transition: all 0.15s;
        margin-left: auto;
      }
      .disc-toggle-btn:hover {
        border-color: #f85149;
        color: #f85149;
      }

      /* ── Section header flex adjustments ── */
      .section-header .header-spacer {
        flex: 1;
      }

      /* ── Inline edit inputs ── */
      .lane-title-input,
      .lane-desc-input {
        font-family: inherit;
      }
      .lane-title-input:focus,
      .lane-desc-input:focus {
        outline: none;
      }
    `;

    document.head.appendChild(style);
  }

  /* ─── Hook into renderRoadmap ──────────────────────────────── */

  function hookIntoRender() {
    var origRender = window.renderRoadmap;
    if (typeof origRender === 'function') {
      window.renderRoadmap = function (data) {
        origRender(data);
        // After original render completes, re-render lanes with management features
        if (data && data.priorities) {
          renderLaneManagement(data.priorities, data.completed_projects || []);
        }
        // Set up discontinued toggle
        setupDiscontinuedToggle(data);
        // Set up overview toggle button
        setupOverviewToggle();
      };
    }
  }

  /* ─── Setup Overview Toggle Button ─────────────────────────── */

  function setupOverviewToggle() {
    var sectionHeader = document.querySelector('.section-header');
    if (!sectionHeader) return;

    // Find or create the priority lanes section header
    var headers = document.querySelectorAll('.section-header h2');
    var priorityHeader = null;
    headers.forEach(function (h) {
      if (h.textContent.indexOf('Priority Lanes') !== -1) {
        priorityHeader = h.parentElement;
      }
    });

    if (!priorityHeader) return;

    // Check if toggle already exists
    if (document.getElementById('overview-toggle')) return;

    var toggleBtn = document.createElement('button');
    toggleBtn.id = 'overview-toggle';
    toggleBtn.className = 'overview-toggle-btn';
    toggleBtn.textContent = '☰ Overview';
    toggleBtn.addEventListener('click', toggleOverview);
    priorityHeader.appendChild(toggleBtn);
  }

  /* ─── Setup Discontinued Toggle ────────────────────────────── */

  function setupDiscontinuedToggle(data) {
    var sectionHeader = document.querySelectorAll('.section-header');
    var discHeader = null;
    sectionHeader.forEach(function (h) {
      var h2 = h.querySelector('h2');
      if (h2 && h2.textContent.indexOf('Discontinued') !== -1) {
        discHeader = h;
      }
    });

    if (!discHeader) return;

    // Remove existing toggle if present
    var existingToggle = document.getElementById('disc-toggle-btn');
    if (existingToggle) existingToggle.remove();

    // Update badge to show count
    var badge = discHeader.querySelector('.badge.discontinued');
    if (badge && data) {
      var discCount = (data.discontinued || []).length;
      badge.textContent = discCount;
    }

    // Add toggle button
    var toggleBtn = document.createElement('button');
    toggleBtn.id = 'disc-toggle-btn';
    toggleBtn.className = 'disc-toggle-btn';
    toggleBtn.textContent = '▼ Show all';
    discHeader.appendChild(toggleBtn);

    // Default: collapsed
    discontinuedExpanded = false;
    var items = document.getElementById('disc-items');
    if (items) items.style.display = 'none';
    var zone = document.getElementById('discontinued-zone');
    if (zone) zone.style.minHeight = '60px';

    toggleBtn.addEventListener('click', toggleDiscontinued);
  }

  /* ─── Escape HTML ──────────────────────────────────────────── */

  function escapeHtml(str) {
    if (!str) return '';
    var div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  /* ─── Init ─────────────────────────────────────────────────── */

  function init() {
    injectStyles();
    hookIntoRender();

    // If data is already loaded, apply now
    if (window.__roadmapData) {
      var data = window.__roadmapData;
      if (data.priorities) {
        renderLaneManagement(data.priorities, data.completed_projects || []);
      }
      setupOverviewToggle();
      setupDiscontinuedToggle(data);
    }

    console.log('[RoadmapLanes] Initialized — lane management, overview toggle, correlations, discontinued collapse');
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

})();
