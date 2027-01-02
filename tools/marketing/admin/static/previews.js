// 채널별 미리보기. 글은 모두 텍스트 노드로만 넣는다 (innerHTML 을 쓰지 않는다).

// ------------------------------------------------------------ DOM 도우미 (app.js 도 쓴다)

export function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props ?? {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "data") Object.assign(el.dataset, v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
  return el;
}

export function webUrl(s) {
  try {
    const u = new URL(s);
    return u.protocol === "http:" || u.protocol === "https:" ? u : null;
  } catch { return null; }
}

export function anchor(url, ...kids) {
  const u = webUrl(url);
  return u ? h("a", { href: u.href, target: "_blank", rel: "noopener noreferrer" }, ...kids) : h("span", null, ...kids);
}

// ------------------------------------------------------------ 글

const TOKEN = /(https?:\/\/[^\s<>"')\]]+)|([#@][\p{L}\p{N}_.]*[\p{L}\p{N}_])/gu;

function rich(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    const glued = m[2] && m.index > 0 && /[\p{L}\p{N}_&/]/u.test(text[m.index - 1]);
    if (glued) continue;
    out.push(text.slice(last, m.index), m[1] ? anchor(m[1], m[1].replace(/^https?:\/\//, "")) : h("span", { class: "tag" }, m[2]));
    last = m.index + m[0].length;
  }
  return [...out, text.slice(last)];
}

const clampWatch = new ResizeObserver((entries) => {
  for (const { target } of entries) {
    const btn = target.nextElementSibling;
    if (btn && target.classList.contains("clamped")) btn.hidden = target.scrollHeight <= target.clientHeight + 2;
  }
});

// 실제 앱처럼 몇 줄만 보이고 나머지는 펼친다
function clamp(body, lines) {
  body.classList.add("clamped");
  body.style.setProperty("--lines", lines);
  const btn = h("button", { type: "button", class: "unfold", hidden: true, "aria-expanded": "false", onclick: () => {
    const open = body.classList.toggle("clamped") === false;
    btn.textContent = open ? "접기" : "더 보기";
    btn.setAttribute("aria-expanded", String(open));
  } }, "더 보기");
  clampWatch.observe(body);
  return [body, btn];
}

const text = (s, lines = 8, cls = "") => (s.trim() ? clamp(h("div", { class: `text ${cls}` }, ...rich(s.trim())), lines) : []);

const INLINE = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(!?\[[^\]\n]*\]\(https?:\/\/[^)\s]+\))/g;

function inline(s) {
  const out = [];
  let last = 0;
  for (const m of s.matchAll(INLINE)) {
    out.push(...rich(s.slice(last, m.index)));
    if (m[1]) out.push(h("code", null, m[1].slice(1, -1)));
    else if (m[2]) out.push(h("strong", null, m[2].slice(2, -2)));
    else {
      const [, label, url] = m[3].match(/\[([^\]]*)\]\(([^)]+)\)/);
      out.push(anchor(url, label || url));
    }
    last = m.index + m[0].length;
  }
  return [...out, ...rich(s.slice(last))];
}

