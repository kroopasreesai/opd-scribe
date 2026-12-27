const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));

const state = {
  config: null,
  turns: [],
  note: null,
  patient: {},
  title: "",
  source: "",
  attested: null,
  demoId: null,
  timings: null,
  duration_s: null,
  asr_s: null,
  role_s: null,
  noteRaw: null,
  cost: null,
  doctor: { name: "Dr. A. Rao", reg_no: "KMC 000000" },
};

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function mmss(sec) {
  const s = Math.max(0, Math.round(sec || 0));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

async function post(body) {
  const res = await fetch("/api/index", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = `${res.status}`;
    try {
      const j = await res.json();
      msg = j.detail || j.error || msg;
    } catch (e) {}
    throw new Error(msg);
  }
  return res.json();
}

async function api(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = `${res.status}`;
    try {
      const j = await res.json();
      msg = j.detail || j.error || msg;
    } catch (e) {}
    throw new Error(msg);
  }
  return res.json();
}

/* ---------- tabs ---------- */
$$(".tabs button").forEach((b) =>
  b.addEventListener("click", () => {
    $$(".tabs button").forEach((x) => x.classList.toggle("on", x === b));
    const tab = b.dataset.tab;
    ["consult", "assumptions", "evaluation"].forEach((t) => {
      $(`#tab-${t}`).style.display = t === tab ? "" : "none";
    });
    $("#actions").style.display = tab === "consult" && state.note ? "flex" : "none";
    if (tab === "evaluation") loadEval();
  })
);

/* ---------- sources ---------- */
async function init() {
  state.config = await post({ op: "config" });
  if (state.config.doctor) state.doctor = state.config.doctor;
  await refreshSessions();
  renderSources();
}

$("#retrySave").addEventListener("click", async () => {
  $("#evalMsg").textContent = "Adding to Evaluation…";
  $("#evalMsg").textContent = await pushPending();
});

// Consultations attested in this browser come first; attested scripted cards are marked.
function renderSources() {
  if (!state.config) return;
  const attested = readScripted();
  const mine = readSessions()
    .map((s, i) => {
      if (!s.saved) return "";
      return `<button class="source" data-saved="${i}">
        <div style="flex:1"><b>${esc(s.title)}</b><small>${esc(s.source)} · ${esc(new Date(s.at).toLocaleString("en-IN"))}</small></div>
        <div style="display:flex;flex-direction:column;gap:4px;align-items:flex-end">
          <span class="tag text">attested</span><span class="hint" style="font-size:11.5px">${esc(s.turns)} turns</span>
        </div>
      </button>`;
    })
    .join("");
  const scripted = state.config.consults
    .map((c) => {
      const tag = attested[c.id]
        ? `<span class="tag text">attested</span>`
        : c.has_audio ? `<span class="tag audio">audio</span>` : `<span class="tag text">transcript</span>`;
      const action = c.has_audio ? `data-audio="${esc(c.id)}"` : `data-demo="${esc(c.id)}"`;
      return `<button class="source" ${action}>
        <div style="flex:1"><b>${esc(c.title)}</b><small>${esc(c.blurb)}</small></div>
        <div style="display:flex;flex-direction:column;gap:4px;align-items:flex-end">
          ${tag}<span class="hint" style="font-size:11.5px">${c.turns} turns</span>
        </div>
      </button>`;
    })
    .join("");
  $("#sources").innerHTML = mine + scripted;
  $$("#sources .source").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (btn.dataset.saved) return openSaved(readSessions()[Number(btn.dataset.saved)].saved, null);
      if (btn.dataset.audio) return runAudioDemo(btn.dataset.audio);
      const done = readScripted()[btn.dataset.demo];
      if (done) return openSaved(done, btn.dataset.demo);
      return runDemo(btn.dataset.demo);
    });
  });
}

function openSaved(saved, demoId) {
  // only the fields snapshot() writes: a shared entry must not replace anything else
  SNAPSHOT_KEYS.forEach((k) => (state[k] = saved[k] === undefined ? null : saved[k]));
  state.demoId = demoId;
  $("#evalMsg").textContent = "";
  $("#retrySave").hidden = true;
  pendingEntry = null;
  stage("");
  renderTurns();
  renderNote();
}

