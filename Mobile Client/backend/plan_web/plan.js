"use strict";

const $ = (id) => document.getElementById(id);

const names = {
  travel: "出行规划",
  party: "聚会协调",
  schedule: "日程安排",
  information: "信息整理",
};

const state = {
  token: "",
  refreshToken: "",
  sessionGen: 0,
  refreshPromise: null,
  work: "",
  snapshot: null,
  request: 0,
  loading: false,
  busy: false,
  mode: "confirmed",
  signature: "",
  page: 0,
  draftKey: "",
  detailCardId: null,
  detailMode: "confirmed",
  drafts: new Map(), // key -> { text, eventId, committedText }
  theme: null,
};

function uuid() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "evt-" + Math.random().toString(36).slice(2) + "-" + Date.now().toString(36);
}

function el(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function tone(value) {
  return ["positive", "attention", "muted"].includes(value) ? value : "";
}

function formatReadableValue(raw) {
  if (typeof raw !== "string") return String(raw ?? "");
  const m = raw.match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:\d{2})$/);
  if (!m) return raw;
  const [, y, mo, d, hh, mm, tz] = m;
  const offset = tz === "Z" ? "+00:00" : tz;
  return `${Number(y)}年${Number(mo)}月${Number(d)}日 ${hh}:${mm}（UTC${offset}）`;
}

function setStatus(message, loginOnly = false) {
  if (loginOnly) {
    $("login-status").textContent = message;
    $("status").textContent = "";
  } else {
    $("status").textContent = message;
    if (!$("login-panel").hidden) $("login-status").textContent = message;
  }
}

