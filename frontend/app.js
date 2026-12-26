(() => {
  "use strict";

  const state = {
    media: null,
    activeTab: "smart",
    mergeAudio: true,
    outputExt: "mp4",
    audioFormatId: "",
    jobs: new Map(),
    streams: new Map(),
  };

  const el = {
    form: document.getElementById("extract-form"),
    urlInput: document.getElementById("url-input"),
    pasteBtn: document.getElementById("paste-btn"),
    clearBtn: document.getElementById("clear-btn"),
    extractBtn: document.getElementById("extract-btn"),
    advancedToggle: document.getElementById("advanced-toggle"),
    advancedPanel: document.getElementById("advanced-panel"),
    cookiesInput: document.getElementById("cookies-input"),
    cookiesFile: document.getElementById("cookies-file"),
    alertBox: document.getElementById("alert-box"),
    resultArea: document.getElementById("result-area"),
    queueList: document.getElementById("queue-list"),
    queueEmpty: document.getElementById("queue-empty"),
    clearFinishedBtn: document.getElementById("clear-finished-btn"),
    navQueueCount: document.getElementById("nav-queue-count"),
    sitesGrid: document.getElementById("sites-grid"),
    extractorCount: document.getElementById("extractor-count"),
    engineDot: document.getElementById("engine-dot"),
    engineLabel: document.getElementById("engine-label"),
    footerMeta: document.getElementById("footer-meta"),
  };

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatNumber(n) {
    if (!n || Number.isNaN(Number(n))) return "";
    const num = Number(n);
    if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(1)}M`;
    if (num >= 1_000) return `${(num / 1_000).toFixed(1)}K`;
    return String(num);
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "";
    const units = ["B", "KB", "MB", "GB"];
    let val = bytes;
    let i = 0;
    while (val >= 1024 && i < units.length - 1) {
      val /= 1024;
      i += 1;
    }
    return i === 0 ? `${val} B` : `${val.toFixed(1)} ${units[i]}`;
  }

  function showAlert(message, type = "error") {
    el.alertBox.hidden = false;
    el.alertBox.className = `alert-box${type === "info" ? " info" : ""}`;
    el.alertBox.textContent = message;
  }

  function clearAlert() {
    el.alertBox.hidden = true;
    el.alertBox.textContent = "";
  }

  function setLoading(loading) {
    el.extractBtn.disabled = loading;
    const label = el.extractBtn.querySelector(".btn-label");
    const spinner = el.extractBtn.querySelector(".spinner");
    label.textContent = loading ? "Fetching..." : "Fetch formats";
    spinner.hidden = !loading;
  }

  async function fetchHealth() {
    try {
      const res = await fetch("/api/health");
      if (!res.ok) throw new Error("Health check failed");
      const data = await res.json();
      el.engineDot.className = `status-dot ${data.ffmpeg_available ? "ok" : "err"}`;
      el.engineLabel.textContent = data.ffmpeg_available
        ? `yt-dlp ${data.yt_dlp_version} · ffmpeg ready`
        : "ffmpeg missing";
      el.footerMeta.textContent = `yt-dlp ${data.yt_dlp_version} · ffmpeg ${data.ffmpeg_available ? "enabled" : "missing"} · max ${data.max_filesize_mb} MB · ${data.disk_free_gb} GB free`;
    } catch {
      el.engineDot.className = "status-dot err";
      el.engineLabel.textContent = "Server offline";
    }
  }

  async function fetchSites() {
    try {
      const res = await fetch("/api/sites");
      if (!res.ok) return;
      const data = await res.json();
      if (data.total_extractors) {
        el.extractorCount.textContent = `${data.total_extractors} extractors`;
      }
      el.sitesGrid.innerHTML = (data.categories || [])
        .map(
          (cat) => `
          <div class="site-cat">
            <h3>${escapeHtml(cat.name)}</h3>
            <div class="site-tags">
              ${(cat.sites || []).map((s) => `<span class="site-tag">${escapeHtml(s)}</span>`).join("")}
            </div>
          </div>
        `
        )
        .join("");
    } catch {
      // Non-critical
    }
  }

  async function extractUrl(url) {
    clearAlert();
    const trimmed = (url || "").trim();
    if (!trimmed) {
      showAlert("Please paste a valid video URL.");
      return;
    }

    setLoading(true);
    try {
      const res = await fetch("/api/extract", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: trimmed,
          cookies: el.cookiesInput.value.trim() || null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || "Could not extract media formats from this link.");
      }
      state.media = data;
      state.audioFormatId = data.best_audio_format_id || "";
      state.activeTab = "smart";
      renderResult();
      el.resultArea.hidden = false;
      el.resultArea.scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      el.resultArea.hidden = true;
      showAlert(err.message || "Extraction failed.");
    } finally {
      setLoading(false);
    }
  }

  function renderResult() {
    const m = state.media;
    if (!m) {
      el.resultArea.hidden = true;
      el.resultArea.innerHTML = "";
      return;
    }

    if (m.type === "playlist") {
      renderPlaylist(m);
      return;
    }

    const thumbHtml = m.thumbnail
      ? `<img src="${escapeHtml(m.thumbnail)}" alt="${escapeHtml(m.title)}" loading="eager" />`
      : `<div style="display:grid;place-items:center;height:100%;color:var(--text-3);font-family:var(--font-mono);font-size:0.82rem;">No preview</div>`;

    const metaParts = [];
    if (m.uploader) metaParts.push(`<span>${escapeHtml(m.uploader)}</span>`);
    if (m.view_count) metaParts.push(`<span>${formatNumber(m.view_count)} views</span>`);
    if (m.subtitles && m.subtitles.length) {
      metaParts.push(`<span>${m.subtitles.length} subtitle tracks</span>`);
    }

    const audioSelectOptions = [
      `<option value="">Best available audio</option>`,
      ...(m.formats?.audio_only || []).map((a) => {
        const label = `${(a.ext || "").toUpperCase()} ${a.acodec || ""} ${a.abr ? `${Math.round(a.abr)}k` : ""}`.trim();
        return `<option value="${escapeHtml(a.format_id)}" ${state.audioFormatId === a.format_id ? "selected" : ""}>${escapeHtml(label)}</option>`;
      }),
    ].join("");

    const presetsHtml = (m.presets || [])
      .map(
        (p, i) => `
        <button type="button" class="preset-btn" data-preset-idx="${i}">
          <div class="preset-top">
            <span class="preset-label">${escapeHtml(p.label)}</span>
            ${p.filesize_label ? `<span class="preset-size">${escapeHtml(p.filesize_label)}</span>` : ""}
          </div>
          <span class="preset-sub">${escapeHtml(p.sublabel)}</span>
        </button>
      `
      )
      .join("");

    const counts = m.counts || {};
    const smartCount = (counts.video_only || 0) + (counts.combined || 0);

    el.resultArea.innerHTML = `
      <div class="media-card">
        <div class="media-head">
          <div class="thumb-wrap">
            ${thumbHtml}
            ${m.duration_label ? `<span class="thumb-duration">${escapeHtml(m.duration_label)}</span>` : ""}
          </div>
          <div class="media-info">
            <div class="media-badges">
              <span class="pill accent">${escapeHtml(m.extractor)}</span>
              <span class="pill">${escapeHtml(m.domain)}</span>
              ${m.is_live ? `<span class="pill warn">LIVE</span>` : ""}
              <span class="pill">${counts.total || 0} streams</span>
            </div>
            <h2 class="media-title">${escapeHtml(m.title)}</h2>
            <div class="media-meta">${metaParts.join("")}</div>
          </div>
        </div>

        ${presetsHtml ? `<div class="presets-strip">${presetsHtml}</div>` : ""}

        <div class="merge-bar">
          <label class="switch-label">
            <input type="checkbox" id="merge-audio-toggle" ${state.mergeAudio ? "checked" : ""} />
            <span>Auto-merge best audio into silent video streams (ffmpeg)</span>
          </label>
          <div class="merge-selects">
            <label class="select-group">
              <span>Container</span>
              <select id="output-ext-select">
                <option value="mp4" ${state.outputExt === "mp4" ? "selected" : ""}>MP4</option>
                <option value="mkv" ${state.outputExt === "mkv" ? "selected" : ""}>MKV</option>
                <option value="webm" ${state.outputExt === "webm" ? "selected" : ""}>WebM</option>
              </select>
            </label>
            ${
              m.has_audio_options
                ? `<label class="select-group">
                    <span>Audio track</span>
                    <select id="audio-track-select">${audioSelectOptions}</select>
                  </label>`
                : ""
            }
          </div>
        </div>

        <div class="format-tabs" role="tablist">
          <button type="button" class="tab-btn ${state.activeTab === "smart" ? "active" : ""}" data-tab="smart" role="tab">
            Video + Audio <span class="tab-count">${smartCount}</span>
          </button>
          <button type="button" class="tab-btn ${state.activeTab === "combined" ? "active" : ""}" data-tab="combined" role="tab">
            Combined <span class="tab-count">${counts.combined || 0}</span>
          </button>
          <button type="button" class="tab-btn ${state.activeTab === "video_only" ? "active" : ""}" data-tab="video_only" role="tab">
            Video Only <span class="tab-count">${counts.video_only || 0}</span>
          </button>
          <button type="button" class="tab-btn ${state.activeTab === "audio_only" ? "active" : ""}" data-tab="audio_only" role="tab">
            Audio Only <span class="tab-count">${counts.audio_only || 0}</span>
          </button>
        </div>

        <div class="formats-list" id="formats-list">
          ${buildFormatsRowsHtml(m)}
        </div>
      </div>
    `;

    // Bind controls inside result card
    el.resultArea.querySelectorAll("[data-preset-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.dataset.presetIdx);
        const p = m.presets[idx];
        if (!p) return;
        startDownload({
          url: m.webpage_url,
          format_id: p.format_id,
          mode: p.mode,
          output_ext: p.output_ext || state.outputExt,
          merge_audio: p.mode === "audio_only" ? false : p.merge_audio,
          audio_format_id: state.audioFormatId || null,
          stream_url: p.stream_url || null,
          referer: p.referer || m.webpage_url || null,
          title: m.title,
        });
      });
    });

    const mergeToggle = document.getElementById("merge-audio-toggle");
    if (mergeToggle) {
      mergeToggle.addEventListener("change", () => {
        state.mergeAudio = mergeToggle.checked;
        const list = document.getElementById("formats-list");
        if (list) list.innerHTML = buildFormatsRowsHtml(m);
        bindFormatRowButtons(m);
      });
    }

    const extSelect = document.getElementById("output-ext-select");
    if (extSelect) {
      extSelect.addEventListener("change", () => {
        state.outputExt = extSelect.value;
      });
    }

    const audioSelect = document.getElementById("audio-track-select");
    if (audioSelect) {
      audioSelect.addEventListener("change", () => {
        state.audioFormatId = audioSelect.value;
      });
    }

    el.resultArea.querySelectorAll("[data-tab]").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.activeTab = tab.dataset.tab;
        el.resultArea.querySelectorAll("[data-tab]").forEach((t) => t.classList.remove("active"));
        tab.classList.add("active");
        const list = document.getElementById("formats-list");
        if (list) list.innerHTML = buildFormatsRowsHtml(m);
        bindFormatRowButtons(m);
      });
    });

    bindFormatRowButtons(m);
  }

  function buildFormatsRowsHtml(m) {
    const f = m.formats || { combined: [], video_only: [], audio_only: [] };
    let rows = [];

    if (state.activeTab === "smart") {
      // Combine video-only (high res) and combined, sorted by quality desc
      rows = [...(f.video_only || []), ...(f.combined || [])].sort(
        (a, b) => (b.height || 0) - (a.height || 0) || (b.fps || 0) - (a.fps || 0) || (b.tbr || 0) - (a.tbr || 0)
      );
    } else if (state.activeTab === "combined") {
      rows = f.combined || [];
    } else if (state.activeTab === "video_only") {
      rows = f.video_only || [];
    } else {
      rows = f.audio_only || [];
    }

    if (!rows.length) {
      return `<div class="empty-state" style="border:0;border-radius:0;"><p>No streams available in this category for this video.</p></div>`;
    }

    return rows
      .map((fmt) => {
        const isAudio = state.activeTab === "audio_only" || (!fmt.has_video && fmt.has_audio);
        const willMerge = !isAudio && fmt.needs_audio_merge && state.mergeAudio && state.activeTab !== "video_only";
        const sizeLabel = willMerge ? fmt.merged_filesize_label || fmt.filesize_label || "—" : fmt.filesize_label || "—";
        const rateLabel = isAudio
          ? fmt.abr
            ? `${Math.round(fmt.abr)} kbps`
            : fmt.tbr
              ? `${Math.round(fmt.tbr)} kbps`
              : "—"
          : fmt.tbr
            ? `${Math.round(fmt.tbr)} kbps`
            : "—";

        const badges = [];
        badges.push(`<span class="pill">${escapeHtml((fmt.ext || "").toUpperCase())}</span>`);
        if (fmt.vcodec) badges.push(`<span class="pill">${escapeHtml(fmt.vcodec)}</span>`);
        if (fmt.acodec) badges.push(`<span class="pill">${escapeHtml(fmt.acodec)}</span>`);
        if (fmt.hdr) badges.push(`<span class="pill accent">HDR</span>`);
        if (willMerge) {
          badges.push(`<span class="pill warn">Auto-merge audio</span>`);
        } else if (!isAudio && fmt.needs_audio_merge) {
          badges.push(`<span class="pill">Video only (silent)</span>`);
        } else if (!isAudio) {
          badges.push(`<span class="pill accent">Includes audio</span>`);
        }
        if (fmt.is_hls) badges.push(`<span class="pill">HLS</span>`);

        const resSub = fmt.width && fmt.height ? `${fmt.width}×${fmt.height}` : fmt.format_id;

        const actionButtons = isAudio
          ? `
            <button type="button" class="btn-dl" data-dl-id="${escapeHtml(fmt.format_id)}" data-dl-mode="audio_only" data-dl-ext="${escapeHtml(fmt.ext)}" data-dl-stream="${escapeHtml(fmt.stream_url || "")}" data-dl-referer="${escapeHtml(fmt.referer || "")}">
              ${escapeHtml((fmt.ext || "audio").toUpperCase())}
            </button>
            <button type="button" class="btn-dl secondary" data-dl-id="${escapeHtml(fmt.format_id)}" data-dl-mode="audio_only" data-dl-ext="mp3" data-dl-stream="${escapeHtml(fmt.stream_url || "")}" data-dl-referer="${escapeHtml(fmt.referer || "")}">
              MP3 320k
            </button>
          `
          : `
            <button type="button" class="btn-dl" data-dl-id="${escapeHtml(fmt.format_id)}" data-dl-mode="${willMerge ? "merged" : fmt.needs_audio_merge ? "video_only" : "combined"}" data-dl-ext="${escapeHtml(state.outputExt)}" data-dl-merge="${willMerge ? "1" : "0"}" data-dl-stream="${escapeHtml(fmt.stream_url || "")}" data-dl-referer="${escapeHtml(fmt.referer || "")}">
              ${willMerge ? "Merge & Download" : "Download"}
            </button>
          `;

        return `
          <div class="format-row">
            <div class="fmt-res">
              <strong>${escapeHtml(fmt.resolution)}</strong>
              <span>${escapeHtml(resSub)}</span>
            </div>
            <div class="fmt-details">${badges.join("")}</div>
            <div class="fmt-size">${escapeHtml(sizeLabel)}</div>
            <div class="fmt-rate">${escapeHtml(rateLabel)}</div>
            <div class="fmt-actions">${actionButtons}</div>
          </div>
        `;
      })
      .join("");
  }

  function bindFormatRowButtons(m) {
    el.resultArea.querySelectorAll("[data-dl-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const formatId = btn.dataset.dlId;
        const mode = btn.dataset.dlMode;
        const ext = mode === "audio_only" ? btn.dataset.dlExt : state.outputExt;
        const mergeAudio = btn.dataset.dlMerge === "1";
        startDownload({
          url: m.webpage_url,
          format_id: formatId,
          mode,
          output_ext: ext,
          merge_audio: mergeAudio,
          audio_format_id: state.audioFormatId || null,
          stream_url: btn.dataset.dlStream || null,
          referer: btn.dataset.dlReferer || (btn.dataset.dlStream ? m.webpage_url : null),
          title: m.title,
        });
      });
    });
  }

  function renderPlaylist(pl) {
    el.resultArea.innerHTML = `
      <div class="media-card">
        <div class="media-head" style="grid-template-columns:1fr;">
          <div class="media-info">
            <div class="media-badges">
              <span class="pill accent">Playlist</span>
              <span class="pill">${escapeHtml(pl.extractor)}</span>
              <span class="pill">${pl.count} items shown</span>
            </div>
            <h2 class="media-title">${escapeHtml(pl.title)}</h2>
            ${pl.uploader ? `<div class="media-meta"><span>${escapeHtml(pl.uploader)}</span></div>` : ""}
          </div>
        </div>
        <div class="playlist-list">
          ${(pl.entries || [])
            .map(
              (item) => `
              <div class="playlist-row">
                <span class="playlist-idx">${item.index}</span>
                ${
                  item.thumbnail
                    ? `<img class="playlist-thumb" src="${escapeHtml(item.thumbnail)}" alt="" loading="lazy" />`
                    : `<div class="playlist-thumb"></div>`
                }
                <div>
                  <div class="playlist-title">${escapeHtml(item.title)}</div>
                  <div class="playlist-dur">${escapeHtml(item.duration_label || "")}</div>
                </div>
                <button type="button" class="btn-dl" data-pl-url="${escapeHtml(item.url)}">Fetch formats</button>
              </div>
            `
            )
            .join("")}
        </div>
      </div>
    `;

    el.resultArea.querySelectorAll("[data-pl-url]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.dataset.plUrl;
        if (!target) return;
        el.urlInput.value = target;
        el.clearBtn.hidden = false;
        extractUrl(target);
      });
    });
  }

  async function startDownload(payload) {
    clearAlert();
    try {
      const res = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...payload,
          cookies: el.cookiesInput.value.trim() || null,
        }),
      });
      const job = await res.json();
      if (!res.ok) {
        throw new Error(job.detail || "Could not start download.");
      }
      state.jobs.set(job.job_id, job);
      renderQueue();
      subscribeToJob(job.job_id);
      document.getElementById("queue").scrollIntoView({ behavior: "smooth", block: "nearest" });
    } catch (err) {
      showAlert(err.message || "Failed to queue download.");
    }
  }

  function subscribeToJob(jobId) {
    if (state.streams.has(jobId)) return;
    const es = new EventSource(`/api/jobs/${jobId}/events`);
    state.streams.set(jobId, es);

    es.onmessage = (event) => {
      try {
        const job = JSON.parse(event.data);
        const prev = state.jobs.get(jobId);
        state.jobs.set(jobId, job);
        renderQueue();

        if (job.status === "completed" || job.status === "error") {
          es.close();
          state.streams.delete(jobId);
          // Auto-trigger save when job transitions to completed
          if (job.status === "completed" && prev?.status !== "completed" && job.download_url) {
            triggerFileSave(job.download_url, job.filename);
          }
        }
      } catch {
        // ignore parse glitch
      }
    };

    es.onerror = () => {
      es.close();
      state.streams.delete(jobId);
    };
  }

  function triggerFileSave(url, filename) {
    const a = document.createElement("a");
    a.href = url;
    if (filename) a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  async function removeJob(jobId) {
    const es = state.streams.get(jobId);
    if (es) {
      es.close();
      state.streams.delete(jobId);
    }
    state.jobs.delete(jobId);
    renderQueue();
    try {
      await fetch(`/api/jobs/${jobId}`, { method: "DELETE" });
    } catch {
      // ignore
    }
  }

  function renderQueue() {
    const jobs = Array.from(state.jobs.values()).sort((a, b) => (b.created_at || 0) - (a.created_at || 0));
    const activeCount = jobs.filter((j) => j.status === "queued" || j.status === "downloading" || j.status === "merging" || j.status === "converting").length;
    const finishedCount = jobs.filter((j) => j.status === "completed" || j.status === "error").length;

    el.navQueueCount.hidden = jobs.length === 0;
    el.navQueueCount.textContent = activeCount > 0 ? String(activeCount) : String(jobs.length);
    el.clearFinishedBtn.hidden = finishedCount === 0;

    if (!jobs.length) {
      el.queueList.innerHTML = `<div class="empty-state" id="queue-empty"><p>No active downloads yet. Paste a link above and choose a format to start.</p></div>`;
      return;
    }

    el.queueList.innerHTML = jobs
      .map((job) => {
        const meta = [];
        meta.push(`<span>${escapeHtml(job.phase_label)}</span>`);
        meta.push(`<span>${escapeHtml((job.output_ext || "mp4").toUpperCase())}</span>`);
        if (job.speed) meta.push(`<span>${escapeHtml(job.speed)}</span>`);
        if (job.eta) meta.push(`<span>ETA ${escapeHtml(job.eta)}</span>`);
        if (job.filesize) meta.push(`<span>${formatBytes(job.filesize)}</span>`);
        else if (job.status !== "error") meta.push(`<span>${Math.round(job.progress || 0)}%</span>`);

        const fillClass =
          job.status === "error"
            ? "progress-fill error"
            : job.status === "merging" || job.status === "converting"
              ? "progress-fill merging"
              : "progress-fill";

        return `
          <div class="job-card" data-job-card="${escapeHtml(job.job_id)}">
            <div class="job-top">
              <div>
                <h3 class="job-title">${escapeHtml(job.filename || job.title)}</h3>
                <div class="job-meta">${meta.join("")}</div>
              </div>
              <div class="job-actions">
                ${
                  job.status === "completed" && job.download_url
                    ? `<a href="${escapeHtml(job.download_url)}" class="btn-dl" download="${escapeHtml(job.filename || "")}">Save file</a>`
                    : ""
                }
                <button type="button" class="btn-ghost-sm" data-remove-job="${escapeHtml(job.job_id)}">Remove</button>
              </div>
            </div>
            <div class="progress-track">
              <div class="${fillClass}" style="width: ${Math.max(0, Math.min(100, job.progress || 0))}%;"></div>
            </div>
            ${job.error ? `<p class="job-error">${escapeHtml(job.error)}</p>` : ""}
          </div>
        `;
      })
      .join("");

    el.queueList.querySelectorAll("[data-remove-job]").forEach((btn) => {
      btn.addEventListener("click", () => removeJob(btn.dataset.removeJob));
    });
  }

  async function restoreJobs() {
    try {
      const res = await fetch("/api/jobs");
      if (!res.ok) return;
      const data = await res.json();
      for (const job of data.jobs || []) {
        state.jobs.set(job.job_id, job);
        if (job.status !== "completed" && job.status !== "error") {
          subscribeToJob(job.job_id);
        }
      }
      renderQueue();
    } catch {
      // ignore
    }
  }

  // Event bindings
  el.form.addEventListener("submit", (e) => {
    e.preventDefault();
    extractUrl(el.urlInput.value);
  });

  el.urlInput.addEventListener("input", () => {
    el.clearBtn.hidden = !el.urlInput.value.trim();
  });

  el.clearBtn.addEventListener("click", () => {
    el.urlInput.value = "";
    el.clearBtn.hidden = true;
    el.resultArea.hidden = true;
    clearAlert();
    el.urlInput.focus();
  });

  el.pasteBtn.addEventListener("click", async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        el.urlInput.value = text.trim();
        el.clearBtn.hidden = false;
        extractUrl(text.trim());
      }
    } catch {
      showAlert("Clipboard access was denied. Paste the URL directly into the input box.", "info");
      el.urlInput.focus();
    }
  });

  el.advancedToggle.addEventListener("click", () => {
    const expanded = el.advancedToggle.getAttribute("aria-expanded") === "true";
    el.advancedToggle.setAttribute("aria-expanded", String(!expanded));
    el.advancedPanel.hidden = expanded;
  });

  el.cookiesFile.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      el.cookiesInput.value = await file.text();
    } catch {
      showAlert("Could not read cookie file.");
    }
  });

  el.clearFinishedBtn.addEventListener("click", async () => {
    const finished = Array.from(state.jobs.values()).filter(
      (j) => j.status === "completed" || j.status === "error"
    );
    await Promise.all(finished.map((j) => removeJob(j.job_id)));
  });

  // Init
  fetchHealth();
  fetchSites();
  restoreJobs();
})();
