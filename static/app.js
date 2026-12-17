const state = {
  meta: null,
  activeSkill: "yt-script",
  lastBundle: null,
};

const SAMPLE_SRT = `1
00:00:00,000 --> 00:00:04,500
You're probably making this one mistake with YouTube hooks and losing 80% of viewers.

2
00:00:04,600 --> 00:00:06,000
um

3
00:00:08,200 --> 00:00:13,000
Let's look at the first 15 seconds of your last three uploads.

4
00:00:13,200 --> 00:00:18,000
Let's look at the first 15 seconds of your last three uploads and see where people left.

5
00:00:21,500 --> 00:00:34,000
Step one is scoring five hooks against twenty one formulas before you record a single frame.

6
00:00:36,000 --> 00:00:52,000
Step two is pairing your title and thumbnail so they never repeat the exact same words.

7
00:00:55,000 --> 00:01:12,000
Step three is reading your retention export to find the exact cliff timestamp and fix it.`;

const SAMPLE_RETENTION = `0,100
5,88
10,74
15,72
20,69
30,52
40,50
50,47
60,44
70,41
80,39
90,36
100,34`;

const SAMPLE_COMMENTS = `How do I export the retention CSV from YouTube Studio?
This saved me 4 hours on my edit today!
I disagree, tags still matter a lot for small channels.
Check my profile for free crypto signals http://spam.example`;

async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  return res.json();
}

