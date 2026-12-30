const esc = (s) => String(s ?? "")
  .replace(/&/g, "&amp;")
  .replace(/</g, "&lt;")
  .replace(/>/g, "&gt;")
  .replace(/"/g, "&quot;");

async function fetchJSON(url, opts) {
  const res = await fetch(url, opts);
  if (!res.ok) throw new Error(`HTTP ${res.status}: ${await res.text()}`);
  return res.json();
}

function openModal(title, html) {
  document.getElementById("modal-title").textContent = title;
  document.getElementById("modal-body").innerHTML = html;
  document.getElementById("modal-backdrop").classList.remove("hidden");
}
document.getElementById("modal-close").onclick = () =>
  document.getElementById("modal-backdrop").classList.add("hidden");
document.getElementById("modal-backdrop").onclick = (e) => {
  if (e.target.id === "modal-backdrop")
    document.getElementById("modal-backdrop").classList.add("hidden");
};

document.querySelectorAll("#nav-tabs .tab").forEach((btn) => {
  btn.onclick = () => {
    document.querySelectorAll("#nav-tabs .tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
  };
});

async function loadOverview() {
  const ov = await fetchJSON("/api/overview");
  const m = ov.meta;
  const prov = m.provenance || { files: {} };

  document.getElementById("header-pills").innerHTML = `
    <span class="pill ${m.provenance_verified ? "ok" : "danger"}">
      SHA-256 ${m.provenance_verified ? "VERIFIED" : "MISMATCH"}
    </span>
    <span class="pill ok">Bridges: ${ov.bridges_passed}/${ov.bridges_total} Passed</span>
    <span class="pill ${(ov.finding_counts.high || 0) > 0 ? "danger" : "ok"}">
      High: ${ov.finding_counts.high || 0} · Med: ${ov.finding_counts.medium || 0}
    </span>
    <span class="pill ${ov.slices_con_ron_passed > 0 ? "ok" : "warn"}">
      con-ron Slices: ${ov.slices_con_ron_passed}/${ov.slices_total}
    </span>
  `;

  const provRows = Object.entries(prov.files || {})
    .map(([fname, info]) => `
      <tr>
        <td><code>${esc(fname)}</code></td>
        <td>${Number(info.size_bytes || 0).toLocaleString()} B</td>
        <td><span class="badge ${info.match ? "passed" : "failed"}">${info.match ? "MATCH" : "MISMATCH"}</span></td>
        <td class="hash">${esc(info.actual)}</td>
      </tr>
    `).join("");

  const ruleRows = Object.entries((m.audit_summary || {}).by_rule || {})
    .map(([k, v]) => `<tr><td><code>${esc(k)}</code></td><td>${v}</td></tr>`)
    .join("");

  document.getElementById("tab-overview").innerHTML = `
    <div class="grid-4">
      <div class="card">
        <div class="kpi-label">Challenge.lean Lines</div>
        <div class="kpi-val">${Number(m.total_lines || 0).toLocaleString()}</div>
        <div class="kpi-sub">${m.total_sections || 0} <code>new_file</code> sections</div>
      </div>
      <div class="card">
        <div class="kpi-label">Parsed Declarations</div>
        <div class="kpi-val">${Number(m.total_declarations || 0).toLocaleString()}</div>
        <div class="kpi-sub">${Number(m.total_edges || 0).toLocaleString()} dependency edges</div>
      </div>
      <div class="card">
        <div class="kpi-label">Lean 4 Bridge Proofs</div>
        <div class="kpi-val" style="color:var(--ok)">${ov.bridges_passed} / ${ov.bridges_total}</div>
        <div class="kpi-sub">3 pure-axiom · 5 direct Challenge-type · 0 local sorry</div>
      </div>
      <div class="card">
        <div class="kpi-label">Spec Findings (High / Med)</div>
        <div class="kpi-val" style="color:var(--warn)">${ov.finding_counts.high || 0} / ${ov.finding_counts.medium || 0}</div>
        <div class="kpi-sub">${ov.finding_counts.info || 0} info telemetry notes</div>
      </div>
    </div>

    <div class="card">
      <h2>Cryptographic Provenance (Pinned to Andrew V. Sutherland MIT Record)</h2>
      <p class="kpi-sub">
        Target: <a href="https://github.com/${esc(ov.repo)}/tree/${esc(ov.commit)}" target="_blank"><code>${esc(ov.repo)}@${esc(ov.commit.slice(0,12))}</code></a>
        · MIT Reference: <a href="${esc(ov.sutherland_url)}" target="_blank">${esc(ov.sutherland_url)}</a>
        · Permitted Axioms: <code>${esc(((m.comparator || {}).permitted_axioms || []).join(", "))}</code>
      </p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>File</th><th>Size</th><th>Status</th><th>SHA-256 Digest</th></tr></thead>
          <tbody>${provRows}</tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h2>Spec-Smell Audit Breakdown by Rule</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Rule ID</th><th>Count</th></tr></thead>
          <tbody>${ruleRows}</tbody>
        </table>
      </div>
    </div>
  `;
}

async function loadHeadlines() {
  const rows = await fetchJSON("/api/headlines");
  const htmlRows = rows.map((h) => `
    <tr>
      <td><a href="#" class="hl-link" data-name="${esc(h.full_name)}"><code>${esc(h.full_name)}</code></a></td>
      <td><a href="${esc(h.github_url)}" target="_blank">L${h.line_start}</a></td>
      <td>${h.clause_count}</td>
      <td>${h.transitive_deps_count}</td>
      <td>${h.custom_defs_count} / ${h.custom_structures_count}</td>
      <td>
        ${h.findings_high ? `<span class="badge high">${h.findings_high} H</span> ` : ""}
        ${h.findings_medium ? `<span class="badge medium">${h.findings_medium} M</span>` : ""}
        ${!h.findings_high && !h.findings_medium ? `<span class="badge passed">Clean</span>` : ""}
      </td>
      <td><code>${esc(h.mathlib_hooks.join(", ") || "—")}</code></td>
    </tr>
  `).join("");

  document.getElementById("tab-headlines").innerHTML = `
    <div class="card">
      <h2>29 Headline Theorems in <code>Results.*</code></h2>
      <p class="kpi-sub">Click any theorem to inspect its parsed clauses, direct dependencies, spec findings, and Lean 4 bridge proofs.</p>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Theorem</th><th>Line</th><th>Clauses</th><th>Trans. Deps</th><th>Defs / Structs</th><th>Findings</th><th>Mathlib Hooks</th></tr>
          </thead>
          <tbody>${htmlRows}</tbody>
        </table>
      </div>
    </div>
  `;

  document.querySelectorAll(".hl-link").forEach((el) => {
    el.onclick = async (e) => {
      e.preventDefault();
      const d = await fetchJSON(`/api/headlines/${encodeURIComponent(el.dataset.name)}`);
      const clausesHtml = d.clauses.map((c, i) => `<div class="code-block"><strong>Clause ${i+1}:</strong>\n${esc(c)}</div>`).join("");
      const findHtml = d.findings.length
        ? d.findings.map((f) => `<div class="finding-card ${esc(f.severity)}"><span class="badge ${esc(f.severity)}">${esc(f.severity)}</span> <code>${esc(f.rule_id)}</code> · <a href="${esc(f.github_url)}" target="_blank">L${f.line_no}</a> — ${esc(f.title)}</div>`).join("")
        : `<p class="kpi-sub">No findings in transitive dependency cone.</p>`;
      openModal(d.full_name, `
        <p><a href="${esc(d.github_url)}" target="_blank">View on GitHub (L${d.line_start}–L${d.line_end})</a> · Transitive deps: <strong>${d.transitive_deps_count}</strong></p>
        <h3>Parsed Top-Level Clauses (${d.clauses.length})</h3>
        ${clausesHtml}
        <h3>Spec Findings in Cone (${d.findings.length})</h3>
        ${findHtml}
      `);
    };
  });
}

async function loadFindings() {
  const sev = document.getElementById("f-sev")?.value || "";
  const q = document.getElementById("f-q")?.value || "";
  const params = new URLSearchParams();
  if (sev) params.set("severity", sev);
  if (q) params.set("q", q);
  const rows = await fetchJSON(`/api/findings?${params}`);

  const listHtml = rows.map((f) => `
    <div class="finding-card ${esc(f.severity)}">
      <div style="display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;align-items:center;">
        <div>
          <span class="badge ${esc(f.severity)}">${esc(f.severity)}</span>
          <code>${esc(f.rule_id)}</code>
          <strong>${esc(f.title)}</strong>
        </div>
        <div>
          <a href="${esc(f.github_url)}" target="_blank">Challenge.lean#L${f.line_no}</a>
          <select class="triage-sel" data-id="${f.id}" style="margin-left:8px;font-size:0.78rem;padding:3px 6px;">
            ${["open","confirmed_gap","benign_covered","needs_bridge"].map((s) =>
              `<option value="${s}" ${f.triage_status === s ? "selected" : ""}>${s}</option>`
            ).join("")}
          </select>
        </div>
      </div>
      <p style="margin:6px 0;font-size:0.86rem;color:var(--muted);">${esc(f.description)}</p>
      <div class="code-block">${esc(f.snippet)}</div>
      <div class="kpi-sub">Decl: <code>${esc(f.decl_full_name)}</code> · Affected headlines: <code>${esc(f.affected_headlines.slice(0,5).join(", ") || "—")}${f.affected_headlines.length > 5 ? ` (+${f.affected_headlines.length - 5} more)` : ""}</code></div>
    </div>
  `).join("");

  const container = document.getElementById("tab-findings");
  if (!document.getElementById("f-sev")) {
    container.innerHTML = `
      <div class="card">
        <h2>Calibrated Spec-Smell Findings</h2>
        <div class="toolbar">
          <select id="f-sev">
            <option value="">All severities</option>
            <option value="high" selected>High</option>
            <option value="medium">Medium</option>
            <option value="info">Info</option>
          </select>
          <input id="f-q" placeholder="Filter by rule, symbol, or text..." style="min-width:260px" />
          <button class="btn" id="f-go">Filter</button>
        </div>
        <div id="findings-list"></div>
      </div>
    `;
    document.getElementById("f-go").onclick = loadFindings;
    document.getElementById("f-sev").onchange = loadFindings;
    return loadFindings();
  }

  document.getElementById("findings-list").innerHTML = listHtml || `<p class="kpi-sub">No findings match this filter.</p>`;
  document.querySelectorAll(".triage-sel").forEach((sel) => {
    sel.onchange = async () => {
      await fetchJSON(`/api/findings/${sel.dataset.id}/triage`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ triage_status: sel.value }),
      });
    };
  });
}

