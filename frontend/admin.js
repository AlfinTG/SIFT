(() => {
  const $ = (selector) => document.querySelector(selector);
  const loginBox = $("#admin-login");
  const view = $("#admin-view");
  const loginForm = $("#admin-login-form");
  const errorBox = $("#admin-error");

  function showError(message) {
    if (!errorBox) return;
    errorBox.textContent = message;
    errorBox.hidden = false;
  }
  function hideError() {
    if (errorBox) errorBox.hidden = true;
  }
  function errorMessage(data, fallback) {
    const detail = data && data.detail;
    if (Array.isArray(detail) && detail[0] && detail[0].msg) return detail[0].msg;
    if (typeof detail === "string" && detail) return detail;
    return fallback;
  }
  function formatTime(iso) {
    try {
      return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
    } catch {
      return "";
    }
  }
  function cell(text) {
    const td = document.createElement("td");
    td.textContent = text;
    return td;
  }

  function renderOverview(data) {
    const totals = data.totals || {};
    const totalGrid = $("#admin-totals");
    if (totalGrid) {
      totalGrid.replaceChildren();
      const items = [
        ["Accounts", totals.accounts || 0],
        ["Keys", totals.keys || 0],
        ["Active keys", totals.active_keys || 0],
        ["Contact messages", totals.contact_messages || 0],
      ];
      items.forEach(([label, value]) => {
        const stat = document.createElement("div");
        stat.className = "stat";
        const b = document.createElement("b");
        b.textContent = String(value);
        const span = document.createElement("span");
        span.textContent = label;
        stat.append(b, span);
        totalGrid.append(stat);
      });
    }
    const feedback = data.feedback || { up: 0, down: 0 };
    const feedbackLine = $("#admin-feedback");
    if (feedbackLine) feedbackLine.textContent = `Feedback taps: ${feedback.up || 0} helpful, ${feedback.down || 0} not helpful. No message text is stored.`;

    const accountsBody = $("#admin-accounts");
    const accounts = data.accounts || [];
    if (accountsBody) {
      accountsBody.replaceChildren();
      accounts.forEach((account) => {
        const tr = document.createElement("tr");
        tr.append(
          cell(account.email),
          cell(account.company_name),
          cell(`${account.plan_label} (${account.daily_limit}/day)`),
          cell(String(account.key_count)),
          cell(String(account.active_key_count)),
          cell(formatTime(account.created_at)),
        );
        accountsBody.append(tr);
      });
    }
    const accountsEmpty = $("#admin-accounts-empty");
    if (accountsEmpty) accountsEmpty.hidden = accounts.length > 0;

    const dailyBody = $("#admin-daily");
    const daily = data.daily_totals || [];
    if (dailyBody) {
      dailyBody.replaceChildren();
      daily.forEach((row) => {
        const tr = document.createElement("tr");
        tr.append(cell(row.day), cell(String(row.checks)));
        dailyBody.append(tr);
      });
    }
    const dailyEmpty = $("#admin-daily-empty");
    if (dailyEmpty) dailyEmpty.hidden = daily.length > 0;

    const contactsBox = $("#admin-contacts");
    const contacts = data.contact_messages || [];
    if (contactsBox) {
      contactsBox.replaceChildren();
      contacts.forEach((item) => {
        const row = document.createElement("div");
        row.className = "key-row";
        const info = document.createElement("div");
        info.className = "key-info";
        const name = document.createElement("span");
        name.className = "key-name";
        name.textContent = `${item.name || "No name"} · ${item.email}`;
        const meta = document.createElement("span");
        meta.className = "key-meta";
        meta.textContent = formatTime(item.created_at);
        const msg = document.createElement("span");
        msg.className = "admin-message";
        msg.textContent = item.message;
        info.append(name, meta, msg);
        row.append(info);
        contactsBox.append(row);
      });
    }
    const contactsEmpty = $("#admin-contacts-empty");
    if (contactsEmpty) contactsEmpty.hidden = contacts.length > 0;
  }

  async function loadOverview() {
    try {
      const response = await fetch("/api/admin/overview", { credentials: "same-origin" });
      const data = await response.json().catch(() => ({}));
      if (response.status === 401 || response.status === 404) {
        if (loginBox) loginBox.hidden = false;
        if (view) view.hidden = true;
        return;
      }
      if (!response.ok) {
        showError(errorMessage(data, "We could not load the console. Try again."));
        return;
      }
      hideError();
      renderOverview(data);
      if (loginBox) loginBox.hidden = true;
      if (view) view.hidden = false;
    } catch {
      showError("We could not reach SIFT. Check your connection and try again.");
    }
  }

  if (loginForm) {
    loginForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      hideError();
      const token = $("#admin-token")?.value || "";
      if (!token.trim()) {
        showError("Enter the admin token first.");
        return;
      }
      try {
        const response = await fetch("/api/admin/login", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: token.trim() }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) {
          showError(errorMessage(data, "That token did not work."));
          return;
        }
        loginForm.reset();
        await loadOverview();
      } catch {
        showError("We could not reach SIFT. Check your connection and try again.");
      }
    });
  }

  const logout = $("#admin-logout");
  if (logout) {
    logout.addEventListener("click", async () => {
      try {
        await fetch("/api/admin/logout", { method: "POST", credentials: "same-origin" });
      } catch {
        // Nothing else to clean up in the browser.
      }
      if (view) view.hidden = true;
      if (loginBox) loginBox.hidden = false;
      hideError();
    });
  }

  loadOverview();
})();
