document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("aiChatForm");
  const input = document.getElementById("aiChatInput");
  const log = document.getElementById("aiChatLog");
  const empty = document.getElementById("aiChatEmpty");
  const status = document.getElementById("aiChatStatus");
  const errorBanner = document.getElementById("aiChatError");
  const errorText = document.getElementById("aiChatErrorText");
  const retryButton = document.getElementById("aiRetryButton");
  const token = document.getElementById("aiCsrfToken");
  const sessionInput = document.getElementById("aiSessionId");
  const sendButton = form?.querySelector('button[type="submit"]');
  const planButton = document.getElementById("generateAiPlan");
  const planFocus = document.getElementById("aiPlanFocus");
  const planStatus = document.getElementById("aiPlanStatus");
  const planResult = document.getElementById("aiPlanResult");
  const messages = [];
  let lastFailedQuestion = "";

  const escapeHtml = (str) =>
    str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const formatInline = (text) => {
    let safe = escapeHtml(text);
    safe = safe.replace(/`([^`]+)`/g, "<code>$1</code>");
    safe = safe.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    safe = safe.replace(/\*([^*]+)\*/g, "<em>$1</em>");
    return safe;
  };

  const renderSafeMarkdown = (raw) => {
    const codeBlocks = [];
    const placeholder = (idx) => `@@CODE_BLOCK_${idx}@@`;
    const withTokens = (raw || "").replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_m, lang, code) => {
      const idx = codeBlocks.length;
      codeBlocks.push(`<pre class="ai-code-block"><code>${escapeHtml(code.trimEnd())}</code></pre>`);
      return `\n${placeholder(idx)}\n`;
    });

    const lines = withTokens.split(/\r?\n/);
    const out = [];
    let inUl = false;
    let inOl = false;

    const closeLists = () => {
      if (inUl) { out.push("</ul>"); inUl = false; }
      if (inOl) { out.push("</ol>"); inOl = false; }
    };

    for (const line of lines) {
      const trimmed = line.trim();
      const tokenMatch = trimmed.match(/^@@CODE_BLOCK_(\d+)@@$/);
      if (tokenMatch) {
        closeLists();
        out.push(codeBlocks[Number(tokenMatch[1])]);
        continue;
      }
      if (!trimmed) {
        closeLists();
        continue;
      }
      if (/^#{1,3}\s+/.test(trimmed)) {
        closeLists();
        const headingText = trimmed.replace(/^#{1,3}\s+/, "");
        out.push(`<h4 class="ai-md-heading">${formatInline(headingText)}</h4>`);
        continue;
      }
      if (/^[-*]\s+/.test(trimmed)) {
        if (inOl) { out.push("</ol>"); inOl = false; }
        if (!inUl) { out.push("<ul>"); inUl = true; }
        out.push(`<li>${formatInline(trimmed.replace(/^[-*]\s+/, ""))}</li>`);
        continue;
      }
      if (/^\d+\.\s+/.test(trimmed)) {
        if (inUl) { out.push("</ul>"); inUl = false; }
        if (!inOl) { out.push("<ol>"); inOl = true; }
        out.push(`<li>${formatInline(trimmed.replace(/^\d+\.\s+/, ""))}</li>`);
        continue;
      }
      closeLists();
      out.push(`<p>${formatInline(trimmed)}</p>`);
    }
    closeLists();
    return out.join("");
  };

  const attachCopyHandler = (btn, getRaw) => {
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(getRaw());
        const old = btn.textContent;
        btn.textContent = "Copied!";
        window.setTimeout(() => { btn.textContent = old; }, 1600);
      } catch (_err) {
        // Ignore clipboard denial
      }
    });
  };

  const attachRegenerateHandler = (btn) => {
    btn.addEventListener("click", async () => {
      if (!messages.length || sendButton?.disabled) return;
      const last = messages[messages.length - 1];
      if (last?.role === "assistant") messages.pop();
      await sendChatRequest({ regenerate: true, targetBubble: btn.closest(".ai-message") });
    });
  };

  // Format persisted messages on load
  if (log) {
    log.querySelectorAll(".ai-message").forEach((node) => {
      const role = node.classList.contains("user") ? "user" : "assistant";
      const rawContent = node.dataset.rawContent || node.querySelector(".ai-msg-body")?.textContent || "";
      if (rawContent) messages.push({ role, content: rawContent });
      const bodyEl = node.querySelector(".ai-msg-body");
      if (bodyEl && role === "assistant") {
        bodyEl.innerHTML = renderSafeMarkdown(rawContent);
      }
      const copyBtn = node.querySelector("[data-copy-msg]");
      if (copyBtn) attachCopyHandler(copyBtn, () => node.dataset.rawContent || rawContent);
      const regenBtn = node.querySelector("[data-regenerate-msg]");
      if (regenBtn) attachRegenerateHandler(regenBtn);
    });
    log.scrollTop = log.scrollHeight;
  }

  document.querySelectorAll("[data-coach-prompt]").forEach((chip) => {
    chip.addEventListener("click", () => {
      if (!input || input.disabled) return;
      input.value = chip.dataset.coachPrompt;
      input.focus();
    });
  });

  const buildMessageBubble = (role, content, isLatestAssistant = false) => {
    const bubble = document.createElement("div");
    bubble.className = `ai-message ${role}`;
    bubble.dataset.rawContent = content;

    const header = document.createElement("div");
    header.className = "ai-msg-header";
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "You" : "AI Career Coach";
    header.appendChild(label);

    if (role === "assistant") {
      const actions = document.createElement("div");
      actions.className = "ai-msg-actions";
      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "ai-msg-btn";
      copyBtn.textContent = "Copy";
      attachCopyHandler(copyBtn, () => bubble.dataset.rawContent || "");
      actions.appendChild(copyBtn);

      if (isLatestAssistant) {
        log.querySelectorAll("[data-regenerate-msg]").forEach((oldBtn) => oldBtn.remove());
        const regenBtn = document.createElement("button");
        regenBtn.type = "button";
        regenBtn.className = "ai-msg-btn";
        regenBtn.dataset.regenerateMsg = "true";
        regenBtn.textContent = "Regenerate";
        attachRegenerateHandler(regenBtn);
        actions.appendChild(regenBtn);
      }
      header.appendChild(actions);
    }

    const body = document.createElement("div");
    body.className = "ai-msg-body";
    if (role === "assistant") {
      body.innerHTML = renderSafeMarkdown(content);
    } else {
      const p = document.createElement("p");
      p.textContent = content;
      body.appendChild(p);
    }

    bubble.append(header, body);
    return bubble;
  };

  const showTypingIndicator = () => {
    const loader = document.createElement("div");
    loader.className = "ai-message assistant ai-typing-bubble";
    loader.id = "aiTypingIndicator";
    loader.innerHTML = `<div class="ai-msg-header"><strong>AI Career Coach</strong></div>
      <div class="ai-typing-dots"><span></span><span></span><span></span><em>Reviewing your readiness &amp; skills…</em></div>`;
    log.append(loader);
    log.scrollTop = log.scrollHeight;
    return loader;
  };

  const errorMessage = async (response) => {
    try {
      const result = await response.json();
      return result.error || "Something went wrong. Please try again.";
    } catch (_err) {
      return "Unexpected server response. Please try again.";
    }
  };

  const showError = (msg) => {
    if (errorBanner && errorText) {
      errorText.textContent = msg;
      errorBanner.hidden = false;
    } else if (status) {
      status.textContent = msg;
    }
  };

  const hideError = () => {
    if (errorBanner) errorBanner.hidden = true;
  };

  const sendChatRequest = async ({ regenerate = false, targetBubble = null } = {}) => {
    const recentMessages = messages.slice(-12);
    hideError();
    if (status) status.textContent = "";
    if (sendButton) sendButton.disabled = true;
    const loader = showTypingIndicator();

    try {
      const response = await fetch("/api/ai/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": token.value,
        },
        body: JSON.stringify({
          session_id: sessionInput?.value || "default",
          messages: recentMessages,
          regenerate,
        }),
      });
      if (!response.ok) throw new Error(await errorMessage(response));
      const result = await response.json();
      messages.push({ role: "assistant", content: result.answer });
      loader.remove();

      if (regenerate && targetBubble) {
        const fresh = buildMessageBubble("assistant", result.answer, true);
        targetBubble.replaceWith(fresh);
      } else {
        log.append(buildMessageBubble("assistant", result.answer, true));
      }
      log.scrollTop = log.scrollHeight;
      lastFailedQuestion = "";
    } catch (error) {
      loader.remove();
      showError(error.message);
      if (!regenerate) {
        const popped = messages.pop();
        if (popped?.role === "user") lastFailedQuestion = popped.content;
      }
    } finally {
      if (sendButton) sendButton.disabled = false;
      input?.focus();
    }
  };

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question) return;

    messages.push({ role: "user", content: question });
    if (empty) empty.hidden = true;
    log.append(buildMessageBubble("user", question));
    log.scrollTop = log.scrollHeight;
    input.value = "";
    await sendChatRequest({ regenerate: false });
  });

  retryButton?.addEventListener("click", async () => {
    if (!lastFailedQuestion) {
      hideError();
      return;
    }
    messages.push({ role: "user", content: lastFailedQuestion });
    await sendChatRequest({ regenerate: false });
  });

  planButton?.addEventListener("click", async () => {
    planButton.disabled = true;
    planStatus.textContent = "Generating tailored roadmap tasks…";
    planResult.hidden = true;
    try {
      const response = await fetch("/api/ai/growth-plan", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": token.value,
        },
        body: JSON.stringify({ focus: planFocus?.value || "gaps" }),
      });
      if (!response.ok) throw new Error(await errorMessage(response));
      const result = await response.json();
      const heading = document.createElement("h3");
      heading.style.fontSize = "14px";
      heading.textContent = result.message;
      const list = document.createElement("ol");
      list.style.paddingLeft = "18px";
      list.style.marginTop = "8px";
      result.tasks.forEach((task) => {
        const item = document.createElement("li");
        item.style.marginBottom = "8px";
        const title = document.createElement("strong");
        title.textContent = task.title;
        const description = document.createElement("p");
        description.className = "muted";
        description.style.fontSize = "12.5px";
        description.textContent = `${task.description} (${task.skill_name}, ${task.estimated_minutes} min)`;
        item.append(title, description);
        list.append(item);
      });
      planResult.replaceChildren(heading, list);
      planResult.hidden = false;
      planStatus.textContent = "";
    } catch (error) {
      planStatus.textContent = error.message;
    } finally {
      planButton.disabled = false;
    }
  });
});
