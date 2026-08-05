/**
 * roadmap_cards.js — Project Card Rendering for Roadmap Page
 * 
 * Fetches completed projects from the local PMOrg API, renders compact
 * 200px × 120px cards with search/filter capability.
 * 
 * Exports: loadProjectCards(), filterCards(), createProjectCard()
 * 
 * Part of PROJ-PARK-2026-07-19-0004 (E2: Roadmap Project Cards)
 * Stage 2 — runs in parallel with E1 (page structure)
 */

/* ─── Color Map ────────────────────────────────────────────── */

const PATTERN_COLORS = {
  technical: '#58a6ff',  // blue
  security:  '#d29922',  // orange (task spec: business=orange)
  strategic: '#3fb950',  // green  (task spec: research=green)
  research:  '#3fb950',  // green
  business:  '#d29922',  // orange
};

function getPatternColor(patternType) {
  return PATTERN_COLORS[patternType] || '#6e7681'; // default gray
}

/* ─── Card Component ───────────────────────────────────────── */

/**
 * Create a single project card DOM element.
 * @param {Object} project - Project object from API
 * @param {string} project.project_id
 * @param {string} project.project_name
 * @param {string} project.description
 * @param {string} project.pattern_type
 * @param {number}  project.epic_count
 * @param {string} [project.completed_at] - ISO date string
 * @param {string} [project.actual_end_date]
 * @returns {HTMLElement}
 */
function createProjectCard(project) {
  const card = document.createElement('div');
  card.className = 'roadmap-card';
  card.dataset.projectId = project.project_id || '';
  card.dataset.projectName = (project.project_name || '').toLowerCase();

  const color = getPatternColor(project.pattern_type);
  const name = project.project_name || 'Unnamed Project';
  const pid = project.project_id || '';
  const desc = (project.description || '').split('\n')[0].trim() || '';
  const epicCount = project.epic_count || 0;

  // Determine completion date from best available source
  let completedDate = project.completed_at || project.actual_end_date || '';
  if (completedDate && completedDate.includes('T')) {
    completedDate = completedDate.split('T')[0];
  }

  card.style.borderLeft = `4px solid ${color}`;

  card.innerHTML = `
    <div class="card-inner">
      <div class="card-epic-badge">${epicCount} epic${epicCount !== 1 ? 's' : ''}</div>
      <div class="card-name" title="${escapeHtml(name)}">${escapeHtml(truncate(name, 50))}</div>
      <div class="card-id">${escapeHtml(pid)}</div>
      <div class="card-desc" title="${escapeHtml(desc)}">${escapeHtml(truncate(desc, 80))}</div>
      <div class="card-date">${completedDate ? 'Completed ' + escapeHtml(completedDate) : ''}</div>
    </div>
  `;

  return card;
}

/**
 * Truncate a string to maxLen chars with ellipsis.
 */
function truncate(str, maxLen) {
  if (str.length <= maxLen) return str;
  return str.slice(0, maxLen - 1) + '\u2026';
}

/**
 * Minimal HTML escaping (safe for innerHTML).
 */
function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

/* ─── Search / Filter ──────────────────────────────────────── */

/**
 * Filter visible cards by project name query (case-insensitive).
 * @param {string} query
 */
function filterCards(query) {
  const q = (query || '').trim().toLowerCase();
  const container = document.getElementById('completed-projects-grid');
  const countEl = document.getElementById('project-count');
  if (!container) return;

  const cards = container.querySelectorAll('.roadmap-card');
  let visible = 0;

  cards.forEach(card => {
    const name = (card.dataset.projectName || '');
    const match = !q || name.includes(q);
    card.style.display = match ? '' : 'none';
    if (match) visible++;
  });

  // Update count
  if (countEl) {
    countEl.textContent = visible + ' project' + (visible !== 1 ? 's' : '');
  }

  // Show/hide empty state
  let emptyEl = container.querySelector('.roadmap-empty-state');
  if (visible === 0 && cards.length > 0) {
    if (!emptyEl) {
      emptyEl = document.createElement('div');
      emptyEl.className = 'roadmap-empty-state';
      emptyEl.textContent = 'No projects match your search';
      container.appendChild(emptyEl);
    }
    emptyEl.style.display = '';
  } else if (emptyEl) {
    emptyEl.style.display = 'none';
  }
}

/**
 * Build and inject the search/filter bar into the completed section.
 */