// 마크다운 일부 (제목, 목록, 인용, 코드, 굵게, 링크). 나머지는 글자 그대로 둔다
function markdown(src) {
  const nodes = [];
  const parts = src.replace(/\r/g, "").split(/^```.*$/m);
  parts.forEach((part, i) => {
    if (i % 2) { nodes.push(h("pre", { tabindex: "0" }, h("code", null, part.trim()))); return; }
    for (const block of part.split(/\n{2,}/).map((b) => b.trim()).filter(Boolean)) {
      const head = block.match(/^#{1,6}\s+(.+?)(?:\n([\s\S]*))?$/);
      const lines = block.split("\n");
      if (head) {
        nodes.push(h("p", { class: "md-h" }, ...inline(head[1])));
        if (head[2]) nodes.push(...markdown(head[2]));
      } else if (lines.every((l) => /^\s*([-*]|\d+\.)\s+/.test(l))) {
        nodes.push(h(/^\s*\d/.test(block) ? "ol" : "ul", null, lines.map((l) => h("li", null, ...inline(l.replace(/^\s*([-*]|\d+\.)\s+/, ""))))));
      } else if (lines.every((l) => l.startsWith(">"))) {
        nodes.push(h("blockquote", null, ...inline(lines.map((l) => l.replace(/^>\s?/, "")).join("\n"))));
      } else nodes.push(h("p", null, ...inline(block)));
    }
  });
  return nodes;
}

const article = (s, lines) => (s.trim() ? clamp(h("div", { class: "text md" }, ...markdown(s.trim())), lines) : []);

// 제목을 따로 보여주는 채널에서 본문 첫 줄의 같은 제목은 뺀다
function bodyOf(p) {
  const s = p.rendered.trimStart();
  const t = (p.title || "").trim();
  const first = s.split("\n", 1)[0].replace(/^#+\s*/, "").replace(/\*\*/g, "").trim();
  return t && first === t ? s.slice(s.split("\n", 1)[0].length) : s;
}

const tagName = (t) => `#${String(t).replace(/^#/, "")}`;
const tagRow = (p) => {
  const extra = (p.tags || []).map(tagName).filter((t) => !p.rendered.includes(t));
  return extra.length ? h("p", { class: "tags" }, extra.map((t) => h("span", { class: "tag" }, t))) : null;
};

// ------------------------------------------------------------ 미디어

const videoWatch = new IntersectionObserver((entries) => {
  for (const { target, isIntersecting } of entries) {
    if (!isIntersecting || target.src) continue;
    target.preload = "metadata";
    target.src = `${target.dataset.src}#t=0.1`;
    videoWatch.unobserve(target);
  }
}, { rootMargin: "400px" });

const between = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

function gone(label, url) {
  return h("div", { class: "gone" }, h("span", null, label), url && anchor(url, "원본 열기"));
}

// lo~hi: 그 채널이 허용하는 가로/세로 비율. 벗어나면 가운데를 자른다
function frame(m, { lo = 0.4, hi = 3, fallback = 1, alt = "", ratio = 0 } = {}) {
  const box = h("div", { class: "frame" });
  const shape = (w, hgt) => { box.style.aspectRatio = String(ratio || between(w / hgt, lo, hi)); };
  shape(...(m.size ?? [fallback, 1]));
  if (!m.url) { box.append(gone(m.missing ? "미디어 파일이 없음" : "미리볼 수 없는 주소")); return box; }
  const onerror = () => box.replaceChildren(gone("미디어를 불러오지 못함", m.external ? m.url : null));
  if (m.kind === "video") {
    const v = h("video", { controls: true, playsinline: true, preload: "none", "aria-label": alt || "영상", onerror, data: { src: m.url } });
    v.addEventListener("loadedmetadata", () => v.videoWidth && shape(v.videoWidth, v.videoHeight));
    videoWatch.observe(v);
    box.append(v);
  } else {
    const img = h("img", { src: m.url, alt, loading: "lazy", decoding: "async", draggable: "false", referrerpolicy: "no-referrer", onerror });
    if (!m.size) img.addEventListener("load", () => shape(img.naturalWidth, img.naturalHeight));
    box.append(img);
  }
  return box;
}

const altOf = (p, i) => `${p.title || p.app} 소재 ${i + 1}/${p.media.length}`;

// 한 장씩 넘기기. 첫 장의 비율로 통일한다
function carousel(p, opt = {}) {
  const n = p.media.length;
  if (!n) return null;
  const size = p.media[0].size ?? [opt.fallback ?? 0.8, 1];
  const ratio = opt.ratio || (n > 1 ? between(size[0] / size[1], opt.lo ?? 0.4, opt.hi ?? 3) : 0);
  if (n === 1) return frame(p.media[0], { ...opt, alt: altOf(p, 0) });
  const count = h("span", { class: "count", "aria-live": "polite" }, `1/${n}`);
  const dots = h("div", { class: "dots", "aria-hidden": "true" }, p.media.map((_, i) => h("i", { class: i ? "" : "on" })));
  const track = h("div", { class: "track" }, p.media.map((m, i) => frame(m, { ...opt, ratio, alt: altOf(p, i) })));
  const at = () => Math.round(track.scrollLeft / (track.clientWidth || 1));
  const go = (d) => {
    const i = between(Number(track.dataset.at || 0) + d, 0, n - 1);
    track.dataset.at = i;
    track.scrollTo({ left: i * track.clientWidth });
    sync(i);
  };
  const prev = h("button", { type: "button", class: "nav prev", "aria-label": "이전 장", disabled: true, onclick: () => go(-1) }, "\u2039");
  const next = h("button", { type: "button", class: "nav next", "aria-label": "다음 장", onclick: () => go(1) }, "\u203a");
  const sync = (i) => {
    count.textContent = `${i + 1}/${n}`;
    [...dots.children].forEach((d, k) => d.classList.toggle("on", k === i));
    prev.disabled = i === 0;
    next.disabled = i === n - 1;
  };
  track.addEventListener("scrollend", () => { track.dataset.at = at(); sync(at()); });
  return h("div", { class: "carousel", role: "group", "aria-label": `이미지 ${n}장` }, track, prev, next, count, dots);
}

// 여러 장을 한 화면에 모아 보여주는 채널
function mosaic(p, { max = 4, lo = 0.56, hi = 2, fallback = 1 } = {}) {
  const n = p.media.length;
  if (!n) return null;
  if (n === 1) return frame(p.media[0], { lo, hi, fallback, alt: altOf(p, 0) });
  const shown = p.media.slice(0, max);
  return h("div", { class: `mosaic n${shown.length}` }, shown.map((m, i) => {
    const f = frame(m, { ratio: shown.length === 3 && i === 0 ? 0.5 : shown.length === 2 ? 0.88 : 1, alt: altOf(p, i) });
    if (i === max - 1 && n > max) f.append(h("span", { class: "plus" }, `+${n - max}`));
    return f;
  }));
}

const strip = (p) => (p.media.length > 1
  ? h("div", { class: "strip", tabindex: "0", role: "group", "aria-label": `이미지 ${p.media.length}장` }, p.media.map((m, i) => frame(m, { lo: 0.6, hi: 1.6, alt: altOf(p, i) })))
  : mosaic(p));

const stack = (p, from = 0) => p.media.slice(from).map((m, i) => frame(m, { alt: altOf(p, i + from) }));

// ------------------------------------------------------------ 공통 조각

function avatar(a) {
  const el = h("span", { class: "avatar", "aria-hidden": "true" }, [...a.name][0] ?? "?");
  const hex = /^#[0-9a-f]{6}$/i.test(a.color) ? a.color : "#65707b";
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  el.style.backgroundColor = hex;
  el.style.color = r * 0.299 + g * 0.587 + b * 0.114 > 150 ? "#1a1a1a" : "#ffffff";
  return el;
}

const who = (c, sub, ...rest) => h("div", { class: "who" }, avatar(c.app), h("div", { class: "who-text" }, h("b", null, c.app.name), h("small", null, sub)), ...rest);
const bar = (...names) => h("p", { class: "bar", "aria-hidden": "true" }, names.map((n) => h("span", null, n)));

// 본문이 아니라 별도 값으로 보내는 링크 (채널 모듈의 publish 와 같은 규칙)
const ATTACHED = { facebook: ["text"], threads: ["text"], linkedin: ["article"], pinterest: ["image", "carousel", "video"] };
const attached = (p) => Boolean(p.link) && (ATTACHED[p.channel] ?? []).includes(p.type);

// 미리보기 카드는 본문에 링크가 있거나 따로 첨부될 때만 생긴다. Bluesky 는 첨부를 보내지 않으면 카드가 없다
function linkCard(p, c) {
  const u = webUrl(p.link);
  const shown = u && !p.media.length && p.channel !== "bluesky" && (attached(p) || p.rendered.includes(p.link));
  return shown ? h("div", { class: "link-card" }, anchor(p.link, h("small", null, u.hostname), h("b", null, p.title || c.app.name))) : null;
}

const linkRow = (p, label) => {
  const u = webUrl(p.link);
  return u && attached(p) ? h("p", { class: "link-row" }, `${label} `, anchor(p.link, u.hostname + (u.pathname === "/" ? "" : u.pathname))) : null;
};

// 저장은 돼 있지만 이 채널에는 나가지 않는 값
const TAG_ROWS = new Set(["youtube", "devto", "medium", "producthunt", "naver_blog", "tistory", "brunch"]);
export function omitted(p) {
  const u = webUrl(p.link);
  const noLink = u && !attached(p) && !p.rendered.includes(p.link) && !p.rendered.includes(u.hostname);
  const lost = (p.tags || []).filter((t, i) => Object.hasOwn(TEMPLATES, p.channel) && !p.rendered.includes(tagName(t)) && !TAG_ROWS.has(p.channel) && !(p.channel === "threads" && i === 0));
  return [noLink && `이 채널의 글에는 링크가 들어가지 않습니다 (${u.hostname}).`, lost.length > 0 && `쓰이지 않는 태그: ${lost.map(tagName).join(" ")}`].filter(Boolean);
}

// ------------------------------------------------------------ 채널 템플릿: (홍보물, {app, when}) -> 노드 목록

const feed = (sub, media, actions, lines = 8) => (p, c) => [
  who(c, sub(c, p)), h("div", { class: "body" }, text(p.rendered, lines), media(p), linkCard(p, c)), bar(...actions)];

const mediaFeed = (sub, media, actions) => (p, c) => [
  who(c, sub(c)), h("div", { class: "body" }, text(p.rendered, 5)), media(p), linkCard(p, c), bar(...actions)];

function instagram(p, c) {
  const caption = h("div", { class: "text" }, h("b", null, c.app.name), " ", ...rich(p.rendered.trim()));
  if (p.type === "video") {
    return [h("div", { class: "reel" }, carousel(p, { lo: 0.5625, hi: 0.5625, ratio: 0.5625 }), h("span", { class: "reel-tag" }, "릴스")),
      who(c, "릴스"), h("div", { class: "body" }, clamp(caption, 3))];
  }
  return [who(c, p.options.location || "게시물"), carousel(p, { lo: 0.8, hi: 1.91, fallback: 0.8 }), bar("좋아요", "댓글", "공유"), h("div", { class: "body" }, clamp(caption, 4))];
}

function shortVideo(label) {
  return (p, c) => [h("div", { class: "short" }, carousel(p, { ratio: 0.5625 }) ?? gone("영상 없음"),
    h("div", { class: "short-over" }, h("b", null, c.app.name), p.title && h("span", { class: "short-title" }, p.title))),
  h("div", { class: "body" }, h("small", { class: "mute" }, label), text(bodyOf(p), 4))];
}

function youtube(p, c) {
  const tall = h("div", { class: "yt" }, p.media.length ? frame(p.media[0], { fallback: 0.5625, alt: p.title }) : gone("영상 없음"));
  return [tall, h("div", { class: "body" }, h("p", { class: "title" }, p.title || "(제목 없음)"), who(c, "채널"),
    h("div", { class: "well" }, text(bodyOf(p), 4), tagRow(p)))];
}

const pinterest = (p, c) => [h("div", { class: "pin" }, carousel(p, { lo: 0.5, hi: 1, fallback: 0.667 })),
  h("div", { class: "body" }, linkRow(p, "연결"), p.title && h("p", { class: "title" }, p.title), text(bodyOf(p), 4), tagRow(p)), who(c, "핀 작성자")];

const telegram = (p, c) => [h("div", { class: "chat" }, h("div", { class: "bubble" }, h("b", { class: "sender" }, c.app.name),
  mosaic(p, { max: 10 }), text(p.rendered, 10), linkCard(p, c), h("small", { class: "stamp" }, c.when)))];

const discord = (p, c) => [h("div", { class: "msg" }, avatar(c.app), h("div", { class: "msg-main" },
  h("p", { class: "msg-head" }, h("b", null, c.app.name), h("span", { class: "chip" }, "앱"), h("small", null, c.when)),
  article(p.rendered, 10), mosaic(p), linkCard(p, c)))];

const devto = (p, c) => [p.media.length ? frame(p.media[0], { ratio: 1000 / 420, alt: altOf(p, 0) }) : null,
  who(c, c.when), h("div", { class: "body" }, h("p", { class: "headline" }, p.title || "(제목 없음)"), tagRow(p), article(bodyOf(p), 12), stack(p, 1))];

const medium = (p, c) => [h("div", { class: "body" }, h("p", { class: "headline" }, p.title || "(제목 없음)"), who(c, c.when), stack(p), article(bodyOf(p), 12), tagRow(p))];

function blog(p, c) {
  const paras = bodyOf(p).trim().split(/\n{2,}/);
  const [lead, rest] = [paras.slice(0, 1).join("\n\n"), paras.slice(1).join("\n\n")];
  return [h("div", { class: "body" }, h("p", { class: "headline" }, p.title || "(제목 없음)"), who(c, c.when), text(lead, 6), stack(p), text(rest, 8), tagRow(p))];
}

const brunch = (p, c) => [h("div", { class: "cover" }, p.media.length ? frame(p.media[0], { ratio: 1.6, alt: altOf(p, 0) }) : null,
  h("div", { class: "cover-text" }, h("p", { class: "headline" }, p.title || "(제목 없음)"), h("small", null, `by ${c.app.name}`))),
h("div", { class: "body" }, text(bodyOf(p), 12), stack(p, 1), tagRow(p))];

const board = (p, c) => [h("div", { class: "board-head" }, h("p", { class: "title" }, p.title || "(제목 없음)"), h("small", null, `${c.app.name} | ${c.when}`)),
  h("div", { class: "body" }, text(bodyOf(p), 10), stack(p), tagRow(p))];

const reddit = (p, c) => [h("div", { class: "body" }, h("p", { class: "sub" }, h("b", null, `r/${String(p.options.subreddit || "서브레딧 미지정").replace(/^r\//, "")}`), h("small", null, c.when)),
  h("p", { class: "title" }, p.title || "(제목 없음)"), carousel(p, { lo: 0.6, hi: 2 }), article(bodyOf(p), 8)), bar("추천", "댓글", "공유")];

const producthunt = (p, c) => [h("div", { class: "body" }, h("div", { class: "who" }, avatar(c.app), h("div", { class: "who-text" }, h("b", null, p.title || c.app.name), h("small", null, (p.tags || []).join(" / ")))),
  carousel(p, { lo: 1, hi: 1.9 }), text(bodyOf(p), 6)), bar("업보트", "댓글")];

const kakao = (p, c) => [h("div", { class: "chat" }, h("p", { class: "ad" }, `(광고) ${c.app.name}`), h("div", { class: "bubble" },
  carousel(p, { lo: 1, hi: 2, fallback: 2 }), h("div", { class: "body" }, p.title && h("p", { class: "title" }, p.title), text(bodyOf(p), 6)),
  p.link && h("p", { class: "cta" }, anchor(p.link, "자세히 보기"))))];

const generic = (p, c) => [who(c, c.when), h("div", { class: "body" }, p.title && h("p", { class: "title" }, p.title), text(bodyOf(p), 10), carousel(p), tagRow(p))];

const TEMPLATES = {
  x: feed((c) => c.when, (p) => mosaic(p), ["답글", "재게시", "좋아요"]),
  bluesky: feed((c) => c.when, (p) => mosaic(p), ["답글", "재게시", "좋아요"]),
  mastodon: feed((c) => c.when, (p) => mosaic(p), ["답글", "부스트", "마음에 들어요"]),
  threads: feed((c, p) => [p.tags?.[0] && `주제: ${String(p.tags[0]).replace(/^#/, "")}`, c.when].filter(Boolean).join(" · "), strip, ["좋아요", "답글", "리포스트"]),
  facebook: mediaFeed((c) => `${c.when} · 전체 공개`, (p) => mosaic(p), ["좋아요", "댓글", "공유"]),
  linkedin: mediaFeed((c) => `${c.when} · 전체 공개`, (p) => mosaic(p), ["추천", "댓글", "퍼가기"]),
  instagram, youtube, pinterest, telegram, discord, devto, medium, brunch, reddit, producthunt, kakao,
  tiktok: shortVideo("캡션"), naver_blog: blog, tistory: blog, clien: board, dcinside: board,
};

export const LABELS = { tiktok: "TikTok", reddit: "Reddit", producthunt: "Product Hunt", naver_blog: "네이버 블로그", tistory: "티스토리", brunch: "브런치",
  clien: "클리앙", dcinside: "디시인사이드", medium: "Medium", kakao: "카카오톡 채널", bluesky: "Bluesky", devto: "DEV", discord: "Discord", facebook: "Facebook",
  instagram: "Instagram", linkedin: "LinkedIn", mastodon: "Mastodon", pinterest: "Pinterest", telegram: "Telegram", threads: "Threads", x: "X", youtube: "YouTube" };

export function preview(p, ctx) {
  const known = Object.hasOwn(TEMPLATES, p.channel);
  const nodes = (known ? TEMPLATES[p.channel] : generic)(p, ctx);
  return h("div", { class: `mock ${known ? `m-${p.channel}` : "m-generic"}` }, nodes);
}
