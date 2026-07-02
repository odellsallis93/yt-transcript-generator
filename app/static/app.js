const form = document.getElementById("transcript-form");
const videoInput = document.getElementById("video-input");
const langInput = document.getElementById("lang-input");
const submitBtn = document.getElementById("submit-btn");
const statusEl = document.getElementById("status");
const resultEl = document.getElementById("result");
const segmentsEl = document.getElementById("segments");
const metaLang = document.getElementById("meta-lang");
const metaCount = document.getElementById("meta-count");
const metaGenerated = document.getElementById("meta-generated");
const copyBtn = document.getElementById("copy-btn");
const downloadBtn = document.getElementById("download-btn");

let currentResult = null;

function formatTimestamp(seconds) {
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const mm = String(m).padStart(2, "0");
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${h}:${mm}:${ss}` : `${m}:${ss}`;
}

function setStatus(message, isError = false) {
  if (!message) {
    statusEl.hidden = true;
    statusEl.textContent = "";
    return;
  }
  statusEl.hidden = false;
  statusEl.textContent = message;
  statusEl.classList.toggle("error", isError);
}

function render(result) {
  currentResult = result;
  metaLang.textContent = `${result.language} (${result.language_code})`;
  metaCount.textContent = `${result.segment_count} segments`;
  metaGenerated.textContent = result.is_generated ? "auto-generated" : "manual";

  segmentsEl.innerHTML = "";
  const fragment = document.createDocumentFragment();
  for (const seg of result.segments) {
    const row = document.createElement("div");
    row.className = "segment";
    const ts = document.createElement("span");
    ts.className = "ts";
    ts.textContent = formatTimestamp(seg.start);
    const txt = document.createElement("span");
    txt.className = "txt";
    txt.textContent = seg.text;
    row.append(ts, txt);
    fragment.append(row);
  }
  segmentsEl.append(fragment);
  resultEl.hidden = false;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const video = videoInput.value.trim();
  if (!video) return;

  submitBtn.disabled = true;
  resultEl.hidden = true;
  setStatus("Fetching transcript…");

  try {
    const params = new URLSearchParams({ video });
    if (langInput.value.trim()) params.set("lang", langInput.value.trim());
    const res = await fetch(`/api/transcript?${params.toString()}`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Request failed.");
    }
    setStatus("");
    render(data);
  } catch (err) {
    setStatus(err.message || "Something went wrong.", true);
  } finally {
    submitBtn.disabled = false;
  }
});

copyBtn.addEventListener("click", async () => {
  if (!currentResult) return;
  await navigator.clipboard.writeText(currentResult.full_text);
  copyBtn.textContent = "Copied!";
  setTimeout(() => (copyBtn.textContent = "Copy text"), 1500);
});

downloadBtn.addEventListener("click", () => {
  if (!currentResult) return;
  const blob = new Blob([currentResult.full_text], { type: "text/plain" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `${currentResult.video_id}.txt`;
  a.click();
  URL.revokeObjectURL(url);
});
