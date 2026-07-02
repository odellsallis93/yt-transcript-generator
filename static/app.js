"use strict";

const form = document.getElementById("fetch-form");
const urlInput = document.getElementById("url-input");
const fetchBtn = document.getElementById("fetch-btn");
const errorMsg = document.getElementById("error-msg");
const results = document.getElementById("results");
const transcriptEl = document.getElementById("transcript");
const videoThumb = document.getElementById("video-thumb");
const metaLang = document.getElementById("meta-lang");
const metaCount = document.getElementById("meta-count");
const langSelect = document.getElementById("lang-select");
const timestampsToggle = document.getElementById("timestamps-toggle");
const copyBtn = document.getElementById("copy-btn");
const copyLabel = document.getElementById("copy-label");

let currentData = null;

/* ---------- Time formatting ---------- */

function formatTimestamp(seconds) {
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  const s = Math.floor(seconds % 60);
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
}

function formatSrtTime(seconds) {
  const h = String(Math.floor(seconds / 3600)).padStart(2, "0");
  const m = String(Math.floor((seconds % 3600) / 60)).padStart(2, "0");
  const s = String(Math.floor(seconds % 60)).padStart(2, "0");
  const ms = String(Math.round((seconds % 1) * 1000)).padStart(3, "0");
  return `${h}:${m}:${s},${ms}`;
}

function formatVttTime(seconds) {
  return formatSrtTime(seconds).replace(",", ".");
}

/* ---------- Export builders ---------- */

function buildTxt(data, withTimestamps) {
  return data.segments
    .map((s) => (withTimestamps ? `[${formatTimestamp(s.start)}] ${s.text}` : s.text))
    .join("\n");
}

function buildSrt(data) {
  return data.segments
    .map((s, i) => {
      const end = s.start + s.duration;
      return `${i + 1}\n${formatSrtTime(s.start)} --> ${formatSrtTime(end)}\n${s.text}\n`;
    })
    .join("\n");
}

function buildVtt(data) {
  const body = data.segments
    .map((s) => {
      const end = s.start + s.duration;
      return `${formatVttTime(s.start)} --> ${formatVttTime(end)}\n${s.text}\n`;
    })
    .join("\n");
  return `WEBVTT\n\n${body}`;
}

function buildCsv(data) {
  const escape = (v) => `"${String(v).replace(/"/g, '""')}"`;
  const rows = data.segments.map(
    (s) => `${s.start.toFixed(3)},${s.duration.toFixed(3)},${escape(s.text)}`
  );
  return `start,duration,text\n${rows.join("\n")}`;
}

function buildJson(data) {
  return JSON.stringify(
    {
      videoId: data.videoId,
      language: data.language,
      segments: data.segments,
    },
    null,
    2
  );
}

/* ---------- Fetch & render ---------- */

async function fetchTranscript(lang) {
  const url = urlInput.value.trim();
  if (!url) return;

  errorMsg.hidden = true;
  fetchBtn.disabled = true;
  fetchBtn.classList.add("loading");

  try {
    const params = new URLSearchParams({ url });
    if (lang) params.set("lang", lang);
    const res = await fetch(`/api/transcript?${params}`);
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.error || "Something went wrong.");
    }

    currentData = data;
    render(data);
  } catch (err) {
    results.hidden = true;
    errorMsg.textContent = err.message;
    errorMsg.hidden = false;
  } finally {
    fetchBtn.disabled = false;
    fetchBtn.classList.remove("loading");
  }
}

function render(data) {
  videoThumb.src = `https://i.ytimg.com/vi/${data.videoId}/mqdefault.jpg`;

  metaLang.textContent = `${data.language.name}${data.isGenerated ? " (auto-generated)" : ""}`;
  metaCount.textContent = `${data.segments.length.toLocaleString()} segments`;

  langSelect.innerHTML = "";

  const tracksGroup = document.createElement("optgroup");
  tracksGroup.label = "Caption tracks";
  for (const lang of data.availableLanguages) {
    const opt = document.createElement("option");
    opt.value = lang.code;
    opt.textContent = `${lang.name}${lang.generated ? " (auto)" : ""}`;
    if (!data.isTranslated && lang.code === data.language.code && lang.generated === data.isGenerated) {
      opt.selected = true;
    }
    tracksGroup.appendChild(opt);
  }
  langSelect.appendChild(tracksGroup);

  const translations = data.translationLanguages || [];
  if (translations.length > 0) {
    const translationsGroup = document.createElement("optgroup");
    translationsGroup.label = "Auto-translate to";
    for (const lang of translations) {
      const opt = document.createElement("option");
      opt.value = lang.code;
      opt.textContent = lang.name;
      if (data.isTranslated && lang.code === data.language.code) {
        opt.selected = true;
      }
      translationsGroup.appendChild(opt);
    }
    langSelect.appendChild(translationsGroup);
  }

  langSelect.hidden = data.availableLanguages.length + translations.length <= 1;

  const frag = document.createDocumentFragment();
  for (const seg of data.segments) {
    const row = document.createElement("div");
    row.className = "segment";

    const time = document.createElement("span");
    time.className = "time";
    const link = document.createElement("a");
    link.href = `https://www.youtube.com/watch?v=${data.videoId}&t=${Math.floor(seg.start)}s`;
    link.target = "_blank";
    link.rel = "noopener";
    link.textContent = formatTimestamp(seg.start);
    link.title = "Open video at this timestamp";
    time.appendChild(link);

    const text = document.createElement("span");
    text.className = "text";
    text.textContent = seg.text;

    row.append(time, text);
    frag.appendChild(row);
  }

  transcriptEl.innerHTML = "";
  transcriptEl.appendChild(frag);
  transcriptEl.scrollTop = 0;
  results.hidden = false;
}

/* ---------- Actions ---------- */

form.addEventListener("submit", (e) => {
  e.preventDefault();
  fetchTranscript();
});

langSelect.addEventListener("change", () => fetchTranscript(langSelect.value));

timestampsToggle.addEventListener("change", () => {
  transcriptEl.classList.toggle("no-timestamps", !timestampsToggle.checked);
});

copyBtn.addEventListener("click", async () => {
  if (!currentData) return;
  const text = buildTxt(currentData, timestampsToggle.checked);
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    // Fallback for non-secure contexts.
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    ta.remove();
  }
  copyBtn.classList.add("copied");
  copyLabel.textContent = "Copied!";
  setTimeout(() => {
    copyBtn.classList.remove("copied");
    copyLabel.textContent = "Copy";
  }, 1800);
});

document.querySelectorAll("[data-format]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!currentData) return;
    const format = btn.dataset.format;
    const builders = {
      txt: () => buildTxt(currentData, timestampsToggle.checked),
      srt: () => buildSrt(currentData),
      vtt: () => buildVtt(currentData),
      csv: () => buildCsv(currentData),
      json: () => buildJson(currentData),
    };
    const mimes = {
      txt: "text/plain",
      srt: "application/x-subrip",
      vtt: "text/vtt",
      csv: "text/csv",
      json: "application/json",
    };
    const content = builders[format]();
    const blob = new Blob([content], { type: `${mimes[format]};charset=utf-8` });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `transcript-${currentData.videoId}.${format}`;
    a.click();
    URL.revokeObjectURL(a.href);
  });
});