function stage(html) {
  $("#stage").innerHTML = html || "";
}

function showError(err) {
  stage("");
  const box = document.createElement("div");
  box.className = "err";
  box.textContent = err.message || String(err);
  $("#noteBody").prepend(box);
}

/* ---------- demos ---------- */
async function runDemo(id) {
  state.demoId = id;
  try {
    stage(`<div class="spin"></div> loading the scripted consultation`);
    const res = await post({ op: "demo", id });
    state.turns = res.turns;
    state.patient = res.patient || {};
    state.title = res.title;
    state.source = res.source || "scripted transcript";
    state.duration_s = res.duration_s || null;
    state.asr_s = null;
    state.role_s = null;
    state.attested = null;
    renderTurns();
    await draftNote();
  } catch (e) {
    showError(e);
  }
}

async function runAudioDemo(id) {
  state.demoId = null;
  try {
    stage(`<div class="spin"></div> transcribing the recording`);
    const res = await post({ op: "demo_audio", id });
    state.turns = res.turns;
    state.patient = res.patient || {};
    state.title = res.title;
    state.source = res.source || "audio through the recogniser";
    state.duration_s = res.duration_s || null;
    state.asr_s = res.asr_s || null;
    state.role_s = res.role_s || null;
    state.attested = null;
    renderTurns();
    await draftNote();
  } catch (e) {
    showError(e);
  }
}

/* ---------- recording ---------- */
let mediaRecorder = null;
let chunks = [];
let recStart = 0;
let tick = null;

$("#recBtn").addEventListener("click", async () => {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    chunks = [];
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4"];
    const mime = types.find((t) => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
    mediaRecorder = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
    mediaRecorder.ondataavailable = (e) => e.data && e.data.size && chunks.push(e.data);
    mediaRecorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      const blob = new Blob(chunks, { type: mediaRecorder.mimeType || "audio/webm" });
      await upload(blob, "consultation.webm");
    };
    mediaRecorder.start();
    recStart = Date.now();
    $("#dot").classList.add("live");
    $("#recBtn").disabled = true;
    $("#stopBtn").disabled = false;
    stage(`<div class="dot live"></div> recording`);
    tick = setInterval(() => ($("#clock").textContent = mmss((Date.now() - recStart) / 1000)), 500);
  } catch (e) {
    showError(new Error("the microphone was refused or unavailable: " + e.message));
  }
});

$("#stopBtn").addEventListener("click", () => {
  if (!mediaRecorder) return;
  mediaRecorder.stop();
  clearInterval(tick);
  $("#dot").classList.remove("live");
  $("#recBtn").disabled = false;
  $("#stopBtn").disabled = true;
  stage(`<div class="spin"></div> transcribing`);
});

async function upload(blob, name) {
  state.demoId = null;
  try {
    const fd = new FormData();
    fd.append("file", blob, name);
    stage(`<div class="spin"></div> transcribing ${mmss(blob.size / 32000)} of audio`);
    fd.append("op", "transcribe");
    const res = await fetch("/api/index", { method: "POST", body: fd }).then(async (r) => {
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `${r.status}`);
      return r.json();
    });
    state.turns = res.turns;
    state.patient = res.patient || { name: "Demo patient" };
    state.title = res.title || "Recorded consultation";
    state.source = res.source || "live microphone";
    state.duration_s = res.duration_s || null;
    state.asr_s = res.asr_s || null;
    state.role_s = res.role_s || null;
    state.attested = null;
    renderTurns();
    await draftNote();
  } catch (e) {
    showError(e);
  }
}

$("#fileInput").addEventListener("change", async (e) => {
  const f = e.target.files && e.target.files[0];
  if (f) await upload(f, f.name);
});

$("#pasteToggle").addEventListener("click", () => {
  const box = $("#pasteBox");
  box.style.display = box.style.display === "none" ? "block" : "none";
});

