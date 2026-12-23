document.addEventListener("DOMContentLoaded", () => {
  const payloadElement = document.getElementById("analyticsChartData");
  if (!payloadElement) return;

  let data;
  try {
    data = JSON.parse(payloadElement.textContent);
  } catch (_error) {
    return;
  }

  // Tab switching (panels already rendered cleanly in DOM)
  const analyticsTabs = [...document.querySelectorAll("[data-analytics-tab]")];
  const panels = Object.fromEntries(
    [...document.querySelectorAll("[data-analytics-panel]")].map((el) => [el.dataset.analyticsPanel, el])
  );

  const activateTab = (name, moveFocus = false) => {
    analyticsTabs.forEach((tab) => {
      const active = tab.dataset.analyticsTab === name;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      if (panels[tab.dataset.analyticsTab]) {
        panels[tab.dataset.analyticsTab].hidden = !active;
      }
    });
    if (moveFocus) analyticsTabs.find((tab) => tab.dataset.analyticsTab === name)?.focus();
    window.requestAnimationFrame(() => {
      if (window.Chart?.instances) {
        Object.values(Chart.instances).forEach((chart) => chart.resize());
      }
    });
  };

  analyticsTabs.forEach((tab, index) => {
    tab.addEventListener("click", () => activateTab(tab.dataset.analyticsTab));
    tab.addEventListener("keydown", (event) => {
      let nextIndex = index;
      if (event.key === "ArrowRight") nextIndex = (index + 1) % analyticsTabs.length;
      else if (event.key === "ArrowLeft") nextIndex = (index - 1 + analyticsTabs.length) % analyticsTabs.length;
      else if (event.key === "Home") nextIndex = 0;
      else if (event.key === "End") nextIndex = analyticsTabs.length - 1;
      else return;
      event.preventDefault();
      activateTab(analyticsTabs[nextIndex].dataset.analyticsTab, true);
    });
  });

  // Charts (Unified Deep Navy, Electric Purple & Lavender Palette)
  if (window.Chart) {
    const css = getComputedStyle(document.documentElement);
    const isDark = document.documentElement.dataset.theme === "dark";
    const colors = {
      cyan: "#9E88F6",
      blue: "#7656E8",
      violet: "#5E43CE",
      emerald: "#10b981",
      amber: "#f59e0b",
      rose: "#ef4444",
      muted: css.getPropertyValue("--text-muted").trim() || "#77718A",
      grid: css.getPropertyValue("--border").trim() || "#E4DDF8",
      labelDark: css.getPropertyValue("--text-secondary").trim() || "#292044",
      surface: css.getPropertyValue("--bg-surface").trim() || (isDark ? "#17152D" : "#FFFFFF"),
    };

    Chart.defaults.color = colors.muted;
    Chart.defaults.font.family = '"Inter", "Segoe UI", sans-serif';
    Chart.defaults.font.size = 11.5;
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.boxWidth = 8;
    Chart.defaults.plugins.tooltip.backgroundColor = "#17152D";
    Chart.defaults.plugins.tooltip.titleColor = "#F5F3FF";
    Chart.defaults.plugins.tooltip.bodyColor = "#D4CEE8";
    Chart.defaults.plugins.tooltip.borderColor = "#3E376E";
    Chart.defaults.plugins.tooltip.borderWidth = 1;
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 8;
    Chart.defaults.animation.duration = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 650;

    const canvas = (id) => document.getElementById(id);
    const axisGrid = { color: colors.grid, drawBorder: false };
    const baseOptions = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      interaction: { intersect: false, mode: "index" },
    };

    const radar = canvas("skillRadarChart");
    if (radar && data.skillLabels.length) {
      new Chart(radar, {
        type: "radar",
        data: {
          labels: data.skillLabels,
          datasets: [{
            label: "Role alignment",
            data: data.skillScores,
            borderColor: colors.blue,
            backgroundColor: "rgba(124, 58, 237, 0.16)",
            pointBackgroundColor: colors.cyan,
            pointBorderColor: colors.surface,
            pointRadius: 3.5,
            borderWidth: 2,
          }],
        },
        options: {
          ...baseOptions,
          scales: {
            r: {
              min: 0,
              max: 100,
              ticks: { stepSize: 25, backdropColor: "transparent", color: colors.muted },
              angleLines: { color: colors.grid },
              grid: { color: colors.grid },
              pointLabels: { color: colors.labelDark, font: { size: 11.5, weight: "600" } },
            },
          },
        },
      });
    }

    const skillDist = canvas("skillDistributionChart");
    if (skillDist && data.skillDistribution) {
      new Chart(skillDist, {
        type: "doughnut",
        data: {
          labels: ["Strong", "Developing", "Missing"],
          datasets: [{
            data: data.skillDistribution,
            backgroundColor: [colors.emerald, colors.blue, isDark ? "#3E376E" : "#E7DFFF"],
            borderWidth: 2,
            borderColor: colors.surface,
          }],
        },
        options: {
          ...baseOptions,
          cutout: "70%",
          plugins: { legend: { display: true, position: "bottom", labels: { color: colors.muted } } },
        },
      });
    }

    const weekly = canvas("weeklyActivityChart");
    if (weekly) {
      const ctx = weekly.getContext("2d");
      const fill = ctx.createLinearGradient(0, 0, 0, weekly.clientHeight || 250);
      fill.addColorStop(0, "rgba(124, 58, 237, 0.24)");
      fill.addColorStop(1, "rgba(124, 58, 237, 0)");
      new Chart(weekly, {
        type: "line",
        data: {
          labels: data.weeklyLabels,
          datasets: [{
            label: "Saved activities",
            data: data.weeklyCounts,
            borderColor: colors.blue,
            backgroundColor: fill,
            fill: true,
            tension: 0.35,
            borderWidth: 2.5,
            pointRadius: 3.5,
            pointBackgroundColor: colors.cyan,
            pointBorderColor: "#ffffff",
            pointBorderWidth: 1.5,
          }],
        },
        options: {
          ...baseOptions,
          scales: {
            x: { grid: { display: false }, border: { display: false } },
            y: { beginAtZero: true, ticks: { precision: 0 }, grid: axisGrid, border: { display: false } },
          },
        },
      });
    }

    const monthly = canvas("monthlyAssessmentChart");
    if (monthly) {
      const seriesColors = [colors.violet, colors.cyan, colors.blue, colors.emerald, colors.amber, colors.rose];
      const monthlyDatasets = data.monthlySeries?.length
        ? data.monthlySeries.map((series, index) => ({
            label: series.category,
            data: series.scores,
            borderColor: seriesColors[index % seriesColors.length],
            backgroundColor: "transparent",
            tension: 0.3,
            spanGaps: false,
            borderWidth: 2,
            pointRadius: 3,
          }))
        : [{
            label: "Average assessment score",
            data: data.monthlyScores,
            borderColor: colors.violet,
            tension: 0.3,
            spanGaps: false,
            borderWidth: 2,
            pointRadius: 3,
          }];
      new Chart(monthly, {
        type: "line",
        data: { labels: data.monthlyLabels, datasets: monthlyDatasets },
        options: {
          ...baseOptions,
          scales: {
            x: { grid: { display: false }, border: { display: false } },
            y: { min: 0, max: 100, ticks: { callback: (v) => `${v}%` }, grid: axisGrid, border: { display: false } },
          },
          plugins: {
            legend: { display: monthlyDatasets.length > 1, position: "bottom" },
          },
        },
      });
    }

    const skillBars = canvas("skillBarsChart");
    if (skillBars && data.skillLabels.length) {
      new Chart(skillBars, {
        type: "bar",
        data: {
          labels: data.skillLabels,
          datasets: [{
            label: "Role alignment",
            data: data.skillScores,
            backgroundColor: data.skillScores.map((s) => (s >= 100 ? colors.emerald : s > 0 ? colors.cyan : (isDark ? "#3E376E" : "#B8B2CF"))),
            borderRadius: 6,
            maxBarThickness: 18,
          }],
        },
        options: {
          ...baseOptions,
          indexAxis: "y",
          scales: {
            x: { min: 0, max: 100, ticks: { callback: (v) => `${v}%` }, grid: axisGrid, border: { display: false } },
            y: { grid: { display: false }, border: { display: false } },
          },
        },
      });
    }

    const assessment = canvas("assessmentComparisonChart");
    if (assessment && data.assessmentLabels.length) {
      new Chart(assessment, {
        type: "bar",
        data: {
          labels: data.assessmentLabels,
          datasets: [
            { label: "Actual Score", data: data.assessmentScores, backgroundColor: colors.cyan, borderRadius: 5, maxBarThickness: 22 },
            { label: "Self-Reported Confidence", data: data.assessmentConfidence, backgroundColor: colors.violet, borderRadius: 5, maxBarThickness: 22 },
          ],
        },
        options: {
          ...baseOptions,
          scales: {
            x: { grid: { display: false }, border: { display: false } },
            y: { min: 0, max: 100, ticks: { callback: (v) => `${v}%` }, grid: axisGrid, border: { display: false } },
          },
          plugins: { legend: { display: true, position: "bottom" } },
        },
      });
    }

    const breakdown = canvas("careerBreakdownChart");
    if (breakdown) {
      new Chart(breakdown, {
        type: "radar",
        data: {
          labels: data.breakdownLabels,
          datasets: [{
            label: "Readiness signals",
            data: data.breakdownScores,
            borderColor: colors.blue,
            backgroundColor: "rgba(124, 58, 237, 0.16)",
            pointBackgroundColor: colors.cyan,
            pointRadius: 3,
            borderWidth: 2,
          }],
        },
        options: {
          ...baseOptions,
          scales: {
            r: {
              min: 0,
              max: 100,
              ticks: { display: false, stepSize: 25 },
              angleLines: { color: colors.grid },
              grid: { color: colors.grid },
            pointLabels: { color: colors.labelDark, font: { size: 11, weight: "600" } },
            },
          },
        },
      });
    }

    const taskStatus = canvas("taskStatusChart");
    if (taskStatus) {
      new Chart(taskStatus, {
        type: "doughnut",
        data: {
          labels: ["Completed", "Open"],
          datasets: [{ data: [data.completedTasks, data.openTasks], backgroundColor: [colors.emerald, isDark ? "#3E376E" : "#E7DFFF"], borderWidth: 2, borderColor: colors.surface }],
        },
        options: { ...baseOptions, cutout: "74%", plugins: { legend: { display: true, position: "bottom" } } },
      });
    }

    const goal = canvas("goalCompletionChart");
    if (goal) {
      new Chart(goal, {
        type: "bar",
        data: {
          labels: ["Last 7 days"],
          datasets: [
            { label: "Tasks completed", data: [data.weeklyCompleted], backgroundColor: colors.cyan, borderRadius: 6, maxBarThickness: 26 },
            { label: "Weekly goal", data: [data.weeklyGoal], backgroundColor: "rgba(167, 139, 250, 0.55)", borderRadius: 6, maxBarThickness: 26 },
          ],
        },
        options: {
          ...baseOptions,
          indexAxis: "y",
          scales: {
            x: { beginAtZero: true, ticks: { precision: 0 }, grid: axisGrid, border: { display: false } },
            y: { grid: { display: false }, border: { display: false } },
          },
          plugins: { legend: { display: true, position: "bottom" } },
        },
      });
    }
  }

  // What-If Simulator
  const sliders = [...document.querySelectorAll("[data-sim-skill]")];
  const simGauge = document.getElementById("simulatedGauge");
  const simValue = document.getElementById("simulatedReadiness");
  const simDelta = document.getElementById("simulatedDelta");
  const resetSim = document.getElementById("resetSimulator");
  if (sliders.length && simGauge && simValue && simDelta) {
    const updateSimulation = () => {
      let total = 0;
      sliders.forEach((slider) => {
        const val = Number(slider.value);
        total += val;
        const output = slider.closest(".simulator-skill")?.querySelector("[data-sim-output]");
        if (output) output.value = `${val}%`;
      });
      const simulated = Math.round(total / sliders.length);
      const current = Number(simGauge.dataset.current || 0);
      simGauge.style.setProperty("--progress", `${simulated}%`);
      simGauge.classList.add("is-updating");
      window.clearTimeout(simGauge._pulseTimer);
      simGauge._pulseTimer = window.setTimeout(() => simGauge.classList.remove("is-updating"), 180);
      simValue.textContent = `${simulated}%`;
      const delta = simulated - current;
      simDelta.textContent = delta === 0 ? `${simulated}% · no change` : `${simulated}% · ${delta > 0 ? "+" : ""}${delta} pts`;
    };
    sliders.forEach((slider) => slider.addEventListener("input", updateSimulation));
    resetSim?.addEventListener("click", () => {
      sliders.forEach((slider) => {
        slider.value = slider.dataset.initial || "0";
      });
      updateSimulation();
    });
  }

  // Interactive Evidence Relationship Graph Filter
  const skillButtons = [...document.querySelectorAll("[data-evidence-skill]")];
  const artifactPills = [...document.querySelectorAll("[data-evidence-artifact]")];
  let selectedEvidenceSkill = null;
  skillButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const skill = btn.dataset.evidenceSkill;
      selectedEvidenceSkill = selectedEvidenceSkill === skill ? null : skill;
      skillButtons.forEach((b) => b.classList.toggle("is-active", b.dataset.evidenceSkill === selectedEvidenceSkill));
      if (!selectedEvidenceSkill) {
        artifactPills.forEach((a) => {
          a.hidden = false;
          a.classList.remove("is-active");
        });
        return;
      }
      const linkedArtifacts = new Set(
        (data.evidenceLinks || [])
          .filter((l) => l.skill === selectedEvidenceSkill)
          .map((l) => l.artifact)
      );
      artifactPills.forEach((a) => {
        const match = linkedArtifacts.has(a.dataset.evidenceArtifact);
        a.hidden = !match;
        a.classList.toggle("is-active", match);
      });
    });
  });

  // Optional AI Analytics Insights
  const aiButton = document.getElementById("generateAnalyticsInsight");
  if (aiButton) {
    const status = document.getElementById("analyticsAiStatus");
    const result = document.getElementById("analyticsAiResult");
    const skeleton = document.getElementById("analyticsAiSkeleton");
    const token = document.getElementById("analyticsCsrfToken");
    aiButton.addEventListener("click", async () => {
      aiButton.disabled = true;
      if (status) status.textContent = "Reviewing your saved skill and assessment signals…";
      if (result) result.hidden = true;
      if (skeleton) skeleton.hidden = false;
      try {
        const response = await fetch("/api/ai/analytics-insights", {
          method: "POST",
          headers: { "X-CSRFToken": token.value, Accept: "application/json" },
          credentials: "same-origin",
        });
        const payload = await response.json();
        if (!response.ok) throw new Error(payload.error || "Could not generate insights.");
        if (result) {
          result.textContent = payload.insight;
          result.hidden = false;
        }
        const pill = document.getElementById("analyticsAiSourcePill");
        if (pill && payload.provider_label) {
          pill.textContent = payload.model ? `${payload.provider_label} · ${payload.model}` : payload.provider_label;
          pill.hidden = false;
        }
        if (status) {
          status.style.color = "";
          status.textContent = "Grounded in the records currently saved to your account.";
        }
      } catch (error) {
        if (status) {
          status.style.color = "var(--rose, #f43f5e)";
          status.textContent = error.message;
        }
      } finally {
        if (skeleton) skeleton.hidden = true;
        aiButton.disabled = false;
      }
    });
  }
});
