"use strict";
// Third-party text (titles, companies, subjects) only ever goes in through textContent, never innerHTML.
const C = window.CONFIG, $ = id => document.getElementById(id);
const STATUSES = ["Applied", "Assessment", "Interview", "Offer", "Rejected"], PAGE = 100;
const HOME = location.origin + "/";
let postings = [], apps = [], tab = "applications", limit = PAGE;

const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const day = s => s ? new Date(s).toLocaleDateString(undefined, { month: "short", day: "numeric", timeZone: s.includes("T00:00:00") ? "UTC" : undefined }) : "";
const b64 = bytes => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const rand = () => b64(crypto.getRandomValues(new Uint8Array(32)));
const fail = m => { $("error").textContent = m; $("error").hidden = !m; };

// ---- sign-in: Cognito hosted page, authorization code + PKCE
async function signIn() {
  const verifier = rand(), state = rand();
  sessionStorage.verifier = verifier; sessionStorage.state = state;
  const challenge = b64(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier))));
  location.href = `${C.auth}/oauth2/authorize?` + new URLSearchParams({ response_type: "code", client_id: C.clientId,
    redirect_uri: HOME, scope: "openid email", state, code_challenge: challenge, code_challenge_method: "S256" });
}
async function finishSignIn() {
  const p = new URLSearchParams(location.search);
  if (!p.has("code")) return;
  history.replaceState(null, "", "/");
  if (p.get("state") !== sessionStorage.state) throw new Error("Sign-in could not be verified. Please try again.");
  const r = await fetch(`${C.auth}/oauth2/token`, { method: "POST", body: new URLSearchParams({ grant_type: "authorization_code",
    client_id: C.clientId, code: p.get("code"), redirect_uri: HOME, code_verifier: sessionStorage.verifier }) });
  if (!r.ok) throw new Error("Sign-in failed. Please try again.");
  sessionStorage.token = (await r.json()).access_token;
}
function signOut() {
  sessionStorage.clear();
  location.href = `${C.auth}/logout?` + new URLSearchParams({ client_id: C.clientId, logout_uri: HOME });
}
async function api(path, body) {
  const r = await fetch(C.api + path, { method: body ? "POST" : "GET", body: body && JSON.stringify(body),
    headers: { authorization: `Bearer ${sessionStorage.token}`, ...(body && { "content-type": "application/json" }) } });
  if (r.status === 401) { delete sessionStorage.token; gate("Your session expired. Sign in again."); throw new Error(""); }
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "The request failed. Please try again.");
  return r.json();
}
function gate(msg) { $("app").hidden = $("signout").hidden = true; $("gate").hidden = false; if (msg) $("gate-msg").textContent = msg; }

// ---- view
const jobId = p => p.key.split(":").pop();
const appFor = p => apps.find(a => a.posting_key === p.key || (a.url && jobId(p).length > 5 && a.url.includes(jobId(p))));

async function setStatus(body, control) {
  control.disabled = true; fail("");
  try { const a = await api("/applications", body); apps = [a, ...apps.filter(x => x.id !== a.id)]; }
  catch (e) { fail(e.message); }
  draw();
}
function statusSelect(a) {
  const s = el("select", { ariaLabel: `Status for ${a.company}` }, ...STATUSES.map(x => el("option", { textContent: x })));
  s.value = a.status; s.style.color = `var(--${a.status})`;
  s.onchange = () => setStatus({ id: a.id, status: s.value }, s);
  return s;
}
const link = (text, url) => /^https:\/\//.test(url || "") ? el("a", { textContent: text, href: url, target: "_blank", rel: "noopener noreferrer" }) : el("span", { textContent: text });

