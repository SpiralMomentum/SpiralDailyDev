import { LABELS, anchor, h, omitted, preview } from "/previews.js";

const $ = (id) => document.getElementById(id);
const POLL_MS = 4000;
const PAGE = 120;
const STATUS = {
  needs_check: "확인 필요", failed: "실패", pending: "승인 대기", publishing: "게시 중", manual_ready: "직접 게시 대기",
  approved: "승인됨", draft: "초안", published: "게시됨", rejected: "반려", deleted: "삭제됨",
};
const ORDER = Object.keys(STATUS);
const METRICS = { views: "조회", likes: "좋아요", comments: "댓글", shares: "공유", clicks: "클릭" };
const EMPTY_FILTER = { status: "", app: "", channel: "", campaign: "", q: "", sort: "attention" };

const S = {
  rev: "", data: null, view: "posts", filter: { ...EMPTY_FILTER }, limit: PAGE,
  selected: new Set(), panels: new Map(), checks: new Map(), openChannels: new Set(), drawn: null, deferred: false,
};

// ------------------------------------------------------------ 순수 함수

const fmt = new Intl.DateTimeFormat("ko-KR", { month: "long", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
const fmtDay = new Intl.DateTimeFormat("ko-KR", { month: "long", day: "numeric", weekday: "short" });
const fmtHour = new Intl.DateTimeFormat("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false });
const when = (iso) => (iso ? fmt.format(new Date(iso)) : "");
const num = (n) => Number(n).toLocaleString("ko-KR");
const appOf = (id) => S.data.apps[id] ?? { name: id, color: "" };
const channelOf = (id) => S.data.channels.find((c) => c.id === id);
const labelOf = (id) => channelOf(id)?.label ?? LABELS[id] ?? id;
const headline = (p) => (p.title || p.text || p.id).split("\n")[0].slice(0, 80);

function localInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function matches(p, f, skipStatus = false) {
  const hay = [p.id, p.title, p.text, p.campaign, labelOf(p.channel), appOf(p.app).name, ...(p.tags || [])].join("\n").toLowerCase();
  return (skipStatus || !f.status || p.status === f.status) && (!f.app || p.app === f.app) && (!f.channel || p.channel === f.channel)
    && (!f.campaign || p.campaign === f.campaign) && f.q.toLowerCase().split(/\s+/).every((w) => hay.includes(w));
}

const rank = (p) => (p.job_error || p.stuck ? 0 : ORDER.indexOf(p.status));
const byCreated = (a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id);
const soon = (p) => (p.scheduled_at ? Date.parse(p.scheduled_at) : Infinity);
const SORTS = {
  attention: (a, b) => rank(a) - rank(b) || (soon(a) === soon(b) ? 0 : soon(a) - soon(b)) || byCreated(a, b),
  created: byCreated,
  scheduled: (a, b) => (soon(a) === soon(b) ? 0 : soon(a) - soon(b)) || byCreated(a, b),
  views: (a, b) => (b.metrics?.latest?.views ?? -1) - (a.metrics?.latest?.views ?? -1) || byCreated(a, b),
};
const visiblePosts = () => S.data.posts.filter((p) => matches(p, S.filter)).sort(SORTS[S.filter.sort] ?? SORTS.attention);

// ------------------------------------------------------------ 통신

// 접속 키는 이 탭에만 둔다. 쿠키와 달리 다른 포트의 프로그램에 전송되지 않는다
const accessKey = () => sessionStorage.getItem("admin-key") ?? "";

async function call(path, body) {
  const key = { "X-Admin-Key": accessKey() };
  const r = await fetch(path, body === undefined ? { headers: key } : {
    method: "POST", headers: { "Content-Type": "application/json", ...key }, body: JSON.stringify(body),
  });
  const out = await r.json();
  if (!r.ok) throw Object.assign(new Error(out.error || `HTTP ${r.status}`), { status: r.status });
  return out;
}

let queue = Promise.resolve();
// 앞 요청이 끝난 뒤 이어서 읽는다. 작업 직후의 refresh 가 오래된 응답을 쓰지 않게 한다
const refresh = () => (queue = queue.then(load));

async function load() {
  try {
    const s = await call(`/api/state?rev=${S.rev}`);
    if (!s.unchanged) { S.rev = s.rev; S.data = s; }
    $("sync").textContent = `${fmtHour.format(new Date())} 갱신`;
    showAlert(S.data.error);
  } catch (e) {
    $("sync").textContent = "연결 안 됨";
    showAlert(e.status === 401 ? e.message : `서버에서 상태를 읽지 못했습니다. 4초마다 다시 시도합니다. (${e.message})`);
    if (!S.data) $("empty").replaceChildren("아직 불러온 홍보물이 없습니다.");
    return;
  }
  if (S.drawn !== S.rev) { S.drawn = S.rev; render(false); } else if (S.view === "posts" && !playing($("grid"))) settle();
}

function showAlert(msg) {
  $("alert").hidden = !msg;
  if ($("alert").textContent !== (msg || "")) $("alert").textContent = msg || "";
}

let toastTimer;
function toast(msg, bad = false) {
  const t = $("toast");
  clearTimeout(toastTimer);
  t.hidden = false;
  t.classList.toggle("bad", bad);
  t.textContent = msg;
  toastTimer = setTimeout(() => { t.hidden = true; }, bad ? 9000 : 4000);
}

async function copy(textToCopy, msg) {
  try { await navigator.clipboard.writeText(textToCopy); toast(msg); } catch { toast("복사하지 못했습니다. 글자를 직접 선택해 복사하세요.", true); }
}

// ------------------------------------------------------------ 대화상자

// submit 이 던진 오류는 대화상자 안에 보이고 대화상자는 닫히지 않는다
function ask({ title, body, ok, submit, tone = "primary", dirty = () => false }) {
  const d = $("dialog");
  const err = h("p", { class: "form-error", role: "alert", hidden: true });
  const say = (m) => { err.textContent = m; err.hidden = false; };
  let warned = false;
  const close = () => {
    if (dirty() && !warned) { warned = true; say("저장하지 않은 내용이 있습니다. 한 번 더 누르면 버리고 닫습니다."); return; }
    d.close();
  };
  const go = ok && h("button", { class: tone }, ok);
  const form = h("form", { onsubmit: async (e) => {
    e.preventDefault();
    if (!submit) { d.close(); return; }
    go.disabled = true;
    err.hidden = true;
    try { await submit(); d.close(); } catch (x) { say(x.message); } finally { go.disabled = false; }
  } }, h("h2", { id: "dialog-title" }, title), h("div", { class: "dialog-body" }, body), err,
  h("div", { class: "dialog-actions" }, h("button", { type: "button", onclick: close }, ok ? "취소" : "닫기"), go));
  d.oncancel = (e) => { e.preventDefault(); close(); };
  d.onclose = () => { if (!d.open) d.replaceChildren(); };   // 입력한 토큰을 화면에 남기지 않는다
  d.replaceChildren(form);
  d.showModal();
}

const field = (label, control, hint) => h("label", { class: "field" }, h("span", null, label), control, hint && h("small", null, hint));
const quote = (p) => h("p", { class: "quote" }, h("b", null, `${labelOf(p.channel)} · ${appOf(p.app).name}`), h("br"), headline(p));

// ------------------------------------------------------------ 작업. p 는 그 패널에 지금 그려진 홍보물이다

async function send(p, action, extra = {}) {
  try { return await call(`/api/posts/${p.id}/${action}`, { content_key: p.content_key, ...extra }); } finally { await refresh(); }
}

const direct = (action, msg) => async (p) => {
  try { await send(p, action); toast(`${labelOf(p.channel)}: ${msg}`); } catch (e) { toast(e.message, true); }
};

function approve(p) {
  if (!p.overdue) return direct("approve", "승인했습니다")(p);
  return ask({ title: "예약 시각이 지났습니다", ok: "승인", submit: () => send(p, "approve"),
    body: [quote(p), h("p", null, `예약 시각(${when(p.scheduled_at)})이 지나 있어, 승인하면 다음 예약 실행 때 바로 공개될 수 있습니다.`)] });
}

function publish(p) {
  const ch = channelOf(p.channel);
  ask({ title: "지금 공개 게시할까요?", ok: S.data.demo ? "게시 흉내 내기" : "외부에 게시", tone: "danger",
    submit: async () => { await send(p, "publish"); toast(`${labelOf(p.channel)}: 게시를 시작했습니다`); },
    body: [quote(p), h("p", null, S.data.demo ? "데모라서 외부로 나가지 않고 상태만 바뀝니다." : `${labelOf(p.channel)}에 누구나 볼 수 있게 올라갑니다. 여기서는 되돌릴 수 없습니다.`),
      p.scheduled_at && !p.overdue && h("p", null, `예약된 시각은 ${when(p.scheduled_at)}입니다. 지금 게시하면 예약은 실행되지 않습니다.`),
      ch?.missing.length ? h("p", { class: "warn" }, `설정이 빠져 있어 게시되지 않습니다: ${ch.missing.join(", ")}`) : null] });
}

function reject(p) {
  const reason = h("textarea", { rows: 3, maxlength: 500 });
  ask({ title: p.status === "manual_ready" ? "게시하지 않고 반려할까요?" : "반려", ok: "반려", tone: "danger", body: [quote(p), field("사유 (선택)", reason)],
    submit: async () => { await send(p, "reject", { reason: reason.value }); toast("반려했습니다"); } });
}

function edit(p) {
  const max = channelOf(p.channel)?.text_max;
  const f = {
    title: h("input", { value: p.title || "" }), text: h("textarea", { rows: 10, value: p.text || "" }),
    link: h("input", { type: "url", inputmode: "url", value: p.link_raw }), tags: h("input", { value: (p.tags || []).join(", ") }),
    when: h("input", { type: "datetime-local", value: localInput(p.scheduled_at) }),
  };
  const first = Object.fromEntries(Object.entries(f).map(([k, el]) => [k, el.value]));
  const changed = (k) => f[k].value !== first[k];
  const counter = h("small");
  const count = () => { counter.textContent = `${num([...f.text.value].length)}자${max ? ` / 채널 한도 ${num(max)}자` : ""} (링크와 태그를 뺀 본문)`; };
  f.text.addEventListener("input", count);
  count();
  const whenNote = h("small");
  const note = () => {
    const past = f.when.value && new Date(f.when.value) <= new Date();
    whenNote.textContent = past ? "지난 시각입니다. 승인된 상태라면 다음 예약 실행 때 바로 게시됩니다." : f.when.value ? "승인된 뒤 이 시각이 지나면 예약 실행이 게시합니다." : "비워 두면 자동으로 게시되지 않습니다.";
  };
  f.when.addEventListener("input", note);
  note();
  ask({ title: `편집: ${labelOf(p.channel)} · ${appOf(p.app).name}`, ok: "저장", dirty: () => Object.keys(f).some(changed),
    body: [p.status !== "draft" && h("p", { class: "hint" }, "내용을 바꾸면 초안으로 돌아가 다시 승인받아야 합니다. 예약 시각만 바꾸면 상태가 유지됩니다."),
      field("제목", f.title), h("label", { class: "field" }, h("span", null, "본문"), f.text, counter), field("링크", f.link), field("태그", f.tags, "쉼표로 구분"),
      h("label", { class: "field" }, h("span", null, "예약 시각"), f.when, whenNote)],
    submit: async () => {
      const changes = {
        ...Object.fromEntries(["title", "text", "link"].filter(changed).map((k) => [k, f[k].value])),
        ...(changed("tags") ? { tags: f.tags.value.split(",").map((t) => t.trim()).filter(Boolean) } : {}),
        ...(changed("when") ? { scheduled_at: f.when.value ? new Date(f.when.value).toISOString() : null } : {}),
      };
      if (!Object.keys(changes).length) return;
      await send(p, "edit", { changes });
      toast("저장했습니다");
    } });
}

function confirmPublished(p) {
  const url = h("input", { type: "url", inputmode: "url", placeholder: "https://" });
  ask({ title: "게시된 것으로 확정", ok: "게시됨으로 확정", body: [quote(p), h("p", null, `${labelOf(p.channel)}에서 글이 올라간 것을 직접 본 뒤 확정하세요.`), field("게시물 주소 (선택)", url)],
    submit: async () => { await send(p, "confirm_published", { url: url.value }); toast("게시됨으로 확정했습니다"); } });
}

const confirmFailed = (p) => ask({ title: "게시되지 않은 것으로 확정", ok: "게시 안 됨으로 확정", tone: "danger",
  body: [quote(p), h("p", null, "채널에 글이 없는 것을 확인했나요? 확정한 뒤 다시 게시하면, 이미 올라간 글이 있을 때 두 번 공개됩니다.")],
  submit: async () => { await send(p, "confirm_failed"); toast("게시 안 됨으로 확정했습니다"); } });

async function makePackage(p) {
  try {
    const r = await send(p, "package");
    ask({ title: "패키지를 만들었습니다", body: [quote(p), h("p", null, "아래 위치의 파일로 직접 게시한 뒤 '게시됨으로 확정'을 누르세요."), h("code", { class: "path" }, r.package),
      h("div", { class: "row" }, h("button", { type: "button", onclick: () => copy(r.package, "경로를 복사했습니다") }, "경로 복사"),
        h("button", { type: "button", onclick: () => copy(p.rendered, "본문을 복사했습니다") }, "본문 복사"))] });
  } catch (e) { toast(e.message, true); }
}

const ACTIONS = {
  submit: ["승인 요청", "primary", direct("submit", "승인을 요청했습니다")],
  approve: ["승인", "primary", approve],
  publish: ["지금 게시", "primary", publish],
  package: ["패키지 만들기", "primary", makePackage],
  confirm_published: ["게시됨으로 확정", "", confirmPublished],
  confirm_failed: ["게시 안 됨", "", confirmFailed],
  unstick: ["확인 필요로 바꾸기", "primary", direct("unstick", "확인 필요로 바꿨습니다")],
  edit: ["편집", "", edit],
  redraft: ["초안으로", "", direct("redraft", "초안으로 되돌렸습니다")],
  reject: ["반려", "", reject],
};

// ------------------------------------------------------------ 지표

const svg = (tag, attrs) => {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  return el;
};

const seriesOf = (p, key) => (p.metrics?.series ?? []).filter((s) => Number.isFinite(s[key]));

function line(rows, key, w, hgt) {
  const vals = rows.map((r) => r[key]);
  const t = rows.map((r) => Date.parse(r.at));
  const max = Math.max(...vals, 1);
  const pad = 5;
  const xy = vals.map((v, i) => [pad + ((t[i] - t[0]) / (t.at(-1) - t[0] || 1)) * (w - pad * 2), hgt - pad - (v / max) * (hgt - pad * 2)]);
  const root = svg("svg", { viewBox: `0 0 ${w} ${hgt}`, width: w, height: hgt, class: "line", "aria-hidden": "true" });
  root.append(svg("line", { x1: pad, x2: w - pad, y1: hgt - pad, y2: hgt - pad, class: "axis" }), svg("polyline", { points: xy.map((c) => c.join(",")).join(" ") }),
    svg("circle", { cx: xy.at(-1)[0], cy: xy.at(-1)[1], r: 4 }));
  return { root, xy };
}

function metricRow(p) {
  const latest = p.metrics?.latest;
  const keys = Object.keys(METRICS).filter((k) => Number.isFinite(latest?.[k]));
  if (!keys.length) return null;
  const trend = keys.find((k) => seriesOf(p, k).length > 1);
  return h("div", { class: "metrics" }, h("dl", null, keys.map((k) => h("div", null, h("dt", null, METRICS[k]), h("dd", null, num(latest[k]))))),
    trend && h("button", { type: "button", class: "spark", data: { act: "trend" }, "aria-label": `${METRICS[trend]} 추이 자세히`, title: `${METRICS[trend]} 추이`, onclick: () => details(p) }, line(seriesOf(p, trend), trend, 84, 28).root));
}

function chart(p, key) {
  const rows = seriesOf(p, key);
  if (rows.length < 2) return null;
  const { root, xy } = line(rows, key, 460, 90);
  const read = h("span", { class: "read" });
  const cursor = svg("line", { y1: 0, y2: 90, class: "cursor", visibility: "hidden" });
  root.append(cursor);
  const show = (i) => { read.textContent = `${when(rows[i].at)}  ${num(rows[i][key])}`; };
  show(rows.length - 1);
  root.addEventListener("pointermove", (e) => {
    const x = (e.offsetX / root.clientWidth) * 460;
    const i = xy.reduce((best, c, k) => (Math.abs(c[0] - x) < Math.abs(xy[best][0] - x) ? k : best), 0);
    cursor.setAttribute("x1", xy[i][0]);
    cursor.setAttribute("x2", xy[i][0]);
    cursor.setAttribute("visibility", "visible");
    show(i);
  });
  root.addEventListener("pointerleave", () => { cursor.setAttribute("visibility", "hidden"); show(rows.length - 1); });
  return h("figure", null, h("figcaption", null, h("b", null, METRICS[key]), read), root);
}

function details(p) {
  const keys = Object.keys(METRICS).filter((k) => seriesOf(p, k).length);
  const rows = [["ID", p.id], ["상태", STATUS[p.status]], ["캠페인", p.campaign], ["종류", p.type], ["출처", p.source], ["만든 때", when(p.created_at)], ["예약", when(p.scheduled_at)],
    ["승인", p.approval && `${p.approval.by}, ${when(p.approval.at)}`], ["게시", p.result && when(p.result.published_at)], ["게시물 ID", p.result?.media_id], ["AI 생성 표시", p.ai_generated ? "예" : "아니요"],
    ...Object.entries(p.options).map(([k, v]) => [`옵션 ${k}`, String(v)])].filter(([, v]) => v);
  ask({ title: "자세히", body: [h("dl", { class: "facts" }, rows.map(([k, v]) => [h("dt", null, k), h("dd", null, v)])),
    keys.length > 0 && [h("h3", null, "지표 추이"), keys.map((k) => chart(p, k)),
      h("div", { class: "scroll", tabindex: "0" }, h("table", null, h("thead", null, h("tr", null, h("th", null, "시각"), keys.map((k) => h("th", null, METRICS[k])))),
        h("tbody", null, p.metrics.series.slice(-30).reverse().map((s) => h("tr", null, h("td", null, when(s.at)), keys.map((k) => h("td", null, Number.isFinite(s[k]) ? num(s[k]) : "")))))))],
    h("h3", null, "기록"), h("ol", { class: "history" }, [...(p.history || [])].reverse().map((x) => h("li", null, h("time", null, when(x.at)), h("b", null, STATUS[x.status] ?? x.status), h("span", null, x.note))))] });
}

// ------------------------------------------------------------ 패널

const badge = (p) => h("span", { class: "badge" }, STATUS[p.status] ?? p.status);

function panelHead(p) {
  const box = h("input", { type: "checkbox", data: { act: "select" }, "aria-label": `${labelOf(p.channel)} ${headline(p)} 선택`, onchange: (e) => { S.selected[e.target.checked ? "add" : "delete"](p.id); drawBulk(); } });
  box.checked = S.selected.has(p.id);
  const time = p.result?.published_at ? `${when(p.result.published_at)} 게시` : p.scheduled_at ? `${when(p.scheduled_at)} 예약` : "예약 없음";
  return h("header", null, h("label", { class: "pick" }, box), h("div", { class: "names" }, h("h2", null, labelOf(p.channel)), h("p", null, `${appOf(p.app).name} · ${p.campaign}`)),
    h("div", { class: "right" }, badge(p), h("time", { class: p.overdue ? "late" : "" }, p.overdue ? `${time} (지남)` : time)));
}

function panelFoot(p) {
  const showError = p.error && ["failed", "needs_check"].includes(p.status);
  const waiting = p.status === "publishing" && !p.stuck;
  return h("footer", null,
    showError && h("p", { class: "reason" }, p.error.message),
    p.job_error && h("p", { class: "reason" }, `게시하지 못함: ${p.job_error}`),
    p.stuck && h("p", { class: "reason" }, "30분 넘게 게시 중입니다. 게시하던 프로그램이 멈춘 것 같습니다."),
    p.problems.length > 0 && h("ul", { class: "problems", "aria-label": "고칠 점" }, p.problems.map((m) => h("li", null, m))),
    !p.rendered_exact && h("p", { class: "hint" }, "채널의 본문 조립 함수가 없어 본문, 링크, 태그를 이어서 보여줍니다."),
    omitted(p).map((m) => h("p", { class: "hint" }, m)),
    waiting && h("p", { class: "busy", role: "status" }, "게시하는 중입니다. 끝나면 자동으로 바뀝니다."),
    metricRow(p),
    h("div", { class: "actions" }, p.actions.map((a) => {
      const [label, tone, run] = ACTIONS[a];
      return h("button", { type: "button", class: tone, data: { act: a }, onclick: async (e) => { const b = e.currentTarget; b.disabled = true; try { await run(p); } finally { b.disabled = false; } } }, label);
    }),
    p.manual && h("button", { type: "button", data: { act: "copy" }, onclick: () => copy(p.rendered, "본문을 복사했습니다") }, "본문 복사"),
    p.result?.permalink && h("span", { class: "open" }, anchor(p.result.permalink, "게시물 열기")),
    h("button", { type: "button", class: "quiet", data: { act: "details" }, onclick: () => details(p) }, "자세히")));
}

const previewSig = (p) => JSON.stringify([p.content_key, p.rendered, p.media, p.options, p.app, p.scheduled_at, p.result?.published_at]);

const fit = new ResizeObserver((entries) => {
  for (const { target } of entries) target.parentElement?.style.setProperty("grid-row-end", `span ${Math.ceil((target.offsetHeight + 16) / 8)}`);
});

const playing = (root) => [...root.querySelectorAll("video")].some((v) => !v.paused && !v.ended);

// 바뀐 부분만 교체한다. 재생 중인 영상이 있으면 그 패널은 통째로 미룬다 (화면과 content_key 가 어긋나지 않게)
function drawPanel(p) {
  const sig = JSON.stringify(p);
  const look = previewSig(p);
  let it = S.panels.get(p.id);
  if (!it) {
    const inner = h("div", { class: "inner" });
    it = { el: h("article", { class: "panel", data: { id: p.id }, tabindex: "-1", "aria-label": `${labelOf(p.channel)} ${headline(p)}` }, inner), inner };
    fit.observe(inner);
    S.panels.set(p.id, it);
  }
  if (it.sig === sig || (it.look !== look && it.look && playing(it.el))) return it.el;
  const focused = it.el.contains(document.activeElement) ? document.activeElement.dataset.act : null;
  const body = it.look === look ? it.body : preview(p, { app: appOf(p.app), when: when(p.result?.published_at || p.scheduled_at) || "게시 전" });
  const [head, foot] = [panelHead(p), panelFoot(p)];
  if (it.look === look) { it.head.replaceWith(head); it.foot.replaceWith(foot); } else it.inner.replaceChildren(head, body, foot);
  it.el.dataset.status = p.status;
  Object.assign(it, { sig, look, head, body, foot, post: p });
  if (focused) (it.el.querySelector(`[data-act="${focused}"]`) ?? it.el).focus({ preventScroll: true });
  return it.el;
}

function place(grid, els) {
  const active = document.activeElement;
  let cursor = grid.firstElementChild;
  for (const el of els) {
    if (cursor === el) { cursor = cursor.nextElementSibling; continue; }
    const tracks = [...el.querySelectorAll(".track")];
    grid.insertBefore(el, cursor);
    tracks.forEach((t) => { t.scrollLeft = Number(t.dataset.at || 0) * t.clientWidth; });
  }
  const keep = new Set(els);
  [...grid.children].filter((c) => !keep.has(c)).forEach((c) => c.remove());
  if (active !== document.activeElement && grid.contains(active)) active.focus({ preventScroll: true });
}

// 영상 재생 때문에 미뤄 둔 변경이 있으면 반영한다
function settle() {
  if (S.deferred) drawGrid(false);
}

function drawGrid(force) {
  const grid = $("grid");
  const ids = new Set(S.data.posts.map((p) => p.id));
  for (const [id, it] of S.panels) if (!ids.has(id)) { fit.unobserve(it.inner); it.el.remove(); S.panels.delete(id); }
  const rows = visiblePosts();
  const shown = rows.slice(0, S.limit);
  const els = shown.map(drawPanel);
  const ok = new Set(shown.map((p) => p.id));
  [...S.selected].filter((id) => !ok.has(id)).forEach((id) => S.selected.delete(id));  // 보이지 않는 것은 일괄 작업에서 뺀다
  S.deferred = !force && playing(grid);  // 재생 중에는 순서를 옮기지 않는다
  if (!S.deferred) place(grid, els);
  $("more").hidden = rows.length <= S.limit;
  $("more").textContent = `더 보기 (${rows.length - shown.length}건)`;
  const empty = $("empty");
  empty.hidden = rows.length > 0;
  if (!rows.length) {
    empty.replaceChildren(...(S.data.posts.length
      ? [h("p", null, "조건에 맞는 홍보물이 없습니다."), h("button", { type: "button", onclick: resetFilter }, "필터 지우기")]
      : [h("p", null, "아직 홍보물이 없습니다."), h("p", null, "정의 파일로 초안을 만들면 여기에 미리보기가 나타납니다."), h("code", null, "python tools/marketing/hub create 파일.yaml")]));
  }
  drawBulk();
}

// ------------------------------------------------------------ 필터와 선택

function options(sel, rows, value, all) {
  const list = value && !rows.some(([v]) => v === value) ? [...rows, [value, value]] : rows;
  const sig = JSON.stringify(list);
  if (sel.dataset.sig !== sig) { sel.replaceChildren(h("option", { value: "" }, all), ...list.map(([v, l]) => h("option", { value: v }, l))); sel.dataset.sig = sig; }
  sel.value = value;
}

function drawFilters() {
  const f = S.filter;
  const uniq = (k) => [...new Set(S.data.posts.map((p) => p[k]))];
  const named = (ids, name) => ids.map((i) => [i, name(i)]).sort((a, b) => a[1].localeCompare(b[1], "ko"));
  options($("f-app"), named(uniq("app"), (i) => appOf(i).name), f.app, "전체");
  options($("f-channel"), named(uniq("channel"), labelOf), f.channel, "전체");
  options($("f-campaign"), named(uniq("campaign"), (i) => i), f.campaign, "전체");
  $("f-sort").value = f.sort;
  if (document.activeElement !== $("f-q")) $("f-q").value = f.q;
  $("f-reset").disabled = !["status", "app", "channel", "campaign", "q"].some((k) => f[k]);
  const pool = S.data.posts.filter((p) => matches(p, f, true));
  const focused = document.activeElement?.dataset?.status;
  const inCounts = $("counts").contains(document.activeElement);
  $("counts").replaceChildren(...[["", "전체", pool.length], ...ORDER.map((s) => [s, STATUS[s], pool.filter((p) => p.status === s).length])]
    .filter(([s, , n]) => !s || n || f.status === s || ["needs_check", "failed", "pending"].includes(s))
    .map(([s, l, n]) => h("button", { type: "button", data: { status: s, n: n ? "some" : "0" }, "aria-pressed": String(f.status === s), onclick: () => setFilter({ status: f.status === s ? "" : s }) }, h("b", null, num(n)), h("span", null, l))));
  if (inCounts) $("counts").querySelector(`[data-status="${focused}"]`)?.focus();
}

function setFilter(part) {
  S.filter = { ...S.filter, ...part };
  S.limit = PAGE;
  saveHash();
  render(true);
}

const resetFilter = () => { $("f-q").value = ""; setFilter({ ...EMPTY_FILTER, sort: S.filter.sort }); };

function drawBulk() {
  const picked = [...S.selected].map((id) => S.panels.get(id)?.post).filter(Boolean);
  const bar = $("bulk");
  bar.hidden = !picked.length || S.view !== "posts";
  if (bar.hidden) return;
  const can = (a) => picked.filter((p) => p.actions.includes(a));
  const btn = (a, label) => h("button", { type: "button", class: "primary", disabled: !can(a).length, onclick: () => bulk(a, label, can(a)) }, `${label} ${can(a).length}건`);
  bar.replaceChildren(h("b", null, `${picked.length}건 선택`), btn("submit", "승인 요청"), btn("approve", "승인"),
    h("button", { type: "button", onclick: () => { S.selected.clear(); syncChecks(); } }, "선택 해제"));
}

function syncChecks() {
  for (const [id, it] of S.panels) it.head.querySelector("input").checked = S.selected.has(id);
  drawBulk();
}

function bulk(action, label, posts) {
  const late = posts.filter((p) => p.overdue);
  ask({ title: `${posts.length}건 ${label}`, ok: label,
    body: [h("ul", { class: "pick-list" }, posts.map((p) => h("li", null, h("b", null, labelOf(p.channel)), ` ${headline(p)}`))),
      action === "approve" && late.length > 0 && h("p", { class: "warn" }, `${late.length}건은 예약 시각이 지나 있어 승인하면 다음 예약 실행 때 바로 공개될 수 있습니다.`)],
    submit: async () => {
      let r;
      try { r = await call("/api/bulk", { action, items: posts.map((p) => ({ id: p.id, content_key: p.content_key })) }); } finally { await refresh(); }
      const bad = r.results.filter((x) => !x.ok);
      r.results.filter((x) => x.ok).forEach((x) => S.selected.delete(x.id));
      syncChecks();
      if (!bad.length) { toast(`${posts.length}건 ${label} 완료`); return; }
      const named = new Map(posts.map((p) => [p.id, labelOf(p.channel)]));
      throw new Error(`${r.results.length - bad.length}건 완료, ${bad.length}건 실패. ${bad.map((x) => `${named.get(x.id)}: ${x.error}`).join(" / ")}`);
    } });
}

// ------------------------------------------------------------ 일정

function openPost(id) {
  S.filter = { ...EMPTY_FILTER, sort: S.filter.sort };
  S.limit = Infinity;
  show("posts");
  const el = S.panels.get(id)?.el;
  el?.scrollIntoView({ block: "center" });
  el?.focus({ preventScroll: true });
}

function scheduleItem(p) {
  const m = p.media.find((x) => x.kind === "image" && x.url);
  return h("li", { data: { status: p.status } }, h("button", { type: "button", class: "slot", onclick: () => openPost(p.id) }, h("time", null, p.overdue ? when(p.scheduled_at) : fmtHour.format(new Date(p.scheduled_at))),
    h("span", { class: "thumb" }, m ? h("img", { src: m.url, alt: "", loading: "lazy" }) : p.media.length ? "영상" : "글"),
    h("span", { class: "slot-text" }, h("b", null, `${labelOf(p.channel)} · ${appOf(p.app).name}`), h("span", null, headline(p))), badge(p)));
}

function drawSchedule() {
  const root = $("view-schedule");
  const rows = S.data.posts.filter((p) => p.scheduled_at && p.status !== "deleted").sort(SORTS.scheduled);
  const late = rows.filter((p) => p.overdue);
  const days = Map.groupBy(rows.filter((p) => !p.overdue), (p) => fmtDay.format(new Date(p.scheduled_at)));
  const group = (title, list, cls = "") => h("section", { class: `day ${cls}` }, h("h2", null, title, h("small", null, `${list.length}건`)), h("ol", null, list.map(scheduleItem)));
  const loose = S.data.posts.filter((p) => p.status === "approved" && !p.scheduled_at).length;
  root.replaceChildren(h("p", { class: "lead" }, "승인된 홍보물만 예약 시각에 게시됩니다.", loose ? ` 승인됐지만 예약이 없는 홍보물이 ${loose}건 있고, 이 홍보물은 자동으로 게시되지 않습니다.` : ""),
    ...(late.length ? [group("예약 시각이 지났는데 게시되지 않음", late, "late-day")] : []),
    ...[...days].map(([d, list]) => group(d, list)),
    ...(rows.length ? [] : [h("div", { class: "empty" }, h("p", null, "예약된 홍보물이 없습니다."), h("p", null, "홍보물 화면에서 편집을 눌러 예약 시각을 정하세요."))]));
}

// ------------------------------------------------------------ 채널

async function probe(c, kind) {
  const key = `${c.id}/${kind}`;
  S.checks.set(key, { busy: true });
  drawChannels();
  try { S.checks.set(key, await call(`/api/channels/${c.id}/${kind}`, {})); } catch (e) { S.checks.set(key, { error: e.message }); }
  drawChannels();
}

async function probeAllTokens() {
  const list = S.data.channels.filter((c) => c.ready && c.can_token && !S.checks.get(`${c.id}/token`)?.busy);
  await Promise.all(list.map((c) => probe(c, "token")));
}

// 값은 서버에서 오지 않는다. 비워 두면 그대로 두고, 적은 것만 바뀐다
function askEnv(title, rows, after) {
  const items = rows.filter((k) => k.editable).map((k) => {
    const input = h("input", { type: k.secret ? "password" : "text", name: k.name, autocomplete: k.secret ? "new-password" : "off", autocapitalize: "off",
      spellcheck: "false", maxlength: "4096", "data-1p-ignore": true, "data-lpignore": "true", placeholder: k.set ? "설정됨. 바꿀 때만 입력" : k.has_default ? "비우면 기본값" : "" });
    const wipe = k.set && h("input", { type: "checkbox", onchange: () => { input.disabled = wipe.checked; if (wipe.checked) input.value = ""; } });
    return { k, input, wipe, el: h("div", { class: "secret" }, field(`${k.name}${k.role === "issued" ? " (로그인하면 자동 저장)" : k.required || k.role ? "" : " (선택)"}`, input, k.help), wipe && h("label", { class: "wipe" }, wipe, "저장된 값 지우기")) };
  });
  const main = items.filter((i) => i.k.set || i.k.role === "app" || (i.k.required && i.k.role !== "issued"));
  const rest = items.filter((i) => !main.includes(i));
  const outside = rows.filter((k) => k.outside);
  const clear = () => items.filter((i) => i.wipe && i.wipe.checked).map((i) => i.k.name);
  const values = () => Object.fromEntries(items.filter((i) => i.input.value.trim()).map((i) => [i.k.name, i.input.value.trim()]));
  ask({ title, ok: "저장", dirty: () => clear().length > 0 || Object.keys(values()).length > 0,
    submit: async () => {
      const body = { values: values(), clear: clear() };
      if (!body.clear.length && !Object.keys(body.values).length) throw new Error("바꿀 값을 입력하세요");
      await call("/api/env", body);
      for (const i of items) i.input.value = "";
      S.checks.clear();
      await refresh();
      toast("저장했습니다");
      after?.();
    },
    body: [h("p", { class: "mute" }, S.data.demo ? "데모라서 임시 파일에 저장되고 종료하면 지워집니다. 실제 토큰은 넣지 마세요." : "이 컴퓨터의 .env 파일에만 저장됩니다. 저장한 값은 다시 볼 수 없습니다."),
      rows.some((k) => k.role === "app") && h("p", null, "앱 정보를 저장한 뒤 로그인으로 발급을 누르면 토큰이 자동으로 저장됩니다."),
      outside.length > 0 && h("p", { class: "reason" }, `실행 환경변수로 들어온 값은 여기서 바꿀 수 없습니다: ${outside.map((k) => k.name).join(", ")}`),
      (main.length ? main : rest).map((i) => i.el), main.length > 0 && rest.length > 0 && h("details", null, h("summary", null, `그 밖의 항목 ${rest.length}개`), h("div", { class: "more-fields" }, rest.map((i) => i.el)))] });
}

const editToken = (c) => askEnv(`${c.label} 토큰`, c.env.filter((k) => !k.shared), () => {
  const now = channelOf(c.id);
  if (now?.ready && now.can_check) probe(now, "check");   // 저장한 값이 맞는지 바로 확인한다
});

async function renew(c) {
  S.checks.set(`${c.id}/refresh`, { busy: true });
  drawChannels();
  try { await call(`/api/channels/${c.id}/refresh`, {}); toast(`${c.label}: 토큰을 갱신했습니다`); } catch (e) { toast(`${c.label}: ${e.message}`, true); }
  S.checks.delete(`${c.id}/refresh`);
  await refresh();
  const now = channelOf(c.id);
  if (now?.ready && now.can_token) await probe(now, "token"); else drawChannels();
}

async function signIn(c) {
  try { await call(`/api/channels/${c.id}/login`, {}); toast(`${c.label} 로그인 화면을 새 탭으로 엽니다`); } catch (e) { toast(e.message, true); }
  await refresh();
}

const disconnect = (c) => ask({ title: `${c.label} 연결 해제`, ok: "저장된 값 지우기", tone: "danger",
  body: [h("p", null, `.env 에서 ${c.label} 전용 값을 모두 지웁니다. 지운 값은 되살릴 수 없습니다.`), h("p", null, "이미 발급된 토큰은 만료될 때까지 유효합니다. 유출이 걱정되면 발급한 사이트에서도 폐기하세요.")],
  submit: async () => { await call(`/api/channels/${c.id}/disconnect`, {}); S.checks.clear(); await refresh(); toast(`${c.label}: 저장된 값을 지웠습니다`); } });

function loginResult(c) {
  const l = c.login;
  if (!l || !(l.running || l.error || l.result)) return null;
  const r = l.result;
  const note = r && [r.warning, r.note, r.next].filter(Boolean).join(". ");
  return [h("p", { class: l.error || r?.warning ? "reason" : "fine", role: "status" }, l.running ? "로그인을 기다리는 중입니다. 탭이 열리지 않으면 어드민을 실행한 터미널에 나온 주소를 여세요. 5분이 지나면 취소됩니다."
    : l.error ? `로그인 실패: ${l.error}` : `로그인 완료. 토큰을 저장했습니다. ${note}`),
  !l.running && r?.boards?.length > 0 && h("ul", { class: "pick-list" }, r.boards.map((b) => h("li", null, h("b", null, b.name), " ", h("code", null, b.id))))];
}

function probeResult(c) {
  const chk = S.checks.get(`${c.id}/check`);
  const tok = S.checks.get(`${c.id}/token`);
  const dday = (d) => (d < 0 ? `만료됨 (${-d}일 지남)` : `만료 D-${d}`);
  return [
    loginResult(c),
    chk && h("p", { class: chk.error ? "reason" : "fine", role: "status" }, chk.busy ? "연결 확인 중" : chk.error ? `연결 실패: ${chk.error}` : `연결됨. ${Object.entries(chk.account).map(([k, v]) => `${k}: ${v}`).join(", ")}`),
    tok && h("p", { class: tok.error || (tok.days !== null && tok.days <= 7 && !tok.busy) ? "reason" : "fine", role: "status" }, tok.busy ? "토큰 확인 중" : tok.error ? `토큰 확인 실패: ${tok.error}`
      : [tok.expires_at ? `${dday(tok.days)} (${when(tok.expires_at)})` : "만료 시각 없음", tok.note, tok.refreshable ? "자동 갱신 가능" : ""].filter(Boolean).join(". ")),
  ];
}

function channelRow(c) {
  const open = S.openChannels.has(c.id);
  const busy = (k) => S.checks.get(`${c.id}/${k}`)?.busy;
  const posts = S.data.posts.filter((p) => p.channel === c.id).length;
  const stateText = c.manual ? "직접 게시" : c.ready ? "준비됨" : `설정 ${c.missing.length}개 빠짐`;
  return h("section", { class: "channel", data: { ready: c.manual ? "manual" : String(c.ready) } },
    h("div", { class: "channel-head" }, h("h3", null, c.label), h("span", { class: "ready" }, stateText),
      h("span", { class: "missing" }, c.missing.map((m) => h("code", null, m))),
      h("div", { class: "row" },
        c.can_check && h("button", { type: "button", data: { act: `${c.id}/check` }, disabled: !c.ready || busy("check"), onclick: () => probe(c, "check") }, "연결 확인"),
        c.can_token && h("button", { type: "button", data: { act: `${c.id}/token` }, disabled: !c.ready || busy("token"), onclick: () => probe(c, "token") }, "토큰 만료 확인"),
        c.can_refresh && h("button", { type: "button", data: { act: `${c.id}/refresh` }, disabled: !c.ready || busy("refresh"), onclick: () => renew(c) }, busy("refresh") ? "갱신 중" : "토큰 갱신"),
        c.login && h("button", { type: "button", data: { act: `${c.id}/login` }, disabled: c.login.needs.length > 0 || c.login.running, title: c.login.needs.length ? `먼저 토큰 입력에서 ${c.login.needs.join(", ")} 를 넣으세요` : null, onclick: () => signIn(c) }, c.login.running ? "로그인 대기 중" : "로그인으로 발급"),
        !c.manual && h("button", { type: "button", class: c.ready ? null : "primary", data: { act: `${c.id}/edit` }, onclick: () => editToken(c) }, "토큰 입력"),
        !c.manual && c.env.some((k) => k.set && k.editable && !k.shared) && h("button", { type: "button", data: { act: `${c.id}/disconnect` }, onclick: () => disconnect(c) }, "연결 해제"),
        h("button", { type: "button", data: { act: `${c.id}/open` }, "aria-expanded": String(open), onclick: () => { S.openChannels[open ? "delete" : "add"](c.id); drawChannels(); } }, open ? "접기" : c.manual ? "게시 방법" : "설정 방법"))),
    probeResult(c),
    open && h("div", { class: "setup" },
      c.env.length > 0 && h("div", null, h("h4", null, "환경변수"), h("ul", { class: "env" }, c.env.map((k) => h("li", null, h("code", null, `${k.name}=`),
        h("span", { class: k.set ? "set" : k.required && !k.has_default ? "unset" : "opt" }, k.set ? "설정됨" : k.has_default ? "기본값 사용" : k.required ? "없음" : "선택"),
        h("button", { type: "button", "aria-label": `${k.name}= 복사`, onclick: () => copy(`${k.name}=`, `${k.name}= 를 복사했습니다`) }, "복사"), h("p", null, k.help)))),
      c.missing.length > 1 && h("button", { type: "button", onclick: () => copy(c.missing.map((m) => `${m}=`).join("\n"), "빠진 키를 모두 복사했습니다") }, "빠진 키 모두 복사")),
      h("div", null, c.setup_steps.length > 0 && [h("h4", null, "순서"), h("ol", { class: "steps" }, c.setup_steps.map((s) => h("li", null, s)))],
        c.setup_url && h("p", null, anchor(c.setup_url, c.manual ? "글쓰기 페이지 열기" : "발급 페이지 열기")), h("p", { class: "mute" }, `글자 한도 ${num(c.text_max)}자 · 가능한 종류 ${c.types.join(", ")} · 홍보물 ${posts}건`))));
}

function drawChannels() {
  const root = $("view-channels");
  const act = root.contains(document.activeElement) ? document.activeElement.dataset.act : null;
  const auto = S.data.channels.filter((c) => !c.manual);
  const manual = S.data.channels.filter((c) => c.manual);
  const block = (title, list, lead) => (list.length ? [h("h2", null, title), h("p", { class: "lead" }, lead), h("div", { class: "channels" }, list.map(channelRow))] : []);
  const nodes = [...block("자동 게시 채널", auto, `${auto.length}개 중 ${auto.filter((c) => c.ready).length}개가 준비됐습니다. 토큰 입력을 눌러 값을 넣으면 바로 쓸 수 있습니다. 저장된 값은 화면에 표시되지 않습니다.`),
    ...block("직접 게시 채널", manual, "공개 API 가 없어 패키지를 만든 뒤 사람이 올립니다.")];
  if (nodes.length) nodes.unshift(
    !S.data.env_file.private && h("p", { class: "reason", role: "alert" }, "이 컴퓨터의 다른 사용자도 .env 파일을 읽을 수 있습니다. 여기서 값을 한 번 저장하거나 터미널에서 chmod 600 .env 를 실행하면 나만 읽을 수 있게 바뀝니다."),
    h("div", { class: "row token-tools" }, h("button", { type: "button", data: { act: "all/token" }, disabled: !auto.some((c) => c.ready && c.can_token), onclick: probeAllTokens }, "모든 토큰 만료 확인")));
  nodes.push(h("h2", null, "공용 설정"), h("div", { class: "channels" }, S.data.shared.map((g, i) => {
    const set = g.env.filter((k) => k.set).length;
    return h("section", { class: "channel", data: { ready: set === g.env.length ? "true" : "manual" } }, h("div", { class: "shared-head" }, h("h3", null, g.title), h("span", { class: "ready" }, `${g.env.length}개 중 ${set}개 설정됨`),
      h("button", { type: "button", data: { act: `shared/${i}` }, onclick: () => askEnv(g.title.split(" (")[0], g.env) }, "값 입력")));
  })));
  root.replaceChildren(...(nodes.length ? nodes.filter(Boolean) : [h("div", { class: "empty" }, h("p", null, "등록된 채널이 없습니다."), h("p", null, "channels/ 폴더에 채널 모듈이 추가되면 서버를 다시 시작하세요."))]));
  if (act) root.querySelector(`[data-act="${CSS.escape(act)}"]`)?.focus({ preventScroll: true });
}

// ------------------------------------------------------------ 화면 전환과 시작

const VIEWS = { posts: (force) => { drawFilters(); drawGrid(force); }, schedule: drawSchedule, channels: drawChannels };

function render(force) {
  if (!S.data) return;
  $("demo").hidden = !S.data.demo;
  document.title = `${S.data.demo ? "[데모] " : ""}홍보물 모니터`;
  for (const v of Object.keys(VIEWS)) $(`view-${v}`).hidden = v !== S.view;
  for (const b of document.querySelectorAll("[data-view]")) b.setAttribute("aria-current", b.dataset.view === S.view ? "page" : "false");
  $("bulk").hidden = S.view !== "posts" || !S.selected.size;
  VIEWS[S.view](force);
}

function saveHash() {
  const q = new URLSearchParams([["view", S.view], ...Object.entries(S.filter).filter(([k, v]) => v && v !== EMPTY_FILTER[k])]);
  history.replaceState(null, "", `#${q}`);
}

function readHash() {
  const q = new URLSearchParams(location.hash.slice(1));
  const key = q.get("key");
  if (key) sessionStorage.setItem("admin-key", key);
  S.view = Object.hasOwn(VIEWS, q.get("view")) ? q.get("view") : "posts";
  S.filter = Object.fromEntries(Object.entries(EMPTY_FILTER).map(([k, d]) => [k, q.get(k) ?? d]));
  if (key) saveHash();   // 키를 주소창과 방문 기록에 남기지 않는다
}

function show(view) {
  S.view = view;
  saveHash();
  render(true);
}

function setSize(v) {
  $("grid").style.setProperty("--size", `${v}px`);
  localStorage.setItem("panel-size", v);
}

function start() {
  readHash();
  for (const b of document.querySelectorAll("[data-view]")) b.addEventListener("click", () => { show(b.dataset.view); scrollTo(0, 0); });
  for (const k of ["app", "channel", "campaign", "sort"]) $(`f-${k}`).addEventListener("change", (e) => setFilter({ [k]: e.target.value }));
  let typing;
  $("f-q").addEventListener("input", (e) => { clearTimeout(typing); typing = setTimeout(() => setFilter({ q: e.target.value.trim() }), 150); });
  $("f-reset").addEventListener("click", resetFilter);
  $("f-size").value = localStorage.getItem("panel-size") ?? 310;
  setSize($("f-size").value);
  $("f-size").addEventListener("input", (e) => setSize(e.target.value));
  $("more").addEventListener("click", () => { S.limit += PAGE; render(true); });
  $("select-all").addEventListener("click", () => { visiblePosts().slice(0, S.limit).forEach((p) => S.selected.add(p.id)); syncChecks(); });
  addEventListener("hashchange", () => { readHash(); render(true); refresh(); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  $(`view-${S.view}`).hidden = false;
  if (S.view === "posts") { $("empty").hidden = false; $("empty").textContent = "불러오는 중"; }
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, POLL_MS);
}

start();
