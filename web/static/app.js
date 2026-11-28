const $ = (id) => document.getElementById(id);

let config = {};
let running = false;
let logLines = 0;

const kwIds = ["kw0", "kw1", "kw2", "kw3"];

function readFormConfig() {
  return {
    product_url: $("cfgProductUrl").value.trim(),
    store_url: $("cfgStoreUrl").value.trim(),
    keywords: kwIds.map((id) => $(id).value.trim()),
    total_hits: parseInt($("cfgTotalHits").value, 10) || 0,
    max_pages: parseInt($("cfgMaxPages").value, 10) || 20,
    parallel: parseInt($("cfgParallel").value, 10) || 5,
    split_by_keyword: $("cfgSplitKw").checked,
    skip_rank_precheck: $("cfgSkipRank").checked,
    headless: $("cfgHeadless").checked,
    question: $("cfgQuestion").value.trim(),
    batch_question: $("cfgBatchQuestion").value.trim(),
    batch_parallel: parseInt($("cfgBatchParallel").value, 10) || 10,
    batch_limit: parseInt($("cfgBatchLimit").value, 10) || 500,
    batch_turbo: $("cfgBatchTurbo").checked,
    batch_favorite: $("batchFav").checked,
    batch_cart: $("batchCart").checked,
    batch_store_follow: $("batchStore").checked,
    batch_question_enabled: $("batchQEnabled").checked,
    create_count: parseInt($("cfgCreateCount").value, 10) || 2,
    create_parallel: parseInt($("cfgCreateParallel").value, 10) || 1,
  };
}

function applyConfig(cfg) {
  config = cfg || {};
  $("cfgProductUrl").value = config.product_url || "";
  $("cfgStoreUrl").value = config.store_url || "";
  const kws = config.keywords || [];
  kwIds.forEach((id, i) => { $(id).value = kws[i] || ""; });
  $("cfgTotalHits").value = config.total_hits ?? 50;
  $("cfgMaxPages").value = config.max_pages ?? 20;
  $("cfgParallel").value = config.parallel ?? 5;
  $("cfgSplitKw").checked = !!config.split_by_keyword;
  $("cfgSkipRank").checked = !!config.skip_rank_precheck;
  $("cfgHeadless").checked = config.headless !== false;
  $("cfgQuestion").value = config.question || "";
  $("cfgBatchQuestion").value = config.batch_question || "";
  $("cfgBatchParallel").value = config.batch_parallel ?? 10;
  $("cfgBatchLimit").value = config.batch_limit ?? 500;
  $("cfgBatchTurbo").checked = config.batch_turbo !== false;
  $("batchFav").checked = !!config.batch_favorite;
  $("batchCart").checked = !!config.batch_cart;
  $("batchStore").checked = !!config.batch_store_follow;
  $("batchQEnabled").checked = !!config.batch_question_enabled;
  $("cfgCreateCount").value = config.create_count ?? 2;
  $("cfgCreateParallel").value = config.create_parallel ?? 1;
}

async function saveConfig() {
  const body = readFormConfig();
  const res = await fetch("/api/config", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (res.ok) applyConfig(await res.json());
}

async function formatApiError(res) {
  try {
    const err = await res.json();
    const d = err.detail;
    if (typeof d === "string") return d;
    if (Array.isArray(d)) return d.map((x) => x.msg || x).join("; ");
    return "Islem basarisiz";
  } catch (_) {
    return `HTTP ${res.status}`;
  }
}

async function apiPost(url, body) {
  const opts = { method: "POST" };
  if (body !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(url, opts);
  if (!res.ok) {
    appendLog({
      ts: timeNow(),
      level: "ERROR",
      message: await formatApiError(res),
    });
    return false;
  }
  return true;
}

function timeNow() {
  return new Date().toTimeString().slice(0, 8);
}

function ingestSiraLog(message) {
  if (!message.startsWith("SIRA|")) return false;
  return true;
}

function appendLog(entry) {
  if (entry.type === "status") return;
  if (ingestSiraLog(entry.message)) return;
  const line = document.createElement("div");
  line.className = "log-line";
  const lvl = (entry.level || "").toLowerCase();
  if (entry.is_hit) line.classList.add("hit");
  else if (lvl === "error") line.classList.add("error");
  else if (lvl === "warning") line.classList.add("warning");
  else if (lvl === "success") line.classList.add("success");
  line.textContent = `[${entry.ts}] ${entry.message}`;
  $("logBox").appendChild(line);
  logLines += 1;
  if (logLines > 150) {
    $("logBox").removeChild($("logBox").firstChild);
    logLines -= 1;
  }
  $("logBox").scrollTop = $("logBox").scrollHeight;
}

function renderKwStats(stats) {
  const el = $("kwStats");
  if (!stats || !Object.keys(stats).length) {
    el.textContent = "Kelime istatistikleri hit ile dolacak";
    return;
  }
  el.innerHTML = Object.entries(stats)
    .map(([kw, s]) => `<div><strong>${kw}</strong> — OK ${s.ok} / FAIL ${s.fail}</div>`)
    .join("");
}

function renderRank(results) {
  const el = $("rankList");
  if (!results || !results.length) {
    el.textContent = "Henuz tarama yok";
    return;
  }
  el.innerHTML = results
    .map((r) => {
      const cls = r.found ? "found" : "miss";
      return `<div class="rank-item ${cls}">${r.summary || r.keyword}</div>`;
    })
    .join("");
}

function formatRank(n) {
  if (n === undefined || n === null) return "—";
  if (n < 0) return "siralamada yok";
  if (n <= 0) return "—";
  return `${n}. sira`;
}

function updateRankStrip(st) {
  const el = $("rankStrip");
  if (!el) return;
  const kw = st.rank_keyword || "kelime";
  const init = formatRank(st.rank_initial);
  const live = formatRank(st.rank_live);
  let durum = st.running ? "HIT AKTIF" : "Hazir";
  if (st.running && (st.hit_ok || 0) > 0) {
    durum = `HIT ATIYOR (${st.hit_ok} OK)`;
  } else if (st.running) {
    durum = "BASLIYOR";
  }
  el.textContent = `"${kw}" · Baslangic: ${init} · Anlik: ${live} · ${durum}`;
  el.classList.toggle("live", !!st.running && (st.hit_ok || 0) > 0);
}

function applyStatus(st) {
  running = st.running;
  $("statusMsg").textContent = st.message || "Hazir";
  updateRankStrip(st);
  $("pillOk").textContent = st.hit_ok ?? 0;
  $("pillFail").textContent = st.hit_fail ?? 0;
  const total = st.config?.total_hits ?? st.hit_total ?? 50;
  $("pillGoal").textContent = total > 0 ? `/ ${total}` : "/ ∞";
  $("liveDot").classList.toggle("on", running);

  const busy = running;
  ["btnHitStart", "btnBatchStart", "btnRankScan", "btnRankScan2", "btnCreateAcc"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = busy;
  });
  ["btnStop", "btnStop2"].forEach((id) => {
    const el = $(id);
    if (el) el.disabled = !busy;
  });

  renderKwStats(st.keyword_stats);
  if (st.rank_results?.length) renderRank(st.rank_results);

  const bc = st.batch_counts || {};
  $("batchCounts").textContent =
    `Fav ${bc.favorite || 0} · Sepet ${bc.cart || 0} · Mag ${bc.store_follow || 0} · Soru ${bc.question || 0}`;
  $("accMeta").textContent = `${st.account_count || 0} hesap (${st.token_count || 0} token'li)`;
}

function connectStream() {
  const es = new EventSource("/api/logs/stream");
  es.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data);
      if (data.type === "status") applyStatus(data);
      else appendLog(data);
    } catch (_) {}
  };
  es.onerror = () => {
    es.close();
    setTimeout(connectStream, 2000);
  };
}