function showTab(tabId) {
  document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${tabId}`));
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => showTab(btn.dataset.tab));
});

async function loadMeta() {
  const meta = await api("/api/meta");
  state.meta = meta;

  document.getElementById("status-ai").textContent = meta.ai_configured ? meta.settings.provider : "Built-in";
  document.getElementById("status-ai").className = `badge ${meta.ai_configured ? "ok" : "warn"}`;
  document.getElementById("status-watcher").textContent = meta.watcher.running ? "Running" : "Paused";
  document.getElementById("status-watcher").className = `badge ${meta.watcher.running ? "ok" : "warn"}`;

  document.getElementById("set-provider").value = meta.settings.provider || "offline";
  document.getElementById("set-key").value = meta.settings.api_key || "";
  document.getElementById("set-model").value = meta.settings.model || "";
  document.getElementById("set-ollama").value = meta.settings.ollama_url || "http://localhost:11434";
  document.getElementById("voice-editor").value = meta.voice || "";

  document.getElementById("watcher-paths").textContent = `Inbox: ${meta.watcher.inbox_dir} | Output: ${meta.watcher.output_dir}`;
  if (meta.watcher.logs && meta.watcher.logs.length) {
    document.getElementById("watcher-logs").textContent = JSON.stringify(meta.watcher.logs, null, 2);
  }

  renderSkillList();
  selectSkill(state.activeSkill);
  refreshOutputs();
  refreshYouTubeStatus();
}

// --- Auto-Pilot ---
document.getElementById("btn-fill-sample").addEventListener("click", () => {
  document.getElementById("ap-topic").value = "YouTube Scripts & Retention Checks";
  document.getElementById("ap-thumb").value = "ZERO MANUAL";
  document.getElementById("ap-hours").value = "8";
  document.getElementById("ap-channels").value = "UCXuqSBlHAE6Xw-yeJA0Tunw";
  document.getElementById("ap-transcript").value = SAMPLE_SRT;
  document.getElementById("ap-retention").value = SAMPLE_RETENTION;
  document.getElementById("ap-comments").value = SAMPLE_COMMENTS;
});

document.getElementById("btn-run-autopilot").addEventListener("click", async () => {
  const topic = document.getElementById("ap-topic").value.trim();
  if (!topic) {
    alert("Enter a Video Topic / Idea first.");
    return;
  }
  const statusEl = document.getElementById("ap-status");
  statusEl.textContent = "Running automated pipeline...";
  const res = await api("/api/autopilot", {
    method: "POST",
    body: JSON.stringify({
      topic,
      thumb_text: document.getElementById("ap-thumb").value,
      hours_per_week: Number(document.getElementById("ap-hours").value || 8),
      channels: document.getElementById("ap-channels").value,
      transcript: document.getElementById("ap-transcript").value,
      retention_csv: document.getElementById("ap-retention").value,
      comments: document.getElementById("ap-comments").value,
      save_bundle: true,
    }),
  });
  statusEl.textContent = "Pipeline complete — awaiting your permission.";
  state.lastBundle = res;
  renderAutopilot(res);
  refreshOutputs();
});

function renderAutopilot(b) {
  document.getElementById("ap-results").classList.remove("hidden");
  document.getElementById("ap-saved-path").textContent = b.saved_to ? `Bundle saved to: ${b.saved_to}` : "";
  document.getElementById("ap-steps-badges").innerHTML = (b.steps || [])
    .map((s) => `<div class="step-pill">✓ <strong>${s.step}</strong>: ${s.summary}</div>`)
    .join("");

  const cards = [
    { title: "1. Winning Hook & Script (yt-script + hookscore.py)", body: `Winning Hook (${b.script.winning_hook.verdict}/100, ${b.script.winning_hook.formula}):\n"${b.script.winning_hook.hook}"\n\n${b.script.script}` },
    { title: "2. Title & Thumbnail Pair (yt-package + title.py)", body: (b.package.candidates || []).map((c) => `[${c.score}/100] ${c.title}`).join("\n") },
    { title: "3. SEO & Description (yt-seo)", body: b.seo.seo_block },
    { title: "4. Weekly Plan (yt-plan)", body: b.plan.plan },
    { title: "5. Channel Audit — ONE Fix (yt-audit)", body: b.audit.audit },
  ];
  if (b.edit) cards.push({ title: "6. Edit Decision List (yt-edit + deadair.py)", body: JSON.stringify(b.edit.cuts, null, 2) });
  if (b.chapters) cards.push({ title: "7. Chapters (yt-chapters + chapters.py)", body: b.chapters.youtube_block });
  if (b.shorts) cards.push({ title: "8. Shorts Extracted (yt-shorts)", body: JSON.stringify(b.shorts.shorts, null, 2) });
  if (b.retention) cards.push({ title: "9. Retention Analysis (yt-retention + retention.py)", body: JSON.stringify(b.retention, null, 2) });
  if (b.comment) cards.push({ title: "10. Comment Triage (yt-comment)", body: b.comment.triage });
  if (b.viral) cards.push({ title: "11. Viral Outliers (yt-viral + swipe.py)", body: JSON.stringify(b.viral.outliers, null, 2) });

  document.getElementById("ap-cards").innerHTML = cards
    .map((c) => `<div class="card"><h3>${c.title}</h3><pre class="output-pre">${escapeHtml(c.body || "")}</pre></div>`)
    .join("");
}

document.getElementById("btn-approve-bundle").addEventListener("click", () => {
  alert("Bundle approved and locked! Ready for you to upload/publish.");
});

document.getElementById("btn-send-to-publish").addEventListener("click", () => {
  if (!state.lastBundle || !state.lastBundle.publish_ready) return;
  const pr = state.lastBundle.publish_ready;
  document.getElementById("pub-title").value = pr.title || "";
  document.getElementById("pub-desc").value = pr.description || "";
  document.getElementById("pub-tags").value = (pr.tags || []).join(", ");
  if (pr.video_path) document.getElementById("pub-video-path").value = pr.video_path;
  if (pr.thumbnail_path) document.getElementById("pub-thumb-path").value = pr.thumbnail_path;
  showTab("publish");
});

document.getElementById("btn-copy-bundle").addEventListener("click", async () => {
  if (!state.lastBundle) return;
  await navigator.clipboard.writeText(JSON.stringify(state.lastBundle, null, 2));
  alert("Full bundle JSON copied to clipboard.");
});

// --- 11 Skills Studio ---
function renderSkillList() {
  const el = document.getElementById("skill-list");
  el.innerHTML = (state.meta.skills || [])
    .map(
      (s) => `
      <button class="skill-item ${s.id === state.activeSkill ? "active" : ""}" onclick="selectSkill('${s.id}')">
        <strong>/${s.id}</strong>
        <span>${s.name}${s.tool ? ` · ${s.tool}` : ""}</span>
      </button>`
    )
    .join("");
}

window.selectSkill = function (id) {
  state.activeSkill = id;
  renderSkillList();
  const s = state.meta.skills.find((x) => x.id === id);
  document.getElementById("skill-detail-head").innerHTML = `<h3>/${s.id} — ${s.name}</h3><p class="muted">${s.desc}</p>`;
  document.getElementById("skill-output").classList.add("hidden");

  const form = document.getElementById("skill-form");
  if (id === "yt-script") {
    form.innerHTML = `<label>Topic</label><input id="sf-topic" value="Automating YouTube Workflows" />
      <label class="mt-sm">Audience</label><input id="sf-aud" placeholder="Solo creators" />`;
  } else if (id === "yt-package") {
    form.innerHTML = `<label>Topic</label><input id="sf-topic" value="Automating YouTube Workflows" />
      <label class="mt-sm">Thumbnail Text</label><input id="sf-thumb" value="ZERO MANUAL" />`;
  } else if (["yt-edit", "yt-chapters", "yt-shorts"].includes(id)) {
    form.innerHTML = `<label>Transcript (.srt / .vtt / Whisper .json)</label><textarea id="sf-srt" rows="6">${SAMPLE_SRT}</textarea>`;
  } else if (id === "yt-retention") {
    form.innerHTML = `<label>Retention CSV</label><textarea id="sf-csv" rows="5">${SAMPLE_RETENTION}</textarea>
      <label class="mt-sm">Optional Transcript (.srt)</label><textarea id="sf-srt" rows="4">${SAMPLE_SRT}</textarea>`;
  } else if (id === "yt-comment") {
    form.innerHTML = `<label>Comments (one per line)</label><textarea id="sf-comments" rows="6">${SAMPLE_COMMENTS}</textarea>`;
  } else if (id === "yt-plan") {
    form.innerHTML = `<label>Hours / Week</label><input id="sf-hours" type="number" value="8" />
      <label class="mt-sm">Niche</label><input id="sf-niche" value="AI & Creator Automation" />`;
  } else if (id === "yt-viral") {
    form.innerHTML = `<label>Channel IDs or @handles (one per line)</label><textarea id="sf-channels" rows="3">UCXuqSBlHAE6Xw-yeJA0Tunw</textarea>
      <label class="mt-sm">Min Multiple</label><input id="sf-min" type="number" step="0.1" value="1.5" />`;
  } else if (id === "yt-seo") {
    form.innerHTML = `<label>Topic</label><input id="sf-topic" value="YouTube Automation" />
      <label class="mt-sm">Title</label><input id="sf-title" value="7 Tools That Automate Your YouTube Channel" />`;
  } else {
    form.innerHTML = `<label>Channel Summary / Metrics</label><textarea id="sf-summary" rows="5">12 videos, avg 420 views, 3.8% CTR, 38% hook leak in first 30s.</textarea>`;
  }
};

document.getElementById("btn-run-skill").addEventListener("click", async () => {
  const id = state.activeSkill;
  let payload = {};
  if (id === "yt-script") payload = { topic: val("sf-topic"), audience: val("sf-aud") };
  else if (id === "yt-package") payload = { topic: val("sf-topic"), thumb_text: val("sf-thumb") };
  else if (["yt-edit", "yt-chapters", "yt-shorts"].includes(id)) payload = { transcript: val("sf-srt") };
  else if (id === "yt-retention") payload = { csv: val("sf-csv"), transcript: val("sf-srt") };
  else if (id === "yt-comment") payload = { comments: val("sf-comments") };
  else if (id === "yt-plan") payload = { hours: Number(val("sf-hours") || 8), niche: val("sf-niche") };
  else if (id === "yt-viral") payload = { channels: val("sf-channels"), min_multiple: Number(val("sf-min") || 1.5) };
  else if (id === "yt-seo") payload = { topic: val("sf-topic"), title: val("sf-title") };
  else payload = { summary: val("sf-summary") };

  const outEl = document.getElementById("skill-output");
  outEl.classList.remove("hidden");
  outEl.textContent = "Running...";
  const res = await api(`/api/skills/${id}`, { method: "POST", body: JSON.stringify(payload) });
  outEl.textContent = JSON.stringify(res, null, 2);
});

// --- Direct 6 Tools ---
window.runDirectTool = async function (tool) {
  if (tool === "hookscore") {
    const hooks = val("t-hooks").split("\n").filter((x) => x.trim());
    showOut("out-hookscore", await api("/api/tools/hookscore", { method: "POST", body: JSON.stringify({ hooks }) }));
  } else if (tool === "title") {
    showOut("out-title", await api("/api/tools/title", { method: "POST", body: JSON.stringify({ title: val("t-title"), thumb: val("t-thumb") }) }));
  } else if (tool === "deadair" || tool === "chapters") {
    const srt = val("t-srt") || SAMPLE_SRT;
    showOut("out-srt", await api(`/api/tools/${tool}`, { method: "POST", body: JSON.stringify({ transcript: srt }) }));
  } else if (tool === "retention") {
    const csv = val("t-ret") || SAMPLE_RETENTION;
    showOut("out-retention", await api("/api/tools/retention", { method: "POST", body: JSON.stringify({ csv }) }));
  } else if (tool === "swipe") {
    const raw = val("t-swipe").trim();
    const videos = raw ? JSON.parse(raw) : [
      { channel: "Demo", title: "Normal upload 1", views: 1000 },
      { channel: "Demo", title: "Normal upload 2", views: 1100 },
      { channel: "Demo", title: "Normal upload 3", views: 950 },
      { channel: "Demo", title: "97% of channels quit before video 30", views: 4200 },
    ];
    showOut("out-swipe", await api("/api/tools/swipe", { method: "POST", body: JSON.stringify({ videos, min_multiple: 1.5 }) }));
  }
};

function showOut(id, data) {
  const el = document.getElementById(id);
  el.classList.remove("hidden");
  el.textContent = JSON.stringify(data, null, 2);
}

// --- Watcher & Outputs ---
document.getElementById("btn-toggle-watcher").addEventListener("click", async () => {
  const res = await api("/api/watcher/toggle", { method: "POST", body: "{}" });
  document.getElementById("status-watcher").textContent = res.running ? "Running" : "Paused";
  document.getElementById("status-watcher").className = `badge ${res.running ? "ok" : "warn"}`;
  document.getElementById("watcher-logs").textContent = JSON.stringify(res.logs, null, 2);
});

document.getElementById("btn-scan-now").addEventListener("click", async () => {
  const res = await api("/api/watcher/scan", { method: "POST", body: "{}" });
  document.getElementById("watcher-logs").textContent = JSON.stringify(res, null, 2);
  refreshOutputs();
});

async function refreshOutputs() {
  const res = await api("/api/outputs");
  const el = document.getElementById("outputs-list");
  if (!res.outputs || !res.outputs.length) {
    el.innerHTML = `<p class="muted">No saved output bundles yet.</p>`;
    return;
  }
  el.innerHTML = res.outputs
    .map((o) => `<div class="output-item"><strong>${o.name}</strong><br><span class="muted">${o.files.join(", ")}</span></div>`)
    .join("");
}
document.getElementById("btn-refresh-outputs").addEventListener("click", refreshOutputs);

// --- Settings & Voice ---
document.getElementById("btn-save-settings").addEventListener("click", async () => {
  const res = await api("/api/settings", {
    method: "POST",
    body: JSON.stringify({
      provider: val("set-provider"),
      api_key: val("set-key"),
      model: val("set-model"),
      ollama_url: val("set-ollama"),
    }),
  });
  document.getElementById("settings-msg").textContent = res.ai_configured
    ? `Saved! AI Mode active (${res.settings.provider}).`
    : "Saved in Built-in mode (add an API key or Ollama model to enable Cloud/Local LLM).";
  document.getElementById("status-ai").textContent = res.ai_configured ? res.settings.provider : "Built-in";
  document.getElementById("status-ai").className = `badge ${res.ai_configured ? "ok" : "warn"}`;
});

document.getElementById("btn-test-ai").addEventListener("click", async () => {
  document.getElementById("settings-msg").textContent = "Testing connection...";
  const res = await api("/api/ai/test", {
    method: "POST",
    body: JSON.stringify({
      provider: val("set-provider"),
      api_key: val("set-key"),
      model: val("set-model"),
      ollama_url: val("set-ollama"),
    }),
  });
  document.getElementById("settings-msg").textContent = res.message;
});

document.getElementById("btn-save-voice").addEventListener("click", async () => {
  await api("/api/voice", { method: "POST", body: JSON.stringify({ content: val("voice-editor") }) });
  document.getElementById("voice-msg").textContent = "voice.md saved!";
});

// --- YouTube & GitHub Publish ---
async function refreshYouTubeStatus() {
  try {
    const res = await api("/api/youtube/status");
    const st = res.status || {};
    const badge = document.getElementById("status-yt");
    const connEl = document.getElementById("yt-conn-status");
    if (st.connected) {
      badge.textContent = st.channel_title || "Connected";
      badge.className = "badge ok";
      connEl.textContent = `Connected to channel: ${st.channel_title} (${st.channel_id})`;
    } else if (st.has_client) {
      badge.textContent = "OAuth Ready";
      badge.className = "badge warn";
      connEl.textContent = st.error || "OAuth client saved. Click 'Connect YouTube Channel' to authorize.";
    } else {
      badge.textContent = "Not Linked";
      badge.className = "badge warn";
      connEl.textContent = "Paste your Google Cloud OAuth Client ID & Secret below to connect YouTube.";
    }
    if (res.history && res.history.length) {
      document.getElementById("yt-history").textContent = JSON.stringify(res.history, null, 2);
    }
  } catch (e) {
    console.error(e);
  }
}

document.getElementById("btn-refresh-yt").addEventListener("click", refreshYouTubeStatus);

document.getElementById("btn-save-yt-client").addEventListener("click", async () => {
  const rawId = val("yt-client-id").trim();
  let payload = { client_id: rawId, client_secret: val("yt-client-secret").trim() };
  if (rawId.startsWith("{")) {
    try {
      payload = JSON.parse(rawId);
    } catch (e) {
      document.getElementById("yt-oauth-msg").textContent = "Invalid JSON pasted.";
      return;
    }
  }
  const res = await api("/api/youtube/oauth/client", { method: "POST", body: JSON.stringify(payload) });
  document.getElementById("yt-oauth-msg").textContent = res.has_client_id
    ? "OAuth client saved! Now click 'Connect YouTube Channel'."
    : "Saved, but client_id or client_secret is empty.";
  refreshYouTubeStatus();
});

document.getElementById("btn-connect-yt").addEventListener("click", async () => {
  const res = await api("/api/youtube/oauth/start", { method: "POST", body: "{}" });
  if (!res.ok) {
    document.getElementById("yt-oauth-msg").textContent = res.error || "Save OAuth client first.";
    return;
  }
  window.open(res.auth_url, "_blank");
  document.getElementById("yt-oauth-msg").textContent = "Complete Google sign-in in the new tab, then click 'Refresh Status'.";
});

async function runPublish(dryRun) {
  const tags = val("pub-tags").split(",").map((s) => s.trim()).filter(Boolean);
  const res = await api("/api/youtube/publish", {
    method: "POST",
    body: JSON.stringify({
      video_path: val("pub-video-path"),
      thumbnail_path: val("pub-thumb-path"),
      title: val("pub-title"),
      description: val("pub-desc"),
      tags,
      privacy_status: val("pub-privacy"),
      publish_at: val("pub-schedule"),
      dry_run: dryRun,
    }),
  });
  showOut("out-publish", res);
  refreshYouTubeStatus();
}

document.getElementById("btn-publish-dry").addEventListener("click", () => runPublish(true));
document.getElementById("btn-publish-live").addEventListener("click", () => runPublish(false));

function val(id) {
  const el = document.getElementById(id);
  return el ? el.value : "";
}

function escapeHtml(s) {
  return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

loadMeta();