async function rawFetch(path, data, tokenOverride) {
  const headers = {};
  const bearer = tokenOverride !== undefined ? tokenOverride : state.token;
  if (bearer) headers.Authorization = "Bearer " + bearer;
  if (data !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method: data === undefined ? "GET" : "POST",
    headers,
    cache: "no-store",
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  const body = await response.json().catch(() => ({}));
  return { ok: response.ok, status: response.status, body };
}

function renewSession() {
  if (state.refreshPromise) return state.refreshPromise;
  const startGen = state.sessionGen;
  const refreshToken = state.refreshToken;
  if (!refreshToken) return Promise.resolve(false);

  const p = (async () => {
    try {
      const res = await rawFetch("/v1/auth/refresh", { refresh_token: refreshToken }, "");
      if (!res.ok || !res.body?.access_token) {
        if (state.sessionGen === startGen) {
          clear();
          setStatus("登录已过期，请重新登录。", true);
        }
        return false;
      }
      // If user signed out (or switched accounts) while refresh was in flight,
      // revoke the newly issued session token cleanly without disturbing the new session.
      if (state.sessionGen !== startGen) {
        rawFetch("/v1/auth/logout", {}, res.body.access_token).catch(() => {});
        return false;
      }
      state.token = res.body.access_token;
      if (res.body.refresh_token) state.refreshToken = res.body.refresh_token;
      return true;
    } catch {
      return false;
    } finally {
      if (state.refreshPromise === p) state.refreshPromise = null;
    }
  })();

  state.refreshPromise = p;
  return p;
}

async function api(path, data, allowRefresh = true) {
  const reqGen = state.sessionGen;
  let res = await rawFetch(path, data);
  if (res.status === 401 && allowRefresh && state.refreshToken && reqGen === state.sessionGen) {
    const renewed = await renewSession();
    if (renewed && reqGen === state.sessionGen) {
      res = await rawFetch(path, data);
    }
  }
  if (!res.ok) {
    throw Object.assign(
      new Error(typeof res.body?.detail === "string" ? res.body.detail : "暂时无法读取方案，请稍后重试。"),
      { status: res.status }
    );
  }
  return res.body;
}

function findCounterpartCard(cardId) {
  const plan = state.snapshot;
  if (!plan || !plan.candidate) return null;
  const pool = state.mode === "candidate" ? plan.confirmed : plan.candidate.cards;
  return (pool || []).find((c) => c.id === cardId) || null;
}

function cardChanged(card) {
  const other = findCounterpartCard(card.id);
  if (!other) return Boolean(state.snapshot?.candidate);
  return other.value !== card.value || JSON.stringify(other.rows || []) !== JSON.stringify(card.rows || []);
}

function fillCardContent(article, card) {
  article.dataset.card = card.id;
  let content = article.querySelector(".slide-body");
  let foot = article.querySelector(".slide-foot");
  let opener = article.querySelector(".open-card");

  if (!content) {
    content = el("div", undefined, "slide-body");
    foot = el("div", undefined, "slide-foot");
    opener = el("button", "查看详情", "open-card");
    opener.type = "button";
    opener.addEventListener("click", () => openDetail(article.dataset.card));
    foot.append(opener);
    article.replaceChildren(content, foot);
  }

  const top = el("div", undefined, "slide-top");
  top.append(el("h2", card.title));
  if (state.mode === "candidate" && cardChanged(card)) {
    top.append(el("span", "已更新", "card-diff-tag"));
  }

  const children = [top, el("p", formatReadableValue(card.value), "value " + tone(card.tone))];
  if (card.detail) children.push(el("p", formatReadableValue(card.detail), "detail"));
  if (Array.isArray(card.segments) && card.segments.length) {
    const bar = el("div", undefined, "segments");
    bar.setAttribute("aria-label", card.segments.map((x) => `${x.label} ${x.count} 人`).join("，"));
    for (const segment of card.segments) {
      const span = el("span", undefined, tone(segment.tone));
      span.style.flexGrow = String(segment.count);
      bar.append(span);
    }
    children.push(bar);
  }
  if (Array.isArray(card.rows) && card.rows.length) {
    const rows = el("dl");
    for (const row of card.rows) {
      const pair = el("div");
      pair.append(el("dt", row.label), el("dd", formatReadableValue(row.value), tone(row.tone)));
      rows.append(pair);
    }
    children.push(rows);
  }
  content.replaceChildren(...children);
  opener.textContent = state.snapshot?.supports_opinions ? "查看与提意见" : "查看详情";
  opener.setAttribute("aria-label", `${card.title}：${opener.textContent}`);
}

function showPosition() {
  const length = $("deck").children.length;
  $("position").textContent = length ? `${state.page + 1} / ${length}` : "";
  $("prev").disabled = state.page <= 0;
  $("next").disabled = state.page >= length - 1;
}

function move(index, behavior = "smooth") {
  const deck = $("deck");
  const card = deck.children[index];
  if (!card) return;
  const offset = card.offsetLeft - deck.children[0].offsetLeft;
  deck.scrollTo({
    left: offset,
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : behavior,
  });
}

function render(plan) {
  const signature = JSON.stringify([state.mode, plan]);
  if (signature === state.signature) return;
  state.signature = signature;

  $("board").hidden = false;
  $("kind").textContent = names[plan.subagent_id] || "事项";
  $("work-title").textContent = plan.title;
  $("confirmed").textContent = plan.version ? `已确认 · 第 ${plan.version} 版` : "还未确认";

  const preview = state.mode === "candidate" && !!plan.candidate;
  $("confirmed").setAttribute("aria-pressed", String(!preview));
  $("candidate").setAttribute("aria-pressed", String(preview));
  $("candidate").hidden = !plan.candidate;
  $("change").textContent = preview ? plan.candidate.summary : "";
  $("change").hidden = !preview || !$("change").textContent;

  const diffPill = $("diff-summary");
  if (plan.candidate) {
    const changed = (plan.candidate.cards || []).filter((c) => {
      const prev = (plan.confirmed || []).find((x) => x.id === c.id);
      return !prev || prev.value !== c.value || JSON.stringify(prev.rows || []) !== JSON.stringify(c.rows || []);
    }).length;
    diffPill.textContent = changed ? `待确认更新包含 ${changed} 张变更卡片` : "待确认更新已就绪";
    diffPill.hidden = false;
  } else {
    diffPill.hidden = true;
  }

  const cards = preview ? plan.candidate.cards : plan.confirmed;
  const deck = $("deck");
  const existingById = new Map(Array.from(deck.children).map((node) => [node.dataset.card, node]));
  const activeId = deck.children[state.page]?.dataset.card;

  $("no-cards").hidden = cards.length > 0;
  deck.hidden = cards.length === 0;

  // Patch existing card nodes in-place by card.id so keyboard focus on `.open-card`
  // is preserved seamlessly across background refreshes!
  const nextNodes = cards.map((card) => {
    const article = existingById.get(card.id) || el("article", undefined, "slide");
    fillCardContent(article, card);
    return article;
  });

  // Remove stale nodes not in nextNodes
  const keepSet = new Set(nextNodes);
  for (const child of Array.from(deck.children)) {
    if (!keepSet.has(child)) child.remove();
  }
  // Insert/reorder cleanly without detaching focused node if already in correct slot
  nextNodes.forEach((node, idx) => {
    if (deck.children[idx] !== node) {
      deck.insertBefore(node, deck.children[idx] || null);
    }
  });

  const match = cards.findIndex((card) => card.id === activeId);
  const nextPage = match >= 0 ? match : 0;
  const pageChanged = nextPage !== state.page;
  state.page = nextPage;
  if (pageChanged) move(state.page, "instant");
  showPosition();

  // Keep open detail dialog synchronized without stealing focus from #opinion
  if (state.detailCardId && !$("card-detail").hidden) {
    syncDetailContent(false);
  }
}

function opinionDraftKey(cardId, mode) {
  return `${state.work}:${mode}:${cardId}`;
}

function getCurrentCards(mode = state.mode) {
  if (!state.snapshot) return [];
  const preview = mode === "candidate" && !!state.snapshot.candidate;
  return preview ? state.snapshot.candidate.cards : state.snapshot.confirmed;
}

function syncDetailContent(resetFocus) {
  const card = getCurrentCards(state.detailMode).find((c) => c.id === state.detailCardId);
  if (!card) {
    closeDetail(false);
    return;
  }
  $("detail-kicker").textContent = state.detailMode === "candidate" ? "待确认候选卡片" : `已确认 · 第 ${state.snapshot?.version || 0} 版`;
  $("detail-title").textContent = card.title;
  $("detail-value").textContent = formatReadableValue(card.value);
  $("detail-desc").textContent = card.detail ? formatReadableValue(card.detail) : "";
  $("detail-desc").hidden = !card.detail;

  const other = findCounterpartCard(card.id);
  const diffEl = $("detail-diff");
  if (state.detailMode === "candidate" && other && other.value !== card.value) {
    diffEl.textContent = `对比已确认版本：${formatReadableValue(other.value)} → ${formatReadableValue(card.value)}`;
    diffEl.hidden = false;
  } else {
    diffEl.hidden = true;
  }

  const rowsEl = $("detail-rows");
  if (Array.isArray(card.rows) && card.rows.length) {
    rowsEl.replaceChildren(...card.rows.map((r) => {
      const div = el("div");
      div.append(el("dt", r.label), el("dd", formatReadableValue(r.value), tone(r.tone)));
      return div;
    }));
    rowsEl.hidden = false;
  } else {
    rowsEl.replaceChildren();
    rowsEl.hidden = true;
  }

  const form = $("opinion-form");
  const canSubmit = Boolean(state.snapshot?.supports_opinions) && (state.detailMode === "candidate" || (state.snapshot?.version || 0) > 0);
  form.hidden = !canSubmit;

  if (resetFocus) {
    const key = opinionDraftKey(card.id, state.detailMode);
    const saved = state.drafts.get(key);
    $("opinion").value = saved ? saved.text : "";
    $("opinion-status").textContent = "";
    if (canSubmit) $("opinion").focus();
    else $("detail-close").focus();
  }
}

function openDetail(cardId) {
  state.detailCardId = cardId;
  state.detailMode = state.mode === "candidate" && state.snapshot?.candidate ? "candidate" : "confirmed";
  $("card-detail").hidden = false;
  syncDetailContent(true);
}

function closeDetail(restoreFocus = true) {
  const targetId = state.detailCardId;
  $("card-detail").hidden = true;
  state.detailCardId = null;
  if (restoreFocus && targetId) {
    const cardEl = Array.from($("deck").children).find((node) => node.dataset.card === targetId);
    cardEl?.querySelector(".open-card")?.focus();
  }
}

async function load(force = false) {
  if (!state.token) return;
  if (state.loading && !force) return;
  state.loading = true;
  const request = ++state.request;
  const reqGen = state.sessionGen;
  const selected = state.work;

  try {
    const { works } = await api("/v1/agent/works");
    if (request !== state.request || reqGen !== state.sessionGen) return;

    const dropdown = $("work-select");
    const options = JSON.stringify(works.map(({ id, title }) => [id, title]));
    if (dropdown.dataset.signature !== options) {
      dropdown.dataset.signature = options;
      dropdown.replaceChildren(...works.map((work) => {
        const option = el("option", work.title);
        option.value = work.id;
        return option;
      }));
    }

    state.work = works.some((work) => work.id === selected) ? selected : works[0]?.id || "";
    dropdown.value = state.work;
    $("empty").hidden = !!state.work;
    if (!state.work) {
      $("board").hidden = true;
      state.snapshot = null;
      return;
    }

    const plan = await api("/v1/agent/works/" + encodeURIComponent(state.work) + "/plan");
    if (request !== state.request || reqGen !== state.sessionGen) return;

    const draftKey = plan.candidate
      ? [plan.candidate.task_id, plan.candidate.revision, plan.candidate.card_version].join(":")
      : "";
    if (draftKey !== state.draftKey || plan.work_id !== state.snapshot?.work_id) {
      state.draftKey = draftKey;
      state.mode = draftKey ? "candidate" : "confirmed";
    }
    state.snapshot = plan;
    render(plan);
    setStatus("");
  } catch (error) {
    if (request !== state.request || reqGen !== state.sessionGen) return;
    if (error.status === 401) {
      clear();
      setStatus("登录已过期，请重新登录。", true);
    } else {
      setStatus("同步暂不可用，稍后自动重试。");
    }
  } finally {
    if (request === state.request) state.loading = false;
  }
}

function clear() {
  state.sessionGen++;
  state.refreshPromise = null;
  Object.assign(state, {
    token: "",
    refreshToken: "",
    work: "",
    snapshot: null,
    signature: "",
    draftKey: "",
    page: 0,
    loading: false,
    detailCardId: null,
  });
  state.request++;
  state.drafts.clear();
  $("deck").replaceChildren();
  $("work-title").textContent = "";
  $("change").textContent = "";
  $("work-select").replaceChildren();
  delete $("work-select").dataset.signature;
  $("opinion").value = "";
  $("opinion-status").textContent = "";
  $("card-detail").hidden = true;
  $("board").hidden = true;
  $("workspace").hidden = true;
  $("login-panel").hidden = false;
  $("logout").hidden = true;
}

/* ==========================================================================
   EVENT LISTENERS
   ========================================================================== */
$("theme-toggle").addEventListener("click", () => {
  const prefersDark = matchMedia("(prefers-color-scheme: dark)").matches;
  const current = state.theme || (prefersDark ? "dark" : "light");
  state.theme = current === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = state.theme;
  $("theme-toggle").textContent = state.theme === "dark" ? "切换浅色" : "切换深色";
});

$("login").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (state.busy) return;
  state.busy = true;
  $("sign-in").disabled = true;
  setStatus("正在登录…", true);
  try {
    const session = await api("/v1/auth/login", {
      username: $("username").value.trim(),
      password: $("password").value,
    }, false);
    state.sessionGen++;
    state.token = session.access_token;
    state.refreshToken = session.refresh_token || "";
    $("login-panel").hidden = true;
    $("workspace").hidden = false;
    $("logout").hidden = false;
    setStatus("");
    await load(true);
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    $("password").value = "";
    $("sign-in").disabled = false;
    state.busy = false;
  }
});

