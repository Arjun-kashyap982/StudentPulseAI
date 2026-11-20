document.addEventListener("DOMContentLoaded", () => {
  const form = document.getElementById("aiChatForm");
  const input = document.getElementById("aiChatInput");
  const log = document.getElementById("aiChatLog");
  const empty = document.getElementById("aiChatEmpty");
  const status = document.getElementById("aiChatStatus");
  const token = document.getElementById("aiCsrfToken");
  const sendButton = form.querySelector('button[type="submit"]');
  const planButton = document.getElementById("generateAiPlan");
  const planStatus = document.getElementById("aiPlanStatus");
  const planResult = document.getElementById("aiPlanResult");
  const messages = [];

  const addMessage = (role, content) => {
    const bubble = document.createElement("div");
    bubble.className = `ai-message ${role}`;
    const label = document.createElement("strong");
    label.textContent = role === "user" ? "You" : "AI coach";
    const text = document.createElement("p");
    text.textContent = content;
    bubble.append(label, text);
    log.append(bubble);
    log.scrollTop = log.scrollHeight;
  };

  const errorMessage = async (response) => {
    const result = await response.json();
    return result.error || "Something went wrong. Please try again.";
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = input.value.trim();
    if (!question) return;

    messages.push({ role: "user", content: question });
    const recentMessages = messages.slice(-12);
    if (empty) empty.hidden = true;
    addMessage("user", question);
    input.value = "";
    status.textContent = "Thinking...";
    sendButton.disabled = true;
    try {
      const response = await fetch("/api/ai/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": token.value,
        },
        body: JSON.stringify({ messages: recentMessages }),
      });
      if (!response.ok) throw new Error(await errorMessage(response));
      const result = await response.json();
      messages.push({ role: "assistant", content: result.answer });
      addMessage("assistant", result.answer);
      status.textContent = "";
    } catch (error) {
      status.textContent = error.message;
      messages.pop();
      input.value = question;
    } finally {
      sendButton.disabled = false;
      input.focus();
    }
  });

  planButton.addEventListener("click", async () => {
    planButton.disabled = true;
    planStatus.textContent = "Creating your plan...";
    planResult.hidden = true;
    try {
      const response = await fetch("/api/ai/growth-plan", {
        method: "POST",
        headers: { "X-CSRFToken": token.value },
      });
      if (!response.ok) throw new Error(await errorMessage(response));
      const result = await response.json();
      const heading = document.createElement("h3");
      heading.textContent = result.message;
      const list = document.createElement("ol");
      result.tasks.forEach((task) => {
        const item = document.createElement("li");
        const title = document.createElement("strong");
        title.textContent = task.title;
        const description = document.createElement("p");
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
