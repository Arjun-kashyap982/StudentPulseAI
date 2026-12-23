document.addEventListener("DOMContentLoaded", () => {
  const genBtn = document.getElementById("generateMockQuestion");
  const retryQBtn = document.getElementById("retryMockQuestion");
  const evalForm = document.getElementById("mockEvaluateForm");
  const csrf = document.getElementById("mockCsrfToken")?.value || "";
  const catEl = document.getElementById("mockCategory");
  const skillEl = document.getElementById("mockSkillFocus");
  const diffEl = document.getElementById("mockDifficulty");
  const qStatus = document.getElementById("mockQuestionStatus");
  const qText = document.getElementById("mockQuestionText");
  const activeCatBadge = document.getElementById("mockActiveCategoryBadge");
  const answerEl = document.getElementById("mockAnswerInput");
  const evalStatus = document.getElementById("mockEvalStatus");
  const evalBox = document.getElementById("mockEvalResult");
  const evalBtn = document.getElementById("submitMockEvaluation");
  const retryEvalBtn = document.getElementById("retryMockEvaluation");
  const followUpBox = document.getElementById("mockFollowUpBox");
  const followUpText = document.getElementById("mockFollowUpText");
  const practiceFollowUpBtn = document.getElementById("practiceFollowUpBtn");
  const sampleAnswerEl = document.getElementById("mockSampleAnswer");
  const evalCatBadge = document.getElementById("mockEvalCategoryBadge");
  let activeQuestion = "";
  let activeCategory = catEl?.value || "Technical";
  let lastFollowUp = "";

  const setActiveQuestion = (question, category) => {
    activeQuestion = question;
    activeCategory = category || catEl?.value || "Technical";
    if (qText) qText.textContent = question;
    if (activeCatBadge) {
      activeCatBadge.textContent = activeCategory;
      activeCatBadge.hidden = false;
    }
  };

  const renderLabeledText = (id, label, value) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (!value) {
      el.replaceChildren();
      el.hidden = true;
      return;
    }
    const strong = document.createElement("strong");
    strong.textContent = label + ":";
    el.replaceChildren(strong, document.createTextNode(" " + value));
    el.hidden = false;
  };

  const requestQuestion = async () => {
    if (!genBtn || genBtn.disabled) return;
    genBtn.disabled = true;
    if (retryQBtn) retryQBtn.hidden = true;
    if (qStatus) {
      qStatus.style.color = "";
      qStatus.textContent = "Generating tailored question…";
    }
    try {
      const res = await fetch("/api/ai/mock-interview/question", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({
          category: catEl?.value || "Technical",
          skill_focus: skillEl?.value || "",
          difficulty: diffEl?.value || "Intermediate",
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "Failed to generate question.");
      setActiveQuestion(data.question, data.category);
      if (qStatus) {
        const providerTag = data.provider_label ? ` · ${data.provider_label}` : "";
        qStatus.textContent = `${data.category} · ${data.role} · ${data.difficulty}${providerTag}`;
      }
      if (evalBox) evalBox.hidden = true;
    } catch (err) {
      if (qStatus) {
        qStatus.style.color = "var(--rose, #f43f5e)";
        qStatus.textContent = err.message || "Could not reach the AI provider.";
      }
      if (retryQBtn) retryQBtn.hidden = false;
    } finally {
      genBtn.disabled = false;
    }
  };

  genBtn?.addEventListener("click", requestQuestion);
  retryQBtn?.addEventListener("click", requestQuestion);

  const submitEvaluation = async () => {
    if (!activeQuestion) {
      if (evalStatus) evalStatus.textContent = "Generate an interview question first.";
      return;
    }
    if (evalBtn?.disabled) return;
    const answer = answerEl?.value.trim() || "";
    if (!answer) return;
    if (evalBtn) evalBtn.disabled = true;
    if (retryEvalBtn) retryEvalBtn.hidden = true;
    if (evalStatus) {
      evalStatus.style.color = "";
      evalStatus.textContent = "Evaluating your response…";
    }
    try {
      const res = await fetch("/api/ai/mock-interview/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({
          question: activeQuestion,
          answer,
          category: activeCategory,
          skill_focus: skillEl?.value || "",
          difficulty: diffEl?.value || "Intermediate",
          record_assessment: document.getElementById("mockRecordAssessment")?.checked,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "Could not evaluate answer.");
      const scoreOutOf10 = data.score_out_of_10 ?? (Math.round((data.score || 0)) / 10);
      document.getElementById("mockScoreBadge").textContent = `Score: ${scoreOutOf10} / 10 (${data.score}%)`;
      const sourcePill = document.getElementById("mockEvalSourcePill");
      if (sourcePill) {
        if (data.provider_label) {
          sourcePill.textContent = data.model ? `${data.provider_label} · ${data.model}` : data.provider_label;
          sourcePill.hidden = false;
        } else {
          sourcePill.hidden = true;
        }
      }
      if (evalCatBadge) {
        evalCatBadge.textContent = data.category || activeCategory;
        evalCatBadge.hidden = false;
      }

      const rubricGrid = document.getElementById("mockRubricGrid");
      if (rubricGrid) {
        if (data.rubric && typeof data.rubric === "object") {
          const dims = [
            ["Relevance", data.rubric.relevance],
            ["Correctness", data.rubric.correctness],
            ["Clarity", data.rubric.clarity],
            ["Completeness", data.rubric.completeness],
          ];
          rubricGrid.replaceChildren(...dims.map(([label, val]) => {
            const box = document.createElement("div");
            box.className = "ai-rubric-item";
            const lbl = document.createElement("span");
            lbl.textContent = label;
            const num = document.createElement("strong");
            num.className = "tabular";
            num.textContent = `${val}%`;
            box.append(lbl, num);
            return box;
          }));
          rubricGrid.hidden = false;
        } else {
          rubricGrid.replaceChildren();
          rubricGrid.hidden = true;
        }
      }

      renderLabeledText("mockStrengths", "Strengths", data.strengths);
      renderLabeledText("mockWeaknesses", "Weaknesses", data.weaknesses);
      renderLabeledText("mockImprovements", "Improvements", data.improvements);
      renderLabeledText("mockFeedback", "Overall feedback", data.feedback);

      const topicsBox = document.getElementById("mockTopicsBox");
      const topicsChips = document.getElementById("mockTopicsChips");
      if (topicsBox && topicsChips) {
        if (Array.isArray(data.topics_to_practice) && data.topics_to_practice.length) {
          topicsChips.replaceChildren(...data.topics_to_practice.map((topic) => {
            const chip = document.createElement("span");
            chip.className = "count-badge";
            chip.textContent = topic;
            return chip;
          }));
          topicsBox.hidden = false;
        } else {
          topicsChips.replaceChildren();
          topicsBox.hidden = true;
        }
      }

      if (sampleAnswerEl) {
        if (data.sample_answer) {
          const title = document.createElement("strong");
          title.textContent = "One possible improved answer (not the only correct response):";
          const text = document.createElement("p");
          text.style.cssText = "margin-top:4px;white-space:pre-line;";
          text.textContent = data.sample_answer;
          sampleAnswerEl.replaceChildren(title, text);
          sampleAnswerEl.hidden = false;
        } else {
          sampleAnswerEl.replaceChildren();
          sampleAnswerEl.hidden = true;
        }
      }

      lastFollowUp = data.follow_up_question || "";
      if (followUpBox && followUpText) {
        if (lastFollowUp) {
          const fTitle = document.createElement("strong");
          fTitle.textContent = "Follow-up question:";
          const fText = document.createElement("p");
          fText.style.cssText = "margin-top:4px;";
          fText.textContent = lastFollowUp;
          followUpText.replaceChildren(fTitle, fText);
          followUpBox.hidden = false;
        } else {
          followUpText.replaceChildren();
          followUpBox.hidden = true;
        }
      }
      if (evalBox) evalBox.hidden = false;

      const historyList = document.getElementById("mockHistoryList");
      const historyEmpty = document.getElementById("mockHistoryEmpty");
      const sessionsCountEl = document.getElementById("mockSessionsCount");
      const savedCountEl = document.getElementById("mockSavedCount");
      if (historyList && data.id) {
        if (historyEmpty) historyEmpty.hidden = true;
        const card = document.createElement("article");
        card.className = "career-requirement";

        const topRow = document.createElement("div");
        topRow.style.cssText = "display:flex;justify-content:space-between;align-items:flex-start;gap:10px;";

        const left = document.createElement("div");
        const diffBadge = document.createElement("span");
        diffBadge.className = "badge badge-blue";
        diffBadge.textContent = diffEl?.value || "Intermediate";
        left.appendChild(diffBadge);
        if (skillEl?.value) {
          const skillBadge = document.createElement("span");
          skillBadge.className = "count-badge";
          skillBadge.style.marginLeft = "6px";
          skillBadge.textContent = skillEl.value;
          left.appendChild(skillBadge);
        }
        const qStrong = document.createElement("strong");
        qStrong.style.cssText = "display:block;margin-top:6px;font-size:14px;";
        qStrong.textContent = activeQuestion;
        left.appendChild(qStrong);

        const right = document.createElement("div");
        right.style.cssText = "display:flex;align-items:center;gap:8px;";
        const scoreBadge = document.createElement("span");
        scoreBadge.className = `badge ${data.score >= 75 ? "badge-emerald" : (data.score >= 55 ? "badge-amber" : "badge-rose")}`;
        scoreBadge.dataset.sessionScore = String(data.score);
        scoreBadge.textContent = `${data.score}%`;
        right.appendChild(scoreBadge);

        const delForm = document.createElement("form");
        delForm.method = "post";
        delForm.action = `/mock-interview/${data.id}/delete`;
        delForm.dataset.confirm = "Delete this mock interview session?";
        const csrfInput = document.createElement("input");
        csrfInput.type = "hidden";
        csrfInput.name = "csrf_token";
        csrfInput.value = csrf;
        const delBtn = document.createElement("button");
        delBtn.className = "icon-button";
        delBtn.type = "submit";
        delBtn.setAttribute("aria-label", "Delete session");
        delBtn.textContent = "×";
        delForm.append(csrfInput, delBtn);
        right.appendChild(delForm);

        topRow.append(left, right);
        card.appendChild(topRow);

        const details = document.createElement("details");
        details.className = "record-edit";
        const summary = document.createElement("summary");
        summary.textContent = "View answer & feedback";
        const body = document.createElement("div");
        body.className = "record-edit-form";
        body.style.fontSize = "13px";
        const ansP = document.createElement("p");
        const ansLabel = document.createElement("strong");
        ansLabel.textContent = "Your answer:";
        ansP.append(ansLabel, document.createTextNode(" " + answer));
        const fbP = document.createElement("p");
        fbP.style.cssText = "margin-top:8px;white-space:pre-line;";
        const fbLabel = document.createElement("strong");
        fbLabel.textContent = "Feedback:";
        const combined = [
          data.strengths ? `Strengths: ${data.strengths}` : "",
          data.weaknesses ? `Weaknesses: ${data.weaknesses}` : "",
          data.improvements ? `Improvements: ${data.improvements}` : "",
          data.feedback || "",
          data.sample_answer ? `Sample better answer: ${data.sample_answer}` : "",
          data.follow_up_question ? `Follow-up question: ${data.follow_up_question}` : "",
        ].filter(Boolean).join("\n");
        fbP.append(fbLabel, document.createTextNode(" " + combined));
        body.append(ansP, fbP);
        details.append(summary, body);
        card.appendChild(details);

        historyList.prepend(card);
        const nextCount = historyList.querySelectorAll("article.career-requirement").length;
        if (sessionsCountEl) sessionsCountEl.textContent = String(nextCount);
        if (savedCountEl) savedCountEl.textContent = `${nextCount} saved`;
        const allScores = Array.from(historyList.querySelectorAll(".badge"))
          .map((b) => {
            const raw = b.dataset.sessionScore || b.textContent.trim().replace("%", "");
            return /^\d+$/.test(raw) ? Number(raw) : null;
          })
          .filter((n) => n !== null);
        const scoredEl = document.getElementById("mockScoredCount");
        const avgEl = document.getElementById("mockAvgScore");
        const bestEl = document.getElementById("mockBestScore");
        if (allScores.length) {
          if (scoredEl) scoredEl.textContent = String(allScores.length);
          if (avgEl) avgEl.textContent = `${Math.round(allScores.reduce((a, b) => a + b, 0) / allScores.length)}%`;
          if (bestEl) bestEl.textContent = `${Math.max(...allScores)}%`;
        }
      }

      if (evalStatus) evalStatus.textContent = data.recorded_assessment ? "Saved to interview history and Assessments." : "Saved to interview history.";
    } catch (err) {
      if (evalStatus) {
        evalStatus.style.color = "var(--rose, #f43f5e)";
        evalStatus.textContent = err.message || "Could not evaluate answer.";
      }
      if (retryEvalBtn) retryEvalBtn.hidden = false;
    } finally {
      if (evalBtn) evalBtn.disabled = false;
    }
  };

  evalForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    submitEvaluation();
  });
  retryEvalBtn?.addEventListener("click", submitEvaluation);

  practiceFollowUpBtn?.addEventListener("click", () => {
    if (!lastFollowUp) return;
    setActiveQuestion(lastFollowUp, activeCategory);
    if (answerEl) {
      answerEl.value = "";
      answerEl.focus();
    }
    if (evalBox) evalBox.hidden = true;
    if (qStatus) qStatus.textContent = `${activeCategory} · Follow-up question loaded`;
    if (evalStatus) evalStatus.textContent = "";
  });

  // Final interview performance summary (Gemini-powered with rules-based fallback)
  const summaryBtn = document.getElementById("generateMockSummary");
  const retrySummaryBtn = document.getElementById("retryMockSummary");
  const summaryStatus = document.getElementById("mockSummaryStatus");
  const summaryResult = document.getElementById("mockSummaryResult");

  const requestSummary = async () => {
    if (!summaryBtn || summaryBtn.disabled) return;
    summaryBtn.disabled = true;
    if (retrySummaryBtn) retrySummaryBtn.hidden = true;
    if (summaryStatus) {
      summaryStatus.style.color = "";
      summaryStatus.textContent = "Building performance summary…";
    }
    try {
      const res = await fetch("/api/ai/mock-interview/summary", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrf },
        body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || "Could not generate summary.");

      if (summaryResult) {
        const header = document.createElement("div");
        header.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;";
        const title = document.createElement("strong");
        title.textContent = data.overall_readiness || "Performance summary";
        const AI_PROVIDER_SOURCES = new Set(["gemini", "groq", "openrouter", "ollama", "openai_compatible"]);
        const pill = document.createElement("span");
        const isFallback = data.source === "rules_fallback" || Boolean(data.fallback);
        const isAi = AI_PROVIDER_SOURCES.has(data.source) && !isFallback;
        pill.className = `ai-source-pill ${isAi ? "is-ai" : (isFallback ? "is-fallback" : "is-rules")}`;
        pill.textContent = isAi
          ? (data.model ? `${data.provider_label} · ${data.model}` : data.provider_label)
          : (isFallback ? "Rules-based fallback" : "Rules-based");
        header.append(title, pill);

        const body = document.createElement("div");
        body.style.cssText = "display:grid;gap:6px;font-size:13px;";
        if (data.warning) {
          const warn = document.createElement("p");
          warn.className = "ai-warning-inline";
          warn.textContent = `${data.warning} Showing rules-based summary instead.`;
          body.appendChild(warn);
        }
        const addLine = (label, text) => {
          if (!text) return;
          const p = document.createElement("p");
          const s = document.createElement("strong");
          s.textContent = label + ": ";
          p.append(s, document.createTextNode(text));
          body.appendChild(p);
        };
        addLine("Overview", data.summary);
        addLine("Strengths", data.strengths);
        addLine("Weak areas", data.weak_areas);
        if (Array.isArray(data.recommended_topics) && data.recommended_topics.length) {
          addLine("Practice topics", data.recommended_topics.join(", "));
        }
        addLine("Next step", data.next_step);
        summaryResult.replaceChildren(header, body);
        summaryResult.hidden = false;
      }
      if (summaryStatus) {
        summaryStatus.textContent = data.fallback
          ? "Showing fallback summary."
          : `${data.session_count || 0} scored session(s) reviewed.`;
      }
      if (data.fallback && retrySummaryBtn) retrySummaryBtn.hidden = false;
    } catch (err) {
      if (summaryStatus) {
        summaryStatus.style.color = "var(--rose, #f43f5e)";
        summaryStatus.textContent = err.message || "Could not load summary.";
      }
      if (retrySummaryBtn) retrySummaryBtn.hidden = false;
    } finally {
      summaryBtn.disabled = false;
    }
  };
  summaryBtn?.addEventListener("click", requestSummary);
  retrySummaryBtn?.addEventListener("click", requestSummary);

  // Rules-based static practice bank (only rendered when AI is unconfigured and not guest mode)
  const practiceSelect = document.getElementById("practiceCategorySelect");
  const nextPracticeBtn = document.getElementById("nextPracticePrompt");
  const practiceText = document.getElementById("practicePromptText");
  const practiceMeta = document.getElementById("practicePromptMeta");
  const checklistStatus = document.getElementById("practiceChecklistStatus");
  if (practiceSelect && practiceText) {
    const roleName = (document.getElementById("mockStudioRoot")?.dataset.role || "Software Developer");
    const promptBank = {
      "Technical": [
        `Walk through the core architecture and trade-offs you would consider when building a small ${roleName} service.`,
        "Explain how you debug a production bug that only appears intermittently and cannot be reproduced locally.",
      ],
      "HR": [
        `Why are you pursuing the ${roleName} path, and which recent step best proves your readiness?`,
        "Tell me about a time you received constructive criticism on your work and how you responded.",
      ],
      "Behavioral": [
        "Tell me about a challenging team project where requirements changed mid-way. How did you adapt and keep progress moving?",
        "Describe a mistake you made in coursework or a project, what you learned from it, and how you prevented it next time.",
      ],
      "Project-based": [
        "Pick one project from your portfolio: what was the hardest technical bottleneck and how did you measure your fix?",
        "If you had two more weeks on your strongest project, what would you refactor first and why?",
      ],
      "DSA/Coding": [
        "Given a large list of records, how would you choose between a hash map, sorting, or a heap to find duplicates or top-k items? State time and space complexity.",
        "Explain how you test an algorithm for edge cases (empty inputs, duplicates, skewed data, and boundary values).",
      ],
      "Resume-based": [
        "Walk me through the most impactful bullet point on your resume: what problem did you solve, what stack did you use, and what measurable result did you achieve?",
        "Which skill listed on your resume do you feel most confident defending in a deep-dive technical discussion, and which one are you actively improving?",
      ],
      "Situational": [
        "A teammate disagrees with your implementation approach two days before a deadline. How do you handle it?",
        "You inherit undocumented code with a critical bug and limited time. What is your step-by-step plan?",
      ],
    };
    let idx = 0;
    const renderPrompt = () => {
      const cat = practiceSelect.value || "Technical";
      const list = promptBank[cat] || promptBank["Technical"];
      idx = idx % list.length;
      practiceText.textContent = list[idx];
      if (practiceMeta) practiceMeta.textContent = `${cat} · ${idx + 1} / ${list.length}`;
    };
    practiceSelect.addEventListener("change", () => {
      idx = 0;
      renderPrompt();
    });
    nextPracticeBtn?.addEventListener("click", () => {
      idx += 1;
      renderPrompt();
    });
    renderPrompt();

    const checks = Array.from(document.querySelectorAll(".practice-check"));
    const updateChecklist = () => {
      const done = checks.filter((c) => c.checked).length;
      if (checklistStatus) {
        checklistStatus.textContent = `Self-check: ${done} / ${checks.length} items reviewed (manual self-assessment, not an AI score).`;
      }
    };
    checks.forEach((c) => c.addEventListener("change", updateChecklist));
  }
});