$("logout").addEventListener("click", async () => {
  const token = state.token;
  clear();
  setStatus("", true);
  if (token) {
    rawFetch("/v1/auth/logout", {}, token).catch(() => {});
  }
});

$("work-select").addEventListener("change", () => {
  closeDetail(false);
  $("board").hidden = true;
  state.work = $("work-select").value;
  state.snapshot = null;
  state.signature = "";
  state.page = 0;
  $("deck").replaceChildren();
  load(true);
});

for (const mode of ["confirmed", "candidate"]) {
  $(mode).addEventListener("click", () => {
    if (!state.snapshot) return;
    state.mode = mode;
    render(state.snapshot);
  });
}

$("prev").addEventListener("click", () => move(state.page - 1));
$("next").addEventListener("click", () => move(state.page + 1));

$("deck").addEventListener("keydown", (event) => {
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    move(state.page + (event.key === "ArrowRight" ? 1 : -1));
  }
});

let frame;
$("deck").addEventListener("scroll", () => {
  if (frame) return;
  frame = requestAnimationFrame(() => {
    frame = undefined;
    const deck = $("deck");
    if (!deck.children.length) return;
    let page = 0;
    let closest = Infinity;
    const max = deck.scrollWidth - deck.clientWidth;
    for (const [i, card] of Array.from(deck.children).entries()) {
      const distance = Math.abs(Math.min(max, card.offsetLeft - deck.children[0].offsetLeft) - deck.scrollLeft);
      if (distance <= closest) {
        closest = distance;
        page = i;
      }
    }
    if (page !== state.page) {
      state.page = page;
      showPosition();
    }
  });
}, { passive: true });