function showPage(name) {
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.page === name);
  });
  document.querySelectorAll(".page").forEach((p) => p.classList.remove("active"));
  $("page-" + name).classList.add("active");
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => showPage(btn.dataset.page));
});

$("btnSaveConfig").addEventListener("click", () => saveConfig());
$("cfgHeadless").addEventListener("change", () => saveConfig());

async function startHit() {
  const body = readFormConfig();
  if (!body.product_url) {
    appendLog({ ts: timeNow(), level: "ERROR", message: "Urun linki girin (Hedefler)" });
    showPage("hedefler");
    return;
  }
  if (!body.keywords.some((k) => k.trim())) {
    appendLog({ ts: timeNow(), level: "ERROR", message: "En az bir kelime girin (Hedefler)" });
    showPage("hedefler");
    return;
  }
  $("logBox").innerHTML = "";
  logLines = 0;
  applyConfig(body);
  await apiPost("/api/hit/start", body);
}

async function startRank() {
  await saveConfig();
  await apiPost("/api/rank/scan");
}

async function startBatch() {
  await saveConfig();
  $("logBox").innerHTML = "";
  logLines = 0;
  await apiPost("/api/batch/start");
}

async function stopAll() {
  await fetch("/api/stop", { method: "POST" });
}

$("btnHitStart").addEventListener("click", startHit);
$("btnRankScan").addEventListener("click", startRank);
$("btnRankScan2").addEventListener("click", startRank);
$("btnBatchStart").addEventListener("click", startBatch);
$("btnStop").addEventListener("click", stopAll);
$("btnStop2").addEventListener("click", stopAll);

document.querySelectorAll("[data-tool]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (running) return;
    await saveConfig();
    if (btn.dataset.tool === "store_follow" && !$("cfgStoreUrl").value.trim()) {
      appendLog({ ts: timeNow(), level: "ERROR", message: "Magaza linki girin (Hedefler)" });
      return;
    }
    $("logBox").innerHTML = "";
    logLines = 0;
    const res = await fetch("/api/tools/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: btn.dataset.tool }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      appendLog({
        ts: timeNow(),
        level: "ERROR",
        message: err.detail || "Baslatilamadi",
      });
    }
  });
});

async function loadAccounts() {
  const res = await fetch("/api/accounts");
  if (!res.ok) return;
  const data = await res.json();
  $("accountsText").value = data.text || "";
  $("accMeta").textContent = `${data.count} hesap (${data.token_count} token'li)`;
}

$("btnAccReload").addEventListener("click", loadAccounts);
$("btnAccSave").addEventListener("click", async () => {
  await fetch("/api/accounts", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text: $("accountsText").value }),
  });
  loadAccounts();
});

$("btnCreateAcc").addEventListener("click", async () => {
  await saveConfig();
  const count = parseInt($("cfgCreateCount").value, 10) || 2;
  const parallel = parseInt($("cfgCreateParallel").value, 10) || 1;
  await fetch("/api/accounts/create", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ count, parallel }),
  });
});

fetch("/api/config")
  .then((r) => r.json())
  .then(applyConfig)
  .catch(() => {});

fetch("/api/status")
  .then((r) => r.json())
  .then(applyStatus)
  .catch(() => {});

loadAccounts();
connectStream();