async function loadBridges() {
  const rows = await fetchJSON("/api/bridges");
  const cards = rows.map((b) => `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;">
        <div>
          <span class="badge ${b.status.startsWith("passed") ? "passed" : "failed"}">${esc(b.status)}</span>
          <span class="badge info">${esc(b.check_kind)}</span>
          <strong style="margin-left:6px">${esc(b.name)}</strong>
        </div>
        <div class="kpi-sub">Target: <code>${esc(b.target_headline)}</code> · ${b.elapsed_s}s</div>
      </div>
      <p style="margin:8px 0;font-size:0.88rem">${esc(b.summary)}</p>
      <p class="kpi-sub">Lean theorem: <code>${esc(b.lean_theorem)}</code> · Axioms: <code>[${esc(b.axioms.join(", "))}]</code> · <code>${esc(b.lean_version)}</code></p>
      <div class="code-block">${esc(b.code_snippet)}</div>
    </div>
  `).join("");

  document.getElementById("tab-bridges").innerHTML = cards || `
    <div class="card">
      <h2>Lean 4 Machine-Checked Bridge Theorems</h2>
      <p class="kpi-sub">No bridge checks recorded yet. Once <code>Challenge.lean</code> finishes building, run the Lean 4 bridge verification suite to populate cryptographic axiom receipts here.</p>
    </div>
  `;
}

