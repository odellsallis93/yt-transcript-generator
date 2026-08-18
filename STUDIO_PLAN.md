# Studio plan: transcripts, clips, timeline, AI edits

This is a research and decision document for extending this repo from a
YouTube transcript exporter into a small **studio**: fetch transcripts,
save source media (whole video or a time range, including live), cut and
rearrange clips on a timeline with a playable preview, search the video
by topic, and generate a few treatment-driven edit variants.

It is written to be answered, not just read. Each section ends with
**questions**. Recommended defaults are marked so implementation can
start once those defaults are accepted or overridden.

The existing [PLAN.md](PLAN.md) is **done**. It only covers replacing
`youtube-transcript-api` with the in-repo `transcripts/` package. That
plan explicitly listed downloading video/audio as a non-goal. This
document is the successor for the studio features.

---

## How to use this document

Reply with answers to the numbered questions (even short ones: “Q1 A,
Q2 B, rest as recommended”). Implementation should not start on download
or export until **Q1–Q4** are settled, because those four answers change
the architecture.

| ID | Question (short) | Recommended default |
|---|---|---|
| Q1 | Who is this for, and is it a public product? | Personal / local-first tool, not a public YouTube downloader |
| Q2 | May we copy YouTube video bytes? | No for third-party videos. Preview via IFrame. Edit/export from user-owned files (optional local yt-dlp later, gated) |
| Q3 | What does “live YouTube videos” mean? | Support `/live/` URLs and ended live VODs first. In-progress recording is a later, fragile phase |
| Q4 | Preview-only v1, or export an MP4? | Preview in v1. Export in v2 |
| Q5 | Keep the no-build-step frontend? | Yes for v1 (vanilla JS studio page). Introduce a bundler only if the timeline outgrows it |
| Q6 | Single video track or a full NLE? | One video track + optional captions track for v1 |
| Q7 | AI: transcript-only or must see pixels? | Transcript-first. Optional Gemini vision pass later |
| Q8 | Where do files and jobs live? | Local disk for a personal app. Object storage + worker if this is hosted |

---

## 0. What this repo is today

One Flask process (`app.py`) plus a dependency-free frontend (`static/`).

```
browser  →  GET /  (static/index.html + app.js)
browser  →  GET /api/transcript?url=…&lang=…
Flask    →  transcripts/  (InnerTube /player → timedtext XML)
```

Useful facts for the studio:

- The public contract is one JSON blob: `videoId`, language metadata, and
  `segments[]` with `{start, duration, text}`. That segment list is the
  cheapest, already-working index of “what was said when.”
- `transcripts/innertube.py` already POSTs YouTube’s `/youtubei/v1/player`
  and reads `playabilityStatus` plus caption tracks. The live player
  response also contains streaming metadata (`streamingData`, HLS/DASH
  manifests). We **do not** parse or persist that today, and doing so is
  the start of a downloader — see §2.
- YouTube already blocks many cloud IPs for *captions*. Video bytes are
  larger, longer-lived, and more aggressively gated (SABR, PO tokens,
  signature n, bot checks). Railway (this app’s documented host) is a
  data-center IP. Downloads from that host will fail often without a
  residential proxy, and even then they fight YouTube’s ToS.
- There is no job queue, no disk media store, no auth, no WebSocket.
  The process is request/response. A 2-hour live capture does not fit
  that model.

---

## 1. Product shape (answer this first)

The four features sound like one app. They are actually two products
glued together:

| Product | Needs video bytes? | Legal/ToS posture | Hard parts |
|---|---|---|---|
| **Research / clip-finding** | No | Fits this repo. Use captions + YouTube IFrame | Topic search, treatment → clip list, IFrame sequencer |
| **Editor / exporter** | Yes | Only clean if the user owns the file (or has a license) | Download/live, storage, timeline, FFmpeg, preview fidelity |

Trying to ship both as “paste any YouTube URL, download it, cut it,
export it” is how you get a ToS-violating, IP-blocked, disk-hungry
service that YouTube will break on a weekly basis. The same UX can be
offered *without* copying third-party video: find moments from the
transcript, preview them in YouTube’s player, and only cut bytes the
user provides.

### Options

**A. Research studio (recommended for a public or hosted app)**  
Paste a YouTube URL → transcript (already shipped) → topic hits and
treatment variants as timestamp lists → preview by seeking the official
IFrame player through those ranges. Export is “download the edit
decision list (EDL/JSON)” or “open these clips on YouTube.” Users who
want an MP4 upload the file they already have (their own recording, a
Studio download of *their* video, a licensed asset).

- Pros: stays close to this repo; no video CDN bill; YouTube API/ToS
  posture is the same as an embed site; AI works today because we
  already have timed text.