$("#pasteRun").addEventListener("click", async () => {
  const text = $("#pasteText").value.trim();
  if (!text) return;
  state.demoId = null;
  try {
    stage(`<div class="spin"></div> reading the transcript`);
    const res = await post({ op: "paste", text });
    state.turns = res.turns;
    state.patient = res.patient || { name: "Demo patient" };
    state.title = res.title || "Pasted transcript";
    state.source = res.source || "pasted transcript";
    state.duration_s = null;
    state.asr_s = null;
    state.role_s = null;
    state.attested = null;
    renderTurns();
    await draftNote();
  } catch (e) {
    showError(e);
  }
});

/* ---------- note ---------- */
async function draftNote() {
  stage(`<div class="spin"></div> drafting the note`);
  const res = await post({
    op: "note",
    turns: state.turns,
    patient: state.patient,
    title: state.title,
    source: state.source,
    duration_s: state.duration_s,
    asr_s: state.asr_s,
    role_s: state.role_s,
    doctor: state.doctor,
  });
  state.note = res.note;
  state.noteRaw = res.note_raw;
  state.turns = res.turns;
  state.timings = res.timings;
  state.cost = res.cost;
  state.draftCounts = { ...res.note.counts };
  state.patient = res.patient || state.patient;
  state.source = res.source;
  state.title = res.source === "scripted transcript" ? res.title : nameFrom(res.note) || res.title;
  renderTurns();
  renderNote();
  stage("");
}

// A consultation is named by what the patient came in with.
function nameFrom(note) {
  const first = (key) => (((note.sections || []).find((s) => s.key === key) || {}).items || [])[0];
  const item = first("chief_complaints") || first("diagnosis");
  const text = ((item && item.text) || "").trim().replace(/\.$/, "");
  return text.length > 60 ? text.slice(0, 57).trimEnd() + "…" : text;
}

/* ---------- this browser's sessions ---------- */
const SESSIONS_KEY = "opd_sessions";
const SCRIPTED_KEY = "opd_attested";

function readScripted() {
  try {
    return JSON.parse(localStorage.getItem(SCRIPTED_KEY) || "{}") || {};
  } catch (e) {
    return {};
  }
}

const SNAPSHOT_KEYS = ["title", "turns", "note", "noteRaw", "patient", "source", "timings", "cost", "attested", "duration_s"];

// What is needed to show an attested consultation again after a reload.
function snapshot() {
  return JSON.parse(JSON.stringify(Object.fromEntries(SNAPSHOT_KEYS.map((k) => [k, state[k]]))));
}

const shared = { enabled: false, sessions: [] };
let pendingEntry = null; // attested but not yet in the shared list

async function refreshSessions() {
  try {
    const res = await post({ op: "sessions" });
    shared.enabled = res.enabled;
    shared.sessions = res.sessions;
  } catch (e) {
    showError(new Error("the shared list could not be loaded: " + e.message));
  }
  $$(".sharedOnly").forEach((x) => (x.hidden = !shared.enabled));
  $("#sessionTitle").textContent = shared.enabled ? "Shared sessions" : "Your sessions in this browser";
  if (shared.enabled)
    $("#sessionLede").textContent =
      "Added here and to the table above when a note is attested. It is scored only if a doctor's answer key was typed. Everyone who opens this site can see these transcripts and notes, and can delete them.";
}

// Sends the waiting entry to the shared list; on failure it stays, with a retry button.
async function pushPending() {
  const retry = $("#retrySave");
  retry.hidden = true;
  if (!pendingEntry) return "";
  const entry = pendingEntry;
  try {
    await post({ op: "save_session", entry });
  } catch (e) {
    retry.hidden = false;
    return `Not added to the shared list: ${e.message}.`;
  }
  if (pendingEntry === entry) pendingEntry = null;
  await refreshSessions();
  renderSources();
  if ($("#tab-evaluation").style.display !== "none") loadEval();
  return entry.score ? "Added to Evaluation with a score." : "Added to Evaluation, not scored.";
}

function readSessions() {
  if (shared.enabled) return shared.sessions;
  try {
    const list = JSON.parse(localStorage.getItem(SESSIONS_KEY) || "[]");
    return Array.isArray(list) ? list.map(({ transcript, ...rest }) => rest) : [];
  } catch (e) {
    return [];
  }
}

