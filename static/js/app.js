document.addEventListener("DOMContentLoaded", () => {
  const themeButtons = [...document.querySelectorAll("[data-theme-toggle]")];
  const applyTheme = (theme) => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute(
      "content",
      theme === "dark" ? "#121024" : "#17152D"
    );
    themeButtons.forEach((button) => {
      const icon = button.querySelector("[data-theme-icon]");
      const nextTheme = theme === "dark" ? "light" : "dark";
      button.setAttribute("aria-label", `Switch to ${nextTheme} theme`);
      button.title = `Switch to ${nextTheme} theme`;
      if (icon) icon.textContent = theme === "dark" ? "☀" : "☾";
    });
    document.dispatchEvent(new CustomEvent("studentpulse:themechange", { detail: { theme } }));
  };

  applyTheme(document.documentElement.dataset.theme || "light");
  themeButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      localStorage.setItem("studentpulse-theme", nextTheme);
      applyTheme(nextTheme);
    });
  });

  // Animated numeric counters; keep server-rendered target visible if reduced-motion or tab is hidden.
  document.querySelectorAll("[data-counter]").forEach((counter) => {
    const target = Number(counter.dataset.counter);
    if (!Number.isFinite(target) || target < 0) return;
    const suffix = counter.dataset.counterSuffix !== undefined ? counter.dataset.counterSuffix : "%";
    const renderFinal = () => {
      if (suffix) {
        counter.innerHTML = `${target}<small>${suffix}</small>`;
      } else {
        counter.textContent = String(target);
      }
    };
    if (
      target === 0 ||
      document.hidden ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      renderFinal();
      return;
    }
    const duration = 680;
    const startedAt = performance.now();
    const tick = (now) => {
      const progress = Math.min((now - startedAt) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = Math.round(target * eased);
      if (suffix) {
        counter.innerHTML = `${current}<small>${suffix}</small>`;
      } else {
        counter.textContent = String(current);
      }
      if (progress < 1) {
        requestAnimationFrame(tick);
      } else {
        renderFinal();
      }
    };
    requestAnimationFrame(tick);
    window.setTimeout(renderFinal, duration + 180);
  });

  // Animated SVG readiness ring draw-in
  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    document.querySelectorAll(".overview-gauge-fill").forEach((circle) => {
      const targetOffset = circle.getAttribute("stroke-dashoffset");
      const total = circle.getAttribute("stroke-dasharray") || "314.16";
      if (!targetOffset) return;
      circle.style.transition = "none";
      circle.setAttribute("stroke-dashoffset", total);
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          circle.style.transition = "stroke-dashoffset 0.95s cubic-bezier(0.22, 1, 0.36, 1)";
          circle.setAttribute("stroke-dashoffset", targetOffset);
        });
      });
    });
  }

  // Sticky topbar subtle scroll shadow
  const topbar = document.querySelector(".topbar");
  if (topbar) {
    const onScroll = () => topbar.classList.toggle("is-scrolled", window.scrollY > 8);
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  // Scroll-reveal for below-the-fold sections (graceful fallback if unsupported/reduced-motion)
  const revealEls = [...document.querySelectorAll(".sp-reveal")];
  if (revealEls.length) {
    if (
      !("IntersectionObserver" in window) ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      revealEls.forEach((el) => el.classList.add("is-visible"));
    } else {
      const io = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              io.unobserve(entry.target);
            }
          });
        },
        { threshold: 0.08, rootMargin: "0px 0px -24px 0px" }
      );
      revealEls.forEach((el) => io.observe(el));
    }
  }

  document.querySelectorAll("[data-progress-bar]").forEach((progressBar) => {
    const fill = progressBar.querySelector("[data-progress-width]");
    if (!fill) return;
    const requestedWidth = Number(fill.dataset.progressWidth);
    const width = Number.isFinite(requestedWidth)
      ? Math.min(100, Math.max(0, requestedWidth))
      : 0;
    fill.style.width = `${width}%`;
    progressBar.setAttribute("aria-valuenow", String(width));
  });

  const syncChartTheme = () => {
    if (!window.Chart) return;
    const styles = getComputedStyle(document.documentElement);
    const text = styles.getPropertyValue("--text-muted").trim();
    const secondaryText = styles.getPropertyValue("--text-secondary").trim();
    const grid = styles.getPropertyValue("--border").trim();
    const surface = styles.getPropertyValue("--bg-surface").trim() || "#ffffff";
    Chart.defaults.color = text;
    Object.values(Chart.instances).forEach((chart) => {
      chart.options.color = text;
      if (chart.config?.type === "doughnut" || chart.config?.type === "pie") {
        (chart.data?.datasets || []).forEach((ds) => {
          ds.borderColor = surface;
        });
      }
      if (chart.data?.datasets) {
        chart.data.datasets.forEach((ds) => {
          if (ds.pointBorderColor && chart.config?.type === "line") {
            ds.pointBorderColor = surface;
          }
        });
      }
      if (chart.options.scales) {
        Object.values(chart.options.scales).forEach((scale) => {
          if (scale.ticks) scale.ticks.color = text;
          if (scale.grid) scale.grid.color = grid;
          if (scale.border) scale.border.color = grid;
          if (scale.angleLines) scale.angleLines.color = grid;
          if (scale.pointLabels) scale.pointLabels.color = secondaryText;
        });
      }
      if (chart.options.plugins?.legend?.labels) {
        chart.options.plugins.legend.labels.color = text;
      }
      chart.update("none");
    });
  };
  document.addEventListener("studentpulse:themechange", syncChartTheme);
  window.setTimeout(syncChartTheme, 0);

  const appShell = document.getElementById("appShell");
  const sidebar = document.getElementById("sidebar");
  const menuToggle = document.getElementById("menuToggle");
  const collapseButton = document.getElementById("sidebarCollapse");
  const backdrop = document.getElementById("sidebarBackdrop");
  const mobileNavigation = window.matchMedia("(max-width: 760px)");

  if (appShell && sidebar && collapseButton) {
    const collapsed = localStorage.getItem("studentpulse-sidebar-collapsed") === "true";
    appShell.classList.toggle("sidebar-collapsed", collapsed);
    collapseButton.setAttribute("aria-pressed", String(collapsed));
    collapseButton.title = collapsed ? "Expand sidebar" : "Collapse sidebar";
    collapseButton.setAttribute("aria-label", collapseButton.title);
    collapseButton.addEventListener("click", () => {
      const next = appShell.classList.toggle("sidebar-collapsed");
      localStorage.setItem("studentpulse-sidebar-collapsed", String(next));
      collapseButton.setAttribute("aria-pressed", String(next));
      collapseButton.title = next ? "Expand sidebar" : "Collapse sidebar";
      collapseButton.setAttribute("aria-label", collapseButton.title);
    });
  }

  const closeMobileNavigation = () => {
    sidebar?.classList.remove("open");
    backdrop?.classList.remove("is-visible");
    menuToggle?.setAttribute("aria-expanded", "false");
  };

  if (menuToggle && sidebar) {
    menuToggle.addEventListener("click", () => {
      const open = sidebar.classList.toggle("open");
      backdrop?.classList.toggle("is-visible", open);
      menuToggle.setAttribute("aria-expanded", String(open));
    });
    sidebar.querySelectorAll(".nav-link").forEach((link) => link.addEventListener("click", closeMobileNavigation));
    backdrop?.addEventListener("click", closeMobileNavigation);
    mobileNavigation.addEventListener?.("change", closeMobileNavigation);
  }

  // Command palette (Ctrl+K)
  const searchDialog = document.getElementById("globalSearchDialog");
  const searchInput = document.getElementById("globalSearchInput");
  const searchItems = [...document.querySelectorAll("[data-search-item]")];
  const noResults = document.getElementById("searchNoResults");
  const searchOpen = document.getElementById("globalSearchOpen");

  const openSearch = () => {
    if (!searchDialog?.showModal) return;
    searchDialog.showModal();
    searchInput?.focus();
  };

  searchOpen?.addEventListener("click", openSearch);
  searchInput?.addEventListener("input", () => {
    const query = searchInput.value.trim().toLocaleLowerCase();
    let visibleCount = 0;
    searchItems.forEach((item) => {
      const matches = item.dataset.searchLabel.includes(query);
      item.hidden = !matches;
      if (matches) visibleCount += 1;
    });
    if (noResults) noResults.hidden = visibleCount > 0;
  });

  searchInput?.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    const firstMatch = searchItems.find((item) => !item.hidden);
    if (firstMatch) window.location.assign(firstMatch.href);
  });

  document.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
      event.preventDefault();
      openSearch();
    }
  });

  // Topbar popovers: close others when one opens
  document.querySelectorAll(".topbar-popover").forEach((popover) => {
    popover.addEventListener("toggle", () => {
      if (!popover.open) return;
      document.querySelectorAll(".topbar-popover").forEach((other) => {
        if (other !== popover) other.open = false;
      });
    });
  });

  // Modals: confirmation, search, and custom workspace dialogs
  const confirmDialog = document.getElementById("confirmDialog");
  const confirmMessage = document.getElementById("confirmMessage");
  const confirmAction = document.getElementById("confirmAction");
  let pendingForm = null;

  document.querySelectorAll("[data-dialog-close]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });

  document.querySelectorAll("[data-modal-open]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const target = document.querySelector(trigger.dataset.modalOpen);
      if (target?.showModal) target.showModal();
    });
  });

  document.querySelectorAll("dialog.workspace-dialog").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches("form[data-confirm]")) return;
    if (form.dataset.confirmed === "true") {
      delete form.dataset.confirmed;
      return;
    }
    event.preventDefault();
    pendingForm = form;
    if (confirmMessage) confirmMessage.textContent = form.dataset.confirm;
    confirmDialog?.showModal();
  });

  confirmAction?.addEventListener("click", () => {
    if (!pendingForm) return;
    const form = pendingForm;
    pendingForm = null;
    confirmDialog?.close();
    form.dataset.confirmed = "true";
    form.requestSubmit();
  });

  // Read-only Public Guest Demo Mode: block workspace mutations with a friendly toast.
  const isGuestMode = document.body?.dataset.guestMode === "true";
  const showGuestToast = (message) => {
    const region = document.getElementById("toastRegion");
    if (!region) {
      window.alert(message);
      return;
    }
    const toast = document.createElement("div");
    toast.className = "flash info";
    toast.setAttribute("role", "status");
    const span = document.createElement("span");
    span.textContent = message;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.setAttribute("aria-label", "Dismiss");
    closeBtn.textContent = "×";
    closeBtn.addEventListener("click", () => toast.remove());
    toast.append(span, closeBtn);
    region.append(toast);
    window.setTimeout(() => {
      toast.classList.add("flash-out");
      window.setTimeout(() => toast.remove(), 220);
    }, 4500);
  };

  if (isGuestMode) {
    // Visually and functionally disable all mutation buttons (Add/Edit/Save/Delete) in Guest Mode.
    document
      .querySelectorAll('form:not([method="get"]):not(#aiChatForm) button[type="submit"], [data-modal-open]')
      .forEach((btn) => {
        btn.disabled = true;
        btn.setAttribute("aria-disabled", "true");
        btn.title = "Read-only Guest Demo Mode — sign in to save changes.";
      });
    document.addEventListener(
      "submit",
      (event) => {
        const form = event.target;
        if (!(form instanceof HTMLFormElement)) return;
        const method = (form.getAttribute("method") || "get").toLowerCase();
        if (method === "get" || form.id === "aiChatForm") return;
        event.preventDefault();
        event.stopImmediatePropagation();
        showGuestToast("Read-only Guest Demo Mode — sign in to save changes.");
      },
      true
    );
  }

  // Form submit spinner
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;
    if (form.id === "aiChatForm" || form.id === "mockEvaluateForm") return;
    if (event.defaultPrevented) return;
    const submitter = event.submitter || form.querySelector('button[type="submit"]');
    if (!submitter || submitter.disabled) return;
    submitter.disabled = true;
    submitter.setAttribute("aria-busy", "true");
    if (submitter.classList.contains("check-button") || submitter.classList.contains("icon-button")) {
      return;
    }
    submitter.dataset.originalContent = submitter.innerHTML;
    const loadingText = submitter.dataset.loadingText || "Saving…";
    submitter.innerHTML = `<span class="button-spinner" aria-hidden="true"></span><span>${loadingText}</span>`;
  });

  // Restore submit buttons if user returns via browser back/forward cache
  window.addEventListener("pageshow", () => {
    document.querySelectorAll('button[type="submit"][data-original-content]').forEach((btn) => {
      btn.disabled = false;
      btn.removeAttribute("aria-busy");
      btn.innerHTML = btn.dataset.originalContent;
      delete btn.dataset.originalContent;
    });
  });

  document.querySelectorAll("form[data-auto-submit] select").forEach((select) => {
    select.addEventListener("change", () => select.form?.requestSubmit());
  });

  // Career explorer card selector
  document.querySelectorAll(".role-card").forEach((button) => {
    button.addEventListener("click", () => {
      document.querySelectorAll(".role-card").forEach((card) => {
        card.classList.remove("selected");
        card.setAttribute("aria-pressed", "false");
      });
      button.classList.add("selected");
      button.setAttribute("aria-pressed", "true");
      const selectedRole = document.getElementById("selectedRole");
      const roleLabel = document.getElementById("roleLabel");
      if (selectedRole) selectedRole.value = button.dataset.role;
      if (roleLabel) roleLabel.textContent = button.dataset.role;
      document.querySelectorAll("[data-career-detail]").forEach((detail) => {
        detail.hidden = detail.dataset.careerDetail !== button.dataset.role;
      });
    });
  });

  // Search filtering + pill filtering
  const applyListFilters = (container) => {
    if (!container) return;
    const searchInputEl = document.querySelector(`[data-list-search="#${container.id}"]`);
    const query = searchInputEl ? searchInputEl.value.trim().toLocaleLowerCase() : "";
    const activePill = document.querySelector(`[data-filter-target="#${container.id}"].is-active`);
    const filterValue = activePill ? activePill.dataset.filterValue : "all";
    const items = [...container.querySelectorAll("[data-search-text]")];
    items.forEach((item) => {
      const textMatch = !query || item.dataset.searchText.includes(query);
      const tags = (item.dataset.filterTags || "").split(",").map((t) => t.trim());
      const tagMatch = filterValue === "all" || tags.includes(filterValue);
      item.hidden = !(textMatch && tagMatch);
    });
    const emptyEl = container.parentElement?.querySelector("[data-filter-empty]") || document.getElementById("skillSearchEmpty");
    if (emptyEl) {
      emptyEl.hidden = items.length === 0 || items.some((el) => !el.hidden);
    }
  };

  document.querySelectorAll("[data-list-search]").forEach((input) => {
    const target = document.querySelector(input.dataset.listSearch);
    input.addEventListener("input", () => applyListFilters(target));
  });

  document.querySelectorAll("[data-filter-target]").forEach((button) => {
    button.addEventListener("click", () => {
      const targetSelector = button.dataset.filterTarget;
      document.querySelectorAll(`[data-filter-target="${targetSelector}"]`).forEach((b) => {
        b.classList.toggle("is-active", b === button);
      });
      applyListFilters(document.querySelector(targetSelector));
    });
  });

  // Generic view tabs (used on Growth Plan)
  document.querySelectorAll("[data-view-tabs]").forEach((tablist) => {
    const tabs = [...tablist.querySelectorAll("[data-view-tab]")];
    const group = tablist.dataset.viewTabs;
    const panels = [...document.querySelectorAll(`[data-view-panel="${group}"]`)];
    tabs.forEach((tab) => {
      tab.addEventListener("click", () => {
        const key = tab.dataset.viewTab;
        tabs.forEach((t) => {
          const active = t === tab;
          t.classList.toggle("is-active", active);
          t.setAttribute("aria-selected", String(active));
        });
        panels.forEach((p) => {
          p.hidden = p.dataset.viewKey !== key;
        });
      });
    });
  });

  // Overview AI insights button with loading skeleton
  const dashboardInsightButton = document.getElementById("generateDashboardInsight");
  if (dashboardInsightButton) {
    const status = document.getElementById("dashboardAiStatus");
    const result = document.getElementById("dashboardAiResult");
    const skeleton = document.getElementById("dashboardAiSkeleton");
    const token = document.getElementById("dashboardCsrfToken");
    dashboardInsightButton.addEventListener("click", async () => {
      dashboardInsightButton.disabled = true;
      dashboardInsightButton.setAttribute("aria-busy", "true");
      if (status) status.textContent = "Synthesizing personalized insights from your records…";
      if (result) result.hidden = true;
      if (skeleton) skeleton.hidden = false;
      try {
        const response = await fetch("/api/ai/analytics-insights", {
          method: "POST",
          headers: { "X-CSRFToken": token.value, Accept: "application/json" },
          credentials: "same-origin",
        });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "Could not generate an insight.");
        if (result) {
          result.textContent = payload.insight;
          result.hidden = false;
        }
        if (status) status.textContent = "Grounded in your live skill, assessment, and goal records.";
      } catch (error) {
        if (status) status.textContent = error.message;
      } finally {
        if (skeleton) skeleton.hidden = true;
        dashboardInsightButton.disabled = false;
        dashboardInsightButton.removeAttribute("aria-busy");
      }
    });
  }

  // Demo quick-fill buttons on login page
  document.querySelectorAll("[data-demo-fill]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const form = btn.closest(".auth-card")?.querySelector("form");
      if (!form) return;
      const emailInput = form.querySelector('input[name="email"]');
      const passInput = form.querySelector('input[name="password"]');
      if (emailInput) emailInput.value = btn.dataset.demoEmail || "";
      if (passInput) passInput.value = btn.dataset.demoPass || "";
    });
  });

  // Flash-to-Toast promotion
  const toastRegion = document.getElementById("toastRegion");
  const flashStack = document.querySelector(".flash-stack");
  if (toastRegion && flashStack) {
    [...flashStack.querySelectorAll(".flash")].forEach((flash) => toastRegion.append(flash));
    flashStack.remove();
  }
  toastRegion?.querySelectorAll(".flash").forEach((flash) => {
    window.setTimeout(() => {
      flash.classList.add("flash-out");
      window.setTimeout(() => flash.remove(), 220);
    }, 6000);
  });
});