- Cons: preview of rearranged cuts has a gap/rebuffer between IFrame
  seeks; no offline file; cannot crop/re-encode YouTube’s pixels;
  live-in-progress cannot be “saved.”

**B. Personal downloader + editor (acceptable as a local-only tool)**  
Same as A, plus an optional **local** media path: `yt-dlp` + `ffmpeg`
on the user’s machine (or a Docker compose stack on localhost). The
UI refuses to expose download on a public host. User checks “I have
the right to this file.”

- Pros: matches the request (portion, whole, live-from-start when DVR
  exists); timeline preview can be frame-accurate against a local MP4.
- Cons: YouTube ToS prohibit downloading except via YouTube’s own
  features; copyright still applies; `yt-dlp` breaks when YouTube
  ships SABR / player JS / PO-token changes; live-from-start is
  experimental and currently buggy with cookies (see §2.4).

**C. Creator-owned pipeline**  
User signs in with Google. We only operate on videos on *their*
channel. Captions can use the official Data API
(`captions.download` with OAuth). There is **still no official API
to download the video file**; creators download from YouTube Studio
in the browser, or we fall back to B for files they already have.

- Pros: honest product story (“edit your own VODs and lives”).
- Cons: OAuth, quota, Google API client identity; still no blessed
  video-bytes API; does not help “analyze any video on YouTube.”

**D. Full hosted SaaS downloader**  
Server fetches any URL, stores MP4s, runs FFmpeg, serves the editor.

- Pros: the demo people imagine.
- Cons: ToS + copyright; Railway disk is ephemeral; bandwidth cost;
  YouTube IP blocks; you become a video host; YouTube API Services
  rules explicitly forbid using the API to download or cache
  audiovisual content. **Do not build this** unless you have legal
  review and YouTube’s written approval.

### Recommendation

Ship **A** as v1 on top of the current Flask app. Design the data
model so **B** can be plugged in as a local media source without
rewriting the timeline or the AI. Do not put `yt-dlp` on the Railway
service.

### Tradeoffs at a glance

| | A Research | B Local download | C Creator OAuth | D Hosted download |
|---|---|---|---|---|
| Matches “download a portion” | No (link/EDL only) | Yes | Only after user has the file | Yes |
| YouTube ToS | Embed path is the blessed one | Violates download clause | Captions OK; video bytes still unofficial | Worst |
| Fits current deploy | Yes | Needs FFmpeg on the machine | Needs Google Cloud project | Needs workers, volumes, CDN |
| Live in progress | Watch in IFrame | Fragile yt-dlp | Same as B | Same + cost |
| AI topic search | Excellent (captions) | Same + optional vision | Same | Same |
| Timeline preview quality | Choppy IFrame cuts | Smooth HTML5 video | Smooth if file present | Smooth |

### Questions

1. **Q1.** Is this a personal tool you will run on your laptop, a
   hosted app other people will use, or a product you intend to
   charge for?
2. **Q2.** Must the app copy YouTube’s video/audio bytes for videos
   the user does not own? If yes, is that only on localhost?
3. **Q3.** When you say “including live YouTube videos,” which of
   these is required in v1?
    - (a) URLs like `youtube.com/live/VIDEOID` for streams that have
      already ended and exist as a normal VOD
    - (b) watch an in-progress live in the UI (IFrame)
    - (c) record an in-progress live to disk from the current edge
    - (d) record from the beginning of an in-progress live (`DVR` /
      `--live-from-start`)
4. **Q4.** Is a playable preview of the *edit decision list* enough
   for v1, or must v1 write an MP4 the user can download?
5. Who is the first user (you editing your own streams, a journalist
   clipping others’ videos, a team making highlight reels, …)? That
   changes Q2 more than any library choice.

---

## 2. Getting media: whole video, a portion, and live

### 2.1 What “download a specified portion” actually does

YouTube does not offer a “bytes from 1:03 to 1:40” API. Every working
approach is:

1. Obtain a playable stream (HLS, DASH, or progressive MP4).
2. Either download the whole thing and cut with FFmpeg, or ask the
   downloader to fetch only some segments (`yt-dlp --download-sections "*1:03-1:40"`, which still needs FFmpeg).

Portion download is therefore not cheaper in *complexity* than full
download. It is cheaper in *disk and time* when it works. On YouTube
it often still has to touch a larger GOP/keyframe window than the
requested range.

### 2.2 Options for obtaining bytes

**Option 1 — Do not download. Preview in the official IFrame.**  
Use `start` / `end` on `loadVideoById`, and on `YT.PlayerState.ENDED`
load the next clip. This is the only approach that is aligned with
YouTube’s Terms (“you may show YouTube videos through the embeddable
YouTube player”).