function readGold() {
  const lines = (id) => $(id).value.split("\n").map((v) => v.trim()).filter(Boolean);
  const gold = {
    diagnosis: lines("#goldDx"),
    prescription: lines("#goldRx").map((drug) => ({ drug })),
    complaint: lines("#goldComplaint"),
    investigations: lines("#goldInv"),
  };
  return Object.values(gold).some((v) => v.length) ? gold : null;
}

// Stays in this browser. Scripted demos are already in the server's table.
async function saveSession() {
  const saved = snapshot(); // taken now: the screen may move on while scoring runs
  if (saved.source === "scripted transcript") {
    try {
      localStorage.setItem(SCRIPTED_KEY, JSON.stringify({ ...readScripted(), [state.demoId]: saved }));
      renderSources();
    } catch (e) {}
    return "Not added: scripted consultations are not added to Evaluation.";
  }
  const t = state.timings || {};
  const n = state.draftCounts || state.note.counts || {};
  const gold = readGold();
  let score = null;
  if (gold) {
    try {
      score = await post({ op: "score", note: state.note, gold });
      $$("#goldBox textarea").forEach((x) => (x.value = "")); // never carried to the next patient
    } catch (e) {
      showError(new Error("the note is attested, but it could not be scored: " + e.message));
    }
  }
  const entry = {
    at: Date.now(),
    score,
    source: saved.source,
    title: saved.title,
    saved,
    turns: saved.turns.length,
    ok: n.ok || 0,
    check: n.check || 0,
    conflict: n.conflict || 0,
    asr_s: t.asr_s || null,
    llm_s: t.llm_s || null,
    inr: state.cost ? state.cost.inr : null,
  };
  if (shared.enabled) {
    pendingEntry = entry;
    return pushPending();
  }
  const list = readSessions();
  list.unshift(entry);
  try {
    localStorage.setItem(SESSIONS_KEY, JSON.stringify(list.slice(0, 50)));
  } catch (e) {
    return "Not added: this browser blocked or filled its storage."; // the note itself is unaffected
  }
  renderSources();
  if ($("#tab-evaluation").style.display !== "none") loadEval();
  return score ? "Added to Evaluation with a score." : "Added to Evaluation, not scored.";
}

function renderSessions() {
  const list = readSessions();
  const el = $("#sessionBody");
  if (!list.length) {
    el.innerHTML = `<p class="hint">Nothing yet. Paste, upload or record a consultation, then attest the note, and it appears here.</p>`;
    return;
  }
  const secs = (v) => (v ? `${esc(v)}s` : "—");
  const rows = list
    .map(
      (s) => `<tr><td>${esc(s.title || s.source)}<br><span class="hint">${esc(s.source)} · ${esc(new Date(s.at).toLocaleString("en-IN"))}</span></td><td>${esc(s.turns)}</td><td>${esc(s.ok)} / ${esc(s.check)} / ${esc(s.conflict)}</td><td>${secs(s.asr_s)}</td><td>${secs(s.llm_s)}</td><td>${s.inr == null ? "—" : "₹" + esc(s.inr)}</td><td><button class="ev" data-del="${esc(s.id || s.at)}">delete</button></td></tr>`
    )
    .join("");
  el.innerHTML = `<table class="eval"><thead><tr><th>Session</th><th>Turns</th><th>Pass / confirm / conflict</th><th>Speech to text</th><th>Note time</th><th>Cost</th><th></th></tr></thead><tbody>${rows}</tbody></table>
    <p><button class="btn ghost" id="clearSessions">Clear this list</button></p>`;
  // Two taps: the first arms the button, the second removes that one row for good.
  $$("#sessionBody [data-del]").forEach((b) => {
    b.addEventListener("click", async () => {
      if (b.textContent === "delete") return (b.textContent = "confirm delete");
      if (shared.enabled) {
        await changeShared({ op: "delete_session", id: b.dataset.del });
      } else {
        const rest = readSessions().filter((s) => String(s.id || s.at) !== b.dataset.del);
        localStorage.setItem(SESSIONS_KEY, JSON.stringify(rest));
      }
      await loadEval();
      renderSources();
    });
    b.addEventListener("blur", () => (b.textContent = "delete"));
  });
  const clear = $("#clearSessions");
  clear.addEventListener("click", async () => {
    if (clear.textContent === "Clear this list") return (clear.textContent = "Confirm: delete every row");
    if (shared.enabled) await changeShared({ op: "clear_sessions" });
    else localStorage.removeItem(SESSIONS_KEY);
    await loadEval();
    renderSources();
  });
  clear.addEventListener("blur", () => (clear.textContent = "Clear this list"));
}

