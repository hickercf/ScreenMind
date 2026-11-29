const byId = id => document.getElementById(id);
const runButton = byId("acceptance-run");
const statusLine = byId("acceptance-status");
const casesNav = byId("acceptance-cases");
const checks = byId("acceptance-checks");
const gallery = byId("acceptance-steps");
let currentCase;
let running = false;

function openCase(entry, button) {
  currentCase = entry.id;
  for (const tab of casesNav.querySelectorAll("button")) {
    tab.classList.toggle("active", tab === button);
    tab.setAttribute("aria-pressed", String(tab === button));
  }
  byId("acceptance-title").textContent = entry.title;
  byId("acceptance-description").textContent = entry.description;
  byId("acceptance-note").textContent = entry.note;
  statusLine.textContent = "";
  checks.replaceChildren();
  gallery.replaceChildren(...entry.steps.map(({image, caption}) => {
    const figure = document.createElement("figure");
    const link = document.createElement("a");
    const picture = document.createElement("img");
    const label = document.createElement("figcaption");
    link.href = "/qa-evidence/" + (entry.evidenceDirectory || entry.id) + "/" + encodeURIComponent(image);
    link.target = "_blank";
    link.rel = "noopener";
    picture.src = link.href;
    picture.alt = caption;
    picture.loading = "lazy";
    label.textContent = caption;
    link.append(picture);
    figure.append(link, label);
    return figure;
  }));
  runButton.disabled = running;
}

async function request(url, options) {
  const response = await fetch(url, options);
  const result = await response.json();
  if (!response.ok) throw new Error(result.detail || "服务器暂时无法完成操作。");
  return result;
}

runButton.addEventListener("click", async () => {
  const caseId = currentCase;
  running = true;
  runButton.disabled = true;
  statusLine.textContent = "正在运行接口回归…";
  checks.replaceChildren();
  try {
    const result = await request("/api/acceptance/" + caseId, {method: "POST"});
    if (caseId !== currentCase) return;
    for (const detail of result.checks) {
      const check = document.createElement("li");
      check.textContent = detail;
      checks.append(check);
    }
    statusLine.textContent = result.passed ? "接口回归通过。" : "接口回归失败。" + (result.failure || "");
  } catch (error) {
    if (caseId === currentCase) statusLine.textContent = "无法完成回归。" + error.message;
  } finally {
    running = false;
    runButton.disabled = false;
  }
});

request("/qa-evidence/manifest.json").then(entries => {
  for (const entry of entries) {
    const button = document.createElement("button");
    button.textContent = entry.title;
    button.addEventListener("click", () => openCase(entry, button));
    casesNav.append(button);
  }
  casesNav.querySelector("button")?.click();
}).catch(error => {
  statusLine.textContent = "无法加载验收场景。" + error.message;
});
