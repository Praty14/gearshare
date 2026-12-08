/* GearShare — small, dependency-free interactions. */
(function () {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const csrf = () => (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ($("[name=csrfmiddlewaretoken]") || {}).value;
  const post = (url, data = {}) =>
    fetch(url, {
      method: "POST",
      headers: { "X-CSRFToken": csrf(), "x-requested-with": "fetch", "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams(data),
      credentials: "same-origin",
    });

  /* ---------- Dropdowns (accessible: click, Esc, arrow keys, outside click) ---------- */
  function closeAll(except) {
    $$(".dd.open").forEach((dd) => {
      if (dd !== except) {
        dd.classList.remove("open");
        const t = $(".dd-toggle", dd);
        t && t.setAttribute("aria-expanded", "false");
      }
    });
  }
  $$(".dd").forEach((dd) => {
    const toggle = $(".dd-toggle", dd);
    const menu = $(".dd-menu", dd);
    if (!toggle || !menu) return;
    toggle.setAttribute("aria-haspopup", "true");
    toggle.setAttribute("aria-expanded", "false");
    toggle.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      const open = !dd.classList.contains("open");
      closeAll(dd);
      dd.classList.toggle("open", open);
      toggle.setAttribute("aria-expanded", String(open));
      if (open) {
        const first = $("a, button, input, select", menu);
        if (first && toggle.dataset.focusFirst !== "false") setTimeout(() => first.focus(), 30);
        dd.dispatchEvent(new CustomEvent("dd:open"));
      }
    });
    menu.addEventListener("keydown", (e) => {
      const items = $$("a, button.dd-item", menu);
      const i = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown") { e.preventDefault(); (items[i + 1] || items[0]).focus(); }
      if (e.key === "ArrowUp") { e.preventDefault(); (items[i - 1] || items[items.length - 1]).focus(); }
    });
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".dd-menu")) closeAll(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      const open = $(".dd.open");
      if (open) { closeAll(); $(".dd-toggle", open).focus(); }
      closeLightbox();
    }
  });

  /* ---------- Mobile menu ---------- */
  const menuBtn = $(".menu-btn");
  menuBtn && menuBtn.addEventListener("click", () => {
    const bar = $(".topbar");
    const open = bar.classList.toggle("menu-open");
    menuBtn.setAttribute("aria-expanded", String(open));
  });

  /* ---------- Flash messages auto-dismiss ---------- */
  $$(".flash").forEach((f, i) => {
    $("button", f) && $("button", f).addEventListener("click", () => f.remove());
    if (!f.classList.contains("error")) setTimeout(() => f.remove(), 6000 + i * 800);
  });

  /* ---------- Theme toggle (cookie) ---------- */
  $$("[data-theme-toggle]").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.preventDefault();
      const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      document.documentElement.dataset.theme = next;
      $$("[data-theme-label]").forEach((l) => (l.textContent = next === "dark" ? "Light theme" : "Dark theme"));
      await post("/theme/", { theme: next });
    })
  );

  /* ---------- Cookie banner ---------- */
  const bar = $(".cookie-bar");
  bar && $$("[data-consent]", bar).forEach((b) =>
    b.addEventListener("click", async () => {
      await post("/cookies/consent/", { choice: b.dataset.consent });
      bar.remove();
    })
  );

  /* ---------- Save (heart) buttons ---------- */
  document.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-save]");
    if (!btn) return;
    e.preventDefault();
    const res = await post(btn.dataset.save);
    if (!res.ok) return;
    const data = await res.json();
    $$(`[data-save="${btn.dataset.save}"]`).forEach((b) => {
      b.setAttribute("aria-pressed", String(data.saved));
      b.setAttribute("aria-label", data.saved ? "Remove from saved" : "Save for later");
      const lbl = $("[data-save-label]", b);
      if (lbl) lbl.textContent = data.saved ? "Saved" : "Save";
    });
    $$("[data-saved-count]").forEach((c) => { c.textContent = data.count; c.hidden = !data.count; });
  });

  /* ---------- Notifications: live badge + mark all ---------- */
  const bell = $("#notif-dd");
  function renderNotifs(data) {
    const badge = $("#notif-badge");
    if (badge) { badge.textContent = data.unread > 9 ? "9+" : data.unread; badge.hidden = !data.unread; }
    const list = $("#notif-list");
    if (!list) return;
    if (!data.items.length) { list.innerHTML = '<p class="notif-empty">Nothing yet. Requests, approvals and messages will show up here.</p>'; return; }
    list.innerHTML = data.items.map((n) => `
      <a class="notif-row ${n.read ? "" : "unread"}" href="${n.url}">
        <i class="dot"></i>
        <div><strong>${escapeHtml(n.title)}</strong>${n.body ? `<div class="small muted">${escapeHtml(n.body)}</div>` : ""}<span>${n.ago}</span></div>
      </a>`).join("");
  }
  function escapeHtml(s) { const d = document.createElement("div"); d.textContent = s; return d.innerHTML; }
  async function poll() {
    try {
      const r = await fetch("/notifications/poll/", { credentials: "same-origin" });
      if (r.ok && r.headers.get("content-type").includes("json")) renderNotifs(await r.json());
    } catch (_) { /* offline — try again next tick */ }
  }
  if (bell) {
    setInterval(() => { if (!document.hidden) poll(); }, 30000);
    const markAll = $("#notif-mark-all");
    markAll && markAll.addEventListener("click", async (e) => {
      e.preventDefault();
      await post("/notifications/read-all/");
      poll();
    });
  }

  /* ---------- Password show/hide + strength ---------- */
  $$("input[type=password]").forEach((inp) => {
    if (inp.closest(".pw-wrap")) return;
    const wrap = document.createElement("div");
    wrap.className = "pw-wrap";
    inp.parentNode.insertBefore(wrap, inp);
    wrap.appendChild(inp);
    const b = document.createElement("button");
    b.type = "button"; b.className = "pw-toggle"; b.setAttribute("aria-label", "Show password");
    b.innerHTML = '<svg class="icon"><use href="#i-eye"/></svg>';
    b.addEventListener("click", () => {
      const show = inp.type === "password";
      inp.type = show ? "text" : "password";
      b.setAttribute("aria-label", show ? "Hide password" : "Show password");
      b.innerHTML = `<svg class="icon"><use href="#i-${show ? "eyeoff" : "eye"}"/></svg>`;
    });
    wrap.appendChild(b);
    if (inp.dataset.strength !== undefined) {
      const m = document.createElement("div");
      m.className = "meter"; m.innerHTML = "<i></i>";
      const hint = document.createElement("div"); hint.className = "help";
      wrap.after(m); m.after(hint);
      inp.addEventListener("input", () => {
        const v = inp.value; let s = 0;
        if (v.length >= 8) s++; if (v.length >= 12) s++;
        if (/[A-Z]/.test(v) && /[a-z]/.test(v)) s++; if (/\d/.test(v)) s++; if (/[^A-Za-z0-9]/.test(v)) s++;
        const pct = [0, 20, 40, 65, 85, 100][s];
        const color = s < 2 ? "var(--brick)" : s < 4 ? "var(--tag-deep)" : "var(--moss)";
        $("i", m).style.width = pct + "%"; $("i", m).style.background = color;
        hint.textContent = v ? ["Too short", "Weak", "Okay", "Good", "Strong", "Very strong"][s] : "";
      });
    }
  });

  /* ---------- Drag & drop upload with previews ---------- */
  $$("[data-dropzone]").forEach((input) => {
    const zone = input.closest(".dropzone");
    const previews = zone && zone.parentElement.querySelector(".previews");
    if (!zone) return;
    ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, () => zone.classList.remove("drag")));
    zone.addEventListener("drop", (e) => {
      e.preventDefault();
      const dt = new DataTransfer();
      Array.from(e.dataTransfer.files).filter((f) => f.type.startsWith("image/")).forEach((f) => dt.items.add(f));
      input.files = dt.files;
      input.dispatchEvent(new Event("change"));
    });
    input.addEventListener("change", () => {
      if (!previews) return;
      previews.innerHTML = "";
      Array.from(input.files).slice(0, 6).forEach((f, i) => {
        const fig = document.createElement("figure");
        const img = document.createElement("img");
        img.alt = ""; img.src = URL.createObjectURL(f);
        const cap = document.createElement("figcaption");
        cap.textContent = `${f.name} · ${(f.size / 1048576).toFixed(1)} MB`;
        fig.append(img, cap);
        if (i === 0 && !previews.dataset.hasExisting) {
          const t = document.createElement("span"); t.className = "tag cover-mark"; t.textContent = "Cover"; fig.append(t);
        }
        previews.append(fig);
      });
      const label = zone.querySelector("[data-drop-label]");
      if (label) label.textContent = input.files.length ? `${input.files.length} photo${input.files.length > 1 ? "s" : ""} ready to upload` : label.dataset.default;
    });
  });

  /* Avatar preview */
  const av = $("#id_p-avatar");
  av && av.addEventListener("change", () => {
    const f = av.files[0]; const img = $("#avatar-preview");
    if (f && img) { img.src = URL.createObjectURL(f); img.hidden = false; const fb = $("#avatar-fallback"); fb && (fb.hidden = true); }
  });

  /* ---------- Gallery + lightbox ---------- */
  const main = $("#gallery-main-img");
  const thumbs = $$("[data-full]");
  let idx = 0;
  function show(i) {
    if (!thumbs.length) return;
    idx = (i + thumbs.length) % thumbs.length;
    main.src = thumbs[idx].dataset.full;
    thumbs.forEach((t, j) => t.setAttribute("aria-current", String(j === idx)));
    const lbImg = $("#lb-img"); if (lbImg) lbImg.src = thumbs[idx].dataset.full;
  }
  thumbs.forEach((t, i) => t.addEventListener("click", () => show(i)));
  const lb = $("#lightbox");
  function openLightbox() { if (lb) { lb.classList.add("open"); $("#lb-img").src = main.src; $(".lb-close", lb).focus(); } }
  function closeLightbox() { lb && lb.classList.remove("open"); }
  window.closeLightbox = closeLightbox;
  $$("[data-lightbox]").forEach((b) => b.addEventListener("click", openLightbox));
  if (lb) {
    $(".lb-close", lb).addEventListener("click", closeLightbox);
    $(".lb-prev", lb).addEventListener("click", () => show(idx - 1));
    $(".lb-next", lb).addEventListener("click", () => show(idx + 1));
    lb.addEventListener("click", (e) => { if (e.target === lb) closeLightbox(); });
    document.addEventListener("keydown", (e) => {
      if (!lb.classList.contains("open")) return;
      if (e.key === "ArrowLeft") show(idx - 1);
      if (e.key === "ArrowRight") show(idx + 1);
    });
  }

  /* ---------- Loan estimate (days between dates) ---------- */
  const s = $("#id_start_date"), en = $("#id_end_date"), est = $("#loan-est");
  function updEst() {
    if (!s || !en || !est) return;
    if (s.value && (!en.value || en.value < s.value)) en.value = s.value;
    en.min = s.value || en.min;
    if (s.value && en.value) {
      const d = Math.round((new Date(en.value) - new Date(s.value)) / 86400000) + 1;
      est.textContent = d > 0 ? `${d} day${d > 1 ? "s" : ""}` : "—";
      const max = parseInt(est.dataset.max, 10);
      est.style.color = d > max ? "var(--brick)" : "";
    }
  }
  s && s.addEventListener("change", updEst); en && en.addEventListener("change", updEst);

  /* ---------- Tabs ---------- */
  $$("[role=tablist]").forEach((list) => {
    const tabs = $$("[role=tab]", list);
    tabs.forEach((t) => t.addEventListener("click", () => {
      tabs.forEach((x) => { x.setAttribute("aria-selected", "false"); $("#" + x.getAttribute("aria-controls")).hidden = true; });
      t.setAttribute("aria-selected", "true");
      $("#" + t.getAttribute("aria-controls")).hidden = false;
      history.replaceState(null, "", "#" + t.id.replace("tab-", ""));
    }));
    const want = location.hash.slice(1);
    const pre = want && $("#tab-" + want, list);
    if (pre) pre.click();
  });

  /* Thread: scroll to newest message */
  const thread = $(".thread"); if (thread) thread.scrollTop = thread.scrollHeight;

  /* Confirm destructive actions */
  document.addEventListener("submit", (e) => {
    const msg = e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });
})();
