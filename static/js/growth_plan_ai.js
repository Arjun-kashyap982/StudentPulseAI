document.addEventListener("DOMContentLoaded", () => {
  const button = document.getElementById("generateAiPlan");
  const retryButton = document.getElementById("retryAiPlan");
  const focus = document.getElementById("growthPlanFocus");
  const token = document.getElementById("growthPlanCsrfToken");
  const status = document.getElementById("aiPlanStatus");
  const resultPanel = document.getElementById("aiPlanResult");

  if (!button || !token || !status || !resultPanel) return;
  let inFlight = false;

  const errorMessage = async (response) => {
    try {
      const result = await response.json();
      return result.error || "Could not generate tasks. Please try again.";
    } catch (_error) {
      return "Unexpected server response. Please try again.";
    }
  };

  const generatePlan = async () => {
    if (inFlight) return;
    inFlight = true;
    button.disabled = true;
    if (retryButton) retryButton.hidden = true;
    status.style.color = "";
    status.textContent = "Generating tailored tasks…";
    resultPanel.hidden = true;
    try {
      const response = await fetch("/api/ai/growth-plan", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": token.value,
        },
        body: JSON.stringify({ focus: focus?.value || "gaps" }),
      });
      if (!response.ok) throw new Error(await errorMessage(response));
      const result = await response.json();
      const head = document.createElement("div");
      head.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;";
      const heading = document.createElement("h3");
      heading.style.fontSize = "14px";
      heading.textContent = result.message;
      head.appendChild(heading);
      if (result.provider_label) {
        const pill = document.createElement("span");
        pill.className = "ai-source-pill is-ai";
        pill.textContent = result.model ? `${result.provider_label} · ${result.model}` : result.provider_label;
        head.appendChild(pill);
      }

      const list = document.createElement("ol");
      list.style.paddingLeft = "18px";
      list.style.marginTop = "10px";
      result.tasks.forEach((task) => {
        const item = document.createElement("li");
        item.style.marginBottom = "10px";
        const title = document.createElement("strong");
        title.textContent = task.title;
        item.append(title);

        if (task.week || task.day_hint) {
          const schedule = document.createElement("span");
          schedule.className = "count-badge";
          schedule.style.marginLeft = "6px";
          schedule.textContent = [task.week, task.day_hint].filter(Boolean).join(" · ");
          item.append(schedule);
        }

        const description = document.createElement("p");
        description.className = "muted";
        description.style.fontSize = "12.5px";
        description.style.marginTop = "2px";
        description.textContent = `${task.description} (${task.skill_name}, ${task.estimated_minutes} min, ${task.priority})`;
        item.append(description);

        if (task.milestone) {
          const milestone = document.createElement("p");
          milestone.style.cssText = "font-size:12px;margin-top:2px;color:var(--text-secondary);";
          milestone.textContent = `Milestone: ${task.milestone}`;
          item.append(milestone);
        }
        if (task.rationale) {
          const rationale = document.createElement("p");
          rationale.style.cssText = "font-size:12px;margin-top:2px;color:var(--violet);";
          rationale.textContent = `Why this priority: ${task.rationale}`;
          item.append(rationale);
        }
        list.append(item);
      });
      const reloadHint = document.createElement("p");
      reloadHint.className = "muted";
      reloadHint.style.cssText = "font-size:12px;margin-top:8px;";
      reloadHint.textContent = "Saved to your growth plan without modifying existing tasks. Refresh the page to edit or check them off in the task queue.";
      resultPanel.replaceChildren(head, list, reloadHint);
      resultPanel.hidden = false;
      status.textContent = "";
    } catch (error) {
      status.style.color = "var(--rose, #f43f5e)";
      status.textContent = error.message;
      if (retryButton) retryButton.hidden = false;
    } finally {
      inFlight = false;
      button.disabled = false;
    }
  };

  button.addEventListener("click", generatePlan);
  retryButton?.addEventListener("click", generatePlan);
});
