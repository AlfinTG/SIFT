(() => {
  const issueBtn = document.querySelector("#issue-key-btn");
  const labelInput = document.querySelector("#key-label");
  const keyBox = document.querySelector("#issued-key");
  const copyKeyBtn = document.querySelector("#copy-key-btn");
  const apiKeyInput = document.querySelector("#api-key-input");
  const batchBtn = document.querySelector("#run-batch-btn");
  const batchInput = document.querySelector("#batch-input");
  const batchStatus = document.querySelector("#batch-status");
  const batchResults = document.querySelector("#batch-results");
  let latestKey = "";

  function setKeyBox(text, empty = false) {
    if (!keyBox) return;
    keyBox.textContent = text;
    keyBox.classList.toggle("empty", empty);
  }

  function levelLabel(level) {
    return {
      critical: "Very high risk",
      high: "High risk",
      moderate: "Be careful",
      low_indicators: "No strong signs",
    }[level] || level;
  }

  if (issueBtn) {
    issueBtn.addEventListener("click", async () => {
      issueBtn.disabled = true;
      const original = issueBtn.textContent;
      issueBtn.textContent = "Making a key…";
      try {
        const response = await fetch("/api/v1/keys", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ label: (labelInput?.value || "demo").trim() || "demo" }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          const message = response.status === 429
            ? "That is a lot of key requests. Take a short break, then try again."
            : data?.detail?.[0]?.msg || data?.detail || "We could not make a key just now. Try again.";
          setKeyBox(String(message), true);
          return;
        }
        latestKey = data.api_key;
        setKeyBox(data.api_key, false);
        if (apiKeyInput) apiKeyInput.value = data.api_key;
        if (batchStatus) batchStatus.textContent = `Key ready: ${data.key_prefix}… · ${data.plan} plan · ${data.limit_per_minute} requests/minute. Copy it now — we only keep a hash, so it will not be shown again.`;
      } catch {
        setKeyBox("We could not reach the API. Check your connection and try again.", true);
      } finally {
        issueBtn.disabled = false;
        issueBtn.textContent = original;
      }
    });
  }

  if (copyKeyBtn) {
    copyKeyBtn.addEventListener("click", async () => {
      if (!latestKey) return;
      try {
        await navigator.clipboard.writeText(latestKey);
        if (batchStatus) batchStatus.textContent = "Key copied to clipboard.";
      } catch {
        if (batchStatus) batchStatus.textContent = "Copy did not work. Select the key and copy it by hand.";
      }
    });
  }

  if (batchBtn) {
    batchBtn.addEventListener("click", async () => {
      const key = (apiKeyInput?.value || "").trim();
      const lines = (batchInput?.value || "").split("\n").map((line) => line.trim()).filter(Boolean);
      batchResults?.replaceChildren();
      if (!key) {
        if (batchStatus) batchStatus.textContent = "Make a demo key first, or paste one you already have.";
        return;
      }
      if (lines.length === 0) {
        if (batchStatus) batchStatus.textContent = "Add at least one message or link. One per line, please.";
        return;
      }
      if (lines.length > 10) {
        if (batchStatus) batchStatus.textContent = "This box takes up to 10 lines. The API itself takes up to 25 items per call.";
        return;
      }
      batchBtn.disabled = true;
      if (batchStatus) batchStatus.textContent = "Running batch check…";
      try {
        const items = lines.map((line, index) => {
          const isLink = /^https?:\/\/\S+$/i.test(line);
          return isLink
            ? { id: `line-${index + 1}`, message: "", url: line }
            : { id: `line-${index + 1}`, message: line };
        });
        const response = await fetch("/api/v1/batch", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-API-Key": key },
          body: JSON.stringify({ items }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          const detail = Array.isArray(data?.detail) ? data.detail[0]?.msg : data?.detail;
          if (batchStatus) batchStatus.textContent = detail || `Batch failed (server ${response.status}).`;
          return;
        }
        const remaining = response.headers.get("X-RateLimit-Remaining");
        if (batchStatus) batchStatus.textContent = `Checked ${data.count} item(s).${remaining !== null ? ` ${remaining} request(s) left this minute.` : ""}`;
        (data.results || []).forEach((result) => {
          const row = document.createElement("div");
          row.className = "batch-item";
          const main = document.createElement("div");
          const strong = document.createElement("strong");
          strong.textContent = `${result.id} · ${levelLabel(result.assessment.level)}`;
          const preview = document.createElement("div");
          const originalLine = lines[Number(String(result.id).replace("line-", "")) - 1] || "";
          preview.className = "preview";
          preview.textContent = originalLine;
          const reasons = (result.signals || []).map((s) => `${s.source}: ${s.signal_id}`).join(", ") || "no warning signs";
          const detail = document.createElement("div");
          detail.className = "preview";
          detail.textContent = reasons;
          main.append(strong, preview, detail);
          const badge = document.createElement("span");
          badge.className = `mini-badge ${result.assessment.level}`;
          badge.textContent = `${(result.signals || []).length} signal${(result.signals || []).length === 1 ? "" : "s"}`;
          row.append(main, badge);
          batchResults?.append(row);
        });
      } catch {
        if (batchStatus) batchStatus.textContent = "We could not reach the API. Check your connection and try again.";
      } finally {
        batchBtn.disabled = false;
      }
    });
  }
})();
