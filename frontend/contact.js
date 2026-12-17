(() => {
  const form = document.querySelector("#contact-form");
  const status = document.querySelector("#contact-status");
  if (!form || !status) return;

  function show(message, isError = false) {
    status.textContent = message;
    status.className = isError ? "form-error" : "form-success";
    status.hidden = false;
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    status.hidden = true;
    const name = (document.querySelector("#contact-name")?.value || "").trim();
    const email = (document.querySelector("#contact-email")?.value || "").trim();
    const message = (document.querySelector("#contact-message")?.value || "").trim();
    if (!email || message.length < 5) {
      show("Add your email and a message of at least 5 characters.", true);
      return;
    }
    const button = form.querySelector("button[type=submit]");
    if (button) button.disabled = true;
    try {
      const response = await fetch("/api/contact", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "X-SIFT-Request": "web" },
        body: JSON.stringify({ name, email, message }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        const detail = data && data.detail;
        const text = Array.isArray(detail) && detail[0] && detail[0].msg ? detail[0].msg : typeof detail === "string" ? detail : "We could not save your message. Try again.";
        show(text, true);
        return;
      }
      form.reset();
      show(`${data.message || "Thanks. Your message is saved."} You can also write directly to ${data.team_email || "alfintomgeorge10747@gmail.com"}.`);
    } catch {
      show("We could not reach SIFT. Check your connection and try again.", true);
    } finally {
      if (button) button.disabled = false;
    }
  });
})();