$("detail-close").addEventListener("click", () => closeDetail(true));
$("card-detail").addEventListener("click", (e) => {
  if (e.target === $("card-detail")) closeDetail(true);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("card-detail").hidden) {
    e.preventDefault();
    closeDetail(true);
  }
});

$("opinion").addEventListener("input", () => {
  if (!state.detailCardId) return;
  const key = opinionDraftKey(state.detailCardId, state.detailMode);
  const existing = state.drafts.get(key);
  const val = $("opinion").value;
  if (!val) {
    state.drafts.delete(key);
  } else {
    state.drafts.set(key, {
      text: val,
      eventId: existing && existing.committedText === val ? existing.eventId : null,
      committedText: existing ? existing.committedText : null,
    });
  }
});

$("opinion-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!state.detailCardId || !state.snapshot) return;
  const text = $("opinion").value.trim();
  if (!text) {
    $("opinion-status").textContent = "请先填写需要调整的意见。";
    return;
  }
  const key = opinionDraftKey(state.detailCardId, state.detailMode);
  let draft = state.drafts.get(key) || { text, eventId: null, committedText: null };
  if (!draft.eventId || draft.committedText !== text) {
    draft = { text, eventId: uuid(), committedText: text };
    state.drafts.set(key, draft);
  }

  const body = {
    event_id: draft.eventId,
    card_id: state.detailCardId,
    version: state.snapshot.version,
    text,
    mode: state.detailMode,
  };
  if (state.detailMode === "candidate" && state.snapshot.candidate) {
    body.task_id = state.snapshot.candidate.task_id;
    body.revision = state.snapshot.candidate.revision;
    body.card_version = state.snapshot.candidate.card_version;
  }

  $("opinion-submit").disabled = true;
  $("opinion-status").textContent = "正在提交意见…";
  try {
    await api(`/v1/agent/works/${encodeURIComponent(state.work)}/plan/opinions`, body);
    state.drafts.delete(key);
    $("opinion").value = "";
    $("opinion-status").textContent = "";
    closeDetail(true);
    setStatus("已收到调整意见，云端正在生成新的候选方案。");
    load();
  } catch (error) {
    if (error.status === 401) {
      clear();
      setStatus("登录已过期，请重新登录。", true);
    } else if (error.status && error.status >= 400 && error.status < 500) {
      $("opinion-status").textContent = error.message;
    } else {
      $("opinion-status").textContent = "网络连接中断，未能确认是否送达，请再试一次（可以重试，不会重复提交）。";
    }
  } finally {
    $("opinion-submit").disabled = false;
  }
});

setInterval(() => {
  if (state.token && !document.hidden && !state.busy) load();
}, 2500);

document.addEventListener("visibilitychange", () => {
  if (state.token && !document.hidden) load();
});