- Preview of a rearranged timeline: yes, with a visible join (seek +
  rebuffer, often 200–1500 ms). Not a frame-accurate NLE.
- Save/share: you save the JSON cut list, not an MP4.
- Live: the IFrame plays live and DVR if YouTube enables it for that
  stream; you cannot persist it.

**Option 2 — `yt-dlp` + FFmpeg (recommended if Q2 is “local only”).**  
Mature extractor, `--download-sections`, format selection, thumbnail,
subtitles, `--live-from-start` (experimental, YouTube/Twitch/TVer),
`--wait-for-video` for scheduled premieres. Python API
(`yt_dlp.YoutubeDL`) can report progress into a job UI.

Tradeoffs:

- YouTube changes extractors constantly. Pinning a yt-dlp version
  means rot; auto-updating means surprise breakage.
- SABR (YouTube’s newer delivery protocol) is an active fight.
  Standard yt-dlp cannot always download SABR-only formats.
- Age-gated / members / bot-gated videos need cookies. Cookies +
  `--live-from-start` is a currently broken combination in several
  open issues (format list empty).
- `--download-sections` needs FFmpeg and is not reliable on an
  *ongoing* live (no known end).
- Running this in *our* Flask process on Railway will collide with
  the same IP blocks the transcript fetcher already has, only worse.

**Option 3 — From-scratch stream extraction in `transcripts/`.**  
Reuse the InnerTube `/player` call we already make, read
`streamingData.adaptiveFormats` / `hlsManifestUrl`, download
fragments, mux with FFmpeg.

- Pros: one HTTP stack, no yt-dlp dependency, ANDROID client already
  avoids some signature-decipher work (that is why captions use it).
- Cons: this is a second, harder InnerTube surface. Signature
  deciphering, n-parameter, PO tokens, SABR, format selection, audio
  + video merge, live fragment windows — yt-dlp exists because this
  is a full-time project. We would be choosing the most expensive
  path for the least reliability. **Not recommended.**

**Option 4 — User file upload / pick-from-disk.**  
`<input type="file">` or a local path. The app never talks to
YouTube for pixels. Pair with the transcript by video id the user
pastes, or transcribe the file with Whisper if there are no captions.

- Pros: legally clean; timeline and export become ordinary FFmpeg
  problems; works offline.
- Cons: user must already have the file. Does not satisfy “paste URL
  and save the video” unless combined with Option 2 locally.

**Option 5 — Third-party download APIs** (Cobalt, various “youtube to
mp4” actors, including Apify video actors).

- Pros: someone else takes the extractor pain.
- Cons: ToS still yours; cost; availability; you proxy copyrighted
  bytes; worse story than running yt-dlp yourself. The existing
  Apify fallback is for *transcripts*, which is a smaller ask. **Do
  not use Apify (or similar) as a silent video-download backend.**

**Option 6 — Browser `MediaRecorder` of the IFrame.**  
Record what the tab is playing.

- Pros: no server download.
- Cons: quality capped by playback; CORS/cross-origin iframe cannot
  be captured via Canvas; tab capture needs a browser extension or
  `getDisplayMedia` (user shares a window); still a copy of YouTube
  audiovisual content. Fragile and user-hostile. Skip.

### 2.3 Cutting a portion once you have a file

| Method | Accuracy | Speed | Use |
|---|---|---|---|
| FFmpeg `-ss` before `-i` + `-c copy` | Nearest keyframe (often ±1–2 s on YouTube) | Seconds | Rough save-a-section |
| FFmpeg `-ss` after `-i` + re-encode | Frame-accurate | Slow | Final export, dialogue cuts |
| Hybrid: copy most GOPs, re-encode only the edges | Near frame-accurate | Medium | Nice v2 optimization |
| ffmpeg.wasm in the browser | Same as native, 2–3× slower | RAM-limited (~2 GB typical) | Short local exports, no server |

Recommendation: preview cuts in the player (no bytes rewritten). For
“save this portion,” use copy-mode for v1 (fast, slightly sloppy) and
offer a “precise (re-encode)” checkbox.

### 2.4 Live, specifically

“Live” is four different problems:

1. **Ended live VOD.** After the stream is processed, it is a normal
   video. Transcripts, IFrame, and (if you insist) yt-dlp work like
   any other watch URL. This repo already accepts `/live/` IDs.
   **Do this first.**
2. **In-progress, watch only.** IFrame with the live video id. No
   save. Easy.
3. **In-progress, record from now.** yt-dlp or Streamlink without
   `--live-from-start`. File grows until the user stops or the
   stream ends. Needs a long-running job, not a Flask request.
   HLS mpegts is the usual container so a crash does not corrupt the
   whole file.