async function loadExplorer() {
  const slices = await fetchJSON("/api/slices");
  const sliceRows = slices.map((s) => `
    <tr>
      <td><code>${esc(s.slice_name)}</code></td>
      <td><code>${esc(s.target_names.join(", "))}</code></td>
      <td>${Number(s.decl_count).toLocaleString()}</td>
      <td>${Number(s.expr_count).toLocaleString()}</td>
      <td>${Number(s.line_count).toLocaleString()}</td>
      <td>${(s.uncompressed_bytes / 1048576).toFixed(2)} MB</td>
      <td><span class="badge ${s.con_ron_status.startsWith("passed") ? "passed" : "info"}">${esc(s.con_ron_status)}</span></td>
      <td><span class="badge ${s.con_leche_status.startsWith("passed") ? "passed" : "info"}">${esc(s.con_leche_status)}</span></td>
    </tr>
  `).join("");

  document.getElementById("tab-explorer").innerHTML = `
    <div class="card">
      <h2>Phase 2: Streaming NDJSON Export Slices (<code>con-ron</code> Unblocking)</h2>
      <p class="kpi-sub">Densely renumbered per-theorem sub-exports sliced via streaming reverse-topological bitsets (&lt;500 MB RAM even on 99.7 GB exports).</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Slice</th><th>Targets</th><th>Decls</th><th>Exprs</th><th>Lines</th><th>Size</th><th>con-ron</th><th>con-leche</th></tr></thead>
          <tbody>${sliceRows || '<tr><td colspan="8" class="kpi-sub">No slices recorded yet. Run <code>rhexas-gln slice-ndjson --verify ...</code></td></tr>'}</tbody>
        </table>
      </div>
    </div>

    <div class="card">
      <h2>Challenge.lean Declaration Explorer (5,230 Indexed Declarations)</h2>
      <div class="toolbar">
        <input id="d-q" placeholder="Search symbol or signature (e.g. IsPure, IsMaassForm, RiemannHypothesis)..." style="min-width:440px" />
        <select id="d-kind">
          <option value="">All kinds</option>
          <option value="theorem">theorem</option>
          <option value="def">def</option>
          <option value="structure">structure</option>
          <option value="abbrev">abbrev</option>
          <option value="class">class</option>
          <option value="instance">instance</option>
        </select>
        <button class="btn" id="d-go">Search</button>
      </div>
      <div id="decl-results" class="table-wrap"></div>
    </div>
  `;

  async function searchDecls() {
    const q = document.getElementById("d-q").value;
    const kind = document.getElementById("d-kind").value;
    const p = new URLSearchParams({ q, limit: "50" });
    if (kind) p.set("kind", kind);
    const items = await fetchJSON(`/api/declarations?${p}`);
    document.getElementById("decl-results").innerHTML = `
      <table>
        <thead><tr><th>Kind</th><th>Full Name</th><th>Line</th><th>Comparator</th></tr></thead>
        <tbody>${items.map((d) => `
          <tr>
            <td><code>${esc(d.kind)}</code></td>
            <td><a href="#" class="decl-link" data-id="${d.id}"><code>${esc(d.full_name)}</code></a></td>
            <td><a href="${esc(d.github_url)}" target="_blank">L${d.line_start}</a></td>
            <td>${d.in_comparator ? '<span class="badge passed">YES</span>' : "—"}</td>
          </tr>
        `).join("")}</tbody>
      </table>
    `;
    document.querySelectorAll(".decl-link").forEach((el) => {
      el.onclick = async (e) => {
        e.preventDefault();
        const dd = await fetchJSON(`/api/declarations/${el.dataset.id}`);
        openModal(dd.full_name, `
          <p><code>${esc(dd.kind)}</code> · <a href="${esc(dd.github_url)}" target="_blank">Challenge.lean#L${dd.line_start}-L${dd.line_end}</a></p>
          <h3>Signature &amp; Body</h3>
          <div class="code-block">${esc(dd.signature)}${dd.body ? "\n:=\n" + esc(dd.body) : ""}</div>
          <h3>Callees (${dd.callees.length})</h3>
          <p class="kpi-sub">${dd.callees.map((c) => `<code>${esc(c.full_name)}</code>`).join(", ") || "—"}</p>
          <h3>Callers (${dd.callers.length})</h3>
          <p class="kpi-sub">${dd.callers.map((c) => `<code>${esc(c.full_name)}</code>`).join(", ") || "—"}</p>
        `);
      };
    });
  }

  document.getElementById("d-go").onclick = searchDecls;
  document.getElementById("d-q").onkeydown = (e) => { if (e.key === "Enter") searchDecls(); };
  await searchDecls();
}