function buildSearchBar(container) {
  const searchWrap = document.createElement('div');
  searchWrap.className = 'roadmap-search-bar';

  searchWrap.innerHTML = `
    <input type="text" id="roadmap-search-input" placeholder="Search projects\u2026" />
    <span class="roadmap-search-count" id="project-count">0 projects</span>
  `;

  container.insertBefore(searchWrap, container.firstChild);

  const input = document.getElementById('roadmap-search-input');
  if (input) {
    input.addEventListener('input', function () {
      filterCards(this.value);
    });
  }
}

/* ─── Data Fetching & Rendering ────────────────────────────── */

/**
 * Main entry point: fetch projects from the PMOrg API and render
 * completed-project cards into the #completed-projects-grid element.
 * 
 * Uses the local dashboard server API (/api/projects) which returns
 * the full project schema including pattern_type and description.
 * Falls back to the remote controller API if the local endpoint fails.
 */
async function loadProjectCards() {
  const grid = document.getElementById('completed-projects-grid');
  if (!grid) {
    console.warn('[RoadmapCards] #completed-projects-grid not found — deferring');
    return;
  }

  // Show loading state
  grid.innerHTML = '<div class="roadmap-loading">Loading projects\u2026</div>';

  try {
    // Try local API first (no auth needed, served by same dashboard server)
    const data = await fetchProjectsLocal();
    renderCompletedProjects(grid, data);
  } catch (localErr) {
    console.warn('[RoadmapCards] Local API failed, trying controller fallback:', localErr);
    try {
      const data = await fetchProjectsRemote();
      renderCompletedProjects(grid, data);
    } catch (remoteErr) {
      console.error('[RoadmapCards] Both API sources failed:', remoteErr);
      grid.innerHTML = '<div class="roadmap-empty-state">Failed to load projects. Check dashboard connection.</div>';
    }
  }
}

/**
 * Fetch projects from the local dashboard server API.
 */
async function fetchProjectsLocal() {
  const resp = await fetch('/api/projects');
  if (!resp.ok) throw new Error(`Local API HTTP ${resp.status}`);
  const json = await resp.json();
  // The /api/projects endpoint wraps projects in { projects: [...], summary: {...} }
  return json.projects || json;
}

/**
 * Fetch projects from the remote PMOrg controller API.
 * Requires PMORG_API_KEY — attempts to resolve it from the server environment
 * by hitting the local proxy, or by looking at cookie/global state.
 */
async function fetchProjectsRemote() {
  const controllerUrl = 'https://localhost:8443';
  const url = `${controllerUrl}/api/v1/pmorgan/projects`;

  // Try to get API key from a global or data attribute
  const apiKey = window.__PMORG_API_KEY || document.body.dataset.pmorgApiKey || '';
  if (!apiKey) {
    throw new Error('No API key available for remote fetch — set window.__PMORG_API_KEY or data-pmorg-api-key on <body>');
  }

  const resp = await fetch(url, {
    headers: {
      'X-API-Key': apiKey,
      'X-Agent-Id': 'hermes-node',
    },
  });
  if (!resp.ok) throw new Error(`Remote API HTTP ${resp.status}`);
  return resp.json();
}

/**
 * Render completed-project cards into the grid container.
 * @param {HTMLElement} grid - The #completed-projects-grid element
 * @param {Array|Object} data - Raw API response
 */
function renderCompletedProjects(grid, data) {
  // Normalize: data might be an array or wrapped in { projects: [...] }
  let projects = Array.isArray(data) ? data : (data.projects || []);

  // Filter to completed projects only
  const completed = projects.filter(p => {
    const s = (p.status || '').toLowerCase();
    return s === 'completed' || s === 'done' || s === 'closed';
  });

  if (completed.length === 0) {
    grid.innerHTML = '<div class="roadmap-empty-state">No completed projects yet</div>';
    return;
  }

  // Sort by completion date descending (newest first), then by name
  completed.sort((a, b) => {
    const dateA = a.completed_at || a.actual_end_date || '';
    const dateB = b.completed_at || b.actual_end_date || '';
    if (dateA && dateB) return dateB.localeCompare(dateA);
    if (dateA) return -1;
    if (dateB) return 1;
    return (a.project_name || '').localeCompare(b.project_name || '');
  });

  // Clear grid
  grid.innerHTML = '';

  // Build search bar if not already present
  if (!grid.previousElementSibling || !grid.previousElementSibling.classList.contains('roadmap-search-bar')) {
    buildSearchBar(grid.parentElement);
  }

  // Render each card with staggered fade-in
  completed.forEach((project, i) => {
    const card = createProjectCard(project);
    card.style.animationDelay = `${i * 50}ms`;
    grid.appendChild(card);
  });

  // Update count
  const countEl = document.getElementById('project-count');
  if (countEl) {
    countEl.textContent = completed.length + ' project' + (completed.length !== 1 ? 's' : '');
  }
}