4. **In-progress, from the beginning.** yt-dlp `--live-from-start`.
   Requires YouTube DVR to be enabled by the streamer. Experimental.
   Recent breakage: cookies + live-from-start → no formats; SABR;
   premature end while catching up. Treat as **best-effort v3**.

Streamlink is a reasonable alternative for (3) and is often simpler
than yt-dlp for “just record the HLS.” It does not help with
`--download-sections` of a VOD the way yt-dlp does.

Scheduled premieres: `--wait-for-video`. Only relevant for B/D.

### 2.5 Recommendation (media)

```
v1  IFrame preview + transcript. No server-side video bytes.
    Optional: user uploads an MP4 they already have.

v2  Local-only yt-dlp job (CLI or localhost worker):
      whole VOD | --download-sections | record-from-live-edge
    FFmpeg copy-mode clip export.

v3  live-from-start, precise re-encode, resume, quality picker.
```

Never extract `streamingData` in `transcripts/` unless we have
explicitly chosen product B and accepted maintenance of a downloader.

### Questions

6. Maximum video length you care about (10 min talk, 3 hour VOD,
   12 hour live)?
7. Target quality (best available, 720p, audio-only)?
8. Do we need to handle age-restricted / members-only, which implies
   the user supplying cookies? (This is a support and security
   swamp; default **no**.)
9. If Q2 is local yt-dlp: is Docker-with-FFmpeg acceptable, or must
   it be `pip install` on a bare laptop?

---

## 3. Timeline editor and preview

### 3.1 The important split: model vs UI vs renderer

Almost every editor that does not collapse under its own weight has
three layers:

1. **Edit decision list (EDL)** — JSON: sources, tracks, clips
   (`sourceId`, `in`, `out`, `start` on the timeline). This is also
   what AI writes. Persist this, not a rendered MP4, as the project
   file.
2. **UI** — ruler, clip boxes, razor, drag-to-reorder, playhead.
3. **Preview renderer** — IFrame sequencer, or HTML5 `<video>`
   elements switched on clip boundaries, or WebCodecs/ffmpeg.wasm
   for a real mix.

If we get (1) right, we can swap (2) and (3) later.

Proposed project schema (v1):

```json
{
  "version": 1,
  "title": "Untitled",
  "sources": [
    {
      "id": "src_1",
      "kind": "youtube",
      "videoId": "dQw4w9WgXcQ",
      "title": "…",
      "duration": 212.0,
      "transcript": { "language": "en", "segments": [] }
    },
    {
      "id": "src_2",
      "kind": "file",
      "name": "vod.mp4",
      "objectUrl": null,
      "duration": 212.0
    }
  ],
  "timeline": {
    "fps": 30,
    "tracks": [
      {
        "id": "V1",
        "type": "video",
        "clips": [
          {
            "id": "c1",
            "sourceId": "src_1",
            "in": 12.48,
            "out": 18.10,
            "start": 0.0
          }
        ]
      }
    ]
  }
}
```

`kind: "youtube"` clips preview in the IFrame. `kind: "file"` clips
preview in `<video>`. A clip may point at either. AI only needs
`in`/`out`/`start`.

### 3.2 UI / engine options

**Option A — Custom vanilla JS (fits this repo).**  
One video track, razor tool, drag reorder, snap to transcript cue
boundaries, keyboard `S` split / space play. Preview = IFrame or
`<video>` sequencer in `static/studio.js`.

- Pros: no build step, no React, same deploy story; we own the EDL;
  enough for “slice and rearrange.”
- Cons: we will reinvent undo, snapping, scroll-virtualized
  timelines, and hit-testing. Multi-track, transitions, and waveforms
  will hurt. CapCut-class UI is years of work, not a feature.

**Option B — Twick (React).**  
Open-source SDK: `@twick/timeline`, `@twick/live-player`,
`@twick/browser-render` (WebCodecs + ffmpeg.wasm), optional
`@twick/render-server`. Built for AI-written timelines.

- Pros: actual editor primitives; preview and export exist; AI can
  emit their timeline JSON.
- Cons: React + bundler; we become a Twick app with a Flask API on
  the side; more moving parts than this repo has ever had.

**Option C — OpenCut-app/OpenCut (CapCut-like GUI).**  
Browser NLE, local processing. Mid-rewrite (Rust core, plugins).
Forking it is adopting someone else’s unfinished product.

- Pros: users already understand the UX.
- Cons: integration cost is “merge two apps”; rewrite risk; not a
  library we call from Flask.

**Option D — Remotion.**  
Code-first: timeline is React components, render via headless Chrome
+ FFmpeg. Excellent for template videos. Weak as an interactive
NLE unless we also build the GUI (or pay for an editor SDK that
wraps it).