function fmtEta(sec) {
  if (sec == null || !isFinite(sec) || sec < 0) return "calculating...";
  const s = Math.round(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  if (h > 0) return `${h}h ${m}m ${r}s`;
  if (m > 0) return `${m}m ${r}s`;
  return `${r}s`;
}

function fmtBytes(b) {
  if (!b) return "0 B";
  if (b >= 1e9) return `${(b / 1e9).toFixed(2)} GB`;
  if (b >= 1e6) return `${(b / 1e6).toFixed(1)} MB`;
  if (b >= 1e3) return `${(b / 1e3).toFixed(1)} KB`;
  return `${b} B`;
}

let lastWorkerState = null;

function drawWorkerCanvas(st) {
  const canvas = document.getElementById("worker-canvas");
  if (!canvas) return;
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const W = Math.max(480, Math.floor(rect.width));
  const H = 230;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr;
    canvas.height = H * dpr;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);

  // Subtle observatory grid
  ctx.strokeStyle = "rgba(56, 189, 248, 0.07)";
  ctx.lineWidth = 1;
  for (let x = 40; x < W; x += 60) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke();
  }

  // --- LANE 1: Export Stream / Scan Head (y: 16..92) ---
  const padL = 18, padR = 18, laneW = W - padL - padR;
  ctx.fillStyle = "#8ea4c2";
  ctx.font = "600 11px ui-monospace, Consolas, monospace";
  const dirLabel = st.direction === "reverse" ? "◀ REVERSE TOPOLOGICAL SCAN (EOF → BOF)" :
                   st.direction === "forward" ? "▶ FORWARD STREAMING PASS (BOF → EOF)" :
                   "● STANDBY";
  ctx.fillText(`EXPORT STREAM SCANNER  ·  ${dirLabel}  ·  ${st.pass_name || "Idle"}`, padL, 20);

  const barY = 32, barH = 32;
  ctx.fillStyle = "#0b1322";
  ctx.strokeStyle = "#20314b";
  ctx.fillRect(padL, barY, laneW, barH);
  ctx.strokeRect(padL, barY, laneW, barH);

  // Draw deterministic pseudo-density ticks representing 1.71B declarations/expressions
  const cur = Math.max(0, Math.min(1, st.cursor_frac || 0));
  const ticks = 120;
  for (let i = 0; i < ticks; i++) {
    const f = i / ticks;
    const x = padL + f * laneW;
    const scanned = st.direction === "reverse" ? (f >= cur) : (f <= cur);
    const h = 8 + ((Math.sin(i * 1.7) * 0.5 + 0.5) * 18);
    ctx.fillStyle = scanned
      ? (st.direction === "reverse" ? "rgba(245, 158, 11, 0.55)" : "rgba(56, 189, 248, 0.55)")
      : "rgba(142, 164, 194, 0.14)";
    ctx.fillRect(x + 1, barY + (barH - h) / 2, Math.max(2, laneW / ticks - 2), h);
  }

  // Active scan head laser line
  const headX = padL + cur * laneW;
  ctx.strokeStyle = st.direction === "reverse" ? "#f59e0b" : "#34d399";
  ctx.lineWidth = 2.5;
  ctx.beginPath(); ctx.moveTo(headX, barY - 4); ctx.lineTo(headX, barY + barH + 4); ctx.stroke();

  ctx.fillStyle = "#cbd5e1";
  ctx.font = "11px ui-monospace, Consolas, monospace";
  ctx.fillText("0 GB (meta)", padL, barY + barH + 16);
  const rightLbl = st.bytes_total ? `${fmtBytes(st.bytes_total)} (EOF)` : "99.7 GB (1.71B lines)";
  const tw = ctx.measureText(rightLbl).width;
  ctx.fillText(rightLbl, padL + laneW - tw, barY + barH + 16);

  // --- LANE 2: Live Throughput Sparkline (left half) + con-ron Arena Gauge (right half) ---
  const midX = Math.floor(W * 0.56);
  const spY = 114, spH = 88, spW = midX - padL - 18;
  ctx.fillStyle = "#8ea4c2";
  ctx.font = "600 11px ui-monospace, Consolas, monospace";
  ctx.fillText(`LIVE THROUGHPUT  (${(st.rate_mb_s || 0).toFixed(2)} MB/s)`, padL, spY - 6);
  ctx.fillStyle = "#080e1a";
  ctx.strokeStyle = "#20314b";
  ctx.fillRect(padL, spY, spW, spH);
  ctx.strokeRect(padL, spY, spW, spH);

  const hist = st.rate_history || [];
  if (hist.length > 0) {
    const maxV = Math.max(1, ...hist) * 1.15;
    ctx.beginPath();
    hist.forEach((v, idx) => {
      const x = padL + (idx / Math.max(1, hist.length - 1)) * spW;
      const y = spY + spH - (v / maxV) * (spH - 12) - 4;
      if (idx === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.lineTo(padL + spW, spY + spH);
    ctx.lineTo(padL, spY + spH);
    ctx.closePath();
    ctx.fillStyle = "rgba(56, 189, 248, 0.14)";
    ctx.fill();

    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px ui-monospace, Consolas, monospace";
    ctx.fillText(`peak ${Math.max(...hist).toFixed(1)} MB/s`, padL + 8, spY + 14);
  } else {
    ctx.fillStyle = "#64748b";
    ctx.font = "11px ui-monospace, Consolas, monospace";
    ctx.fillText("Waiting for throughput samples...", padL + 12, spY + spH / 2 + 4);
  }

  // Right half: con-ron Expression Arena Comparison
  const arX = midX + 6, arW = W - arX - padR;
  ctx.fillStyle = "#8ea4c2";
  ctx.font = "600 11px ui-monospace, Consolas, monospace";
  ctx.fillText("CON-RON EXPRESSION ARENA BUDGET (1.07B SAFE LIMIT)", arX, spY - 6);
  ctx.fillStyle = "#080e1a";
  ctx.strokeStyle = "#20314b";
  ctx.fillRect(arX, spY, arW, spH);
  ctx.strokeRect(arX, spY, arW, spH);

  // Full export bar (1.71B -> overflows at 69%)
  const limitFrac = 1.071 / 1.715;
  const limX = arX + 10 + limitFrac * (arW - 20);
  // Bar 1: Monolithic export
  ctx.fillStyle = "#f87171";
  ctx.fillRect(arX + 10, spY + 18, arW - 20, 14);
  ctx.fillStyle = "#cbd5e1";
  ctx.font = "10px ui-monospace, Consolas, monospace";
  ctx.fillText("Monolithic Results-solution: 1.71B lines (OVERFLOWS @ 69%)", arX + 10, spY + 14);

  // Bar 2: Active cone slice
  const sliceLines = (st.needed_exprs || 0) + (st.needed_names || 0) + (st.needed_decls || 0);
  const sliceFrac = Math.min(1, Math.max(sliceLines > 0 ? 0.04 : 0.02, sliceLines / 1715000000));
  ctx.fillStyle = "#34d399";
  ctx.fillRect(arX + 10, spY + 56, sliceFrac * (arW - 20), 14);
  ctx.fillStyle = "#cbd5e1";
  const coneTxt = sliceLines > 0
    ? `Active Slice (${st.target_theorem || "cone"}): ${sliceLines.toLocaleString()} kept items`
    : `Target Per-Theorem Slice: dense rank1 IDs -> fits inside limit`;
  ctx.fillText(coneTxt.slice(0, 56), arX + 10, spY + 52);

  // Vertical dashed con-ron arena ceiling line
  ctx.save();
  ctx.setLineDash([4, 3]);
  ctx.strokeStyle = "#f59e0b";
  ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(limX, spY + 6); ctx.lineTo(limX, spY + spH - 6); ctx.stroke();
  ctx.restore();
  ctx.fillStyle = "#f59e0b";
  ctx.font = "10px ui-monospace, Consolas, monospace";
  ctx.fillText("con-ron limit", Math.max(arX + 10, limX - 36), spY + spH - 4);
}

function renderWorkerTab(st) {
  lastWorkerState = st;
  const stageIdx = (st.stages || []).findIndex((x) => x.id === st.stage);

  // Update persistent live banner on all tabs
  const lb = document.getElementById("live-banner");
  if (st.active) {
    lb.classList.remove("hidden");
    document.getElementById("lb-title").textContent = st.task_title;
    document.getElementById("lb-detail").textContent = st.detail;
    document.getElementById("lb-metrics").textContent =
      `${st.progress_pct.toFixed(1)}% · ${(st.rate_mb_s || 0).toFixed(1)} MB/s · ETA ${fmtEta(st.eta_s)}`;
    document.getElementById("lb-bar").style.width = `${st.progress_pct}%`;
  } else {
    lb.classList.add("hidden");
  }

  const stepperHtml = (st.stages || []).map((s, i) => {
    let cls = "";
    if (st.stage === "done" || (stageIdx >= 0 && i < stageIdx)) cls = "done";
    else if (i === stageIdx && st.active) cls = "active";
    else if (i === stageIdx && st.progress_pct >= 100) cls = "done";
    return `<div class="step-box ${cls}"><span class="step-ind"></span><span>${esc(s.label)}</span></div>`;
  }).join("");

  const disk = st.disk || {};
  const logsHtml = (st.logs || []).slice().reverse().map((l) => `
    <div class="log-row">
      <span class="log-ts">${esc((l.ts || "").slice(11, 19))} UTC</span>
      <span class="log-stage">[${esc(l.stage)}]</span>
      <span>${esc(l.msg)}</span>
    </div>
  `).join("") || `<div class="log-row"><span class="log-ts">--:--:--</span>Waiting for worker events...</div>`;

  document.getElementById("tab-worker").innerHTML = `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:12px;">
        <div>
          <h2 style="margin:0">${st.active ? "⚡ Live Verification Worker" : "Verification Worker Telemetry"}</h2>
          <div class="kpi-sub">${esc(st.task_title)} ${st.detail ? "· " + esc(st.detail) : ""}</div>
        </div>
        <div>
          <span class="pill ${st.active ? "ok" : "warn"}">${st.active ? "ACTIVE" : "STANDBY"} · ${st.progress_pct.toFixed(1)}%</span>
          <span class="pill">${(st.rate_mb_s || 0).toFixed(2)} MB/s</span>
          <span class="pill">ETA: ${fmtEta(st.eta_s)}</span>
        </div>
      </div>

      <div class="stepper">${stepperHtml}</div>

      <div class="progress-track" style="margin-bottom:14px;">
        <div class="progress-fill" style="width:${st.progress_pct}%"></div>
      </div>

      <canvas id="worker-canvas" class="viz-canvas"></canvas>
    </div>

    <div class="grid-4">
      <div class="card">
        <div class="kpi-label">Compressed .zst on C:</div>
        <div class="kpi-val">${fmtBytes(disk.zst_bytes || 0)}</div>
        <div class="kpi-sub">of ${fmtBytes(disk.zst_expected_bytes || 12176000000)}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Uncompressed .ndjson</div>
        <div class="kpi-val">${fmtBytes(disk.raw_bytes || 0)}</div>
        <div class="kpi-sub">of ~99.7 GB (1.71B lines)</div>
      </div>
      <div class="card">
        <div class="kpi-label">Active Cone Decls / Exprs</div>
        <div class="kpi-val">${Number(st.needed_decls || 0).toLocaleString()}</div>
        <div class="kpi-sub">${Number(st.needed_exprs || 0).toLocaleString()} kept expressions</div>
      </div>
      <div class="card">
        <div class="kpi-label">Target Work Unit</div>
        <div class="kpi-val" style="font-size:1.05rem;word-break:break-word;"><code>${esc(st.target_theorem || "—")}</code></div>
        <div class="kpi-sub">Updated ${esc((st.updated_at || "").slice(11, 19))} UTC</div>
      </div>
    </div>

    <div class="card">
      <h2>Live Worker Activity Feed</h2>
      <div class="log-feed">${logsHtml}</div>
    </div>
  `;

  drawWorkerCanvas(st);
}

async function pollWorker() {
  try {
    const st = await fetchJSON("/api/worker");
    renderWorkerTab(st);
  } catch (_err) {
    // ignore transient poll error during server reload
  }
}

Promise.all([loadOverview(), loadHeadlines(), loadFindings(), loadBridges(), loadExplorer(), pollWorker()])
  .catch((err) => {
    document.getElementById("tab-overview").innerHTML = `<div class="card"><h2>Error</h2><pre>${esc(err.stack || err)}</pre></div>`;
  });

setInterval(pollWorker, 1500);
window.addEventListener("resize", () => { if (lastWorkerState) drawWorkerCanvas(lastWorkerState); });