async function changeShared(body) {
  $("#shareMsg").textContent = "";
  try {
    await post(body);
  } catch (e) {
    $("#shareMsg").textContent = `Nothing was deleted: ${e.message}.`;
  }
}

function speakerClass(s) {
  return ["doctor", "patient", "attendant"].includes(s) ? s : "unknown";
}

function renderTurns() {
  const el = $("#turns");
  if (!state.turns.length) {
    el.innerHTML = `<div class="empty">Nothing yet.</div>`;
    return;
  }
  el.innerHTML = state.turns
    .map(
      (t) => `<div class="turn ${speakerClass(t.speaker)}" id="turn-${esc(t.id)}">
        <div class="who">${esc(t.speaker === "unknown" ? "—" : t.speaker)}</div>
        <div class="t">${esc(t.text)}</div>
        <div class="stamp">${t.start ? mmss(t.start) : ""}</div>
      </div>`
    )
    .join("");
}

function itemLine(item) {
  if (item.drug) {
    const bits = [item.drug, item.strength].filter(Boolean).join(" ");
    const tail = [item.frequency, item.duration].filter(Boolean).join(", ");
    return `${bits}${tail ? " — " + tail : ""}${item.instruction ? " (" + item.instruction + ")" : ""}`;
  }
  if (item.name) {
    return `${item.name} ${item.value || ""} ${item.unit || ""}`.trim();
  }
  return item.text || "";
}

