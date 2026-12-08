document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-copy-target]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const target = document.getElementById(btn.dataset.copyTarget);
      if (!target) return;
      try {
        await navigator.clipboard.writeText(target.textContent.trim());
        const old = btn.textContent;
        btn.textContent = "Copied!";
        window.setTimeout(() => { btn.textContent = old; }, 1500);
      } catch (_err) {
        // Ignore clipboard errors
      }
    });
  });

  document.querySelectorAll("[data-api-try]").forEach((button) => {
    button.addEventListener("click", async () => {
      const card = button.closest(".api-endpoint-card");
      const code = card?.querySelector("[data-api-output] code");
      const output = card?.querySelector("[data-api-output]");
      const statusBadge = card?.querySelector("[data-api-status]");
      const latencyBadge = card?.querySelector("[data-api-latency]");
      const copyRespBtn = card?.querySelector("[data-copy-response]");
      if (!code || !output) return;

      const originalLabel = button.textContent;
      button.disabled = true;
      button.textContent = "Executing…";
      code.textContent = "Requesting " + button.dataset.apiUrl + " …";
      output.classList.add("has-output");

      const t0 = performance.now();
      try {
        const response = await fetch(button.dataset.apiUrl, {
          headers: { Accept: "application/json" },
          credentials: "same-origin",
        });
        const elapsed = Math.round(performance.now() - t0);
        const payload = await response.json();
        const formatted = JSON.stringify(payload, null, 2);
        code.textContent = formatted;

        if (statusBadge) {
          statusBadge.textContent = `${response.status} ${response.ok ? "OK" : "ERR"}`;
          statusBadge.className = `api-status-badge ${response.ok ? "is-ok" : "is-err"}`;
          statusBadge.hidden = false;
        }
        if (latencyBadge) {
          latencyBadge.textContent = `${elapsed} ms`;
          latencyBadge.hidden = false;
        }
        if (copyRespBtn) {
          copyRespBtn.hidden = false;
          copyRespBtn.onclick = async () => {
            try {
              await navigator.clipboard.writeText(formatted);
              copyRespBtn.textContent = "Copied!";
              window.setTimeout(() => { copyRespBtn.textContent = "Copy JSON"; }, 1500);
            } catch (_err) {}
          };
        }
      } catch (error) {
        const elapsed = Math.round(performance.now() - t0);
        if (statusBadge) {
          statusBadge.textContent = "NETWORK ERR";
          statusBadge.className = "api-status-badge is-err";
          statusBadge.hidden = false;
        }
        if (latencyBadge) {
          latencyBadge.textContent = `${elapsed} ms`;
          latencyBadge.hidden = false;
        }
        code.textContent = JSON.stringify(
          { error: "The request could not be completed. Check your connection and try again." },
          null,
          2,
        );
      } finally {
        button.disabled = false;
        button.textContent = originalLabel;
      }
    });
  });
});
