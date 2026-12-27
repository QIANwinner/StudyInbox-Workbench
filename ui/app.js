let STATE = null;
let settingsLoaded = false;
let themeLoaded = false;
let dragDepth = 0;
let liveProgSnapshot = null;
let liveProgRecvAt = 0;
let pollHandle = null;
let progressFilter = "all";
let activePreviewItemId = "";
let previewAudioObj = null;

const selectedInbox = new Set();
const selectedItems = new Set();
const selectedDrills = new Set();

const KIND_ICON = {
  document: "📄", image: "🖼️", media: "🎬", subtitle: "💬", links: "🔗",
  youtube: "▶️", bilibili: "📺", arxiv: "📑", web: "🌐", processing: "⏳", other: "📎"
};
const STATUS_LABEL = {
  done: ["已完成", "done"], processing: ["处理中", "processing"], syncing: ["待入库同步", "syncing"],
  queued: ["排队中", "queued"], unsupported: ["不支持", "err"], empty_links: ["无有效链接", "err"]
};

function api() {
  if (!window.pywebview || !window.pywebview.api) {
    throw new Error("桌面桥接尚未就绪，请稍候 1 秒重试");
  }
  return window.pywebview.api;
}

function toast(msg, type = "") {
  const wrap = document.getElementById("toastWrap");
  const el = document.createElement("div");
  el.className = "toast " + type;
  el.textContent = msg;
  wrap.appendChild(el);
  setTimeout(() => { el.style.opacity = "0"; setTimeout(() => el.remove(), 220); }, 4500);
}

