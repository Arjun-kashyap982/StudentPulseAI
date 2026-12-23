document.addEventListener("DOMContentLoaded", () => {
  const printBtn = document.getElementById("printResumeBtn");
  printBtn?.addEventListener("click", () => window.print());

  const csrf = document.getElementById("resumeCsrfToken")?.value || "";
  const form = document.getElementById("resumeForm");
  const refreshAtsBtn = document.getElementById("refreshAtsBtn");
  const atsScoreNum = document.getElementById("atsScoreNum");
  const atsChecksList = document.getElementById("atsChecksList");
  const atsStatus = document.getElementById("atsStatus");

  const setAtsStatus = (message, isError = false) => {
    if (!atsStatus) return;
    atsStatus.textContent = message;
    atsStatus.style.color = isError ? "var(--rose)" : "";
    atsStatus.hidden = !message;
  };

  const getFormData = () => {
    if (!form) return {};
    const fd = new FormData(form);
    return {
      title: fd.get("title") || "",
      target_role: fd.get("target_role") || "",
      summary: fd.get("summary") || "",
      education_text: fd.get("education_text") || "",
      skills_text: fd.get("skills_text") || "",
      experience_text: fd.get("experience_text") || "",
      projects_text: fd.get("projects_text") || "",
      certifications_text: fd.get("certifications_text") || "",
      links_text: fd.get("links_text") || "",
    };
  };

  refreshAtsBtn?.addEventListener("click", async () => {
    refreshAtsBtn.disabled = true;
    setAtsStatus("Re-checking ATS-style checklist…");
    try {
      const res = await fetch("/api/resume/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify(getFormData()),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "ATS-style analysis failed. Please try again.");
      if (atsScoreNum) atsScoreNum.textContent = `${data.estimate_score}%`;
      if (atsChecksList && Array.isArray(data.checks)) {
        atsChecksList.replaceChildren(...data.checks.map((chk) => {
          const row = document.createElement("div");
          row.style.cssText = "display:flex;justify-content:space-between;align-items:flex-start;gap:8px;padding:8px 10px;border-radius:8px;background:var(--bg-elevated);border:1px solid var(--border);font-size:12.5px;";
          const left = document.createElement("div");
          const title = document.createElement("strong");
          title.textContent = `${chk.passed ? "✓" : "○"} ${chk.label}`;
          const hint = document.createElement("small");
          hint.className = "muted";
          hint.style.cssText = "display:block;margin-top:2px;";
          hint.textContent = chk.hint;
          left.append(title, hint);
          const badge = document.createElement("span");
          badge.className = `badge ${chk.passed ? "badge-emerald" : "badge-amber"}`;
          badge.textContent = `${chk.points} pts`;
          row.append(left, badge);
          return row;
        }));
      }
      setAtsStatus(`Updated checklist (${data.estimate_score}/100).`);
    } catch (err) {
      setAtsStatus(err?.message || "Could not refresh ATS-style checklist. Previous results were kept.", true);
    } finally {
      refreshAtsBtn.disabled = false;
    }
  });

  const matchBtn = document.getElementById("matchJdBtn");
  const jdInput = document.getElementById("jdInput");
  const jdStatus = document.getElementById("jdMatchStatus");
  const jdResult = document.getElementById("jdMatchResult");
  const useAiEl = document.getElementById("matchJdUseAi");

  matchBtn?.addEventListener("click", async () => {
    const jd = (jdInput?.value || "").trim();
    if (!jd) {
      if (jdStatus) jdStatus.textContent = "Paste a job description first.";
      return;
    }
    matchBtn.disabled = true;
    if (jdStatus) jdStatus.textContent = "Comparing keywords…";
    if (jdResult) jdResult.hidden = true;
    try {
      const fd = getFormData();
      const resumeText = [fd.summary, fd.skills_text, fd.projects_text, fd.experience_text, fd.certifications_text].join("\n");
      const res = await fetch("/api/resume/match-jd", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({
          job_description: jd,
          resume_text: resumeText,
          use_ai: Boolean(useAiEl?.checked),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not match job description.");

      const nodes = [];
      const headline = document.createElement("strong");
      headline.textContent = data.match_percent !== null ? `Keyword overlap: ${data.match_percent}%` : "Keyword overlap unavailable";
      nodes.push(headline);

      const note = document.createElement("p");
      note.className = "muted";
      note.textContent = data.note || "";
      nodes.push(note);

      if (data.matched_keywords?.length) {
        const p = document.createElement("p");
        const s = document.createElement("strong");
        s.textContent = "Matched: ";
        p.append(s, document.createTextNode(data.matched_keywords.join(", ")));
        nodes.push(p);
      }
      if (data.missing_keywords?.length) {
        const p = document.createElement("p");
        const s = document.createElement("strong");
        s.textContent = "Missing from draft: ";
        p.append(s, document.createTextNode(data.missing_keywords.join(", ")));
        nodes.push(p);
      }
      if (data.ai_tips) {
        const tipBox = document.createElement("div");
        tipBox.style.cssText = "padding:8px 10px;border-radius:8px;background:var(--bg-surface);border:1px solid var(--border);white-space:pre-line;font-size:12.5px;";
        const lbl = document.createElement("strong");
        const labelText = data.model
          ? `${data.provider_label || data.source} · ${data.model}`
          : (data.provider_label || data.source);
        lbl.textContent = `AI tailoring tips (${labelText}):\n`;
        tipBox.append(lbl, document.createTextNode(data.ai_tips));
        nodes.push(tipBox);
      } else if (useAiEl?.checked && (data.fallback || data.source === "rules_fallback")) {
        const warnBox = document.createElement("p");
        warnBox.className = "ai-warning-inline";
        warnBox.textContent = `${data.warning || "AI tailoring tips are currently unavailable."} Showing deterministic keyword overlap only (rules-based fallback).`;
        nodes.push(warnBox);
      }
      const disc = document.createElement("small");
      disc.className = "muted";
      disc.textContent = data.disclaimer || "";
      nodes.push(disc);

      if (jdResult) {
        jdResult.replaceChildren(...nodes);
        jdResult.hidden = false;
      }
      if (jdStatus) jdStatus.textContent = "";
    } catch (err) {
      if (jdStatus) jdStatus.textContent = err.message || "Matching failed.";
    } finally {
      matchBtn.disabled = false;
    }
  });
});
