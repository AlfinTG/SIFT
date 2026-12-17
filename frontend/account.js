(() => {
  const $ = (selector) => document.querySelector(selector);
  const authView = $("#auth-view");
  const accountView = $("#account-view");
  const authError = $("#auth-error");
  const loginForm = $("#login-form");
  const signupForm = $("#signup-form");
  const tabLogin = $("#tab-login");
  const tabSignup = $("#tab-signup");
  const accountStatus = $("#account-status");
  const accountKeys = $("#account-keys");
  const keysEmpty = $("#keys-empty");
  const newKeyBox = $("#new-key-box");
  const newKeyValue = $("#new-key-value");
  const planGrid = $("#plan-grid");
  const toast = $("#toast");
  let latestSecret = "";
  let currentPlan = "demo";

  function showToast(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.classList.add("show");
    window.clearTimeout(showToast._timer);
    showToast._timer = window.setTimeout(() => toast.classList.remove("show"), 2800);
  }

  function showAuthError(message) {
    if (!authError) return;
    authError.textContent = message;
    authError.hidden = false;
  }
  function hideAuthError() {
    if (authError) authError.hidden = true;
  }
  function showStatus(message, isError = false) {
    if (!accountStatus) return;
    accountStatus.textContent = message;
    accountStatus.className = isError ? "form-error" : "form-success";
    accountStatus.hidden = false;
  }
  function hideStatus() {
    if (accountStatus) accountStatus.hidden = true;
  }

  function errorMessage(data, fallback) {
    const detail = data && data.detail;
    if (Array.isArray(detail) && detail[0] && detail[0].msg) return detail[0].msg;
    if (typeof detail === "string" && detail) return detail;
    return fallback;
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-SIFT-Request": "web", ...(options.headers || {}) },
      ...options,
    });
    const data = await response.json().catch(() => ({}));
    return { response, data };
  }

  function setAuthTab(mode) {
    hideAuthError();
    const login = mode === "login";
    if (loginForm) loginForm.hidden = !login;
    if (signupForm) signupForm.hidden = login;
    if (tabLogin) tabLogin.setAttribute("aria-selected", String(login));
    if (tabSignup) tabSignup.setAttribute("aria-selected", String(!login));
  }
  if (tabLogin) tabLogin.addEventListener("click", () => setAuthTab("login"));
  if (tabSignup) tabSignup.addEventListener("click", () => setAuthTab("signup"));
  const toSignup = $("#to-signup");
  const toLogin = $("#to-login");
  if (toSignup) toSignup.addEventListener("click", () => setAuthTab("signup"));
  if (toLogin) toLogin.addEventListener("click", () => setAuthTab("login"));

  if (loginForm) {
    loginForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideAuthError();
      const email = ($("#login-email")?.value || "").trim();
      const password = $("#login-password")?.value || "";
      if (!email || !password) {
        showAuthError("Add your email and password first.");
        return;
      }
      try {
        const { response, data } = await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({ email, password }),
        });
        if (!response.ok) {
          showAuthError(errorMessage(data, "We could not sign you in. Try again."));
          return;
        }
        loginForm.reset();
        await showAccountView();
      } catch {
        showAuthError("We could not reach SIFT. Check your connection and try again.");
      }
    });
  }

  if (signupForm) {
    signupForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideAuthError();
      const company_name = ($("#signup-company")?.value || "").trim();
      const email = ($("#signup-email")?.value || "").trim();
      const password = $("#signup-password")?.value || "";
      if (!company_name || !email || password.length < 8) {
        showAuthError("Fill in all three fields. The password needs at least 8 characters.");
        return;
      }
      try {
        const { response, data } = await api("/api/auth/signup", {
          method: "POST",
          body: JSON.stringify({ company_name, email, password }),
        });
        if (!response.ok) {
          showAuthError(errorMessage(data, "We could not create your account. Check the details."));
          return;
        }
        signupForm.reset();
        showStatus("Account created. You are signed in.");
        await showAccountView();
      } catch {
        showAuthError("We could not reach SIFT. Check your connection and try again.");
      }
    });
  }

  const logoutBtn = $("#logout-btn");
  if (logoutBtn) {
    logoutBtn.addEventListener("click", async () => {
      try {
        await api("/api/auth/logout", { method: "POST", body: "{}" });
      } catch {
        // Clear the local view even if the network call fails.
      }
      latestSecret = "";
      if (authView) authView.hidden = false;
      if (accountView) accountView.hidden = true;
      hideStatus();
      setAuthTab("login");
    });
  }

  function renderPlanGrid(plan) {
    currentPlan = plan;
    if (!planGrid) return;
    planGrid.querySelectorAll(".plan-option").forEach((button) => {
      button.classList.toggle("selected", button.dataset.plan === plan);
      button.setAttribute("aria-pressed", String(button.dataset.plan === plan));
    });
  }

  function renderKeyRow(key) {
    const row = document.createElement("div");
    row.className = `key-row${key.revoked_at ? " revoked" : ""}`;
    const info = document.createElement("div");
    info.className = "key-info";
    const name = document.createElement("span");
    name.className = "key-name";
    name.textContent = key.label || "default";
    const prefix = document.createElement("span");
    prefix.className = "key-prefix";
    prefix.textContent = `${key.key_prefix}…`;
    const meta = document.createElement("span");
    meta.className = "key-meta";
    const created = new Date(key.created_at).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
    const used = key.last_used_at ? new Date(key.last_used_at).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : "never";
    meta.textContent = `${key.plan_label} · created ${created} · last used ${used} · ${key.request_count} request(s) · ${key.today_checks} check(s) today of ${key.daily_limit}/day`;
    info.append(name, prefix, meta);
    row.append(info);

    const actions = document.createElement("div");
    actions.className = "key-actions";
    if (key.revoked_at) {
      const badge = document.createElement("span");
      badge.className = "sev-chip critical";
      badge.textContent = "Revoked";
      actions.append(badge);
    } else {
      const rotate = document.createElement("button");
      rotate.type = "button";
      rotate.className = "btn btn-secondary btn-sm";
      rotate.textContent = "Rotate";
      rotate.addEventListener("click", async () => {
        hideStatus();
        try {
          const { response, data } = await api(`/api/account/keys/${key.id}/rotate`, { method: "POST", body: "{}" });
          if (!response.ok) {
            showStatus(errorMessage(data, "We could not rotate that key. Try again."), true);
            return;
          }
          latestSecret = data.api_key;
          if (newKeyValue) newKeyValue.textContent = latestSecret;
          if (newKeyBox) newKeyBox.hidden = false;
          showStatus("Key rotated. The old key stopped working right away. Copy the new key now.");
          await loadKeys();
        } catch {
          showStatus("We could not reach SIFT. Check your connection and try again.", true);
        }
      });
      const revoke = document.createElement("button");
      revoke.type = "button";
      revoke.className = "btn btn-ghost btn-sm";
      revoke.textContent = "Revoke";
      revoke.addEventListener("click", async () => {
        if (!window.confirm("Revoke this key? Anything using it will stop working right away.")) return;
        hideStatus();
        try {
          const { response, data } = await api(`/api/account/keys/${key.id}/revoke`, { method: "POST", body: "{}" });
          if (!response.ok) {
            showStatus(errorMessage(data, "We could not revoke that key. Try again."), true);
            return;
          }
          showStatus("Key revoked. It cannot be used again.");
          await loadKeys();
        } catch {
          showStatus("We could not reach SIFT. Check your connection and try again.", true);
        }
      });
      actions.append(rotate, revoke);
    }
    row.append(actions);
    return row;
  }

  async function loadKeys() {
    try {
      const { response, data } = await api("/api/account/keys");
      if (response.status === 401) {
        if (authView) authView.hidden = false;
        if (accountView) accountView.hidden = true;
        return;
      }
      if (!response.ok) {
        showStatus(errorMessage(data, "We could not load your keys. Refresh the page."), true);
        return;
      }
      const keys = data.keys || [];
      if (accountKeys) {
        accountKeys.replaceChildren();
        keys.forEach((key) => accountKeys.append(renderKeyRow(key)));
      }
      if (keysEmpty) keysEmpty.hidden = keys.length > 0;
      const used = Number(data.usage_today || 0);
      const limit = Number(data.daily_limit || 100);
      const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
      const usageUsed = $("#usage-used");
      const usageLimit = $("#usage-limit");
      const usageFill = $("#usage-fill");
      const usageBar = $("#usage-bar");
      if (usageUsed) usageUsed.textContent = String(used);
      if (usageLimit) usageLimit.textContent = `/ ${limit.toLocaleString()} checks`;
      if (usageFill) {
        usageFill.style.width = `${pct}%`;
        usageFill.classList.toggle("near", pct >= 75 && pct < 100);
        usageFill.classList.toggle("full", pct >= 100);
      }
      if (usageBar) usageBar.setAttribute("aria-valuenow", String(pct));
      const activeTag = $("#account-active-tag");
      if (activeTag) activeTag.textContent = `${data.active_keys} active key${data.active_keys === 1 ? "" : "s"}`;
    } catch {
      showStatus("We could not load your keys. Check your connection and try again.", true);
    }
  }

  async function applyPlan(plan) {
    if (!plan || plan === currentPlan) return;
    hideStatus();
    try {
      const { response, data } = await api("/api/account/plan", {
        method: "PATCH",
        body: JSON.stringify({ plan }),
      });
      if (!response.ok) {
        showStatus(errorMessage(data, "We could not change the plan. Try again."), true);
        return;
      }
      const label = data.plan_label || plan;
      const tag = $("#account-plan-tag");
      if (tag) tag.textContent = label;
      renderPlanGrid(data.plan);
      const usageLimit = $("#usage-limit");
      if (usageLimit) usageLimit.textContent = `/ ${Number(data.daily_limit).toLocaleString()} checks`;
      showStatus(`Plan label is now ${label}. No payment was charged. The new daily limit applies right away.`);
      await loadKeys();
    } catch {
      showStatus("We could not reach SIFT. Check your connection and try again.", true);
    }
  }
  if (planGrid) {
    planGrid.querySelectorAll(".plan-option").forEach((button) => {
      button.addEventListener("click", () => applyPlan(button.dataset.plan));
    });
  }

  const createKeyForm = $("#create-key-form");
  if (createKeyForm) {
    createKeyForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideStatus();
      const label = ($("#key-label")?.value || "").trim() || "default";
      try {
        const { response, data } = await api("/api/account/keys", {
          method: "POST",
          body: JSON.stringify({ label }),
        });
        if (!response.ok) {
          showStatus(errorMessage(data, "We could not make that key. Try again."), true);
          return;
        }
        latestSecret = data.api_key;
        if (newKeyValue) newKeyValue.textContent = latestSecret;
        if (newKeyBox) newKeyBox.hidden = false;
        createKeyForm.reset();
        showStatus("Key made. Copy it now. SIFT will not show it again.");
        await loadKeys();
      } catch {
        showStatus("We could not reach SIFT. Check your connection and try again.", true);
      }
    });
  }

  const copyNewKey = $("#copy-new-key");
  if (copyNewKey) {
    copyNewKey.addEventListener("click", async () => {
      if (!latestSecret) return;
      try {
        await navigator.clipboard.writeText(latestSecret);
        showToast("Key copied to clipboard.");
      } catch {
        showStatus("Copy did not work. Select the key and copy it by hand.", true);
      }
    });
  }

  if (new URLSearchParams(window.location.search).get("mode") === "signup") {
    setAuthTab("signup");
  }

  async function showAccountView() {
    try {
      const { response, data } = await api("/api/auth/me");
      if (!response.ok) {
        if (authView) authView.hidden = false;
        if (accountView) accountView.hidden = true;
        return;
      }
      const company = $("#account-company");
      const email = $("#account-email");
      const planTag = $("#account-plan-tag");
      if (company) company.textContent = data.company_name;
      if (email) email.textContent = data.email;
      if (planTag) planTag.textContent = data.plan_label;
      renderPlanGrid(data.plan);
      if (authView) authView.hidden = true;
      if (accountView) accountView.hidden = false;
      await loadKeys();
    } catch {
      if (authView) authView.hidden = false;
      if (accountView) accountView.hidden = true;
    }
  }

  showAccountView();
})();