function drawSummary() {
  $("funnel").replaceChildren(...STATUSES.map(s => {
    const b = el("button", { onclick: () => { tab = "applications"; $("status").value = s; limit = PAGE; draw(); } },
      el("b", { textContent: apps.filter(a => a.status === s).length }), s);
    b.style.color = `var(--${s})`; return b;
  }));
  const answered = apps.filter(a => a.status !== "Applied");
  const waits = apps.filter(a => a.applied_at).map(a => {
    const first = (a.history || []).find(h => h.status !== "Applied" && h.source === "email");
    return first && (new Date(first.at) - new Date(a.applied_at)) / 864e5;
  }).filter(d => d >= 0).sort((x, y) => x - y);
  $("stats").textContent = apps.length ? `${apps.length} applications, ${Math.round(100 * answered.length / apps.length)}% have heard back` +
    (waits.length ? `, typically after ${Math.round(waits[Math.floor(waits.length / 2)])} days` : "") + `. ${postings.length} internships tracked.` : "";
}
function draw() {
  drawSummary();
  const onApps = tab === "applications", q = $("q").value.toLowerCase(), cat = $("category").value, st = $("status").value;
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-pressed", b.dataset.tab === tab));
  $("status").hidden = !onApps; $("category").hidden = $("fresh-wrap").hidden = onApps;
  const hit = (...f) => f.join(" ").toLowerCase().includes(q);
  const dayAgo = new Date(Date.now() - 864e5).toISOString();
  const list = onApps
    ? apps.filter(a => (!st || a.status === st) && hit(a.company, a.role, a.location || "")).sort((x, y) => (y.updated_at || "").localeCompare(x.updated_at || ""))
    : postings.filter(p => (!cat || (cat === "relevant" ? p.category !== "Other" : p.category === cat)) && (!$("fresh").checked || p.first_seen >= dayAgo) && hit(p.company, p.title, p.location || ""));
  $("count").textContent = `${list.length} shown`;
  $("head").replaceChildren(el("tr", {}, ...(onApps ? ["Company", "Role", "Applied", "Last update", "Status"] : ["Company", "Role", "Location", "First seen", "Application"]).map(t => el("th", { textContent: t, scope: "col" }))));
  const td = (...k) => el("td", {}, ...k), date = s => el("td", { className: "date", textContent: day(s) });
  $("rows").replaceChildren(...list.slice(0, limit).map(x => {
    if (onApps) {
      const last = (x.history || []).at(-1);
      const upd = el("td", { className: "date", textContent: day(x.updated_at) }, el("small", { textContent: last ? `from ${last.source}` : "" }));
      return el("tr", {}, td(x.company), td(link(x.role, x.url), x.needs_review ? el("small", { textContent: "Role unclear from the email" }) : ""), date(x.applied_at), upd, td(statusSelect(x)));
    }
    const a = appFor(x), mark = el("button", { textContent: "Mark applied" });
    mark.onclick = () => setStatus({ company: x.company, role: x.title, url: x.url, posting_key: x.key, status: "Applied" }, mark);
    return el("tr", {}, td(x.company), td(link(x.title, x.url), el("small", { textContent: x.category })), td(x.location || ""), date(x.first_seen), td(a ? statusSelect(a) : mark));
  }));
  if (!list.length) $("rows").append(el("tr", {}, el("td", { colSpan: 5, textContent: "Nothing matches these filters." })));
  $("more").hidden = list.length <= limit;
}

async function start() {
  $("signin").onclick = signIn; $("signout").onclick = signOut;
  $("status").append(el("option", { value: "", textContent: "All statuses" }), ...STATUSES.map(s => el("option", { textContent: s })));
  document.querySelectorAll("nav button").forEach(b => b.onclick = () => { tab = b.dataset.tab; limit = PAGE; draw(); });
  for (const id of ["q", "status", "category", "fresh"]) $(id).oninput = () => { limit = PAGE; draw(); };
  $("more").onclick = () => { limit += PAGE; draw(); };
  try {
    await finishSignIn();
    if (!sessionStorage.token) return;
    $("gate-msg").textContent = "Loading..."; $("signin").hidden = true;
    [postings, apps] = await Promise.all([api("/postings"), api("/applications")]);
    $("gate").hidden = true; $("app").hidden = $("signout").hidden = false;
    draw();
  } catch (e) { $("signin").hidden = false; gate("Sign in to see your internships and applications."); fail(e.message); }
}
start();