function renderNote() {
  const n = state.note;
  $("#actions").style.display = "flex";
  const t = state.timings || {};
  const c = state.cost || {};
  const meta = [
    t.audio_s ? `<span>audio <b>${mmss(t.audio_s)}</b></span>` : "",
    t.asr_s ? `<span>speech to text <b>${esc(t.asr_s)} s</b></span>` : "",
    t.role_s ? `<span>speakers <b>${esc(t.role_s)} s</b></span>` : "",
    t.llm_s ? `<span>note <b>${esc(t.llm_s)} s</b></span>` : "",
    c.inr != null ? `<span>cost <b>₹${esc(c.inr)}</b></span>` : "",
    `<span>checks <b>${esc(n.counts.ok || 0)} pass · ${esc(n.counts.check || 0)} to confirm · ${esc(n.counts.conflict || 0)} conflict</b></span>`,
  ].join("");

  const head = `<div class="note-head">
      <div>
        <div class="who">${esc(state.patient.name || "Demo patient")}${state.patient.age ? `, ${esc(state.patient.age)}${state.patient.sex ? " " + esc(state.patient.sex[0].toUpperCase()) : ""}` : ""}</div>
        <div class="hint">${esc(state.title)} · ${esc(state.source)}${state.note ? "" : ""}</div>
      </div>
      <div class="spacer"></div>
      ${state.attested && state.demoId ? `<button class="ev" id="redraftBtn">draft again</button>` : ""}
      <span class="tag text" id="attestTag">${state.attested ? "attested" : "draft · not attested"}</span>
    </div>
    <div class="metrics">${meta}</div>`;

  const tray = n.tray.length
    ? `<div class="tray"><h3>Needs your confirmation (${n.tray.length})</h3>
        <div class="hint">These lines did not pass the checks. They are shown, not hidden, and they are not part of the note until you accept them.</div>
        <ul>${n.tray
          .map(
            (i, idx) => `<li><b>${esc(i.section)}:</b> ${esc(itemLine(i))} <span class="hint">— ${esc(i.flags.join("; "))}</span>
            ${i.status === "conflict" ? `<span class="flag">change the drug and draft again</span>` : `<button class="ev" data-accept="${idx}">looks right</button>`}</li>`
          )
          .join("")}</ul></div>`
    : "";

  const sections = n.sections
    .map((sec) => {
      const items = sec.items
        .map((it) => {
          const ev = (it.evidence || [])
            .map((e) => `<button class="ev" data-turn="${esc(e.turn)}" title="${esc(e.text)}">turn ${esc(e.turn)} · ${esc(e.speaker)}</button>`)
            .join("");
          const flags = (it.flags || []).map((f) => `<span class="flag">${esc(f)}</span>`).join("");
          const withheld = it.withheld
            ? ` <span class="badge-withheld">withheld &mdash; do not dispense</span>`
            : "";
          return `<div class="item ${esc(it.status)}${it.withheld ? " withheld" : ""}">
            <div class="txt">${esc(itemLine(it))}${it.generic ? ` <span class="hint">(${esc(it.generic)})</span>` : ""}${withheld}</div>
            <div class="meta">${ev}${flags}</div>
          </div>`;
        })
        .join("");
      return `<div class="sec"><h3>${esc(sec.label)}</h3>${items}</div>`;
    })
    .join("");

  $("#noteBody").innerHTML = head + tray + sections;

  const attestBtn = $("#attestBtn");
  const blocked = n.counts.conflict > 0;
  attestBtn.disabled = blocked || !!state.attested;
  if (!state.attested) {
    $("#evalMsg").textContent = "";
    $("#retrySave").hidden = true;
    pendingEntry = null;
  }
  attestBtn.textContent = state.attested ? "Attested" : blocked ? "Resolve the conflict first" : "Attest note";
  const stateEl = $("#attestState");
  stateEl.removeAttribute("style");
  if (state.attested) {
    stateEl.textContent = `Attested by ${state.doctor.name} · ${state.attested}`;
    stateEl.className = "stampbox";
  } else if (blocked) {
    stateEl.textContent = "Blocked: a prescribed drug conflicts with a recorded allergy.";
    stateEl.className = "stampbox";
    stateEl.style.borderColor = "#f3c6c6";
    stateEl.style.background = "#fdeaea";
    stateEl.style.color = "#b91c1c";
  } else {
    stateEl.textContent = "Draft only. The doctor must attest.";
    stateEl.className = "hint";
  }

  const redraft = $("#redraftBtn");
  if (redraft)
    redraft.addEventListener("click", () => {
      state.attested = null;
      draftNote().catch(showError);
    });

  $$("#noteBody [data-turn]").forEach((b) =>
    b.addEventListener("click", () => {
      const el = $(`#turn-${b.dataset.turn}`);
      if (!el) return;
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("hl");
      setTimeout(() => el.classList.remove("hl"), 1800);
    })
  );
  $$("#noteBody [data-accept]").forEach((b) =>
    b.addEventListener("click", () => {
      const it = n.tray[Number(b.dataset.accept)];
      if (!it) return;
      it.status = "ok";
      it.flags = [];
      n.tray.splice(Number(b.dataset.accept), 1);
      n.counts.check = Math.max(0, (n.counts.check || 0) - 1);
      n.counts.ok = (n.counts.ok || 0) + 1;
      renderNote();
    })
  );
}

/* ---------- actions ---------- */
$("#attestBtn").addEventListener("click", async () => {
  if (!state.note || !state.note.can_attest) return;
  state.attested = new Date().toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
  renderNote();
  $("#evalMsg").textContent = "Adding to Evaluation…";
  const saved = await saveSession();
  $("#evalMsg").textContent = saved;
});

function noteAsText() {
  const lines = [`OPD note — ${state.patient.name || "Demo patient"}`, `Source: ${state.source}`, ""];
  (state.note.sections || []).forEach((s) => {
    lines.push(s.label.toUpperCase());
    s.items.forEach((i) =>
      lines.push("  - " + itemLine(i) + (i.withheld ? " [WITHHELD - allergy conflict, do not dispense]" : ""))
    );
    lines.push("");
  });
  lines.push("Draft generated by OPD Scribe. Reviewed and attested by the treating doctor.");
  return lines.join("\n");
}

