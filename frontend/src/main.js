import "./style.css";

const app = document.querySelector("#app");
const icon = (name) => ({
  camera: '<svg viewBox="0 0 24 24"><path d="M14 5h-4l-2 2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2-2Z"/><circle cx="12" cy="13" r="3"/></svg>',
  image: '<svg viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/></svg>',
  download: '<svg viewBox="0 0 24 24"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4m4-5 5 5 5-5m-5 5V3"/></svg>',
  lock: '<svg viewBox="0 0 24 24"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
  refresh: '<svg viewBox="0 0 24 24"><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.6 9a7 7 0 0 1 11.6-2L20 12M4 12l2.8 5a7 7 0 0 0 11.6-2"/></svg>',
})[name];

const shell = (content) => `<main class="shell">${content}</main>`;
const button = (label, glyph, id, extra = "") =>
  `<button id="${id}" class="button ${extra}">${icon(glyph)}<span>${label}</span></button>`;

async function request(path, options) {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error((await response.json()).error || "Request failed");
  return response.status === 204 ? null : response.json();
}

function login(error = "") {
  app.innerHTML = shell(`<section class="login-card">
    <div class="brand-mark">${icon("camera")}</div><p class="eyebrow">PRIVATE CAMERA</p>
    <h1>Welcome back.</h1><p class="muted">Enter your camera password to continue.</p>
    <form id="login"><label for="password">Password</label>
      <div class="password-wrap">${icon("lock")}<input id="password" type="password" autocomplete="current-password" required autofocus placeholder="Your password"></div>
      <p class="error">${error}</p><button class="button primary wide">Unlock camera <span>→</span></button>
    </form><div class="secure-note">${icon("lock")} Password protected · Private by design</div>
  </section>`);
  document.querySelector("#login").onsubmit = async (event) => {
    event.preventDefault();
    const submit = event.currentTarget.querySelector("button");
    submit.disabled = true;
    try {
      await request("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: document.querySelector("#password").value }) });
      await dashboard();
    } catch (error) {
      login(error.message);
    }
  };
}

async function dashboard() {
  let status;
  try { status = await request("/api/status"); }
  catch { return login(); }
  app.innerHTML = shell(`<header class="topbar"><a class="brand" href="#">${icon("camera")}<span>Klipper<span class="brand-light">Cam</span></span></a>
    <div class="top-meta"><span class="secure-pill">${icon("lock")} PRIVATE</span><button id="logout" class="icon-button" title="Lock camera">↗</button></div></header>
    <section class="welcome"><div><p class="eyebrow">YOUR CAMERA, AT A GLANCE</p><h1>Live view<span class="period">.</span></h1>
      <p class="muted">A private window into your space.</p></div><div class="clock"><span class="clock-dot"></span><span id="clock">--:--:--</span></div></section>
    <section class="viewer">
      <div class="viewer-head"><div class="live-label"><span class="live-dot"></span> LIVE FEED</div><div class="feed-meta" id="feed-meta">${status.width} × ${status.height} <i></i> ${status.fps} FPS</div></div>
      <div class="feed"><img id="stream" alt="Live camera stream"><div id="feed-error" class="feed-error">${status.error || "Connecting to camera…"}</div>
        <div class="feed-overlay"><span class="feed-tag">${icon("camera")} KLIPPERCAM</span><span class="feed-time" id="feed-time"></span></div></div>
      <div class="viewer-footer"><span id="connection"><i class="status-light"></i> Connecting to camera</span>${button("Take snapshot", "camera", "snapshot", "primary")}</div>
    </section>
    <section class="library-head"><div><p class="eyebrow">CAPTURED MOMENTS</p><h2>Photo library <span id="photo-count" class="count">0</span></h2></div>
      <p class="muted library-caption">Snapshots are stored privately on your Pi.</p></section>
    <section id="photos" class="photos"><div class="empty">${icon("image")}<strong>No photos yet</strong><span>Your snapshots will appear here.</span></div></section>
    <footer><span>KLIPPERCAM <b>·</b> YOUR PRIVATE CAMERA</span><span>Running on your Raspberry Pi</span></footer>`);

  document.querySelector("#logout").onclick = async () => {
    await fetch("/api/logout", { method: "POST" });
    login();
  };
  document.querySelector("#snapshot").onclick = async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try { await request("/api/snapshot", { method: "POST" }); await loadPhotos(); }
    catch (error) { alert(error.message); }
    finally { button.disabled = false; }
  };
  document.querySelector("#stream").src = `/api/stream?fresh=${Date.now()}`;
  document.querySelector("#stream").onload = () => {
    document.querySelector("#feed-error").classList.add("hidden");
    document.querySelector("#connection").innerHTML = '<i class="status-light online"></i> Camera connected';
  };
  document.querySelector("#stream").onerror = () => {
    document.querySelector("#feed-error").textContent = "Camera unavailable. Reconnecting…";
    document.querySelector("#feed-error").classList.remove("hidden");
    document.querySelector("#connection").innerHTML = '<i class="status-light"></i> Reconnecting';
  };
  async function loadPhotos() {
    const photos = await request("/api/photos");
    document.querySelector("#photo-count").textContent = photos.length;
    document.querySelector("#photos").innerHTML = photos.length ? photos.map((photo) => `
      <article class="photo"><a href="/api/photo/${encodeURIComponent(photo.name)}" target="_blank"><img loading="lazy" src="/api/photo/${encodeURIComponent(photo.name)}" alt="Captured snapshot"></a>
        <div class="photo-info"><span>${new Date(Number(photo.name.slice(0, 8).replace(/^(\d{4})(\d{2})(\d{2})$/, "$1-$2-$3") + "T" + photo.name.slice(9, 15).replace(/(\d{2})(\d{2})(\d{2})/, "$1:$2:$3"))).toLocaleString()}</span>
        <a class="download" href="/api/download/${encodeURIComponent(photo.name)}" title="Download photo">${icon("download")}</a></div></article>`).join("") :
      `<div class="empty">${icon("image")}<strong>No photos yet</strong><span>Your snapshots will appear here.</span></div>`;
  }
  await loadPhotos();
  const tick = () => {
    const now = new Date();
    document.querySelector("#clock").textContent = now.toLocaleTimeString();
    document.querySelector("#feed-time").textContent = now.toLocaleString();
  };
  tick(); setInterval(tick, 1000);
}

request("/api/status").then(dashboard).catch(() => login());