function esc(s) {
  return String(s || "").replace(/[&<>"']/g, m => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]));
}

/* Offline Math Formula Beautification ($...$ and \(...\)) */
const MATH_SYMS = {
  "\\alpha":"α","\\beta":"β","\\gamma":"γ","\\delta":"δ","\\epsilon":"ε","\\varepsilon":"ε",
  "\\zeta":"ζ","\\eta":"η","\\theta":"θ","\\lambda":"λ","\\mu":"μ","\\nu":"ν","\\xi":"ξ",
  "\\pi":"π","\\rho":"ρ","\\sigma":"σ","\\tau":"τ","\\phi":"φ","\\varphi":"φ","\\chi":"χ",
  "\\psi":"ψ","\\omega":"ω","\\Gamma":"Γ","\\Delta":"Δ","\\Theta":"Θ","\\Lambda":"Λ",
  "\\Pi":"Π","\\Sigma":"Σ","\\Phi":"Φ","\\Psi":"Ψ","\\Omega":"Ω",
  "\\times":"×","\\cdot":"·","\\pm":"±","\\mp":"∓","\\le":"≤","\\leq":"≤","\\ge":"≥","\\geq":"≥",
  "\\neq":"≠","\\ne":"≠","\\approx":"≈","\\equiv":"≡","\\sim":"∼","\\propto":"∝",
  "\\infty":"∞","\\partial":"∂","\\nabla":"∇","\\int":"∫","\\sum":"∑","\\prod":"∏",
  "\\to":"→","\\rightarrow":"→","\\Rightarrow":"⇒","\\leftrightarrow":"↔","\\Leftrightarrow":"⇔",
  "\\in":"∈","\\notin":"∉","\\subset":"⊂","\\subseteq":"⊆","\\cup":"∪","\\cap":"∩",
  "\\forall":"∀","\\exists":"∃","\\degree":"°","\\circ":"∘","\\ldots":"…","\\cdots":"⋯",
  "\\mathbb{R}":"ℝ","\\mathbb{C}":"ℂ","\\mathbb{Z}":"ℤ","\\mathbb{N}":"ℕ","\\mathbb{E}":"𝔼",
  "\\hat":"^","\\bar":"¯","\\vec":"→","\\,":" ","\\;":" ","\\quad":"  "
};
function _renderTexExpr(tex) {
  let s = esc(tex.trim());
  // Handle \text{...} / \mathrm{...} and \sqrt{...} first so nested \frac{1}{\sqrt{d_k}} matches cleanly
  s = s.replace(/\\(?:text|mathrm|operatorname|mathbf)\{([^{}]+)\}/g, "$1");
  for (let pass = 0; pass < 2; pass++) {
    s = s.replace(/\\sqrt\{([^{}]+)\}/g, "√($1)");
  }
  // Replace symbols (longest first) before superscripts/fractions so \mathbb{R} etc. expand cleanly
  const keys = Object.keys(MATH_SYMS).sort((a, b) => b.length - a.length);
  for (const k of keys) {
    if (s.includes(k)) s = s.split(k).join(MATH_SYMS[k]);
  }
  // Superscripts & subscripts inside braces
  s = s.replace(/\^\{([^{}]+)\}/g, "<sup>$1</sup>");
  s = s.replace(/_\{([^{}]+)\}/g, "<sub>$1</sub>");
  s = s.replace(/\^([A-Za-z0-9+\-])/g, "<sup>$1</sup>");
  s = s.replace(/_([A-Za-z0-9+\-])/g, "<sub>$1</sub>");
  // Now handle \frac{num}{den} (up to 2 nested passes)
  for (let pass = 0; pass < 2; pass++) {
    s = s.replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, '<span class="math-frac"><span class="num">$1</span><span class="den">$2</span></span>');
  }
  s = s.replace(/\\left|\\right/g, "");
  return `<span class="math-expr">${s}</span>`;
}
function formatMathHtml(raw) {
  const txt = String(raw || "");
  let out = "";
  let i = 0;
  const re = /\$\$([^$]+)\$\$|\$([^$\n]+)\$|\\\(([\s\S]*?)\\\)/g;
  let m;
  while ((m = re.exec(txt)) !== null) {
    if (m.index > i) out += esc(txt.slice(i, m.index));
    const expr = m[1] || m[2] || m[3] || "";
    out += _renderTexExpr(expr);
    i = re.lastIndex;
  }
  if (i < txt.length) out += esc(txt.slice(i));
  return out;
}

function applyThemeUI(theme) {
  const t = theme === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", t);
  document.getElementById("themeBtnLight").classList.toggle("active", t === "light");
  document.getElementById("themeBtnDark").classList.toggle("active", t === "dark");
  try { localStorage.setItem("studyinbox_theme", t); } catch (_) {}
}

async function changeTheme(theme) {
  applyThemeUI(theme);
  try { await api().set_theme(theme); }
  catch (e) { toast("切换主题失败：" + (e.message || e), "err"); }
}

try {
  const saved = localStorage.getItem("studyinbox_theme");
  if (saved === "light" || saved === "dark") applyThemeUI(saved);
} catch (_) {}

function switchPage(id) {
  document.querySelectorAll(".nav-btn").forEach(b => b.classList.toggle("active", b.dataset.page === id));
  document.querySelectorAll(".page").forEach(p => p.classList.toggle("active", p.id === "page-" + id));
  if (id === "logs") refreshLogs();
  if (id === "drills") loadWeakStats();
  if (id === "settings" && activeSettingsTab === "storage") loadStorageStats();
}

/* Collapsible Sidebar */
function applySidebarState(collapsed) {
  const shell = document.getElementById("appShell");
  const btn = document.getElementById("sidebarCollapseBtn");
  if (!shell) return;
  shell.classList.toggle("collapsed", !!collapsed);
  if (btn) btn.textContent = collapsed ? "»" : "«";
  try { localStorage.setItem("studyinbox_sidebar_collapsed", collapsed ? "1" : "0"); } catch (_) {}
}
function toggleSidebar() {
  const shell = document.getElementById("appShell");
  if (!shell) return;
  applySidebarState(!shell.classList.contains("collapsed"));
}
try {
  if (localStorage.getItem("studyinbox_sidebar_collapsed") === "1") applySidebarState(true);
} catch (_) {}

/* Feed Right Card Switcher: Links vs Quick Text Note */
function switchFeedInput(mode) {
  const isNote = mode === "note";
  document.getElementById("feedTabLinksBtn").classList.toggle("active", !isNote);
  document.getElementById("feedTabNoteBtn").classList.toggle("active", isNote);
  document.getElementById("feedPaneLinks").style.display = isNote ? "none" : "flex";
  document.getElementById("feedPaneNote").style.display = isNote ? "flex" : "none";
}
function updateQuickNoteCount() {
  const len = (document.getElementById("quickNoteBody")?.value || "").trim().length;
  const el = document.getElementById("quickNoteCount");
  if (el) el.textContent = `${len} 字` + (len < 15 ? "（至少 15 字）" : " · 已就绪");
}
function clearQuickNote() {
  document.getElementById("quickNoteTitle").value = "";
  document.getElementById("quickNoteBody").value = "";
  updateQuickNoteCount();
}
async function submitQuickNote() {
  const title = document.getElementById("quickNoteTitle").value;
  const body = document.getElementById("quickNoteBody").value;
  const cat = document.getElementById("feedCategory")?.value || "";
  const btn = document.getElementById("submitQuickNoteBtn");
  btn.disabled = true;
  try {
    const r = await api().submit_quick_note(title, body, cat);
    if (!r.ok) { toast(r.error || "投喂失败", "err"); return; }
    if (r.skipped) { toast(r.message, ""); return; }
    toast(`已投喂快速笔记 ${r.filename}（${r.size}）` + (r.auto_started ? "，已自动启动后台" : ""), "ok");
    clearQuickNote();
    refreshState();
  } catch (e) {
    toast("投喂失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

/* Selection Helpers */
function syncSelectionUI() {
  const inboxTotal = STATE ? STATE.inbox_files.length : 0;
  const itemsTotal = getFilteredItems().length;
  const drillsTotal = STATE ? STATE.drills.items.length : 0;

  const cbInbox = document.getElementById("checkAllInbox");
  const btnInbox = document.getElementById("batchDelInboxBtn");
  cbInbox.checked = inboxTotal > 0 && selectedInbox.size === inboxTotal;
  cbInbox.indeterminate = selectedInbox.size > 0 && selectedInbox.size < inboxTotal;
  btnInbox.style.display = selectedInbox.size > 0 ? "inline-flex" : "none";
  btnInbox.textContent = `批量移除 (${selectedInbox.size})`;

  const cbProg = document.getElementById("checkAllProgress");
  const btnProg = document.getElementById("batchDelProgressBtn");
  cbProg.checked = itemsTotal > 0 && selectedItems.size === itemsTotal;
  cbProg.indeterminate = selectedItems.size > 0 && selectedItems.size < itemsTotal;
  btnProg.style.display = selectedItems.size > 0 ? "inline-flex" : "none";
  btnProg.textContent = `批量同步删除 (${selectedItems.size})`;

  const cbDrills = document.getElementById("checkAllDrills");
  const btnDrills = document.getElementById("batchDelDrillsBtn");
  cbDrills.checked = drillsTotal > 0 && selectedDrills.size === drillsTotal;
  cbDrills.indeterminate = selectedDrills.size > 0 && selectedDrills.size < drillsTotal;
  btnDrills.style.display = selectedDrills.size > 0 ? "inline-flex" : "none";
  btnDrills.textContent = `批量删除 (${selectedDrills.size})`;
}

function toggleSelectOne(kind, checkbox) {
  const val = decodeURIComponent(checkbox.dataset.val);
  const set = kind === "progress" ? selectedItems : (kind === "drills" ? selectedDrills : selectedInbox);
  if (checkbox.checked) set.add(val);
  else set.delete(val);
  const row = checkbox.closest(".row");
  if (row) row.classList.toggle("selected", checkbox.checked);
  syncSelectionUI();
}

function toggleSelectAll(kind, checked) {
  if (!STATE) return;
  if (kind === "progress") {
    selectedItems.clear();
    if (checked) getFilteredItems().forEach(it => selectedItems.add(it.id));
    renderProgressList();
  } else if (kind === "drills") {
    selectedDrills.clear();
    if (checked) STATE.drills.items.forEach(d => selectedDrills.add(d.id));
    renderState(STATE);
  } else {
    selectedInbox.clear();
    if (checked) STATE.inbox_files.forEach(f => selectedInbox.add(f.name));
    renderState(STATE);
  }
}

/* Progress Search & Filter */
function setProgressFilter(f, btn) {
  progressFilter = f;
  document.querySelectorAll(".filter-chip").forEach(b => b.classList.toggle("active", b === btn));
  renderProgressList();
}

function getFilteredItems() {
  if (!STATE) return [];
  const q = (document.getElementById("progressSearch")?.value || "").trim().toLowerCase();
  return STATE.items.filter(it => {
    if (progressFilter === "doc" && !["document", "image", "other"].includes(it.kind)) return false;
    if (progressFilter === "video" && !["bilibili", "youtube", "media", "subtitle"].includes(it.kind)) return false;
    if (progressFilter === "web" && !["arxiv", "web"].includes(it.kind)) return false;
    if (q) {
      const hay = `${it.title} ${it.filename} ${it.category || ""} ${it.mode || ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderProgressList() {
  const progEl = document.getElementById("progressList");
  const list = getFilteredItems();
  if (!list.length) {
    const hasFilter = !!(document.getElementById("progressSearch")?.value.trim()) || progressFilter !== "all";
    progEl.innerHTML = hasFilter
      ? '<div class="empty">没有匹配当前搜索或类型筛选的学习成果。</div>'
      : `<div class="empty-rich">
           <div class="empty-rich-ico">📚</div>
           <h4>还没有处理完成的学习成果</h4>
           <p>拖入 PDF / 课件 / 视频，或粘贴 B站、arXiv、网页链接即可全自动生成微课、导图与闪卡</p>
           <button class="btn btn-sm btn-primary" onclick="switchPage('feed')">前往投喂资料</button>
         </div>`;
    syncSelectionUI();
    return;
  }
  progEl.innerHTML = list.map(it => {
    const [lbl, cls] = STATUS_LABEL[it.status] || [it.status, "queued"];
    const unit = it.range ? `${it.mode} · ${it.range}` : `第 ${it.end}/${it.total} ${it.kind === "web" ? "节" : "页"}`;
    const checked = selectedItems.has(it.id);
    const catBadge = it.category ? `<span class="cat-tag">${esc(it.category)}</span>` : "";
    const btns = [];
    if (it.cards_total > 0) btns.push(`<button class="btn btn-sm" data-id="${encodeURIComponent(it.id)}" onclick="openCardPreviewBtn(this)">卡片 (${it.cards_total})</button>`);
    if (it.md_rel) btns.push(`<button class="btn btn-sm btn-primary" data-obsidian="${encodeURIComponent(it.md_rel)}" onclick="openObsidianBtn(this)">${it.moc_rel && it.md_rel === it.moc_rel ? "总览" : "讲义"}</button>`);
    if (it.cv_rel) btns.push(`<button class="btn btn-sm" data-obsidian="${encodeURIComponent(it.cv_rel)}" onclick="openObsidianBtn(this)">导图</button>`);
    if (it.cards_total > 0) btns.push(`<button class="btn btn-sm" data-id="${encodeURIComponent(it.id)}" data-title="${encodeURIComponent(it.title)}" onclick="openExportModalBtn(this)" title="导出 .apkg 共享牌组或完整合并讲义">📦 导出</button>`);
    btns.push(`<button class="btn btn-sm" data-id="${encodeURIComponent(it.id)}" data-title="${encodeURIComponent(it.title)}" onclick="promptRegenerateItem(this)" title="保留原始课件/链接，用当前新设置重新制卡">🔄 重做</button>`);
    if (it.source_url) btns.push(`<button class="btn btn-sm" data-url="${encodeURIComponent(it.source_url)}" onclick="openUrlBtn(this)">原文</button>`);
    btns.push(`<button class="btn btn-sm btn-danger" data-id="${encodeURIComponent(it.id)}" data-title="${encodeURIComponent(it.title)}" onclick="promptDeleteItem(this)">删除</button>`);
    const cardMeta = it.anki_skipped
      ? "仅生成笔记（已跳过 Anki 卡片）"
      : (it.obsidian_skipped
        ? `仅制卡 · Anki 卡片 ${it.cards_done}/${it.cards_total}`
        : `Anki 卡片 ${it.cards_done}/${it.cards_total}`);
    return `<div class="row ${checked ? 'selected' : ''}">
      <input type="checkbox" class="row-check" data-val="${encodeURIComponent(it.id)}" ${checked ? 'checked' : ''} onchange="toggleSelectOne('progress', this)">
      <div class="row-icon">${KIND_ICON[it.kind] || "📚"}</div>
      <div class="row-main">
        <div class="row-title">${catBadge}${esc(it.title)}</div>
        <div class="row-sub">${esc(it.filename)} · ${esc(unit)} · ${cardMeta}</div>
      </div>
      <div class="row-actions">
        <span class="pill ${cls}">${lbl}</span>
        ${btns.join("")}
      </div>
    </div>`;
  }).join("");
  syncSelectionUI();
}

/* Main State Rendering */
function renderState(s) {
  STATE = s;
  if (!themeLoaded && s.theme) {
    applyThemeUI(s.theme);
    themeLoaded = true;
  }
  if (s.needs_setup) {
    openOnboardingWizard(s);
    return;
  }
  const wizEl = document.getElementById("onboardingOverlay");
  if (wizEl) wizEl.classList.remove("show");

  const provName = { agy: "Antigravity Gemini", openai: "OpenAI 兼容 API", ollama: "本地 Ollama" }[s.config.ai_provider || "agy"] || "AI 引擎";
  document.getElementById("sidebarEngineTag").textContent = provName + " 驱动";

  const wVal = document.getElementById("watcherVal");
  const wBtn = document.getElementById("watcherBtn");
  if (s.watcher_running) {
    wVal.innerHTML = '<span class="dot ok"></span>运行中 · 监控收件夹';
    wBtn.textContent = "停止";
    wBtn.className = "btn btn-sm btn-danger";
  } else {
    wVal.innerHTML = '<span class="dot err"></span>已暂停';
    wBtn.textContent = "启动";
    wBtn.className = "btn btn-sm btn-primary";
  }

  const aVal = document.getElementById("ankiVal");
  const aBtn = document.getElementById("ankiBtn");
  if (s.anki.connected) {
    aVal.innerHTML = `<span class="dot ok"></span>${esc(s.anki.profile)} · ${s.anki.study_notes}卡 / ${s.anki.drill_notes}错题`;
    aBtn.textContent = "同步";
    aBtn.className = "btn btn-sm";
  } else {
    aVal.innerHTML = '<span class="dot err"></span>Anki 未启动';
    aBtn.textContent = "启动 Anki";
    aBtn.className = "btn btn-sm btn-primary";
  }

  const lim = s.usage.limit === 0 ? "不限" : s.usage.limit;
  const shortModel = (s.config.ai_model || "gemini-4-neon-medium").replace("gemini-4-", "");
  document.getElementById("usageVal").textContent = `${s.usage.used} / ${lim} · ${shortModel}`;

  document.getElementById("navProgressBadge").textContent = s.items.length;
  document.getElementById("navDrillBadge").textContent = s.drills.done;

  // Prominent output switches on Feed page
  renderOutputToggleBar(s.config.make_obsidian !== false, s.config.make_anki !== false);

  // Categories selector on Feed page
  const catSel = document.getElementById("feedCategory");
  const prevCat = catSel.value || s.config.active_category || "默认";
  catSel.innerHTML = (s.categories || ["默认"]).map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
  if ((s.categories || []).includes(prevCat)) catSel.value = prevCat;

  const logBar = document.getElementById("lastLogBar");
  if (s.last_log) {
    logBar.style.display = "block";
    logBar.textContent = "后台最新动态：" + s.last_log;
  } else {
    logBar.style.display = "none";
  }

  liveProgSnapshot = s.live_progress || null;
  liveProgRecvAt = Date.now() / 1000;
  tickLiveProgress();
  scheduleNextPoll(!!(liveProgSnapshot && liveProgSnapshot.active));

  const validInbox = new Set(s.inbox_files.map(f => f.name));
  for (const v of [...selectedInbox]) if (!validInbox.has(v)) selectedInbox.delete(v);
  const validItems = new Set(s.items.map(it => it.id));
  for (const v of [...selectedItems]) if (!validItems.has(v)) selectedItems.delete(v);
  const validDrills = new Set(s.drills.items.map(d => d.id));
  for (const v of [...selectedDrills]) if (!validDrills.has(v)) selectedDrills.delete(v);

  const inboxEl = document.getElementById("inboxList");
  if (!s.inbox_files.length) {
    inboxEl.innerHTML = `<div class="empty-rich">
      <div class="empty-rich-ico">📥</div>
      <h4>AI收件夹目前是空的</h4>
      <p>把课件拖到上方、按 Ctrl+V 粘贴截图，或点下方按钮选择本地文件即可开始学习</p>
      <button class="btn btn-sm btn-primary" onclick="pickFiles()">选择本地文件</button>
    </div>`;
  } else {
    inboxEl.innerHTML = s.inbox_files.map(f => {
      const [lbl, cls] = STATUS_LABEL[f.status] || [f.status, "queued"];
      const checked = selectedInbox.has(f.name);
      return `<div class="row ${checked ? 'selected' : ''}">
        <input type="checkbox" class="row-check" data-val="${encodeURIComponent(f.name)}" ${checked ? 'checked' : ''} onchange="toggleSelectOne('inbox', this)">
        <div class="row-icon">${KIND_ICON[f.kind] || "📎"}</div>
        <div class="row-main">
          <div class="row-title">${esc(f.name)}</div>
          <div class="row-sub">${esc(f.size)} · 更新于 ${esc(f.mtime)}</div>
        </div>
        <div class="row-actions">
          <span class="pill ${cls}">${lbl}</span>
          <button class="btn btn-sm btn-danger" data-name="${encodeURIComponent(f.name)}" onclick="promptDeleteInbox(this)">移除</button>
        </div>
      </div>`;
    }).join("");
  }

  renderProgressList();

  const drillEl = document.getElementById("drillList");
  if (!s.drills.items.length) {
    drillEl.innerHTML = `<div class="empty-rich">
      <div class="empty-rich-ico">🎯</div>
      <h4>还没有错题强化记录</h4>
      <p>在 Anki 刷「AI学习」卡点过「重来」并同步到电脑后，点击下方按钮即可立刻生成变式练习</p>
      <button class="btn btn-sm btn-primary" onclick="scanDrillsNow()">🔍 立即扫描错题</button>
    </div>`;
  } else {
    drillEl.innerHTML = s.drills.items.map(d => {
      const checked = selectedDrills.has(d.id);
      const btn = d.md_rel ? `<button class="btn btn-sm btn-primary" data-obsidian="${encodeURIComponent(d.md_rel)}" onclick="openObsidianBtn(this)">打开错题讲义</button>` : "";
      const del = `<button class="btn btn-sm btn-danger" data-id="${encodeURIComponent(d.id)}" data-title="${encodeURIComponent(d.title)}" onclick="promptDeleteDrill(this)">删除</button>`;
      return `<div class="row ${checked ? 'selected' : ''}">
        <input type="checkbox" class="row-check" data-val="${encodeURIComponent(d.id)}" ${checked ? 'checked' : ''} onchange="toggleSelectOne('drills', this)">
        <div class="row-icon">🎯</div>
        <div class="row-main">
          <div class="row-title">${esc(d.title)}（${d.cards_done}/${d.cards_total} 张强化卡）</div>
          <div class="row-sub">原题：${esc(d.original)} · 来源：${esc(d.filename)} ${esc(d.range)}</div>
        </div>
        <div class="row-actions">${btn}${del}</div>
      </div>`;
    }).join("");
  }
  syncSelectionUI();

  if (!settingsLoaded) populateSettings(s);
}

function populateSettings(s) {
  const provSel = document.getElementById("setProvider");
  provSel.innerHTML = (s.providers || []).map(p => `<option value="${esc(p.id)}">${esc(p.label)}</option>`).join("");
  provSel.value = s.config.ai_provider || "agy";

  const sel = document.getElementById("setModel");
  sel.innerHTML = (s.models || []).map(m => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join("");
  const curModel = s.config.ai_model || "gemini-4-neon-medium";
  if ((s.config.ai_provider || "agy") === "agy" && !(s.models || []).some(m => m.id === curModel)) {
    sel.innerHTML += `<option value="${esc(curModel)}">${esc(curModel)}</option>`;
  }
  sel.value = curModel;

  document.getElementById("setApiBase").value = s.config.api_base || "";
  document.getElementById("setApiKey").value = s.config.api_key || "";
  document.getElementById("setOllamaUrl").value = s.config.ollama_url || "http://127.0.0.1:11434";
  document.getElementById("setCustomModel").value = (s.config.ai_provider && s.config.ai_provider !== "agy") ? curModel : "";
  document.getElementById("setReasoningEffort").value = s.config.reasoning_effort || "";
  syncProviderUI();
  syncReasoningHint("set");

  const presetWrap = document.getElementById("presetButtons");
  presetWrap.innerHTML = (s.presets || []).map((p, idx) =>
    `<button class="btn btn-sm" type="button" onclick="applyPreset(${idx})">${esc(p.label)}</button>`
  ).join("");

  document.getElementById("setPersona").value = s.config.persona || "";
  document.getElementById("setCardLang").value = s.config.card_lang || "en_exam";
  document.getElementById("setCardType").value = s.config.card_type || "basic";
  document.getElementById("setCardDensity").value = s.config.card_density || "balanced";
  document.getElementById("setCustomPrompt").value = s.config.custom_prompt || "";
  document.getElementById("setDaily").value = s.config.daily ?? 12;
  document.getElementById("setFallbackProvider").value = s.config.fallback_provider || "";
  document.getElementById("setFallbackModel").value = s.config.fallback_model || "";

  document.getElementById("setMakeObsidian").checked = s.config.make_obsidian !== false;
  document.getElementById("setMakeAnki").checked = s.config.make_anki !== false;
  document.getElementById("setStrictAudit").checked = s.config.strict_audit !== false;
  document.getElementById("setSpeech").checked = !!s.config.speech;
  const engSel = document.getElementById("setTtsEngine");
  engSel.innerHTML = (s.tts_engines || []).map(x => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join("");
  engSel.value = s.config.tts_engine || "edge";
  const voiceSel = document.getElementById("setTtsVoice");
  voiceSel.innerHTML = (s.tts_voices || []).map(x => `<option value="${esc(x.id)}">${esc(x.label)}</option>`).join("");
  voiceSel.value = s.config.tts_voice || "en-US-JennyNeural";
  document.getElementById("setSpeechEnOnly").checked = s.config.speech_english_only !== false;
  syncTtsControls();

  document.getElementById("setPractice").checked = !!s.config.practice;
  document.getElementById("setVideo").checked = !!s.config.video;
  document.getElementById("setCloud").checked = !!s.config.cloud;
  document.getElementById("setToast").checked = s.config.toast !== false;
  document.getElementById("setTray").checked = !!s.config.minimize_to_tray;
  const autoEl = document.getElementById("setAutostart");
  if (autoEl) autoEl.checked = !!s.config.autostart;
  document.getElementById("connInfo").textContent =
    `Obsidian 仓库：${s.config.root} ｜ Anki 用户：${s.config.profile}（${s.config.model}）`;
  settingsLoaded = true;
}

function applyPreset(idx) {
  const p = (STATE?.presets || [])[idx];
  if (!p) return;
  document.getElementById("setPersona").value = p.persona;
  document.getElementById("setCardLang").value = p.card_lang;
  document.getElementById("setCardType").value = p.card_type;
  setSettingsDirty(true);
  toast(`已套用预设「${p.label}」，点底部「保存设置并生效」即可应用`, "ok");
}

function syncProviderUI() {
  const p = document.getElementById("setProvider").value || "agy";
  document.getElementById("agyModelField").style.display = p === "agy" ? "flex" : "none";
  document.getElementById("customProviderBox").style.display = p === "agy" ? "none" : "block";
  document.getElementById("apiBaseField").style.display = p === "openai" ? "flex" : "none";
  document.getElementById("apiKeyField").style.display = p === "openai" ? "flex" : "none";
  document.getElementById("ollamaUrlField").style.display = p === "ollama" ? "flex" : "none";
  if (p !== "agy") scheduleModelDetect("set");
}

/* Auto Model Discovery & Reasoning Effort Helpers (shared by Settings & Wizard) */
const detectedModelsStore = { set: [], wiz: [] };
const detectTimers = { set: null, wiz: null };
const lastDetectSig = { set: "", wiz: "" };

function _detectIds(scope) {
  const s = scope === "wiz" ? "wiz" : "set";
  return {
    provider: document.getElementById(s === "wiz" ? "wizProvider" : "setProvider"),
    apiBase: document.getElementById(s === "wiz" ? "wizApiBase" : "setApiBase"),
    apiKey: document.getElementById(s === "wiz" ? "wizApiKey" : "setApiKey"),
    ollamaUrl: document.getElementById(s === "wiz" ? "wizOllamaUrl" : "setOllamaUrl"),
    status: document.getElementById(s + "ModelStatus"),
    wrap: document.getElementById(s + "ModelPickerWrap"),
    filter: document.getElementById(s + "ModelFilter"),
    select: document.getElementById(s + "ModelSelect"),
    input: document.getElementById(s + "CustomModel"),
    btn: document.getElementById(s + "FetchModelsBtn"),
    hint: document.getElementById(s + "ReasoningHint"),
  };
}

function scheduleModelDetect(scope) {
  if (detectTimers[scope]) clearTimeout(detectTimers[scope]);
  detectTimers[scope] = setTimeout(() => triggerModelDetect(scope, false), 650);
}

async function triggerModelDetect(scope, force = false) {
  const el = _detectIds(scope);
  if (!el.provider) return;
  const prov = el.provider.value || "agy";
  if (prov === "agy") return;
  const base = (el.apiBase?.value || "").trim();
  const key = (el.apiKey?.value || "").trim();
  const ollama = (el.ollamaUrl?.value || "").trim();

  if (prov === "openai") {
    if (!/^https?:\/\/.+/i.test(base) || key.length < 6) {
      if (force && el.status) {
        el.status.style.color = "var(--warn)";
        el.status.textContent = "请先填好以 http(s):// 开头的 API Base URL 和完整 API Key";
      }
      return;
    }
  } else if (prov === "ollama" && !/^https?:\/\/.+/i.test(ollama)) {
    return;
  }

  const sig = `${prov}|${base}|${key}|${ollama}`;
  if (!force && sig === lastDetectSig[scope] && detectedModelsStore[scope].length > 0) return;
  lastDetectSig[scope] = sig;

  if (el.btn) el.btn.disabled = true;
  if (el.status) {
    el.status.style.color = "var(--brand)";
    el.status.textContent = "⏳ 正在自动识别可用模型…";
  }
  try {
    const r = await api().fetch_provider_models({
      ai_provider: prov,
      api_base: base,
      api_key: key,
      ollama_url: ollama,
    });
    if (!r.ok) {
      detectedModelsStore[scope] = [];
      if (el.wrap) el.wrap.style.display = "none";
      if (el.status) {
        el.status.style.color = "var(--err)";
        el.status.textContent = "✘ " + (r.error || "未能识别模型列表");
      }
      return;
    }
    if (prov === "openai" && r.normalized_base && r.normalized_base !== base && el.apiBase) {
      el.apiBase.value = r.normalized_base;
    }
    detectedModelsStore[scope] = r.models || [];
    if (el.wrap) el.wrap.style.display = "flex";
    if (el.filter) {
      el.filter.value = "";
      el.filter.style.display = detectedModelsStore[scope].length > 10 ? "block" : "none";
    }
    renderDetectedModels(scope);
    const curVal = (el.input?.value || "").trim();
    const listIds = detectedModelsStore[scope].map(m => m.id);
    if (!curVal && listIds.length) {
      el.input.value = listIds[0];
      if (el.select) el.select.value = listIds[0];
    } else if (curVal && listIds.includes(curVal) && el.select) {
      el.select.value = curVal;
    }
    syncReasoningHint(scope);
    if (el.status) {
      el.status.style.color = "var(--ok)";
      const rCnt = detectedModelsStore[scope].filter(m => m.reasoning).length;
      el.status.textContent = `✔ 已自动识别 ${r.count} 个模型` + (rCnt ? `（含 ${rCnt} 个 🧠 推理模型）` : "") + "，请下方选择";
    }
  } catch (e) {
    if (el.status) {
      el.status.style.color = "var(--err)";
      el.status.textContent = "✘ 识别失败：" + (e.message || e);
    }
  } finally {
    if (el.btn) el.btn.disabled = false;
  }
}

function renderDetectedModels(scope) {
  const el = _detectIds(scope);
  if (!el.select) return;
  const q = (el.filter?.value || "").trim().toLowerCase();
  const all = detectedModelsStore[scope] || [];
  const list = q ? all.filter(m => m.id.toLowerCase().includes(q)) : all;
  const cur = (el.input?.value || "").trim();
  const opts = list.map(m =>
    `<option value="${esc(m.id)}">${m.reasoning ? "🧠 " : ""}${esc(m.id)}</option>`
  );
  if (cur && !list.some(m => m.id === cur)) {
    opts.unshift(`<option value="${esc(cur)}">${esc(cur)}（当前手动输入）</option>`);
  }
  el.select.innerHTML = opts.length ? opts.join("") : '<option value="">（无匹配模型）</option>';
  if (cur && [...el.select.options].some(o => o.value === cur)) {
    el.select.value = cur;
  }
}

function filterDetectedModels(scope) {
  renderDetectedModels(scope);
}

function onModelSelectChange(scope) {
  const el = _detectIds(scope);
  if (!el.select || !el.input) return;
  if (el.select.value) {
    el.input.value = el.select.value;
    if (scope === "set") setSettingsDirty(true);
    syncReasoningHint(scope);
  }
}

function syncReasoningHint(scope) {
  const el = _detectIds(scope);
  if (!el.hint || !el.input) return;
  const mid = (el.input.value || "").trim();
  const isR = /(?:^o[134](?:[-.]|$)|gpt-5|deepseek-r|reasoner|thinking|gemini-2\.5|gemini-3|claude-(?:3\.7|4|sonnet-4|opus-4)|qwq|qwen3|grok-3-mini|r1)/i.test(mid);
  if (mid && isR) {
    el.hint.style.color = "var(--brand)";
    el.hint.textContent = `🧠 检测到「${mid}」支持深度思考，可直接调节上方推理强度（低/中/高/关闭）`;
  } else {
    el.hint.style.color = "var(--muted)";
    el.hint.textContent = "支持 o3 / GPT-5 / DeepSeek-R1 / Gemini 2.5+ / Qwen3 等思考模型；非思考模型会自动兼容忽略";
  }
}

function renderOutputToggleBar(makeObs, makeAnki) {
  const obs = !!makeObs;
  const anki = !!makeAnki;
  const obsCb = document.getElementById("quickMakeObsidian");
  const ankiCb = document.getElementById("quickMakeAnki");
  if (obsCb) obsCb.checked = obs;
  if (ankiCb) ankiCb.checked = anki;
  const pObs = document.getElementById("outPillObsidian");
  const pAnki = document.getElementById("outPillAnki");
  if (pObs) {
    pObs.classList.toggle("active", obs);
    pObs.classList.toggle("off", !obs);
  }
  if (pAnki) {
    pAnki.classList.toggle("active", anki);
    pAnki.classList.toggle("off", !anki);
  }
  const subObs = document.getElementById("outSubObsidian");
  const subAnki = document.getElementById("outSubAnki");
  if (subObs) subObs.textContent = obs ? "已开启 · 生成微课讲义与思维导图" : "已关闭 · 不写入 Obsidian 笔记";
  if (subAnki) subAnki.textContent = anki ? "已开启 · 自动制卡并同步 Anki" : "已关闭 · 不生成卡片，更省额度";
  const summary = document.getElementById("outputModeSummary");
  const dropSub = document.getElementById("feedDropSub");
  if (obs && anki) {
    if (summary) summary.textContent = "当前模式：Obsidian 笔记 + Anki 卡片（即时生效）";
    if (dropSub) dropSub.textContent = "自动生成微课讲义、Canvas 导图、Anki 卡片与发音";
  } else if (obs) {
    if (summary) summary.textContent = "当前模式：仅生成 Obsidian 笔记与导图（跳过 Anki 制卡）";
    if (dropSub) dropSub.textContent = "仅生成 Obsidian 微课讲义与 Canvas 思维导图（不制卡）";
  } else {
    if (summary) summary.textContent = "当前模式：仅生成 Anki 卡片并同步（跳过 Obsidian 笔记）";
    if (dropSub) dropSub.textContent = "仅提炼高价值 Anki 卡片并同步（不写 Obsidian 笔记）";
  }
}

async function toggleOutputTarget(which, checked) {
  const obsCb = document.getElementById("quickMakeObsidian");
  const ankiCb = document.getElementById("quickMakeAnki");
  let obs = obsCb ? obsCb.checked : true;
  let anki = ankiCb ? ankiCb.checked : true;
  if (!obs && !anki) {
    // Prevent turning both off simultaneously
    if (which === "obsidian") { obs = true; if (obsCb) obsCb.checked = true; }
    else { anki = true; if (ankiCb) ankiCb.checked = true; }
    toast("Obsidian 笔记和 Anki 卡片至少要开启一项", "err");
    return;
  }
  renderOutputToggleBar(obs, anki);
  const setObs = document.getElementById("setMakeObsidian");
  const setAnki = document.getElementById("setMakeAnki");
  if (setObs) setObs.checked = obs;
  if (setAnki) setAnki.checked = anki;
  try {
    const r = await api().save_settings({ make_obsidian: obs, make_anki: anki }, false);
    if (!r.ok) {
      toast(r.error || "切换失败", "err");
      refreshState();
      return;
    }
    if (STATE && STATE.config) {
      STATE.config.make_obsidian = obs;
      STATE.config.make_anki = anki;
    }
    const msg = (obs && anki)
      ? "已切换：同时生成 Obsidian 笔记 + Anki 卡片（即时生效）"
      : (obs ? "已切换：仅生成 Obsidian 笔记与导图（已关闭 Anki 卡片）" : "已切换：仅生成 Anki 卡片（已关闭 Obsidian 笔记）");
    toast(msg, "ok");
  } catch (e) {
    toast("保存开关失败：" + (e.message || e), "err");
    refreshState();
  }
}

function syncSettingsOutputPair(which) {
  const setObs = document.getElementById("setMakeObsidian");
  const setAnki = document.getElementById("setMakeAnki");
  if (!setObs || !setAnki) return;
  if (!setObs.checked && !setAnki.checked) {
    if (which === "obsidian") setObs.checked = true;
    else setAnki.checked = true;
    toast("Obsidian 笔记和 Anki 卡片至少要开启一项", "err");
  }
}

function syncTtsControls() {
  const on = document.getElementById("setSpeech").checked;
  const eng = document.getElementById("setTtsEngine").value || "edge";
  document.getElementById("ttsSubBox").style.opacity = on ? "1" : "0.55";
  document.getElementById("ttsVoiceField").style.display = eng === "edge" ? "flex" : "none";
}

async function onCategoryChanged() {
  const val = document.getElementById("feedCategory").value;
  try { await api().save_settings({ active_category: val }, false); } catch (_) {}
}

async function refreshState(showToast = false) {
  try {
    const s = await api().get_state();
    renderState(s);
    if (showToast) toast("状态已刷新");
  } catch (e) {
    toast("刷新失败：" + (e.message || e), "err");
  }
}

/* File & Link Ingestion */
function handleImportResult(res) {
  if (!res || res.cancelled) return;
  if (!res.ok) { toast(res.error || "投放失败", "err"); return; }
  const parts = [];
  if (res.added.length) parts.push(`已投放 ${res.added.length} 个文件`);
  if (res.skipped.length) parts.push(`去重跳过 ${res.skipped.length} 个`);
  if (res.rejected.length) parts.push(`不支持 ${res.rejected.length} 个（${res.rejected[0].reason}）`);
  if (res.auto_started) parts.push("已自动启动后台处理");
  toast(parts.join("；") || "无新文件", res.added.length ? "ok" : "");
  refreshState();
}

window.__onNativeDropCancel = () => {
  dragDepth = 0;
  document.getElementById("dropOverlay").classList.remove("show");
  document.getElementById("dropzone").classList.remove("dragover");
};
window.__onNativeDropResult = (res) => { window.__onNativeDropCancel(); handleImportResult(res); };

async function pickFiles() {
  try {
    const cat = document.getElementById("feedCategory")?.value || "";
    const res = await api().pick_files(cat);
    handleImportResult(res);
  } catch (e) {
    toast("选择文件失败：" + (e.message || e), "err");
  }
}

let linkTimer = null;
async function updateLinkPreview() {
  const text = document.getElementById("linkInput").value;
  const el = document.getElementById("linkPreview");
  const bar = document.getElementById("biliPartsBar");
  if (!text.trim()) {
    el.innerHTML = '<span style="font-size:12px;color:var(--muted);">等待粘贴 B站、YouTube、arXiv 或网页链接…</span>';
    bar.classList.remove("show");
    document.getElementById("biliPartsInfo").textContent = "";
    return;
  }
  try {
    const r = await api().parse_links(text);
    bar.classList.toggle("show", !!r.bili_base);
    if (!r.links.length) {
      el.innerHTML = '<span style="font-size:12px;color:var(--err);">未识别到有效的 B站、YouTube、arXiv 或公网网页链接</span>';
    } else {
      el.innerHTML = r.links.map(x =>
        `<span class="link-tag ${x.done ? 'done' : ''}">${esc(x.platform)}${x.done ? ' (已处理)' : ''}</span>`
      ).join("") + `<span style="font-size:12px;color:var(--muted);margin-left:4px;">共识别 ${r.links.length} 条</span>`;
    }
  } catch (_) {}
}
document.getElementById("linkInput").addEventListener("input", () => {
  clearTimeout(linkTimer);
  linkTimer = setTimeout(updateLinkPreview, 180);
});

async function inspectBiliParts() {
  const btn = document.getElementById("checkPartsBtn");
  const info = document.getElementById("biliPartsInfo");
  btn.disabled = true;
  info.textContent = "查询中…";
  try {
    const r = await api().inspect_bilibili_parts(document.getElementById("linkInput").value);
    if (!r.ok) { info.textContent = ""; toast(r.error || "查询失败", "err"); return; }
    info.textContent = `共 ${r.count} 集`;
    document.getElementById("biliStartP").value = 1;
    document.getElementById("biliEndP").value = Math.min(r.count, 5);
    toast(`该 B站视频共 ${r.count} 集分 P（已预填 P1~P${Math.min(r.count, 5)}，单次上限 30 集）`, "ok");
  } catch (e) {
    info.textContent = "";
    toast("查询失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

async function expandBiliParts() {
  const text = document.getElementById("linkInput").value;
  const s = parseInt(document.getElementById("biliStartP").value || "1", 10);
  const e = parseInt(document.getElementById("biliEndP").value || "1", 10);
  try {
    const r = await api().expand_bilibili_parts(text, s, e);
    if (!r.ok) { toast(r.error || "展开失败", "err"); return; }
    document.getElementById("linkInput").value = r.urls.join("\n") + "\n";
    toast(`已展开 P${s} ~ P${e}（共 ${r.count} 条链接）`, "ok");
    updateLinkPreview();
  } catch (err) {
    toast("展开失败：" + (err.message || err), "err");
  }
}

function clearLinks() {
  document.getElementById("linkInput").value = "";
  document.getElementById("biliPartsBar").classList.remove("show");
  document.getElementById("biliPartsInfo").textContent = "";
  document.getElementById("linkPreview").innerHTML = '<span style="font-size:12px;color:var(--muted);">等待粘贴 B站、YouTube、arXiv 或网页链接…</span>';
}

async function submitLinks() {
  const text = document.getElementById("linkInput").value;
  const cat = document.getElementById("feedCategory")?.value || "";
  const btn = document.getElementById("submitLinksBtn");
  btn.disabled = true;
  try {
    const r = await api().submit_links(text, cat);
    if (!r.ok) { toast(r.error, "err"); return; }
    let msg = r.already ? `这 ${r.count} 条链接已在收件夹中` : `成功投放 ${r.count} 条链接！`;
    if (r.auto_started) msg += "（已自动启动后台处理）";
    toast(msg, "ok");
    clearLinks();
    refreshState();
  } catch (e) {
    toast("投放失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

/* Card Preview, Inline Edit, Math Rendering & Interactive Flip-Card Quiz */
let previewCardsCache = [];
let previewMode = "list";
let quizIdx = 0;
let quizFlipped = false;
let quizKnown = new Set();
let quizReview = new Set();

function openCardPreviewBtn(btn) { openCardPreview(decodeURIComponent(btn.dataset.id)); }
async function openCardPreview(itemId) {
  activePreviewItemId = itemId;
  previewMode = "list";
  quizIdx = 0;
  quizFlipped = false;
  quizKnown.clear();
  quizReview.clear();
  document.getElementById("modeListBtn")?.classList.add("active");
  document.getElementById("modeQuizBtn")?.classList.remove("active");
  const body = document.getElementById("cardPreviewBody");
  body.innerHTML = '<div class="empty">正在读取卡片…</div>';
  document.getElementById("cardPreviewModal").classList.add("show");
  try {
    const r = await api().get_item_cards(itemId);
    if (!r.ok) { body.innerHTML = `<div class="empty">${esc(r.error)}</div>`; return; }
    previewCardsCache = r.cards || [];
    document.getElementById("cardPreviewTitle").textContent = `卡片预览 · ${r.title}`;
    document.getElementById("cardPreviewSub").textContent = `共 ${previewCardsCache.length} 张卡片（已美化数学公式，支持翻卡自测、在线编辑与单卡删除）`;
    if (!previewCardsCache.length) {
      body.innerHTML = '<div class="empty">该项目目前没有卡片</div>';
      return;
    }
    renderPreviewCards(itemId);
  } catch (e) {
    body.innerHTML = `<div class="empty">读取失败：${esc(e.message || e)}</div>`;
  }
}
function setPreviewMode(mode) {
  previewMode = mode === "quiz" ? "quiz" : "list";
  document.getElementById("modeListBtn")?.classList.toggle("active", previewMode === "list");
  document.getElementById("modeQuizBtn")?.classList.toggle("active", previewMode === "quiz");
  if (!previewCardsCache.length) return;
  if (previewMode === "quiz") {
    quizFlipped = false;
    renderQuizCard();
  } else {
    renderPreviewCards(activePreviewItemId);
  }
}
function renderQuizCard() {
  const body = document.getElementById("cardPreviewBody");
  if (!previewCardsCache.length) {
    body.innerHTML = '<div class="empty">暂无可自测卡片</div>';
    return;
  }
  quizIdx = Math.max(0, Math.min(previewCardsCache.length - 1, quizIdx));
  const c = previewCardsCache[quizIdx];
  const ansHtml = quizFlipped
    ? `<div class="flip-answer-box">
         <div class="flip-answer">A：${formatMathHtml(c.answer)}</div>
         <div class="flip-reason">解析：${formatMathHtml(c.reason)}</div>
       </div>`
    : `<div class="flip-prompt">👆 点击卡片任意位置翻转查看答案与中文解析</div>`;
  body.innerHTML = `
    <div class="flip-meta">
      <span>第 <b>${quizIdx + 1}</b> / ${previewCardsCache.length} 张 · ${esc(c.location)}</span>
      <span>✅ 已掌握 ${quizKnown.size} &nbsp;｜&nbsp; 🔁 待巩固 ${quizReview.size}</span>
    </div>
    <div class="flip-card" onclick="toggleFlipAnswer()">
      <div class="flip-tag">${quizFlipped ? "答案与解析" : "问题（点击翻面）"}</div>
      <div class="flip-question">${formatMathHtml(c.question)}</div>
      ${ansHtml}
    </div>
    <div class="flip-controls">
      <div style="display:flex;gap:6px;">
        <button class="btn btn-sm" type="button" onclick="stepQuizCard(-1)" ${quizIdx === 0 ? "disabled" : ""}>⬅ 上一张</button>
        <button class="btn btn-sm" type="button" onclick="stepQuizCard(1)" ${quizIdx >= previewCardsCache.length - 1 ? "disabled" : ""}>下一张 ➡</button>
        ${c.spoken_question ? `<button class="btn btn-sm" type="button" data-spoken="${encodeURIComponent(c.spoken_question)}" onclick="playCardSpoken(this)">🔊 读题</button>` : ""}
      </div>
      <div style="display:flex;gap:6px;">
        <button class="btn btn-sm" type="button" onclick="toggleFlipAnswer()">${quizFlipped ? "隐藏答案" : "显示答案"}</button>
        <button class="btn btn-sm btn-danger" type="button" onclick="markQuizResult('again')">🔁 待巩固</button>
        <button class="btn btn-sm btn-primary" type="button" onclick="markQuizResult('known')">✅ 记住了</button>
      </div>
    </div>`;
}
function toggleFlipAnswer() {
  quizFlipped = !quizFlipped;
  renderQuizCard();
}
function stepQuizCard(delta) {
  quizIdx = Math.max(0, Math.min(previewCardsCache.length - 1, quizIdx + delta));
  quizFlipped = false;
  renderQuizCard();
}
function markQuizResult(kind) {
  if (kind === "known") { quizKnown.add(quizIdx); quizReview.delete(quizIdx); }
  else { quizReview.add(quizIdx); quizKnown.delete(quizIdx); }
  if (quizIdx < previewCardsCache.length - 1) {
    quizIdx++;
    quizFlipped = false;
    renderQuizCard();
  } else {
    toast(`本轮速刷完成：已掌握 ${quizKnown.size} 张，待巩固 ${quizReview.size} 张！`, "ok");
    renderQuizCard();
  }
}
function renderPreviewCards(itemId, editingPos = -1) {
  const body = document.getElementById("cardPreviewBody");
  body.innerHTML = previewCardsCache.map((c, i) => {
    if (i === editingPos) {
      return `
        <div class="flashcard-item" style="border-color:var(--brand);">
          <div class="flashcard-head">
            <span class="pill processing">正在编辑 #${i + 1} · ${esc(c.location)}</span>
            <div style="display:flex;gap:6px;">
              <button class="btn btn-sm" onclick="renderPreviewCards('${esc(itemId)}', -1)">取消</button>
              <button class="btn btn-sm btn-primary" id="saveCardBtn_${i}" onclick="saveEditedCard('${esc(itemId)}', ${i})">保存并同步 Anki</button>
            </div>
          </div>
          <div class="flashcard-edit">
            <label>正面问题（支持 $...$ 与 Cloze 语法）</label>
            <textarea class="input" id="editCardQ_${i}">${esc(c.question)}</textarea>
            <label>背面答案</label>
            <textarea class="input" id="editCardA_${i}">${esc(c.answer)}</textarea>
            <label>中文解析 / 易错点</label>
            <textarea class="input" id="editCardR_${i}">${esc(c.reason)}</textarea>
          </div>
        </div>`;
    }
    return `
      <div class="flashcard-item">
        <div class="flashcard-head">
          <span class="pill ${c.synced ? 'done' : 'queued'}">#${i + 1} · ${esc(c.location)} · ${c.synced ? '已入库' : '排队中'}</span>
          <div style="display:flex;gap:6px;">
            ${c.spoken_question ? `<button class="btn btn-sm" data-spoken="${encodeURIComponent(c.spoken_question)}" onclick="playCardSpoken(this)">🔊 读题</button>` : ""}
            <button class="btn btn-sm" onclick="renderPreviewCards('${esc(itemId)}', ${i})">✏️ 编辑</button>
            <button class="btn btn-sm btn-danger" onclick="deleteOneCard('${esc(itemId)}','${esc(c.batch)}',${c.index})">删除此卡</button>
          </div>
        </div>
        <div class="flashcard-q">Q：${formatMathHtml(c.question)}</div>
        <div class="flashcard-a">A：${formatMathHtml(c.answer)}</div>
        <div class="flashcard-r">解析：${formatMathHtml(c.reason)}</div>
      </div>`;
  }).join("");
}
async function saveEditedCard(itemId, pos) {
  const c = previewCardsCache[pos];
  if (!c) return;
  const q = document.getElementById(`editCardQ_${pos}`).value;
  const a = document.getElementById(`editCardA_${pos}`).value;
  const rsn = document.getElementById(`editCardR_${pos}`).value;
  const btn = document.getElementById(`saveCardBtn_${pos}`);
  btn.disabled = true;
  btn.textContent = "同步中…";
  try {
    const res = await api().update_single_card(itemId, c.batch, c.index, q, a, rsn);
    if (!res.ok) { toast(res.error || "保存失败", "err"); btn.disabled = false; btn.textContent = "保存并同步 Anki"; return; }
    let msg = res.anki_updated > 0
      ? (res.ankiweb_synced ? "已保存并同步更新 Anki 与 AnkiWeb！" : "已保存并更新本地 Anki 卡片！")
      : "已保存到本地记录" + (res.warning ? `（Anki 未同步：${res.warning}）` : "");
    toast(msg, "ok");
    await openCardPreview(itemId);
  } catch (e) {
    toast("保存失败：" + (e.message || e), "err");
    btn.disabled = false;
    btn.textContent = "保存并同步 Anki";
  }
}
function closeCardPreview() {
  document.getElementById("cardPreviewModal").classList.remove("show");
}

/* Skip Current Running Task */
async function skipCurrentTask() {
  const btn = document.getElementById("skipTaskBtn");
  if (btn) { btn.disabled = true; btn.textContent = "跳过中…"; }
  try {
    const r = await api().skip_current_task();
    toast(r.ok ? r.message : (r.error || "跳过失败"), r.ok ? "ok" : "err");
  } catch (e) {
    toast("跳过失败：" + (e.message || e), "err");
  } finally {
    setTimeout(() => { if (btn) { btn.disabled = false; btn.textContent = "跳过本任务"; } }, 1500);
  }
}

/* One-Click Exam Cheat Sheet & Mock Quiz */
async function generateExamPack(sourcePage) {
  const btnId = sourcePage === "drills" ? "examPackDrillsBtn" : "examPackProgressBtn";
  const btn = document.getElementById(btnId);
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ AI 生成中…";
  try {
    const ids = sourcePage === "progress" ? [...selectedItems] : [];
    const r = await api().generate_exam_pack(ids, true);
    if (!r.ok) { toast(r.error || "生成失败", "err"); return; }
    toast(`已生成《${r.title}》，正在 Obsidian 中打开…`, "ok");
    if (r.md_rel) await openInObsidian(r.md_rel);
  } catch (e) {
    toast("生成考前速查表失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}
async function playCardSpoken(btn) {
  const txt = decodeURIComponent(btn.dataset.spoken);
  btn.disabled = true;
  try {
    const eng = STATE?.config?.tts_engine || "edge";
    const voice = STATE?.config?.tts_voice || "en-US-JennyNeural";
    const r = await api().preview_tts(eng, voice, txt);
    if (!r.ok) { toast(r.error || "播放失败", "err"); return; }
    if (previewAudioObj) previewAudioObj.pause();
    previewAudioObj = new Audio(r.audio_uri);
    previewAudioObj.play().catch(() => {});
  } finally {
    btn.disabled = false;
  }
}
async function deleteOneCard(itemId, batchName, cardIndex) {
  try {
    const r = await api().delete_single_card(itemId, batchName, cardIndex);
    if (!r.ok) { toast(r.error || "删除失败", "err"); return; }
    toast(r.ankiweb_synced ? "已删除该卡片并同步至 AnkiWeb" : "已删除该卡片（未完成云端同步）", "ok");
    await openCardPreview(itemId);
    await refreshState();
  } catch (e) {
    toast("删除失败：" + (e.message || e), "err");
  }
}

/* Drills & Weak Stats */
async function scanDrillsNow() {
  const btn = document.getElementById("scanDrillsBtn");
  btn.disabled = true;
  btn.textContent = "扫描中…";
  try {
    const r = await api().scan_drills_now();
    toast(r.ok ? r.message : (r.error || "扫描失败"), r.ok ? "ok" : "err");
    await refreshState();
    await loadWeakStats();
  } catch (e) {
    toast("扫描失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "🔍 立即扫描错题";
  }
}

async function loadWeakStats() {
  const barsEl = document.getElementById("weakDeckBars");
  const topEl = document.getElementById("weakTopCards");
  const subEl = document.getElementById("weakStatsSub");
  try {
    const r = await api().get_weak_stats();
    if (!r.connected) {
      subEl.textContent = "Anki 未启动，打开桌面 Anki 后即可查看近 30 天薄弱点统计";
      barsEl.innerHTML = '<div class="empty" style="padding:14px;">请先启动桌面 Anki</div>';
      topEl.innerHTML = '<div class="empty" style="padding:14px;">--</div>';
      return;
    }
    subEl.textContent = `近 30 天累计按「重来」${r.total_again} 次，涉及 ${r.weak_cards} 张薄弱卡片`;
    if (!r.by_deck.length) {
      barsEl.innerHTML = '<div class="empty" style="padding:14px;">近 30 天暂无「重来」记录，继续保持！</div>';
      topEl.innerHTML = '<div class="empty" style="padding:14px;">暂无高频遗忘卡片</div>';
      return;
    }
    const maxC = Math.max(...r.by_deck.map(x => x.count), 1);
    barsEl.innerHTML = r.by_deck.map(x => `
      <div class="weak-bar-row">
        <span class="weak-bar-name" title="${esc(x.deck)}">${esc(x.deck)}</span>
        <div class="weak-bar-track"><div class="weak-bar-fill" style="width:${Math.round(x.count / maxC * 100)}%"></div></div>
        <span class="weak-bar-num">${x.count}次</span>
      </div>
    `).join("");
    topEl.innerHTML = r.top_cards.map(c => `
      <div class="row" style="padding:8px 11px;">
        <div class="row-main">
          <div class="row-title" style="font-size:12.5px;">${formatMathHtml(c.question)}</div>
          <div class="row-sub">${esc(c.deck)}</div>
        </div>
        <span class="pill err">重来 ${c.again_count} 次</span>
      </div>
    `).join("");
  } catch (e) {
    barsEl.innerHTML = `<div class="empty">统计失败：${esc(e.message || e)}</div>`;
  }
}

/* Watcher, Anki, Quota, Settings, Logs */
async function retryWatcherNow() {
  const btn = document.getElementById("retryNowBtn");
  btn.disabled = true;
  try {
    const r = await api().restart_watcher();
    toast(r.ok ? "已重启后台并立即开始处理队列" : (r.error || "重试失败"), r.ok ? "ok" : "err");
    await refreshState();
  } catch (e) {
    toast("重试失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

async function toggleWatcher() {
  const btn = document.getElementById("watcherBtn");
  btn.disabled = true;
  try {
    if (!STATE) await refreshState();
    if (STATE && STATE.watcher_running) {
      await api().stop_watcher();
      toast("已停止 StudyInbox 后台服务");
    } else {
      const r = await api().start_watcher();
      toast(r.ok ? "StudyInbox 后台已启动" : r.error, r.ok ? "ok" : "err");
    }
    await refreshState();
  } catch (e) {
    toast("操作失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

async function ankiAction() {
  const btn = document.getElementById("ankiBtn");
  btn.disabled = true;
  try {
    if (!STATE) await refreshState();
    if (!STATE || !STATE.anki.connected) {
      const r = await api().start_anki();
      toast(r.ok ? "正在启动 Anki，请稍候几秒…" : r.error, r.ok ? "ok" : "err");
      setTimeout(() => refreshState(), 4000);
    } else {
      const r = await api().sync_anki();
      toast(r.ok ? r.message : "同步失败：" + r.error, r.ok ? "ok" : "err");
    }
  } catch (e) {
    toast("Anki 操作失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

async function checkQuota() {
  const btn = document.getElementById("quotaBtn");
  btn.disabled = true;
  toast("正在检测当前 AI 后端状态与额度…");
  try {
    const r = await api().check_agy_usage(true);
    if (r.ok) toast(r.lines || r.message || "状态正常", "ok");
    else toast("检测失败：" + r.error, "err");
  } catch (e) {
    toast("检测失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

async function testProvider() {
  const btn = document.getElementById("testProviderBtn");
  btn.disabled = true;
  const prov = document.getElementById("setProvider").value;
  const model = prov === "agy" ? document.getElementById("setModel").value : document.getElementById("setCustomModel").value;
  try {
    const r = await api().test_provider({
      ai_provider: prov,
      ai_model: model,
      api_base: document.getElementById("setApiBase").value,
      api_key: document.getElementById("setApiKey").value,
      ollama_url: document.getElementById("setOllamaUrl").value,
    });
    toast(r.ok ? r.message : "连接失败：" + r.error, r.ok ? "ok" : "err");
  } catch (e) {
    toast("测试失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
  }
}

async function previewTts() {
  const btn = document.getElementById("previewTtsBtn");
  const engine = document.getElementById("setTtsEngine").value || "edge";
  const voice = document.getElementById("setTtsVoice").value || "en-US-JennyNeural";
  btn.disabled = true;
  btn.textContent = "生成中…";
  try {
    const r = await api().preview_tts(engine, voice, "");
    if (!r.ok) { toast(r.error || "试听失败", "err"); return; }
    if (previewAudioObj) previewAudioObj.pause();
    previewAudioObj = new Audio(r.audio_uri);
    previewAudioObj.play().catch(() => {});
    const note = (engine === "edge" && r.actual_engine === "sapi")
      ? "Edge 网络暂不可用，已自动降级使用本地 SAPI 播放"
      : `正在试听：${r.actual_engine === "edge" ? voice : "Windows 本地 SAPI"}`;
    toast(note, "ok");
  } catch (e) {
    toast("试听失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "🔊 试听当前音色";
  }
}

/* Settings Sub-tabs, Dirty-State Bar & Storage Maintenance */
let activeSettingsTab = "ai";
function switchSettingsTab(tab) {
  activeSettingsTab = tab;
  document.querySelectorAll("#settingsTabs .seg-tab").forEach(b => b.classList.toggle("active", b.dataset.stab === tab));
  document.querySelectorAll(".settings-pane").forEach(p => p.classList.toggle("active", p.id === "stab-" + tab));
  if (tab === "storage") loadStorageStats();
}
function setSettingsDirty(dirty) {
  const bar = document.getElementById("dirtyBar");
  if (bar) bar.classList.toggle("show", !!dirty);
}
function revertSettings() {
  if (!STATE) return;
  settingsLoaded = false;
  populateSettings(STATE);
  setSettingsDirty(false);
  toast("已还原为上次保存的设置");
}
async function loadStorageStats() {
  try {
    const r = await api().get_storage_stats();
    if (!r.ok) return;
    document.getElementById("stVoiceSize").textContent = r.voice_size;
    document.getElementById("stVoiceCnt").textContent = `${r.voice_count} 个音频`;
    document.getElementById("stTempSize").textContent = r.temp_size;
    document.getElementById("stTempCnt").textContent = `${r.temp_count} 个文件`;
    document.getElementById("stTotalSize").textContent = r.total_state_size;
    document.getElementById("stTotalCnt").textContent = `${r.total_state_files} 个文件`;
    document.getElementById("stWhisperSize").textContent = r.whisper_cache_size;
  } catch (_) {}
}
async function clearAppCache(which) {
  try {
    const r = await api().clear_cache(which);
    if (!r.ok) { toast(r.error || "清理失败", "err"); return; }
    toast(`已清理 ${r.removed} 个缓存文件，释放 ${r.freed} 空间`, "ok");
    if (r.stats) {
      document.getElementById("stVoiceSize").textContent = r.stats.voice_size;
      document.getElementById("stVoiceCnt").textContent = `${r.stats.voice_count} 个音频`;
      document.getElementById("stTempSize").textContent = r.stats.temp_size;
      document.getElementById("stTempCnt").textContent = `${r.stats.temp_count} 个文件`;
      document.getElementById("stTotalSize").textContent = r.stats.total_state_size;
      document.getElementById("stTotalCnt").textContent = `${r.stats.total_state_files} 个文件`;
    }
  } catch (e) {
    toast("清理失败：" + (e.message || e), "err");
  }
}
function reopenOnboardingWizard() {
  if (!STATE) return;
  const closeBtn = document.getElementById("wizCloseBtn");
  if (closeBtn) closeBtn.style.display = "inline-flex";
  wizStep = 1;
  openOnboardingWizard(STATE);
  if (STATE.config?.root) document.getElementById("wizRoot").value = STATE.config.root;
  wizRenderStep();
}
function closeOnboardingWizard() {
  document.getElementById("onboardingOverlay")?.classList.remove("show");
}

async function saveSettings() {
  try {
    const prov = document.getElementById("setProvider").value || "agy";
    const model = prov === "agy" ? document.getElementById("setModel").value : document.getElementById("setCustomModel").value;
    const patch = {
      ai_provider: prov,
      ai_model: model,
      api_base: document.getElementById("setApiBase").value,
      api_key: document.getElementById("setApiKey").value,
      ollama_url: document.getElementById("setOllamaUrl").value,
      reasoning_effort: document.getElementById("setReasoningEffort").value,
      fallback_provider: document.getElementById("setFallbackProvider").value,
      fallback_model: document.getElementById("setFallbackModel").value,
      persona: document.getElementById("setPersona").value,
      card_lang: document.getElementById("setCardLang").value,
      card_type: document.getElementById("setCardType").value,
      card_density: document.getElementById("setCardDensity").value,
      custom_prompt: document.getElementById("setCustomPrompt").value,
      daily: parseInt(document.getElementById("setDaily").value || "12", 10),
      make_obsidian: document.getElementById("setMakeObsidian").checked,
      make_anki: document.getElementById("setMakeAnki").checked,
      strict_audit: document.getElementById("setStrictAudit").checked,
      speech: document.getElementById("setSpeech").checked,
      tts_engine: document.getElementById("setTtsEngine").value,
      tts_voice: document.getElementById("setTtsVoice").value,
      speech_english_only: document.getElementById("setSpeechEnOnly").checked,
      practice: document.getElementById("setPractice").checked,
      video: document.getElementById("setVideo").checked,
      cloud: document.getElementById("setCloud").checked,
      toast: document.getElementById("setToast").checked,
      minimize_to_tray: document.getElementById("setTray").checked,
      autostart: !!document.getElementById("setAutostart")?.checked,
    };
    const r = await api().save_settings(patch, true);
    if (!r.ok) { toast(r.error, "err"); return; }
    setSettingsDirty(false);
    toast(r.restarted ? "设置已保存并自动重启后台生效" : "设置已保存", "ok");
    settingsLoaded = false;
    refreshState();
  } catch (e) {
    toast("保存失败：" + (e.message || e), "err");
  }
}

/* Color-Coded Logs + Live Filter */
let rawWatcherLog = "";
function renderLogBox() {
  const box = document.getElementById("watcherLogBox");
  const q = (document.getElementById("logSearchInput")?.value || "").trim().toLowerCase();
  const lines = (rawWatcherLog || "").split(/\r?\n/).filter(l => l.trim());
  const filtered = q ? lines.filter(l => l.toLowerCase().includes(q)) : lines;
  if (!filtered.length) {
    box.innerHTML = `<div class="log-line" style="color:var(--muted);">${q ? "没有匹配该关键字的日志行" : "暂无日志"}</div>`;
    return;
  }
  box.innerHTML = filtered.map(ln => {
    let cls = "";
    if (ln.startsWith("---")) cls = "head";
    else if (/错误|失败|异常|未能|Error|Traceback|401|403/.test(ln)) cls = "err";
    else if (/暂缓|重试|跳过|排队|离线|限流|cooldown/.test(ln)) cls = "warn";
    else if (/已检查入库|已完成|已恢复|已请求|成功/.test(ln)) cls = "ok";
    const m = ln.match(/^(\d{2}-\d{2}\s+\d{2}:\d{2})\s+(.*)$/);
    const body = m ? `<span class="log-ts">${esc(m[1])}</span>${esc(m[2])}` : esc(ln);
    return `<div class="log-line ${cls}">${body}</div>`;
  }).join("");
  box.scrollTop = box.scrollHeight;
}

async function refreshLogs() {
  try {
    const r = await api().get_logs();
    rawWatcherLog = r.watcher_log || "";
    renderLogBox();
    const errCard = document.getElementById("aiErrCard");
    if (r.ai_error) {
      errCard.style.display = "block";
      document.getElementById("aiErrBox").textContent = r.ai_error;
    } else {
      errCard.style.display = "none";
    }
  } catch (e) {
    toast("读取日志失败：" + (e.message || e), "err");
  }
}

async function clearLogs() {
  try {
    const r = await api().clear_logs();
    if (r.ok) { toast("已清空运行日志与旧报错记录", "ok"); refreshLogs(); refreshState(); }
    else toast(r.error || "清空失败", "err");
  } catch (e) {
    toast("清空失败：" + (e.message || e), "err");
  }
}

async function openFolder(w) {
  try { const r = await api().open_folder(w); if (!r.ok) toast(r.error || "打开失败", "err"); }
  catch (e) { toast("打开目录失败：" + (e.message || e), "err"); }
}
async function openInObsidian(rel) {
  try { await api().open_in_obsidian(rel); }
  catch (e) { toast("打开 Obsidian 失败：" + (e.message || e), "err"); }
}
function openObsidianBtn(btn) { openInObsidian(decodeURIComponent(btn.dataset.obsidian)); }
async function openUrlBtn(btn) {
  try { await api().open_url(decodeURIComponent(btn.dataset.url)); }
  catch (e) { toast("打开链接失败：" + (e.message || e), "err"); }
}

/* Modals for Single & Batch Synced Delete */
let pendingModalAction = null;
function openModal(title, targetText, bullets, confirmLabel, onConfirm) {
  document.getElementById("modalTitle").textContent = title;
  document.getElementById("modalTarget").textContent = targetText;
  document.getElementById("modalDesc").innerHTML = bullets.map(b => `<li>${esc(b)}</li>`).join("");
  const cBtn = document.getElementById("modalConfirmBtn");
  cBtn.textContent = confirmLabel || "确认删除";
  cBtn.disabled = false;
  document.getElementById("modalCancelBtn").disabled = false;
  pendingModalAction = onConfirm;
  document.getElementById("confirmModal").classList.add("show");
}
function closeModal() {
  document.getElementById("confirmModal").classList.remove("show");
  pendingModalAction = null;
}
async function runModalConfirm() {
  if (!pendingModalAction) return;
  const cBtn = document.getElementById("modalConfirmBtn");
  const cancelBtn = document.getElementById("modalCancelBtn");
  cBtn.disabled = true;
  cancelBtn.disabled = true;
  cBtn.textContent = "正在同步删除…";
  try {
    await pendingModalAction();
    closeModal();
  } catch (e) {
    toast("删除失败：" + (e.message || e), "err");
    cBtn.disabled = false;
    cancelBtn.disabled = false;
    cBtn.textContent = "确认同步删除";
  }
}

/* Export (.apkg / Merged .md) & Regenerate Item */
let activeExportItemId = "";
function openExportModalBtn(btn) {
  activeExportItemId = decodeURIComponent(btn.dataset.id);
  document.getElementById("exportModalTitle").textContent = decodeURIComponent(btn.dataset.title);
  document.getElementById("exportModal").classList.add("show");
}
function closeExportModal() {
  document.getElementById("exportModal").classList.remove("show");
}
async function runExportItem(fmt) {
  if (!activeExportItemId) return;
  const btn = document.getElementById(fmt === "apkg" ? "exportApkgBtn" : "exportMdBtn");
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = "正在导出…";
  try {
    const r = await api().export_item(activeExportItemId, fmt);
    if (!r.ok) { toast(r.error || "导出失败", "err"); return; }
    toast(`已导出 ${r.filename}（${r.size}），已为你打开所在目录`, "ok");
    closeExportModal();
  } catch (e) {
    toast("导出失败：" + (e.message || e), "err");
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

function promptRegenerateItem(btn) {
  const id = decodeURIComponent(btn.dataset.id);
  const title = decodeURIComponent(btn.dataset.title);
  openModal("确认用当前设置重新生成该项目？", title, [
    "保留 AI收件夹 中的原始课件或课程链接不动",
    "清除该项目旧版 Obsidian 讲义、导图与 Anki 子牌组卡片",
    "立即唤醒后台，使用当前最新的 AI 引擎、制卡语言、模板与密度重新生成"
  ], "确认重新生成", async () => {
    const r = await api().regenerate_item(id);
    if (!r.ok) throw new Error(r.error || "重做失败");
    toast(`已触发重新生成「${r.filename}」` + (r.warning ? `（提示：${r.warning}）` : ""), "ok");
    await refreshState();
  });
}

function promptDeleteItem(btn) {
  const id = decodeURIComponent(btn.dataset.id);
  const title = decodeURIComponent(btn.dataset.title);
  openModal("确认同步删除整个学习项目？", title, [
    "删除 Obsidian 中该项目的微课讲义、Canvas 思维导图及关联错题讲义",
    "删除 Anki 对应子牌组（AI学习 / AI错题强化）与全部卡片，并立即同步至 AnkiWeb",
    "移除 AI收件夹中对应的源文件或链接，防止后台重复生成",
    "不会影响你原有的其他笔记、牌组和学习记录"
  ], "确认同步删除", async () => {
    const r = await api().delete_item(id);
    if (!r.ok) { toast(r.error || "删除失败", "err"); return; }
    selectedItems.delete(id);
    let msg = `已删除项目（Anki 删除 ${r.deleted_notes} 张卡、Obsidian 删除 ${r.removed_obsidian.length} 项）`;
    msg += r.ankiweb_synced ? "，已同步至 AnkiWeb" : `（AnkiWeb 同步未完成：${r.sync_error}）`;
    toast(msg, r.ankiweb_synced ? "ok" : "err");
    await refreshState();
  });
}

function promptDeleteDrill(btn) {
  const id = decodeURIComponent(btn.dataset.id);
  const title = decodeURIComponent(btn.dataset.title);
  openModal("确认同步删除该条错题强化？", title, [
    "删除 Anki「AI错题强化」中该批强化卡片，并立即同步至 AnkiWeb",
    "删除 Obsidian「AI学习笔记/错题强化」中对应的讲义文件",
    "原学习卡片和原学习记录完全保留"
  ], "确认删除强化题", async () => {
    const r = await api().delete_drill(id);
    if (!r.ok) { toast(r.error || "删除失败", "err"); return; }
    selectedDrills.delete(id);
    let msg = `已删除 ${r.deleted_notes} 张错题强化卡与讲义`;
    msg += r.ankiweb_synced ? "，已同步至 AnkiWeb" : `（AnkiWeb 同步未完成：${r.sync_error}）`;
    toast(msg, r.ankiweb_synced ? "ok" : "err");
    await refreshState();
  });
}

function promptDeleteInbox(btn) {
  const name = decodeURIComponent(btn.dataset.name);
  openModal("从 AI收件夹移除该文件？", name, [
    "仅删除 Obsidian AI收件夹中的这个原始文件/链接清单",
    "若需连同笔记、导图和 AnkiWeb 卡片一并删除，请到「学习成果」页操作"
  ], "确认移除", async () => {
    const r = await api().delete_inbox_file(name);
    if (!r.ok) { toast(r.error || "移除失败", "err"); return; }
    selectedInbox.delete(name);
    toast(`已从 AI收件夹移除：${r.filename}`, "ok");
    await refreshState();
  });
}

function promptBatchDeleteItems() {
  const ids = [...selectedItems];
  if (!ids.length) return;
  const titles = (STATE?.items || []).filter(it => selectedItems.has(it.id)).map(it => it.title);
  const preview = titles.slice(0, 4).join("、") + (titles.length > 4 ? ` 等共 ${titles.length} 项` : "");
  openModal(`确认批量同步删除 ${ids.length} 个学习项目？`, preview, [
    `同步删除这 ${ids.length} 个项目在 Obsidian 中的全部讲义、Canvas 导图及关联错题讲义`,
    "删除 Anki 对应子牌组与全部卡片，并合并执行一次 AnkiWeb 同步",
    "同步移除 AI收件夹中对应的源文件或链接，防止后台重新处理",
    "不会影响你原有的其他笔记、牌组和学习记录"
  ], `确认同步删除 (${ids.length})`, async () => {
    const r = await api().delete_items(ids);
    if (!r.ok) { toast(r.error || "批量删除失败", "err"); return; }
    ids.forEach(id => selectedItems.delete(id));
    let msg = `已批量删除 ${r.deleted_count} 个项目（共删 ${r.deleted_notes} 张 Anki 卡）`;
    msg += r.ankiweb_synced ? "，已同步至 AnkiWeb" : `（AnkiWeb 同步未完成：${r.sync_error}）`;
    toast(msg, r.ankiweb_synced ? "ok" : "err");
    await refreshState();
  });
}

function promptBatchDeleteDrills() {
  const ids = [...selectedDrills];
  if (!ids.length) return;
  const titles = (STATE?.drills?.items || []).filter(d => selectedDrills.has(d.id)).map(d => d.title);
  const preview = titles.slice(0, 4).join("、") + (titles.length > 4 ? ` 等共 ${titles.length} 条` : "");
  openModal(`确认批量删除 ${ids.length} 条错题强化？`, preview, [
    "删除 Anki「AI错题强化」中选中的强化卡片，并立即同步至 AnkiWeb",
    "删除 Obsidian「AI学习笔记/错题强化」中对应的讲义文件",
    "原学习卡片和原学习记录完全保留"
  ], `确认批量删除 (${ids.length})`, async () => {
    const r = await api().delete_drills(ids);
    if (!r.ok) { toast(r.error || "批量删除失败", "err"); return; }
    ids.forEach(id => selectedDrills.delete(id));
    let msg = `已批量删除 ${r.deleted_count} 条错题强化（共 ${r.deleted_notes} 张卡）`;
    msg += r.ankiweb_synced ? "，已同步至 AnkiWeb" : `（AnkiWeb 同步未完成：${r.sync_error}）`;
    toast(msg, r.ankiweb_synced ? "ok" : "err");
    await refreshState();
  });
}

function promptBatchDeleteInbox() {
  const names = [...selectedInbox];
  if (!names.length) return;
  const preview = names.slice(0, 4).join("、") + (names.length > 4 ? ` 等共 ${names.length} 个文件` : "");
  openModal(`批量从 AI收件夹移除 ${names.length} 个文件？`, preview, [
    "仅移除 Obsidian AI收件夹中勾选的原始文件/链接清单",
    "若需连同笔记、导图和 AnkiWeb 卡片一起删，请到「学习成果」页批量删除"
  ], `确认批量移除 (${names.length})`, async () => {
    const r = await api().delete_inbox_files(names);
    if (!r.ok) { toast(r.error || "批量移除失败", "err"); return; }
    names.forEach(n => selectedInbox.delete(n));
    toast(`已从 AI收件夹批量移除 ${r.removed_count} 个文件`, "ok");
    await refreshState();
  });
}

/* Live Progress Bar & ETA */
function fmtClock(sec) {
  sec = Math.max(0, Math.floor(sec));
  return String(Math.floor(sec / 60)).padStart(2, "0") + ":" + String(sec % 60).padStart(2, "0");
}
function fmtEta(sec) {
  sec = Math.round(sec);
  if (sec <= 5) return "正在收尾，即将完成…";
  if (sec < 60) return `预计还需约 ${sec} 秒`;
  const m = Math.floor(sec / 60), s = sec % 60;
  return s >= 10 ? `预计还需约 ${m} 分 ${s} 秒` : `预计还需约 ${m} 分钟`;
}
function tickLiveProgress() {
  const wrap = document.getElementById("liveProgWrap");
  const card = document.getElementById("liveProgCard");
  if (!liveProgSnapshot) { wrap.classList.remove("show"); return; }
  const lp = liveProgSnapshot;
  const nowServer = (lp.server_now || liveProgRecvAt) + (Date.now() / 1000 - liveProgRecvAt);
  const isDone = lp.stage === "done" && !lp.active;
  if (isDone && nowServer - (lp.completed_at || 0) > 15) { wrap.classList.remove("show"); return; }
  wrap.classList.add("show");
  card.classList.toggle("done", isDone);
  document.getElementById("liveProgName").textContent = lp.name || "学习资料";
  const pill = document.getElementById("liveProgStagePill");
  pill.textContent = isDone ? "已完成" : (lp.stage_label || "处理中");
  pill.className = "pill " + (isDone ? "done" : "processing");

  const elapsedTotal = Math.max(0, nowServer - (lp.started_at || nowServer));
  const elapsedStage = Math.max(0, nowServer - (lp.stage_started_at || lp.updated_at || nowServer));
  document.getElementById("liveProgElapsed").textContent = "已耗时 " + fmtClock(elapsedTotal);

  let pct = 100;
  if (!isDone) {
    const p0 = Number(lp.pct_start || 0);
    const p1 = Number(lp.pct_end || Math.min(99, p0 + 15));
    const sEst = Math.max(6, Number(lp.stage_est_sec || 35));
    const frac = Math.min(0.92, 1 - Math.exp(-2.1 * (elapsedStage / sEst)));
    pct = Math.max(1, Math.min(99, Math.round(p0 + (p1 - p0) * frac)));
    document.getElementById("liveProgEta").textContent = fmtEta(Number(lp.remaining_est_sec || sEst) - elapsedStage);
  } else {
    document.getElementById("liveProgEta").textContent = "已入库并同步至 AnkiWeb";
  }
  document.getElementById("liveProgFill").style.width = pct + "%";
  document.getElementById("liveProgPct").textContent = pct + "%";
  const skipBtn = document.getElementById("skipTaskBtn");
  if (skipBtn) skipBtn.style.display = isDone ? "none" : "inline-flex";
  const unitName = lp.kind === "course" ? "段" : (lp.kind === "web" ? "节" : "页");
  document.getElementById("liveProgDetail").textContent = lp.batch_total > 1 ? `批次 ${lp.batch_index}/${lp.batch_total}` : (lp.unit_total ? `共 ${lp.unit_total} ${unitName}` : "");

  const order = { fetch: 0, convert: 0, transcribe: 0, generate: 1, audit: 2, anki: 3, done: 4 };
  const idx = order[lp.stage] ?? 0;
  document.querySelectorAll("#liveProgSteps .prog-step").forEach((el, i) => {
    el.classList.remove("done", "now");
    if (isDone || i < idx) el.classList.add("done");
    else if (i === idx) el.classList.add("now");
  });
}

/* Built-in 3-Step Visual Onboarding Wizard */
let wizStep = 1;
let wizAnkiModels = [];
let wizInited = false;

function openOnboardingWizard(s) {
  const ov = document.getElementById("onboardingOverlay");
  if (!ov) return;
  ov.classList.add("show");
  if (!wizInited) {
    wizInited = true;
    const pSel = document.getElementById("wizProvider");
    pSel.innerHTML = (s.providers || []).map(p => `<option value="${esc(p.id)}">${esc(p.label)}</option>`).join("");
    pSel.value = "agy";
    const mSel = document.getElementById("wizAgyModel");
    mSel.innerHTML = (s.models || []).map(m => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join("");
    const prSel = document.getElementById("wizPreset");
    prSel.innerHTML = (s.presets || []).map((p, i) => `<option value="${i}">${esc(p.label)}</option>`).join("");
    wizSyncProvider();
    wizRenderStep();
  }
}

function wizRenderStep() {
  for (let i = 1; i <= 3; i++) {
    document.getElementById(`wizPane${i}`).classList.toggle("active", i === wizStep);
    const pill = document.getElementById(`wizPill${i}`);
    pill.classList.remove("active", "done");
    if (i < wizStep) pill.classList.add("done");
    else if (i === wizStep) pill.classList.add("active");
  }
  document.getElementById("wizPrevBtn").style.visibility = wizStep > 1 ? "visible" : "hidden";
  document.getElementById("wizNextBtn").style.display = wizStep < 3 ? "inline-flex" : "none";
  document.getElementById("wizFinishBtn").style.display = wizStep === 3 ? "inline-flex" : "none";
}

function wizMove(delta) {
  if (delta > 0 && wizStep === 1 && !document.getElementById("wizRoot").value.trim()) {
    toast("请先选择 Obsidian 仓库目录", "err");
    return;
  }
  if (delta > 0 && wizStep === 2) {
    if (!document.getElementById("wizAnkiProfile").value.trim() || !document.getElementById("wizAnkiModel").value) {
      toast("请先点击「检测 AnkiConnect」完成 Anki 用户与笔记类型识别", "err");
      return;
    }
  }
  wizStep = Math.max(1, Math.min(3, wizStep + delta));
  wizRenderStep();
  if (wizStep === 2 && !document.getElementById("wizAnkiProfile").value) {
    wizDetectAnki();
  }
}

async function wizPickVault() {
  try {
    const r = await api().pick_vault_dir();
    if (!r.ok || r.cancelled) return;
    document.getElementById("wizRoot").value = r.path;
    document.getElementById("wizVaultStatus").innerHTML = r.is_obsidian
      ? `<span style="color:var(--ok);font-weight:700;">✔ 已识别 Obsidian 仓库「${esc(r.vault_name)}」</span><br>将自动创建 AI收件夹 与 AI学习笔记，绝不改动原有文件。`
      : `<span style="color:var(--warn);font-weight:700;">⚠ 未检测到 .obsidian 标志</span><br>仍可作为目标目录使用：${esc(r.path)}`;
  } catch (e) {
    toast("选择目录失败：" + (e.message || e), "err");
  }
}

async function wizDetectAnki() {
  const btn = document.getElementById("wizDetectAnkiBtn");
  const st = document.getElementById("wizAnkiStatus");
  btn.disabled = true;
  st.textContent = "正在检测本机 AnkiConnect（127.0.0.1:8765）…";
  try {
    const r = await api().detect_anki_setup();
    if (!r.connected) {
      st.innerHTML = `<span style="color:var(--err);font-weight:700;">✘ 未检测到 AnkiConnect</span><br>请先打开桌面 Anki 并安装插件 AnkiConnect（2055492159），再点一次「检测 AnkiConnect」。`;
      return;
    }
    wizAnkiModels = r.models || [];
    document.getElementById("wizAnkiProfile").value = r.profile || "";
    const sel = document.getElementById("wizAnkiModel");
    sel.innerHTML = wizAnkiModels.map(m => `<option value="${esc(m.name)}">${esc(m.name)} (${esc(m.fields.join(" / "))})</option>`).join("");
    if (r.recommended_model) sel.value = r.recommended_model;
    st.innerHTML = `<span style="color:var(--ok);font-weight:700;">✔ 已连接 Anki 用户「${esc(r.profile)}」</span>，检测到 ${wizAnkiModels.length} 个双字段问答笔记类型。`;
  } catch (e) {
    st.textContent = "检测失败：" + (e.message || e);
  } finally {
    btn.disabled = false;
  }
}

async function wizLaunchAnki() {
  try {
    const r = await api().launch_anki();
    toast(r.ok ? "正在启动桌面 Anki，请等待几秒后点「检测 AnkiConnect」" : (r.error || "启动失败"), r.ok ? "ok" : "err");
  } catch (e) {
    toast("启动失败：" + (e.message || e), "err");
  }
}

function wizSyncProvider() {
  const p = document.getElementById("wizProvider").value || "agy";
  document.getElementById("wizAgyField").style.display = p === "agy" ? "flex" : "none";
  document.getElementById("wizCustomBox").style.display = p === "agy" ? "none" : "block";
  document.getElementById("wizApiBaseField").style.display = p === "openai" ? "flex" : "none";
  document.getElementById("wizApiKeyField").style.display = p === "openai" ? "flex" : "none";
  document.getElementById("wizOllamaField").style.display = p === "ollama" ? "flex" : "none";
  if (p !== "agy") scheduleModelDetect("wiz");
}

async function wizTestProvider() {
  const btn = document.getElementById("wizTestProvBtn");
  const st = document.getElementById("wizProvStatus");
  btn.disabled = true;
  st.style.display = "block";
  st.textContent = "正在验证 AI 后端连通性…";
  try {
    const p = document.getElementById("wizProvider").value || "agy";
    const m = p === "agy" ? document.getElementById("wizAgyModel").value : document.getElementById("wizCustomModel").value;
    const r = await api().test_provider({
      ai_provider: p,
      ai_model: m,
      api_base: document.getElementById("wizApiBase").value,
      api_key: document.getElementById("wizApiKey").value,
      ollama_url: document.getElementById("wizOllamaUrl").value,
    });
    st.innerHTML = r.ok
      ? `<span style="color:var(--ok);font-weight:700;">✔ ${esc(r.message)}</span>`
      : `<span style="color:var(--err);font-weight:700;">✘ ${esc(r.error)}</span>`;
  } catch (e) {
    st.innerHTML = `<span style="color:var(--err);">✘ ${esc(e.message || e)}</span>`;
  } finally {
    btn.disabled = false;
  }
}

async function wizFinish() {
  const btn = document.getElementById("wizFinishBtn");
  btn.disabled = true;
  btn.textContent = "正在保存并启动工作台…";
  try {
    const modelName = document.getElementById("wizAnkiModel").value;
    const found = wizAnkiModels.find(x => x.name === modelName);
    const p = document.getElementById("wizProvider").value || "agy";
    const aiModel = p === "agy" ? document.getElementById("wizAgyModel").value : document.getElementById("wizCustomModel").value;
    const presetIdx = parseInt(document.getElementById("wizPreset").value || "0", 10);
    const preset = (STATE?.presets || [])[presetIdx] || {};
    const r = await api().complete_onboarding({
      root: document.getElementById("wizRoot").value,
      profile: document.getElementById("wizAnkiProfile").value,
      model: modelName,
      fields: found ? found.fields : ["Front", "Back"],
      cloud: document.getElementById("wizCloud").checked,
      ai_provider: p,
      ai_model: aiModel,
      api_base: document.getElementById("wizApiBase").value,
      api_key: document.getElementById("wizApiKey").value,
      ollama_url: document.getElementById("wizOllamaUrl").value,
      reasoning_effort: document.getElementById("wizReasoningEffort")?.value || "",
      persona: preset.persona || "",
      card_lang: preset.card_lang || "en_exam",
      card_type: preset.card_type || "basic",
    });
    if (!r.ok) {
      toast(r.error || "保存失败", "err");
      btn.disabled = false;
      btn.textContent = "完成配置并进入工作台";
      return;
    }
    document.getElementById("onboardingOverlay").classList.remove("show");
    toast("初始化配置完成！现在可以直接拖入课件或粘贴链接开始学习。", "ok");
    settingsLoaded = false;
    await refreshState();
  } catch (e) {
    toast("初始化失败：" + (e.message || e), "err");
    btn.disabled = false;
    btn.textContent = "完成配置并进入工作台";
  }
}

function scheduleNextPoll(fast) {
  if (pollHandle) clearTimeout(pollHandle);
  pollHandle = setTimeout(() => refreshState(false), fast ? 2500 : 6000);
}

/* Global Drag Overlay */
window.addEventListener("dragenter", (e) => {
  e.preventDefault();
  dragDepth++;
  document.getElementById("dropOverlay").classList.add("show");
  document.getElementById("dropzone").classList.add("dragover");
});
window.addEventListener("dragover", (e) => e.preventDefault());
window.addEventListener("dragleave", () => {
  dragDepth = Math.max(0, dragDepth - 1);
  if (dragDepth === 0) window.__onNativeDropCancel();
});
window.addEventListener("drop", (e) => {
  e.preventDefault();
  window.__onNativeDropCancel();
});

/* Ctrl+V Clipboard Screenshot Paste on Feed Page */
window.addEventListener("paste", (e) => {
  const feedActive = document.getElementById("page-feed")?.classList.contains("active");
  if (!feedActive) return;
  const items = e.clipboardData?.items;
  if (!items) return;
  for (const it of items) {
    if (it.type && it.type.startsWith("image/")) {
      const file = it.getAsFile();
      if (!file) continue;
      e.preventDefault();
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const cat = document.getElementById("feedCategory")?.value || "";
          const r = await api().import_clipboard_image(String(reader.result || ""), cat);
          if (!r.ok) { toast(r.error || "粘贴截图失败", "err"); return; }
          if (r.skipped) { toast(r.message, ""); return; }
          toast(`已粘贴截图 ${r.filename}（${r.size}）` + (r.auto_started ? "，已自动启动后台" : ""), "ok");
          refreshState();
        } catch (err) {
          toast("粘贴截图失败：" + (err.message || err), "err");
        }
      };
      reader.readAsDataURL(file);
      break;
    }
  }
});

/* Settings Dirty-State Tracking */
const _settingsEl = document.getElementById("page-settings");
if (_settingsEl) {
  const _onDirty = (e) => {
    if (settingsLoaded && e.target && e.target.closest("input, select, textarea")) {
      setSettingsDirty(true);
    }
  };
  _settingsEl.addEventListener("input", _onDirty);
  _settingsEl.addEventListener("change", _onDirty);
}

function boot() {
  if (window.__booted) return;
  window.__booted = true;
  refreshState();
  setInterval(tickLiveProgress, 1000);
}
if (window.pywebview && window.pywebview.api) boot();
else window.addEventListener("pywebviewready", boot);