$("#copyBtn").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(noteAsText());
    $("#copyBtn").textContent = "Copied";
    setTimeout(() => ($("#copyBtn").textContent = "Copy for EMR"), 1500);
  } catch (e) {
    showError(e);
  }
});

$("#fhirBtn").addEventListener("click", async () => {
  try {
    const res = await fetch("/api/index", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ op: "fhir", note_raw: state.noteRaw, patient: state.patient, doctor: state.doctor }),
    });
    if (!res.ok) throw new Error("could not build the FHIR export");
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "opconsult-record.json";
    a.click();
  } catch (e) {
    showError(e);
  }
});

$("#printBtn").addEventListener("click", () => {
  if (!state.note) return;
  const get = (k) => (state.note.sections.find((s) => s.key === k) || { items: [] }).items;
  const rx = get("prescription");
  const vitals = get("vitals");
  const advice = get("advice");
  const follow = get("follow_up");
  const reds = get("red_flags");
  const complaint = get("chief_complaints");
  const dx = get("diagnosis");
  const inv = get("investigations");
  const p = state.patient;
  $("#print-rx").innerHTML = `<div class="rx-sheet">
    <div class="clinic"><h1>${esc(state.doctor.name || "Dr. A. Rao")}</h1><div>MBBS, MD<br>Reg. no. ${esc(state.doctor.reg_no || "")}</div></div>
    <div class="pt"><b>${esc(p.name || "Demo patient")}</b>${p.age ? ` · ${esc(p.age)} y${p.sex ? " / " + esc(p.sex[0].toUpperCase()) : ""}` : ""} · ${new Date().toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" })}</div>
    ${complaint.length ? `<div><b>C/O</b> ${complaint.map((i) => esc(i.text)).join("; ")}</div>` : ""}
    ${vitals.length ? `<div style="margin-top:6px"><b>Vitals</b> ${vitals.map((i) => esc(itemLine(i))).join(" · ")}</div>` : ""}
    ${dx.length ? `<div style="margin-top:6px"><b>Dx</b> ${dx.map((i) => esc(i.text)).join("; ")}</div>` : ""}
    <div class="sym">℞</div>
    <table><thead><tr><th style="width:38%">Medicine</th><th>Dose</th><th>Frequency</th><th>Duration</th></tr></thead><tbody>
      ${rx.map((m) => `<tr><td>${esc(m.drug)} ${esc(m.strength || "")}</td><td>1 tab</td><td>${esc(m.frequency || "")}</td><td>${esc(m.duration || "")}</td></tr>`).join("")}
    </tbody></table>
    ${inv.length ? `<div style="margin-top:10px"><b>Investigations</b> ${inv.map((i) => esc(i.text)).join("; ")}</div>` : ""}
    ${advice.length ? `<div style="margin-top:8px"><b>Advice</b><ul>${advice.map((i) => `<li>${esc(i.text)}</li>`).join("")}</ul></div>` : ""}
    ${reds.length ? `<div style="margin-top:6px"><b>Return immediately if</b> ${reds.map((i) => esc(i.text)).join("; ")}</div>` : ""}
    ${follow.length ? `<div style="margin-top:8px"><b>Follow-up</b> ${follow.map((i) => esc(i.text)).join("; ")}</div>` : ""}
    <div class="foot"><span>Drafted by OPD Scribe (AI). Reviewed and attested by the treating doctor${state.attested ? ` on ${esc(state.attested)}` : ""}.</span><span>Demo record. Synthetic patient.</span></div>
  </div>`;
  window.print();
});