- Pros: high-quality programmatic export of AI variants (render
  three MP4s from three EDLs).
- Cons: heavy; licensing for companies past a seat limit; does not
  give us a drag timeline by itself.

**Option E — Commercial editor SDKs** (IMG.LY CE.SDK, DesignCombo).  
Fastest path to a pretty timeline. Cost, vendor lock, and awkward
fit with a tiny Flask exporter.

**Option F — Vue `@metagptx/video-clip`.**  
Unstyled timeline + ffmpeg.wasm exporter. Same class as Twick, Vue
instead of React. Only win if we were already on Vue.

### 3.3 Preview strategies (independent of UI)

| Strategy | Smooth joins | Works on YouTube without download | Frame-accurate | Notes |
|---|---|---|---|---|
| IFrame `start`/`end` sequencer | No | Yes | No | Legal preview; 2026 player chrome flashes on `seekTo` |
| Dual `<video>` ping-pong (preload next clip) | Mostly | No (needs bytes) | Close | Best v1 for local files |
| WebAudio + HTML5 video clock | Good A/V | No | Close | Needed if we add a music track |
| WebCodecs / ffmpeg.wasm realtime | Best | No | Yes | Hard; RAM; COOP/COEP headers |
| Server preview proxy (HLS of the EDL) | Good | If we have bytes | Yes | Needs FFmpeg worker; overkill for v1 |

YouTube IFrame limitations to budget for:

- `seekTo` during a custom scrub bar does not reliably show a preview
  frame (reported regression vs older player).
- Programmatic seeks can flash the player chrome for several seconds.
- Autoplay of the next clip may require the first play to be a user
  gesture; after that, sequencing usually works.
- Joins will never look like a local NLE. Set user expectations:
  “YouTube preview” vs “file preview.”

### 3.4 Export (when Q4 is yes)

1. **EDL / JSON / FCPXML / Premiere XML / ShotCut MLT** — no pixels,
   opens in a real editor. Cheap and useful even in product A.
2. **Server FFmpeg concat** — filter concat for frame-accurate,
   demuxer concat + copy for fast. Needs the source file.
3. **ffmpeg.wasm** — same commands in the browser. Needs
   `Cross-Origin-Opener-Policy: same-origin` and
   `Cross-Origin-Embedder-Policy: require-corp` for the threaded
   core (SharedArrayBuffer). Those headers can break third-party
   scripts and YouTube embeds on the same origin if we are not
   careful (YouTube IFrame + COEP is a known headache). Prefer
   native FFmpeg on a worker, or a separate origin for the WASM
   exporter.
4. **Remotion/Twick render server** — only if we picked those UIs.

Recommendation: v1 export = download `project.json` + a plain-text
cue sheet (timestamp list). v2 = FFmpeg concat of local files.

### 3.5 Recommendation (editor)

v1: **Option A**, one track, vanilla JS, IFrame sequencer for
YouTube sources and dual-`<video>` for files. Persist EDL in
`localStorage` / downloadable JSON.

v2: if we are still happy in vanilla after the single-track editor
is real, stay. If we want waveforms, transitions, and magnetic
timeline, **stop and switch to Twick** rather than growing a
third-rate NLE.

Do not fork OpenCut. Do not buy CE.SDK until the product is a
business.

### Questions

10. **Q5 / Q6.** Is a single video track that can split, trim, reorder,
    and play a preview enough for v1? Or do you need B-roll, titles,
    and a music track on day one?
11. Must cuts snap to caption cues (easier, looks “AI native”) or to
    arbitrary milliseconds?
12. Multi-source: one YouTube video per project, or a timeline that
    mixes several videos?
13. Undo/redo depth? (v1: 50 in-memory states is easy; v1: none is
    also fine.)
14. Are you willing to add a Node/Vite build for the frontend, or is
    “clone, pip install, python app.py” still a hard requirement?

---

## 4. AI: find timestamps for a topic

This feature does **not** need video bytes if a caption track exists.
That is the whole point of this repo.

### 4.1 Options

**Option 1 — Lexical search (ship first, no model).**  
Normalize query and segment text, match tokens / phrases, maybe
expand with a small synonym list. Return windows of N segments with
scores. Click → seek IFrame.

- Pros: free, offline, deterministic, easy to test with fixtures.
- Cons: “the part about liability” will miss “who is on the hook.”

**Option 2 — Embedding search.**  
Chunk transcript into overlapping windows (e.g. 30 s, 10 s hop).
Embed with a small model (`text-embedding-3-small`, or local
`all-MiniLM-L6-v2`). Cosine similarity vs the query. Optional
MMR to diversify hits.

