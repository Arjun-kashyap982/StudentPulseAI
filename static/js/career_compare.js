document.addEventListener("DOMContentLoaded", () => {
  const btn = document.getElementById("compareRolesBtn");
  const roleA = document.getElementById("compareRoleA");
  const roleB = document.getElementById("compareRoleB");
  const out = document.getElementById("compareRolesResult");
  if (!btn || !roleA || !roleB || !out) return;

  btn.addEventListener("click", async () => {
    btn.disabled = true;
    try {
      const qs = new URLSearchParams({ role_a: roleA.value, role_b: roleB.value });
      const res = await fetch(`/career/compare?${qs.toString()}`);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not compare roles.");
      const row1 = document.createElement("p");
      const s1 = document.createElement("strong");
      s1.textContent = `${data.role_a.role}: ${data.role_a.readiness}%`;
      row1.append(s1, document.createTextNode(` vs ${data.role_b.role}: ${data.role_b.readiness}%`));
      const row2 = document.createElement("p");
      const s2 = document.createElement("strong");
      s2.textContent = "Shared skills: ";
      row2.append(s2, document.createTextNode(data.shared_skills.join(", ") || "None"));
      const row3 = document.createElement("p");
      const s3 = document.createElement("strong");
      s3.textContent = `Only in ${data.role_a.role}: `;
      row3.append(s3, document.createTextNode(data.only_in_a.join(", ") || "None"));
      const row4 = document.createElement("p");
      const s4 = document.createElement("strong");
      s4.textContent = `Only in ${data.role_b.role}: `;
      row4.append(s4, document.createTextNode(data.only_in_b.join(", ") || "None"));
      out.replaceChildren(row1, row2, row3, row4);
      out.hidden = false;
    } catch (err) {
      out.textContent = err.message || "Comparison failed.";
      out.hidden = false;
    } finally {
      btn.disabled = false;
    }
  });
});