/* ---------- evaluation ---------- */
// Headline figures over the stored cases plus the ones scored in this browser.
function totals(data, mine) {
  const cases = data.cases || [];
  if (!mine.length) {
    return { count: cases.length, recall: data.field_recall, unsupported: data.unsupported_total, median: data.median_llm_s, cost: data.avg_cost_inr };
  }
  const sum = (list) => list.reduce((a, b) => a + (b || 0), 0);
  const found = sum(cases.map((c) => c.fields_found)) + sum(mine.map((s) => s.score && s.score.found));
  const expected = sum(cases.map((c) => c.fields_expected)) + sum(mine.map((s) => s.score && s.score.expected));
  const times = [...cases.map((c) => c.llm_s), ...mine.map((s) => s.llm_s)].filter(Boolean).sort((a, b) => a - b);
  const mid = Math.floor(times.length / 2);
  const costs = [...cases.map((c) => c.cost_inr), ...mine.map((s) => s.inr)].filter((v) => v != null);
  return {
    count: cases.length + mine.length,
    scored: cases.length + mine.filter((s) => s.score && s.score.expected).length,
    recall: expected ? ((100 * found) / expected).toFixed(1) : "0.0",
    unsupported: data.unsupported_total + sum(mine.map((s) => s.check + s.conflict)),
    median: times.length ? (times.length % 2 ? times[mid] : (times[mid - 1] + times[mid]) / 2).toFixed(2) : 0,
    cost: costs.length ? (sum(costs) / costs.length).toFixed(2) : 0,
  };
}

async function loadEval() {
  await refreshSessions();
  renderSessions();
  try {
    const data = await post({ op: "eval" });
    const body = $("#evalBody");
    if (!data.available) {
      body.innerHTML = `<p class="hint">No run recorded yet. The bench writes its results here.</p>`;
      return;
    }
    const mine = readSessions();
    const mineRows = mine
      .map((s) => {
        const name = s.title || `${s.source.charAt(0).toUpperCase() + s.source.slice(1)}, ${new Date(s.at).toLocaleString("en-IN")}`;
        return `<tr><td>${esc(name)}</td><td>${s.score && s.score.expected ? esc(s.score.found) + "/" + esc(s.score.expected) : "not scored"}</td><td>${esc(s.check + s.conflict)}</td><td>${s.llm_s ? esc(s.llm_s) + "s" : "—"}</td></tr>`;
      })
      .join("");
    const all = totals(data, mine);
    const rows = (data.cases || [])
      .map(
        (c) => `<tr><td>${esc(c.title)}</td><td>${c.fields_found}/${c.fields_expected}</td><td>${c.unsupported}</td><td>${c.llm_s}s</td></tr>`
      )
      .join("");
    body.innerHTML = `
      <div class="callout"><b>${all.count} consultations</b> · field recall <b>${all.recall}%</b>${all.scored < all.count ? ` over ${all.scored} scored` : ""} · lines with no supporting turn <b>${all.unsupported}</b> · median note time <b>${all.median}s</b> · cost per consultation <b>₹${all.cost}</b></div>
      <table class="eval"><thead><tr><th>Consultation</th><th>Gold fields found</th><th>Unsupported lines</th><th>Note time</th></tr></thead><tbody>${rows}${mineRows}</tbody></table>
      ${mine.length ? `<p class="hint">The figures above include ${mine.length} consultation(s) ${shared.enabled ? "from the shared list" : "attested in this browser"}. Recall covers only those with a typed answer key.${shared.enabled ? "" : " Other visitors do not see them."}</p>` : ""}
      <p class="hint" style="margin-top:12px">${esc(data.note || "")}</p>`;
    $("#evalSummary").textContent = `Field recall ${data.field_recall}% across ${data.cases ? data.cases.length : 0} scripted consultations, with ${data.unsupported_total} lines that had no supporting transcript turn. Full table on the Evaluation tab.`;
  } catch (e) {
    $("#evalBody").innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
}

init()
  .then(() => {
    const q = new URLSearchParams(location.search);
    const demo = q.get("demo");
    if (demo) {
      const c = (state.config.consults || []).find((x) => x.id === demo);
      if (c && c.has_audio) runAudioDemo(demo);
      else if (c) runDemo(demo);
    }
    if (location.hash === "#assumptions") {
      const b = document.querySelector('.tabs button[data-tab="assumptions"]');
      if (b) b.click();
    }
  })
  .catch((e) => showError(e));
