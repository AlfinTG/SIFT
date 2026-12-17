(() => {
  const $ = (selector) => document.querySelector(selector);
  const HISTORY_KEY = "sift_history_v1";
  const MAX_HISTORY = 8;

  const modeTabs = Array.from(document.querySelectorAll(".tab[data-mode]"));
  const panels = {
    message: $("#panel-message"),
    link: $("#panel-link"),
    screenshot: $("#panel-screenshot"),
  };
  const messageInput = $("#message-input");
  const linkInput = $("#link-input");
  const screenshotInput = $("#screenshot-input");
  const screenshotPreview = $("#screenshot-preview");
  const previewWrap = $("#screenshot-preview-wrap");
  const ocrStatus = $("#ocr-status");
  const charCount = $("#char-count");
  const incidentStatus = $("#incident-status");
  const analyzeBtn = $("#analyze-btn");
  const analyzeBtnText = $("#analyze-btn-text");
  const formError = $("#form-error");
  const formErrorText = $("#form-error-text");
  const formErrorClose = $("#form-error-close");
  const loading = $("#loading");
  const checksRun = $("#checks-run");
  const results = $("#results");
  const resultContent = $("#result-content");
  const historyList = $("#history-list");
  const historyEmpty = $("#history-empty");
  const historyCount = $("#history-count");
  const clearHistoryBtn = $("#clear-history-btn");
  const toast = $("#toast");

  let activeMode = "message";
  let currentRecordId = null;
  let ocrText = "";
  let checksTimer = null;

  const VERDICTS = {
    critical: {
      label: "Very high risk",
      code: "CRITICAL",
      stamp: "do not pay",
      note: "Do not pay. Do not share the code or PIN. Do not open the link. If money already left, call your bank now.",
    },
    high: {
      label: "High risk",
      code: "HIGH",
      stamp: "check first",
      note: "Pause before you reply or pay. Check the sender through an official app or a number you find yourself.",
    },
    moderate: {
      label: "Be careful",
      code: "MODERATE",
      stamp: "go slow",
      note: "Something looks off. Take a minute and check it another way before you act.",
    },
    low_indicators: {
      label: "No strong signs",
      code: "LOW",
      stamp: "looks calm",
      note: "Nothing obvious jumped out. That is a good sign, not a guarantee. Check the sender another way if money is involved.",
    },
  };
  const SOURCE_LABELS = { rule: "Rule", url: "Link shape", ml: "Text model" };
  const MESSAGE_BTN = {
    message: "Sift this message",
    link: "Sift this link",
    screenshot: "Pick a screenshot first",
  };
  const SAMPLES = {
    internship: { mode: "message", text: "Congratulations, you are shortlisted for an internship. Pay ₹799 as a registration fee today to confirm your seat." },
    upipin: { mode: "message", text: "Your refund is pending. Scan the QR code and enter your UPI PIN immediately to receive the amount." },
    kyc: { mode: "message", text: "Your account will be suspended today. Reply with your OTP to complete your KYC." },
    benign: { mode: "message", text: "Security reminder: Never share your OTP, password, or UPI PIN with anyone." },
    link: { mode: "link", text: "https://bit.ly/offer" },
  };

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("show");
    window.clearTimeout(showToast._timer);
    showToast._timer = window.setTimeout(() => toast.classList.remove("show"), 2800);
  }

  function showError(message) {
    if (formErrorText) formErrorText.textContent = message;
    if (formError) formError.hidden = false;
  }
  function hideError() {
    if (formError) formError.hidden = true;
  }
  if (formErrorClose) formErrorClose.addEventListener("click", hideError);

  function updateCharCount() {
    const count = messageInput ? messageInput.value.length : 0;
    if (charCount) charCount.textContent = `${count.toLocaleString()} / 10,000 characters`;
  }
  if (messageInput) messageInput.addEventListener("input", updateCharCount);

  function setMode(mode) {
    activeMode = mode;
    modeTabs.forEach((tab) => tab.setAttribute("aria-selected", String(tab.dataset.mode === mode)));
    Object.entries(panels).forEach(([key, panel]) => {
      if (panel) panel.hidden = key !== mode;
    });
    hideError();
    if (analyzeBtnText && !analyzeBtn?.disabled) analyzeBtnText.textContent = MESSAGE_BTN[mode] || "Sift this message";
    const target = mode === "link" ? linkInput : mode === "message" ? messageInput : screenshotInput;
    if (target && mode !== "screenshot") target.focus();
  }
  modeTabs.forEach((tab) => tab.addEventListener("click", () => setMode(tab.dataset.mode)));

  document.querySelectorAll(".sample-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const sample = SAMPLES[chip.dataset.sample];
      if (!sample) return;
      setMode(sample.mode);
      if (sample.mode === "link" && linkInput) linkInput.value = sample.text;
      if (sample.mode === "message" && messageInput) {
        messageInput.value = sample.text;
        updateCharCount();
      }
      runAnalysis();
    });
  });

  // Live checks readout shown while the request is in flight.
  function startChecks() {
    if (!checksRun) return;
    const items = Array.from(checksRun.querySelectorAll("li"));
    items.forEach((item) => item.classList.remove("active", "done"));
    if (loading) loading.classList.remove("done");
    let index = 0;
    if (items[0]) items[0].classList.add("active");
    window.clearInterval(checksTimer);
    checksTimer = window.setInterval(() => {
      if (index < items.length) {
        items[index].classList.remove("active");
        items[index].classList.add("done");
      }
      index += 1;
      if (index < items.length) items[index].classList.add("active");
      if (index >= items.length) window.clearInterval(checksTimer);
    }, 360);
  }
  function finishChecks() {
    window.clearInterval(checksTimer);
    checksTimer = null;
    if (!checksRun) return;
    checksRun.querySelectorAll("li").forEach((item) => {
      item.classList.remove("active");
      item.classList.add("done");
    });
    if (loading) loading.classList.add("done");
  }

  // Local history stays on this device only.
  function readHistory() {
    try {
      const raw = window.localStorage.getItem(HISTORY_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      return Array.isArray(parsed) ? parsed.slice(0, MAX_HISTORY) : [];
    } catch {
      return [];
    }
  }
  function writeHistory(records) {
    try {
      window.localStorage.setItem(HISTORY_KEY, JSON.stringify(records.slice(0, MAX_HISTORY)));
      return true;
    } catch {
      return false;
    }
  }
  function formatTime(iso) {
    try {
      return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    } catch {
      return "";
    }
  }
  function renderHistory() {
    if (!historyList || !historyEmpty) return;
    const records = readHistory();
    historyList.replaceChildren();
    if (historyCount) historyCount.textContent = records.length === 0 ? "0 saved on this device" : `${records.length} saved on this device`;
    historyEmpty.hidden = records.length > 0;
    records.forEach((record) => {
      const item = document.createElement("button");
      item.type = "button";
      item.className = "history-item";
      const main = document.createElement("span");
      main.className = "history-main";
      const preview = document.createElement("span");
      preview.className = "history-preview";
      preview.textContent = record.preview || "(no preview)";
      const meta = document.createElement("span");
      meta.className = "history-meta";
      meta.textContent = `${record.mode === "link" ? "LINK" : "MSG"} · ${formatTime(record.ts)}`;
      main.append(preview, meta);
      const right = document.createElement("span");
      right.className = "history-right";
      const badge = document.createElement("span");
      badge.className = `mini-badge ${record.level}`;
      badge.textContent = (VERDICTS[record.level] || VERDICTS.low_indicators).label;
      right.append(badge);
      item.append(main, right);
      item.addEventListener("click", () => {
        if (!record.result) return;
        renderResult(record.result, { recordId: record.id, save: false });
        results.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      historyList.append(item);
    });
  }
  if (clearHistoryBtn) {
    clearHistoryBtn.addEventListener("click", () => {
      writeHistory([]);
      renderHistory();
      showToast("Cleared. Your history is gone from this browser.");
    });
  }

  function prettyTitle(id) {
    const text = (id || "signal").replace(/_/g, " ").replace(/^upi\b/i, "UPI").replace(/\botp\b/gi, "OTP").replace(/\bkyc\b/gi, "KYC").replace(/\bqr\b/gi, "QR");
    return text.charAt(0).toUpperCase() + text.slice(1);
  }

  function createSignalCard(signal) {
    const card = document.createElement("div");
    card.className = "signal-card";
    const top = document.createElement("div");
    top.className = "signal-top";
    const titleWrap = document.createElement("div");
    titleWrap.className = "signal-title";
    const source = document.createElement("span");
    source.className = `source-tag ${signal.source}`;
    source.textContent = SOURCE_LABELS[signal.source] || signal.source;
    const title = document.createElement("span");
    title.textContent = prettyTitle(signal.signal_id);
    titleWrap.append(source, title);
    const sev = document.createElement("span");
    sev.className = `sev-chip ${signal.severity}`;
    sev.textContent = signal.severity;
    top.append(titleWrap, sev);
    card.append(top);
    if (signal.evidence) {
      const quote = document.createElement("div");
      quote.className = "signal-quote";
      quote.textContent = `“${signal.evidence}”`;
      card.append(quote);
    }
    const reason = document.createElement("p");
    reason.className = "signal-reason";
    reason.textContent = signal.reason || "";
    card.append(reason);
    if (signal.recommended_action) {
      const action = document.createElement("p");
      action.className = "signal-action";
      action.textContent = `Next: ${signal.recommended_action}`;
      card.append(action);
    }
    return card;
  }

  function buildPlainText(data) {
    const verdict = VERDICTS[data.assessment.level] || VERDICTS.low_indicators;
    const lines = [
      `SIFT result: ${verdict.label}`,
      data.assessment.summary,
      "",
      "Evidence:",
      ...(data.signals || []).map((s) => `- [${SOURCE_LABELS[s.source] || s.source}] ${s.signal_id.replace(/_/g, " ")} (${s.severity}): ${s.reason}`),
      "",
      "Next steps:",
      ...(data.next_steps || []).map((step, index) => `${index + 1}. ${step}`),
      "",
      "What SIFT cannot verify:",
      ...(data.limitations || []).map((item) => `- ${item}`),
    ];
    return lines.join("\n");
  }

  function renderResult(data, options = {}) {
    const { recordId = null, save = true } = options;
    currentRecordId = recordId;
    const level = data.assessment.level;
    const verdict = VERDICTS[level] || VERDICTS.low_indicators;
    resultContent.replaceChildren();

    const card = document.createElement("div");
    card.className = `result-card level-${level}`;

    const verdictBlock = document.createElement("div");
    verdictBlock.className = "verdict-block";

    const riskRow = document.createElement("div");
    riskRow.className = "risk-row";
    const badge = document.createElement("span");
    badge.className = `risk-badge ${level}`;
    badge.textContent = `${verdict.code} // ${verdict.label}`;
    riskRow.append(badge);
    if (data.assessment.confidence) {
      const conf = document.createElement("span");
      conf.className = "conf-chip";
      conf.textContent = `Evidence: ${data.assessment.confidence}`;
      riskRow.append(conf);
    }
    const uncertain = document.createElement("span");
    uncertain.className = "conf-chip";
    uncertain.textContent = "Not a safety guarantee";
    riskRow.append(uncertain);
    const stamp = document.createElement("span");
    stamp.className = "verdict-stamp";
    stamp.setAttribute("aria-hidden", "true");
    stamp.textContent = verdict.stamp;
    riskRow.append(stamp);
    verdictBlock.append(riskRow);

    const summary = document.createElement("h4");
    summary.className = "result-summary";
    summary.textContent = data.assessment.summary;
    verdictBlock.append(summary);

    const verdictNote = document.createElement("p");
    verdictNote.className = "verdict-note";
    const strongNote = document.createElement("strong");
    strongNote.textContent = `${verdict.label === "No strong signs" ? "Good sign, not proof. " : ""}`;
    verdictNote.append(strongNote, document.createTextNode(verdict.note));
    verdictBlock.append(verdictNote);

    if (data.assessment.confidence_basis) {
      const basis = document.createElement("p");
      basis.className = "conf-basis";
      basis.textContent = data.assessment.confidence_basis;
      verdictBlock.append(basis);
    }
    card.append(verdictBlock);

    const stepsSection = document.createElement("div");
    stepsSection.className = "result-section";
    const stepsTitle = document.createElement("h4");
    stepsTitle.textContent = "Do this next";
    const stepsList = document.createElement("ol");
    stepsList.className = "steps-list";
    (data.next_steps || []).forEach((step, index) => {
      const li = document.createElement("li");
      const num = document.createElement("span");
      num.className = "num";
      num.textContent = String(index + 1);
      const text = document.createElement("span");
      text.textContent = step;
      li.append(num, text);
      stepsList.append(li);
    });
    stepsSection.append(stepsTitle, stepsList);
    card.append(stepsSection);

    const evidenceSection = document.createElement("div");
    evidenceSection.className = "result-section";
    const evidenceTitle = document.createElement("h4");
    const signals = data.signals || [];
    evidenceTitle.textContent = `What we found (${signals.length} signal${signals.length === 1 ? "" : "s"})`;
    evidenceSection.append(evidenceTitle);
    const signalsList = document.createElement("div");
    signalsList.className = "signals-list";
    if (signals.length === 0) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "No clear warning signs turned up in the text or link shape. That is good news, not proof. A clean result is not a guarantee.";
      signalsList.append(empty);
    } else {
      signals.forEach((signal) => signalsList.append(createSignalCard(signal)));
    }
    evidenceSection.append(signalsList);
    card.append(evidenceSection);

    if ((data.urls || []).length > 0) {
      const urlSection = document.createElement("div");
      urlSection.className = "result-section";
      const urlTitle = document.createElement("h4");
      urlTitle.textContent = "Link shape check";
      const urlList = document.createElement("div");
      urlList.className = "url-list";
      data.urls.forEach((u) => {
        const item = document.createElement("div");
        item.className = "url-item";
        if (u.valid) {
          item.textContent = `${u.submitted_url} · host ${u.host || "unknown"} · ${u.signals?.length || 0} structural signal(s) · not opened`;
        } else {
          item.textContent = `${u.submitted_url} · ${u.error || "could not be parsed"}`;
        }
        urlList.append(item);
      });
      urlSection.append(urlTitle, urlList);
      card.append(urlSection);
    }

    const modelSection = document.createElement("div");
    modelSection.className = "result-section";
    const modelTitle = document.createElement("h4");
    modelTitle.textContent = "Text model check";
    const modelPanel = document.createElement("div");
    modelPanel.className = "model-panel";
    const modelLine = document.createElement("div");
    modelLine.className = "model-line";
    const modelLabel = document.createElement("span");
    modelLabel.textContent = "Local classifier";
    const modelState = document.createElement("span");
    modelState.className = "model-state";
    modelState.textContent = data.model?.available ? "Model active" : "Rules-only fallback";
    modelLine.append(modelLabel, modelState);
    modelPanel.append(modelLine);
    if (data.model?.available) {
      const pred = document.createElement("p");
      pred.className = "model-prediction";
      const score = typeof data.model.score === "number" ? data.model.score.toFixed(2) : "n/a";
      pred.textContent = `Prediction: ${data.model.prediction} · uncalibrated score ${score}`;
      modelPanel.append(pred);
    }
    const modelNote = document.createElement("p");
    modelNote.textContent = data.model?.limitation || "Local text model status is not available.";
    modelPanel.append(modelNote);
    modelSection.append(modelTitle, modelPanel);
    card.append(modelSection);

    const limitsSection = document.createElement("div");
    limitsSection.className = "result-section";
    const limitsTitle = document.createElement("h4");
    limitsTitle.textContent = "What SIFT cannot verify";
    const limitsList = document.createElement("ul");
    limitsList.className = "limits-list";
    (data.limitations || []).forEach((limit) => {
      const li = document.createElement("li");
      li.textContent = limit;
      limitsList.append(li);
    });
    limitsSection.append(limitsTitle, limitsList);
    card.append(limitsSection);

    const actions = document.createElement("div");
    actions.className = "result-actions";
    const feedbackGroup = document.createElement("div");
    feedbackGroup.className = "feedback-group";
    const feedbackLabel = document.createElement("span");
    feedbackLabel.textContent = "Did this help?";
    feedbackGroup.append(feedbackLabel);
    ["up", "down"].forEach((value) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "feedback-btn";
      btn.dataset.feedback = value;
      btn.textContent = value === "up" ? "Yes, thanks" : "Not really";
      btn.addEventListener("click", () => saveFeedback(value));
      feedbackGroup.append(btn);
    });
    const feedbackNote = document.createElement("span");
    feedbackNote.className = "feedback-note";
    feedbackNote.id = "feedback-note";
    feedbackNote.textContent = "Saved on this device only. The tap is also counted, without your message.";
    feedbackGroup.append(feedbackNote);
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn-secondary btn-sm";
    copyBtn.textContent = "Copy result";
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(buildPlainText(data));
        showToast("Copied. Keep it somewhere safe if you need to report this.");
      } catch {
        showToast("Clipboard is not available in this browser. Select the text and copy it.");
      }
    });
    actions.append(feedbackGroup, copyBtn);
    card.append(actions);

    resultContent.append(card);
    results.hidden = false;

    if (save) {
      const previewSource = (data._preview || "").trim();
      const record = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        ts: new Date().toISOString(),
        mode: data._mode || "message",
        preview: previewSource.slice(0, 140) + (previewSource.length > 140 ? "…" : ""),
        level,
        confidence: data.assessment.confidence || "low",
        summary: data.assessment.summary,
        feedback: null,
        result: sanitizeForStorage(data),
      };
      const records = [record, ...readHistory().filter((item) => item.id !== record.id)].slice(0, MAX_HISTORY);
      writeHistory(records);
      currentRecordId = record.id;
      renderHistory();
    } else {
      syncFeedbackButtons();
    }
  }

  function sanitizeForStorage(data) {
    const clone = JSON.parse(JSON.stringify(data));
    delete clone._preview;
    delete clone._mode;
    return clone;
  }

  function syncFeedbackButtons() {
    const records = readHistory();
    const record = records.find((item) => item.id === currentRecordId);
    document.querySelectorAll(".feedback-btn").forEach((btn) => {
      btn.classList.toggle("selected", Boolean(record && record.feedback === btn.dataset.feedback));
    });
    const note = document.querySelector("#feedback-note");
    if (note) {
      note.textContent = record && record.feedback
        ? `Thanks. Saved here and counted without your message (${record.feedback === "up" ? "helpful" : "not helpful"}).`
        : "Saved on this device only. The tap is also counted, without your message.";
    }
  }

  function saveFeedback(value) {
    const records = readHistory();
    const record = records.find((item) => item.id === currentRecordId);
    const next = records.map((item) => (item.id === currentRecordId ? { ...item, feedback: value } : item));
    writeHistory(next);
    syncFeedbackButtons();
    fetch("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-SIFT-Request": "web" },
      body: JSON.stringify({ helpful: value === "up", level: record?.level || "", mode: record?.mode || "message" }),
    }).catch(() => {});
    showToast("Thanks. Feedback saved here and counted without your message.");
  }

  // Screenshot flow: OCR runs in the browser, the image is never sent to SIFT.
  let tesseractLoading = null;
  function loadTesseract() {
    if (window.Tesseract) return Promise.resolve(window.Tesseract);
    if (tesseractLoading) return tesseractLoading;
    tesseractLoading = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://cdn.jsdelivr.net/npm/tesseract.js@5/dist/tesseract.min.js";
      script.async = true;
      script.onload = () => (window.Tesseract ? resolve(window.Tesseract) : reject(new Error("The text reader did not load. Check your connection, or type the message instead.")));
      script.onerror = () => reject(new Error("The text reader could not load. Check your connection, or type the message instead."));
      document.head.append(script);
    });
    return tesseractLoading;
  }

  async function handleScreenshot(file) {
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      if (ocrStatus) ocrStatus.textContent = "That file is not an image. Pick a PNG or JPG screenshot.";
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      if (ocrStatus) ocrStatus.textContent = "That image is over 8 MB. Pick a smaller screenshot.";
      return;
    }
    if (screenshotPreview && previewWrap) {
      screenshotPreview.src = URL.createObjectURL(file);
      previewWrap.classList.add("show");
    }
    if (ocrStatus) ocrStatus.textContent = "Loading the text reader. It runs in your browser…";
    try {
      const Tesseract = await loadTesseract();
      if (ocrStatus) ocrStatus.textContent = "Reading the text from your screenshot. The image stays on your device…";
      const result = await Tesseract.recognize(file, "eng");
      const text = (result?.data?.text || "").replace(/[ \t]+\n/g, "\n").trim();
      if (!text) {
        if (ocrStatus) ocrStatus.textContent = "We could not find text in that image. Try a tighter crop, or type the message instead.";
        return;
      }
      ocrText = text;
      if (ocrStatus) ocrStatus.textContent = "Text pulled out in your browser. Check it below, then sift it.";
      setMode("message");
      if (messageInput) {
        messageInput.value = text;
        updateCharCount();
      }
      showToast("Text pulled from your screenshot. Give it a quick read, then sift it.");
    } catch (error) {
      if (ocrStatus) ocrStatus.textContent = error?.message || "We could not read that image. Try a clearer one, or type the text instead.";
    }
  }
  if (screenshotInput) {
    screenshotInput.addEventListener("change", () => handleScreenshot(screenshotInput.files?.[0]));
  }

  async function runAnalysis() {
    hideError();
    let payload;
    let previewText = "";
    if (activeMode === "link") {
      const url = (linkInput?.value || "").trim();
      if (!url) {
        showError("Add a link first, for example https://bit.ly/offer.");
        linkInput?.focus();
        return;
      }
      if (url.length > 2048) {
        showError("That link is over 2,048 characters. Try a shorter one.");
        return;
      }
      payload = { message: "", url, include_url_inspection: true, incident_status: incidentStatus?.value || "received_only" };
      previewText = url;
    } else if (activeMode === "screenshot") {
      showError("Pick a screenshot first. We'll read the text in your browser, then check it.");
      return;
    } else {
      const text = (messageInput?.value || "").trim();
      if (!text) {
        showError("Paste a message first — we need something to sift.");
        messageInput?.focus();
        return;
      }
      if (text.length > 10000) {
        showError("That message is over the 10,000 character limit. Paste the part that matters most.");
        return;
      }
      payload = { message: text, url: null, include_url_inspection: true, incident_status: incidentStatus?.value || "received_only" };
      previewText = text;
    }

    if (analyzeBtn) analyzeBtn.disabled = true;
    if (analyzeBtnText) analyzeBtnText.textContent = "Sifting…";
    if (loading) loading.hidden = false;
    if (results) results.hidden = true;
    startChecks();

    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        if (response.status === 422) {
          const err = await response.json().catch(() => null);
          const detail = err?.detail?.[0]?.msg || "Please check your input.";
          showError(`We could not read that input. Check it and try again: ${detail}`);
        } else if (response.status === 429) {
          showError("That is a lot of checks in one minute. Take a short break, then try again.");
        } else {
          showError(`The check hit a snag (server ${response.status}). Give it another go.`);
        }
        return;
      }
      const data = await response.json();
      data._preview = previewText;
      data._mode = activeMode;
      finishChecks();
      renderResult(data, { save: true });
      results.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch {
      showError("We could not reach SIFT. Check your connection and try again.");
    } finally {
      finishChecks();
      if (analyzeBtn) analyzeBtn.disabled = false;
      if (analyzeBtnText) analyzeBtnText.textContent = MESSAGE_BTN[activeMode] || "Sift this message";
      if (loading) loading.hidden = true;
    }
  }

  if (analyzeBtn) analyzeBtn.addEventListener("click", runAnalysis);
  document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") runAnalysis();
  });

  updateCharCount();
  renderHistory();
})();