- Pros: handles paraphrase; still grounded in real timestamps
  (the chunk’s `start`/`end` come from our parser, not the model).
- Cons: API key or a local model; embedding quality is weak for
  very short cues; no understanding of *pictures*.

**Option 3 — LLM over indexed segments (recommended for “topic”).**  
Give the model numbered segments **without asking it for times**:

```
[12] 00:01:04  we should talk about the recall
[13] 00:01:08  the battery swell in the 2022 batch
```

Ask for JSON `{ "hits": [ { "start_segment": 12, "end_segment": 20,
"reason": "…" } ] }`. Map indices back to `segments[i].start` in
code.

- Pros: this is the known way to stop timestamp hallucination
  (same trick as auto-chapters). Reasons are useful in the UI.
- Cons: cost; long videos need map-reduce (chapter then search, or
  retrieve-then-LLM on Option 2’s top chunks).
- Provider: any of OpenAI / Anthropic / Gemini. Structured output
  mode is worth using.

**Option 4 — Gemini (or similar) video understanding.**  
Upload the MP4 (or a 1 fps proxy). Ask for MM:SS of moments related
to the topic. Gemini samples ~1 fps by default; good for “show me
when the red car appears,” uselessly expensive and legally messy
if the MP4 was scraped from YouTube.

- Pros: sees the frame; works when captions are missing or when the
  topic is visual (“the slide with the hockey stick chart”).
- Cons: needs bytes; token cost scales with duration; timestamps
  can still drift by a second; not a substitute for captions on
  speech-heavy videos.

**Option 5 — WhisperX on user files when captions are missing.**  
Word-level alignment, then Option 2/3. This is the right fallback
for uploads with no YouTube track — not the default for YouTube
URLs that already have ASR captions.

### 4.2 Recommendation (topic search)

```
always    lexical highlight (instant)
v1        Option 3 on the existing /api/transcript segments
v1.5      retrieve-then-LLM if duration > ~45 min
v2        optional Gemini pass on user-uploaded files for visual topics
never     let the model emit raw timestamps as the source of truth
```

API sketch (fits Flask):

`POST /api/topic-search`  
`{ videoId, query, lang, maxHits }` →
`{ hits: [{ start, end, text, reason, score }] }`

The frontend already knows how to deep-link a timestamp; we add a
hit list and “add to timeline.”

### Questions

15. **Q7.** Do you need visual search (“the moment the logo is on
    screen”) in v1, or is spoken-topic search enough?
16. Whose API key? Server env var (you pay) vs bring-your-own key in
    the UI vs local-only models (Ollama).
17. How should misses work — empty list, or a lower-precision
    “maybe related” bucket?
18. Languages: English only, or whatever caption track the user
    already selected?

---

## 5. AI: treatment in, several edit variants out

This is not “the model edits the video.” The model writes **EDLs**.
The timeline we already need for §3 is the output format. Preview is
the same player as manual edits. That is the whole architecture.

### 5.1 Pipeline (recommended)

```
treatment text
    │
    ├─ 1. Parse treatment into beats
    │     [{ id, intent, duration_hint, must_include }]
    │
    ├─ 2. Retrieve candidate windows from the transcript
    │     (same engine as topic search, one query per beat)
    │
    ├─ 3. For each variant k in 1..N:
    │     LLM picks an ordered subset of candidate indices
    │     constrained by total duration, no overlap unless allowed
    │
    ├─ 4. Validate in code
    │     clamp times, drop unknown ids, enforce min clip length
    │
    └─ 5. Materialize N project.json timelines
          user previews A/B/C and can keep editing by hand
```

Step 1 and 3 should also use **indices, not clocks**. Step 4 is
mandatory; otherwise you will ship 3:14 clips that start at 3:50.

For speech-driven treatments (“open on the apology, then the
product shot, cut the rambling Q&A”), transcript retrieval is
enough. For “match this cinematic treatment” that cares about
faces, B-roll, and silence, you need vision (Gemini on a proxy)
or you tell the user the tool is dialogue-based.

### 5.2 How many variants, and how they should differ

Ask the model for diversity axes rather than “give me 3 edits”:

| Variant | Bias |
|---|---|
| A Tight | Shortest; drop repeats; aim 30–40% of source |
| B Narrative | Preserve treatment beat order strictly |
| C Alternate | Different supporting quotes, same beats |

N=3 is the right default. More than 5 and the user will not watch
them. Each variant is a named timeline the UI can swap.

### 5.3 Options for the model layer

**Transcript-only LLM** (recommended v1). Cheap, testable with
fixtures, no video upload. Fails when the treatment refers to
things never said.

