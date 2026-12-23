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
  const aiConfigured = form?.dataset.aiConfigured === "true";
  const defaultProviderLabel = form?.dataset.providerLabel || "Rules-based";
  const messages = [];
  let lastFailedQuestion = "";
  let inFlight = false;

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
    const withTokens = (raw || "").replace(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g, (_m, _lang, code) => {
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
      if (!messages.length || inFlight) return;
      const last = messages[messages.length - 1];
      if (last?.role === "assistant") messages.pop();
      await sendChatRequest({ regenerate: true, targetBubble: btn.closest(".ai-message") });
    });
  };

  const AI_PROVIDER_SOURCES = new Set(["gemini", "groq", "openrouter", "ollama", "openai_compatible"]);

  const buildSourcePill = (meta) => {
    if (!meta || !meta.source) return null;
    const pill = document.createElement("span");
    const isFallback = meta.source === "rules_fallback" || Boolean(meta.fallback);
    const isAi = AI_PROVIDER_SOURCES.has(meta.source) && !isFallback;
    pill.className = `ai-source-pill ${isAi ? "is-ai" : (isFallback ? "is-fallback" : "is-rules")}`;
    if (isAi) {
      pill.textContent = meta.model ? `${meta.provider_label} · ${meta.model}` : (meta.provider_label || "AI-powered");
    } else if (isFallback) {
      pill.textContent = "Rules-based fallback";
    } else {
      pill.textContent = meta.provider_label || "Rules-based";
    }
    return pill;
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

  document.querySelectorAll("[data-advisor-prompt]").forEach((chip) => {
    chip.addEventListener("click", () => {
      if (!input || input.disabled || inFlight) return;
      input.value = chip.dataset.advisorPrompt;
      input.focus();
    });
  });

  const buildMessageBubble = (role, content, isLatestAssistant = false, meta = null) => {
    const bubble = document.createElement("div");
    bubble.className = `ai-message ${role}`;
    bubble.dataset.rawContent = content;

    const header = document.createElement("div");
    header.className = "ai-msg-header";
    const titleWrap = document.createElement("div");
    titleWrap.style.cssText = "display:flex;align-items:center;gap:8px;flex-wrap:wrap;";
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "You" : "Career Advisor";
    titleWrap.appendChild(label);
    if (role === "assistant") {
      const pill = buildSourcePill(meta);
      if (pill) titleWrap.appendChild(pill);
    }
    header.appendChild(titleWrap);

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
        regenBtn.textContent = "Refresh guidance";
        attachRegenerateHandler(regenBtn);
        actions.appendChild(regenBtn);
      }
      header.appendChild(actions);
    }

    const body = document.createElement("div");
    body.className = "ai-msg-body";
    if (role === "assistant") {
      body.innerHTML = renderSafeMarkdown(content);
      if (meta?.warning) {
        const note = document.createElement("p");
        note.className = "ai-warning-inline";
        note.textContent = `${meta.warning} Showing transparent rules-based guidance instead.`;
        body.prepend(note);
      }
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
    const loadingText = aiConfigured
      ? `Generating personalized guidance with ${defaultProviderLabel}…`
      : "Checking your saved career goal & skills…";
    loader.innerHTML = `<div class="ai-msg-header"><strong>Career Advisor</strong></div>
      <div class="ai-typing-dots"><span></span><span></span><span></span><em>${escapeHtml(loadingText)}</em></div>`;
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
    if (inFlight) return;
    inFlight = true;
    const recentMessages = messages.slice(-12);
    const activeQuestion = [...recentMessages].reverse().find((m) => m.role === "user")?.content || "";
    hideError();
    if (status) status.textContent = "";
    if (sendButton) sendButton.disabled = true;
    if (retryButton) retryButton.disabled = true;
    const loader = showTypingIndicator();

    try {
      const chatEndpoint = form?.dataset.chatEndpoint || "/api/ai/chat";
      const response = await fetch(chatEndpoint, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": token.value,
        },
        body: JSON.stringify({
          session_id: sessionInput?.value || "default",
          messages: recentMessages,
          regenerate,
          allow_fallback: true,
        }),
      });
      if (!response.ok) throw new Error(await errorMessage(response));
      const result = await response.json();
      loader.remove();

      const fresh = buildMessageBubble("assistant", result.answer, true, result);
      if (result.fallback) {
        lastFailedQuestion = activeQuestion;
        showError(`${result.warning || "AI provider is temporarily unavailable."} Showing rules-based fallback.`);
        if (regenerate && targetBubble) {
          targetBubble.replaceWith(fresh);
        } else {
          log.append(fresh);
        }
        messages.push({ role: "assistant", content: result.answer });
      } else {
        messages.push({ role: "assistant", content: result.answer });
        if (regenerate && targetBubble) {
          targetBubble.replaceWith(fresh);
        } else {
          log.append(fresh);
        }
        lastFailedQuestion = "";
      }
      log.scrollTop = log.scrollHeight;
    } catch (error) {
      loader.remove();
      showError(error.message);
      if (!regenerate) {
        const popped = messages.pop();
        if (popped?.role === "user") lastFailedQuestion = popped.content;
      }
    } finally {
      inFlight = false;
      if (sendButton) sendButton.disabled = false;
      if (retryButton) retryButton.disabled = false;
      input?.focus();
    }
  };

  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (inFlight) return;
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
    if (inFlight) return;
    if (!lastFailedQuestion) {
      hideError();
      return;
    }
    const lastMsg = messages[messages.length - 1];
    if (lastMsg?.role === "assistant") messages.pop();
    if (!messages.length || messages[messages.length - 1].role !== "user") {
      messages.push({ role: "user", content: lastFailedQuestion });
    }
    await sendChatRequest({ regenerate: false });
  });
});