/* ─── CSS Injection ─────────────────────────────────────────── */

/**
 * Inject roadmap card styles into the page. Called once on first load.
 */
function injectStyles() {
  if (document.getElementById('roadmap-cards-style')) return;

  const style = document.createElement('style');
  style.id = 'roadmap-cards-style';
  style.textContent = `

    /* ── Search Bar ── */
    .roadmap-search-bar {
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 16px;
      padding: 0 4px;
    }
    .roadmap-search-bar input {
      flex: 1;
      max-width: 320px;
      background: #161b22;
      border: 1px solid #30363d;
      border-radius: 12px;
      padding: 8px 14px;
      color: #c9d1d9;
      font-size: 13px;
      outline: none;
      transition: border-color 0.2s;
    }
    .roadmap-search-bar input:focus {
      border-color: #58a6ff;
    }
    .roadmap-search-bar input::placeholder {
      color: #484f58;
    }
    .roadmap-search-count {
      font-size: 12px;
      color: #8b949e;
      background: #161b22;
      border: 1px solid #30363d;
      border-radius: 10px;
      padding: 4px 10px;
      white-space: nowrap;
    }

    /* ── Card Grid ── */
    #completed-projects-grid {
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      padding: 4px;
      min-height: 120px;
    }

    /* ── Individual Card ── */
    .roadmap-card {
      max-width: 200px;
      min-height: 120px;
      background: #1a1a2e;
      border: 1px solid #30363d;
      border-radius: 6px;
      padding: 10px;
      position: relative;
      cursor: pointer;
      transition: box-shadow 0.2s, transform 0.15s, border-color 0.2s;
      animation: roadmap-fade-in 0.35s ease-out both;
      flex: 0 0 auto;
      display: flex;
      flex-direction: column;
    }
    .roadmap-card:hover {
      box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
      border-color: #58a6ff;
      transform: translateY(-2px);
    }

    .card-inner {
      display: flex;
      flex-direction: column;
      height: 100%;
      gap: 2px;
    }

    .card-name {
      font-weight: 700;
      font-size: 14px;
      color: #c9d1d9;
      line-height: 1.3;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
      text-overflow: ellipsis;
      word-break: break-word;
      margin-bottom: 2px;
    }

    .card-id {
      font-size: 10px;
      color: #6e7681;
      font-family: monospace;
      margin-bottom: 4px;
    }

    .card-desc {
      font-size: 12px;
      color: #8b949e;
      line-height: 1.3;
      display: -webkit-box;
      -webkit-line-clamp: 1;
      -webkit-box-orient: vertical;
      overflow: hidden;
      text-overflow: ellipsis;
      flex: 1;
    }

    .card-date {
      font-size: 10px;
      color: #484f58;
      margin-top: auto;
    }

    .card-epic-badge {
      position: absolute;
      top: 6px;
      right: 6px;
      font-size: 9px;
      font-weight: 600;
      color: #58a6ff;
      background: rgba(88, 166, 255, 0.1);
      border: 1px solid rgba(88, 166, 255, 0.25);
      border-radius: 8px;
      padding: 1px 7px;
      white-space: nowrap;
      line-height: 1.5;
    }

    /* ── States ── */
    .roadmap-loading,
    .roadmap-empty-state {
      width: 100%;
      text-align: center;
      padding: 40px 20px;
      color: #484f58;
      font-size: 14px;
    }
    .roadmap-empty-state {
      color: #6e7681;
    }

    /* ── Animation ── */
    @keyframes roadmap-fade-in {
      from { opacity: 0; transform: translateY(8px); }
      to   { opacity: 1; transform: translateY(0); }
    }
  `;

  document.head.appendChild(style);
}

/* ─── Auto-init ─────────────────────────────────────────────── */

// Inject styles on script load
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', injectStyles);
} else {
  injectStyles();
}

// Auto-run loadProjectCards when the DOM is ready and the grid exists
// Wires up via MutationObserver so it works even if roadmap.html loads
// this script before the grid element exists.
(function autoInit() {
  function tryLoad() {
    if (document.getElementById('completed-projects-grid')) {
      loadProjectCards();
      return true;
    }
    return false;
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      if (!tryLoad()) {
        // Grid not yet in DOM — observe for it
        const observer = new MutationObserver(() => {
          if (tryLoad()) observer.disconnect();
        });
        observer.observe(document.body, { childList: true, subtree: true });
      }
    });
  } else {
    if (!tryLoad()) {
      const observer = new MutationObserver(() => {
        if (tryLoad()) observer.disconnect();
      });
      observer.observe(document.body, { childList: true, subtree: true });
    }
  }
})();