**Two-model**: small/cheap model for retrieval queries, larger
model for the assembly pass. Worth it on long VODs.

**Multimodal Gemini** on the file, with the treatment as the
prompt, asking for clip lists. Stronger on visual treatments;
weaker at respecting exact dialogue in/out points. Hybrid: Gemini
proposes rough windows, we snap to caption cues.

**Fine-tuned editor model.** Not until we have human-accepted EDLs
to learn from. Skip.

**Agent loop** (model cuts, watches a proxy, revises). Impressive
demo, expensive, hard to test. Not v1.

### 5.4 Preview of variants without an MP4

This is why §1 product A still satisfies the request:

- Variant tabs load different `timeline.tracks[0].clips`.
- The IFrame sequencer plays them.
- A side-by-side is optional later; sequential A/B is enough.

If we have local files, the same EDL drives the `<video>` sequencer
and later FFmpeg.

### 5.5 Recommendation (treatment)

v1: transcript-grounded, 3 variants, duration cap input
(“target 60–90 s”), output is three EDLs the user can edit.
No automatic export.

Prompting detail that matters: pass a **duration budget per beat**,
a **minimum clip length** (e.g. 1.5 s — YouTube IFrame cannot
usefully play 200 ms slices), and a hard rule “use only provided
segment ids.”

### Questions

19. Typical treatment length (a sentence, a page, a full script)?
20. Target output duration — user-specified, or “as short as
    possible while covering the treatment”?
21. Must every beat appear in every variant, or may a variant drop
    a beat?
22. Is it OK that v1 only uses speech (captions) and will ignore
    purely visual instructions?
23. Human-in-the-loop: auto-load variant A onto the timeline, or
    require the user to click “apply”?

---

## 6. Recommended architecture (given the defaults)

If Q1–Q8 stay at the recommended defaults, the system looks like
this — still one Flask app, still no video bytes on the server.

```
static/
  index.html          existing transcript exporter
  studio.html         new: url bar, transcript, topic, treatment, timeline
  studio.js           EDL, IFrame sequencer, timeline UI
  app.js              unchanged

app.py
  GET  /                    exporter
  GET  /studio              studio page
  GET  /api/transcript      existing
  POST /api/topic-search    LLM or lexical over segments
  POST /api/treatments      treatment → N EDLs

transcripts/                unchanged caption pipeline
ai/                         new: prompts, segment indexing, EDL validate
```

Later, local media (product B) adds a **sidecar worker**, not code
inside the request path:

```
studio-worker/          yt-dlp + ffmpeg, localhost only
  POST /jobs            { url, section?, live? }
  GET  /jobs/:id        progress
  GET  /media/:id       file

EDL source.kind = "file" → <video src=/media/…>
```

Hosted Railway should run only the left side (Flask + static + AI
text). Putting yt-dlp on Railway is how the app inherits every
existing block issue and a ToS problem.

### Why not rewrite in Next.js

A rewrite throws away a working exporter, its offline tests, and
the Railway setup, to get a bundler we only need if we pick Twick
or Remotion. Revisit if Q5 is “I want a real NLE UI.”

### Persistence

| Environment | Projects | Media |
|---|---|---|
| v1 personal | `localStorage` + JSON download | Browser `File` / object URLs (lost on refresh unless IndexedDB) |
| v2 personal | IndexedDB for files + EDL | Disk via worker |
| hosted multi-user | Postgres + object storage | Do not store YouTube bytes |

### Auth

v1: none. v2 personal: none. Hosted: only if we store anyone’s
files or API keys.

---

## 7. Build phases (after Q1–Q4)

Each phase should land behind tests. AI routes that call a vendor
need fixture-recorded HTTP like `transcripts/` already does.

### Phase 0 — Decisions

Lock Q1–Q4. Write the EDL schema as a typed dataclass / JSDoc and
a couple of example JSON files in `tests/fixtures/studio/`.

### Phase 1 — Studio shell (no AI, no download)

- `/studio` page: paste URL, reuse `/api/transcript`.
- YouTube IFrame next to the transcript (click cue → `seekTo`).
- Empty one-track timeline; “add cue as clip”; split; reorder;
  play preview via IFrame sequencer.
- Save/load `project.json`.

This phase is already a useful product and proves preview quality
before we spend money on models.

### Phase 2 — Topic search

- Lexical search in the client (no backend change).
- Then `POST /api/topic-search` with indexed-segment LLM.
- “Add hit to timeline.”

### Phase 3 — Treatment variants

- `POST /api/treatments` → three EDLs.
- Variant switcher on the same timeline.
- Validation tests: invented timestamps must be rejected.

### Phase 4 — Local files

