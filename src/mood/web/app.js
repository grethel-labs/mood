// The page of the mood service: shows the palette and the mood of a scope, live, and
// lets a mood editor (signed in) change it. Every text from the service goes into the
// page as text, never as HTML.
"use strict";

const ROLES = ["background", "primary", "accent", "highlight", "foreground"];
const SCOPE = /^[a-z0-9-]{1,40}$/;
const lang = (navigator.language || "en").slice(0, 2) === "de" ? "de" : "en";
let me = { read: false, write: false };
let current = null;
let stream = null;

const $ = (id) => document.getElementById(id);
const label = (labels) => (labels && (labels[lang] || labels.en)) || "";

function say(text) { $("message").textContent = text; }

async function call(method, path, body) {
  const init = { method, credentials: "same-origin", headers: {} };
  if (body !== undefined) {
    init.headers["content-type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  const response = await fetch(path, init);
  if (!response.ok) {
    let detail = String(response.status);
    try { detail = (await response.json()).detail || detail; } catch (e) { /* not JSON */ }
    throw new Error(detail);
  }
  return response.status === 204 ? null : response.json();
}

function swatches(target, colors) {
  target.replaceChildren(...ROLES.map((role) => {
    const span = document.createElement("span");
    span.style.background = colors[role];
    span.title = role;
    return span;
  }));
}

function show(doc) {
  if (current && doc.scope === current.scope && doc.revision <= current.revision) return;
  current = doc;
  swatches($("swatches"), doc.colors);
  $("name").textContent = label(doc.labels) || doc.id;
  $("meta").textContent = `${doc.scope} · revision ${doc.revision}`;
  document.body.style.setProperty("--bg", doc.colors.background);
  document.body.style.setProperty("--fg", doc.colors.foreground);
  document.body.style.setProperty("--accent", doc.colors.primary);
  for (const tile of document.querySelectorAll(".tile")) {
    tile.setAttribute("aria-pressed", String(tile.dataset.id === doc.id));
  }
  $("follow").hidden = !(me.write && doc.scope !== "home");
}

function scope() {
  const value = $("scope").value.trim();
  return SCOPE.test(value) ? value : "home";
}

function follow() {
  if (stream) stream.close();
  current = null;
  stream = new EventSource(`/v1/scopes/${scope()}/events`);
  stream.addEventListener("mood", (event) => show(JSON.parse(event.data)));
  stream.onerror = () => say("The live connection is interrupted; it reconnects by itself.");
  stream.onopen = () => say("");
}

async function choose(id) {
  try {
    show(await call("PUT", `/v1/scopes/${scope()}/mood`, { id }));
  } catch (error) {
    say(`Not changed: ${error.message}`);
  }
}

async function start() {
  me = await call("GET", "/v1/me");
  $("who").textContent = me.kind === "person" ? me.name : "";
  $("signin").hidden = me.kind === "person" || !me.sign_in;
  $("signout").hidden = me.kind !== "person";
  if (!me.read) {
    say(me.sign_in ? "Sign in to see and change the mood." : "This page needs a sign-in, which is not set up.");
    return;
  }
  const [palette, scopes] = await Promise.all([call("GET", "/v1/palette"), call("GET", "/v1/scopes")]);
  $("scopes").replaceChildren(...scopes.scopes.map((s) => {
    const option = document.createElement("option");
    option.value = s.scope;
    return option;
  }));
  $("palette").replaceChildren(...Object.entries(palette.moods).map(([id, mood]) => {
    const tile = document.createElement("button");
    tile.type = "button";
    tile.className = "tile";
    tile.dataset.id = id;
    tile.disabled = !me.write;
    const colors = document.createElement("div");
    colors.className = "colors";
    swatches(colors, mood.colors);
    const name = document.createElement("div");
    name.textContent = label(mood.labels);
    tile.append(colors, name);
    tile.addEventListener("click", () => choose(id));
    return tile;
  }));
  follow();
}

document.addEventListener("DOMContentLoaded", () => {
  $("scope").addEventListener("change", follow);
  $("follow").addEventListener("click", async () => {
    try { show(await call("DELETE", `/v1/scopes/${scope()}/mood`)); } catch (error) { say(error.message); }
  });
  $("signout").addEventListener("click", async () => {
    await call("POST", "/auth/logout");
    window.location.reload();
  });
  start().catch((error) => say(`The service did not answer: ${error.message}`));
});