- Drop an MP4; dual-`<video>` preview for `kind: "file"` clips.
- WhisperX (optional, local) if no captions.
- FFmpeg export of the EDL (copy-mode, then precise).

### Phase 5 — Local yt-dlp worker (only if Q2 says so)

- Separate process, progress events, section download, record from
  live edge.
- Explicit UI copy: this copies YouTube media; use only on content
  you have rights to; not enabled in the hosted deploy.

### Phase 6 — Live-from-start, vision pass, multi-track

Only after 1–5 are boringly stable. Live-from-start will be the
noisiest maintenance item in the repo if we take it.

---

## 8. Testing and operability

This repo’s tests are offline fixtures. Keep that bar.

| Area | How to test |
|---|---|
| EDL validate / snap-to-segment | Pure unit tests |
| IFrame sequencer | Manual; optional Playwright later |
| Topic search | Recorded LLM JSON + a fixture transcript |
| Treatments | Same; assert clip times ⊆ source duration |
| FFmpeg export | Tiny committed MP4 fixture, hash duration |
| yt-dlp | Do not hit YouTube in CI. Mock the Python API |

New env vars (if we add AI): `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`
or `GEMINI_API_KEY`, plus `AI_PROVIDER`. Do not send YouTube video
bytes to a vendor unless the user uploaded the file and we say so
in the UI.

COOP/COEP: do not turn them on globally on Flask until we know we
need ffmpeg.wasm; they will fight the YouTube embed.

---

## 9. Risks (the ones that actually matter)

1. **ToS and copyright.** YouTube forbids downloading except through
   their own features. The Data API forbids caching audiovisual
   content. A public “paste URL, get MP4” button is the product
   equivalent of walking into a propeller. Keep that button off the
   hosted app.
2. **YouTube will break unofficial downloaders.** SABR, PO tokens,
   client version rot — we already feel a milder version of this on
   captions. A from-scratch downloader in `transcripts/` would
   become the most expensive module in the repo overnight.
3. **Live-from-start is not a feature, it is a research project.**
   DVR optional, cookies currently incompatible in several yt-dlp
   issues, catch-up logic racy. Promise (a) and (b) from Q3, not (d).
4. **IFrame preview will feel worse than CapCut.** If the success
   criterion is “Premiere in the browser for YouTube URLs,” we will
   fail. If it is “find the quotes, order them, watch a sketch,
   export when I have the file,” we will succeed.
5. **LLM timestamp hallucination.** Solved by indices + validation,
   not by a better model. Do not skip step 4 in §5.1.
6. **Scope.** A timeline NLE is larger than this entire repository.
   Vanilla single-track is in-character. Twick is the escape hatch.
   OpenCut-the-app is a different company.
7. **Railway disk and timeouts.** Gunicorn request timeouts and
   ephemeral filesystems cannot host 8-hour lives. Workers and
   volumes are a different architecture (and still a ToS problem
   if the payload is YouTube).
8. **Existing IP blocks.** The transcript path already needs
   Webshare/Apify. Video download on the same host will need the
   same proxies and will burn bandwidth. Another reason download
   stays local.

---

## 10. What I would actually build first

In order, assuming you accept the defaults:

1. EDL JSON + `/studio` with transcript + IFrame + one-track
   timeline and a sequencer preview.
2. Lexical topic search, then LLM topic search grounded on segment
   ids.
3. Treatment → 3 validated EDLs.
4. File upload + FFmpeg export.
5. Stop and only then discuss a localhost yt-dlp worker.

That order means every phase is demoable, and the controversial
download step is optional rather than foundational.

---

## 11. Answer sheet (copy this back)

```
Q1  audience / hosted vs local:
Q2  copy YouTube bytes? (no / localhost only / hosted):
Q3  live meaning (a ended VOD / b watch live / c record from now / d from start):
Q4  v1 export MP4? (preview only / yes):
Q5  keep no-build frontend? (yes / React+Twick ok):
Q6  tracks in v1 (single video / multi):
Q7  AI vision in v1? (no transcript-only / yes Gemini):
Q8  storage (browser / local disk / S3):

Q6-duration  max length:
Q7-quality   :
Q8-cookies   age-restricted? (no/yes):
Q9-install   Docker ok for ffmpeg/yt-dlp? :
Q10-NLE      single track enough? :
Q11-snap     caption cues vs milliseconds:
Q12-sources  one video vs many:
Q13-undo     :
Q14-build    pip-only still required? :
Q15-visual   :
Q16-keys     server / BYOK / local model:
Q17-misses   :
Q18-langs    :
Q19-treatment length:
Q20-target duration:
Q21-drop beats? :
Q22-speech-only ok? :
Q23-auto-apply variant? :
```

Anything left blank will use the recommended default in the table
at the top.
