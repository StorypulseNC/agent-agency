/* Shared by every page and the map: quick search (Ctrl+K or /), toasts, first-time tour. */
(function () {
  "use strict";
  var COLORS = { approvals: "#F59E0B", products: "#3B82F6", launches: "#A78BFA", results: "#22C55E", coach: "#EC4899", settings: "#A3A3A3" };
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function store(key, value) {                // localStorage can be missing or blocked; never let that break the page
    try { if (value === undefined) return window.localStorage.getItem(key); window.localStorage.setItem(key, value); } catch (e) { return null; }
  }

  // ---------- toasts ----------
  var wrap = null;
  function toast(html, ms) {
    if (!wrap) { wrap = document.createElement("div"); wrap.className = "toast-wrap"; wrap.setAttribute("role", "status"); wrap.setAttribute("aria-live", "polite"); document.body.appendChild(wrap); }
    var t = document.createElement("div"); t.className = "toast"; t.innerHTML = html; wrap.appendChild(t);
    setTimeout(function () { t.remove(); }, ms || 8000);
    return t;
  }

  // ---------- quick search ----------
  var EXTRA = [
    { label: "Map", where: "", hint: "Back to the map", go: "/" },
    { label: "List view", where: "", hint: "Everything as tiles and lists", go: "/summary" },
    { label: "Show the tour again", where: "Help", hint: "A short walk through the dashboard", go: "/?tour=1" },
  ];
  var items = null, shown = [], sel = 0, back = null, input = null, list = null, lastFocus = null;

  function build() {
    back = document.createElement("div"); back.className = "pal-back";
    back.innerHTML = '<div class="pal" role="dialog" aria-modal="true" aria-label="Search">' +
      '<div class="pal-in"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/></svg>' +
      '<input type="text" placeholder="Search products, drafts, actions…" aria-label="Search" role="combobox" aria-expanded="true" aria-controls="pal-list" autocomplete="off"></div>' +
      '<ul id="pal-list" role="listbox"></ul><div class="pal-foot">↑ ↓ to move, Enter to open, Esc to close</div></div>';
    document.body.appendChild(back);
    input = back.querySelector("input"); list = back.querySelector("ul");
    back.addEventListener("mousedown", function (e) { if (e.target === back) close(); });
    input.addEventListener("input", function () { sel = 0; filter(); });
  }

  function score(it, words) {
    var label = it.label.toLowerCase(), hay = (it.label + " " + it.where + " " + it.hint).toLowerCase(), s = 0;
    for (var i = 0; i < words.length; i++) {
      var w = words[i];
      if (hay.indexOf(w) === -1) return -1;
      s += label.indexOf(w) === 0 ? 30 : label.indexOf(" " + w) !== -1 ? 20 : label.indexOf(w) !== -1 ? 12 : 4;
    }
    return s - Math.min(label.length, 60) / 20;
  }

  function filter() {
    var q = input.value.trim().toLowerCase(), all = (items || []).concat(EXTRA);
    if (!q) shown = all.filter(function (it) { return !it.where || it.where.indexOf("›") === -1; }).slice(0, 14);
    else {
      var words = q.split(/\s+/);
      shown = all.map(function (it) { return { it: it, s: score(it, words) }; }).filter(function (x) { return x.s >= 0; })
        .sort(function (a, b) { return b.s - a.s; }).slice(0, 30).map(function (x) { return x.it; });
    }
    if (!items) { list.innerHTML = '<li class="pal-empty" role="presentation">Loading…</li>'; return; }
    if (!shown.length) { list.innerHTML = '<li class="pal-empty" role="presentation">Nothing matches “' + esc(input.value) + '”. Try a product name or “approve”.</li>'; return; }
    list.innerHTML = shown.map(function (it, i) {
      return '<li role="option" id="pal-' + i + '" aria-selected="' + (i === sel) + '" class="' + (it.disabled ? "off" : "") + '" data-i="' + i + '">' +
        '<span class="pdot" style="color:' + (COLORS[it.section] || "#E5E5E5") + '"></span><span class="pt"><b>' + esc(it.label) + "</b><small>" +
        esc([it.where, it.disabled ? it.hint : ""].filter(Boolean).join(" · ") || it.hint) + "</small></span></li>";
    }).join("");
    input.setAttribute("aria-activedescendant", "pal-" + sel);
    list.querySelectorAll("li[data-i]").forEach(function (li) {
      li.onmousemove = function () { if (sel !== +li.dataset.i) { sel = +li.dataset.i; mark(); } };
      li.onclick = function () { sel = +li.dataset.i; pick(); };
    });
  }
  function mark() {
    list.querySelectorAll("li[data-i]").forEach(function (li) { li.setAttribute("aria-selected", String(+li.dataset.i === sel)); });
    input.setAttribute("aria-activedescendant", "pal-" + sel);
    var cur = list.querySelector('[aria-selected="true"]'); if (cur) cur.scrollIntoView({ block: "nearest" });
  }
  function pick() {
    var it = shown[sel]; if (!it) return;
    if (it.disabled) { toast(esc(it.label) + ": " + esc(it.hint)); return; }
    close(); location.href = it.go;
  }
  function open() {
    if (!back) build();
    lastFocus = document.activeElement;
    back.classList.add("open"); input.value = ""; sel = 0; filter(); input.focus();
    if (!items) fetch("/api/palette").then(function (r) { return r.json(); }).then(function (d) { items = d.items; filter(); }).catch(function () { items = []; filter(); });
  }
  function close() { if (back) back.classList.remove("open"); if (lastFocus && lastFocus.focus) lastFocus.focus(); }
  function isOpen() { return back && back.classList.contains("open"); }

  window.addEventListener("keydown", function (e) {
    var tag = (e.target.tagName || "").toLowerCase(), typing = tag === "input" || tag === "textarea" || tag === "select" || e.target.isContentEditable;
    if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.stopImmediatePropagation(); isOpen() ? close() : open(); return; }
    if (e.key === "/" && !typing && !isOpen()) { e.preventDefault(); e.stopImmediatePropagation(); open(); return; }
    if (!isOpen()) return;
    e.stopImmediatePropagation();                     // keep the page's own shortcuts quiet while searching
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(shown.length - 1, sel + 1); mark(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(0, sel - 1); mark(); }
    else if (e.key === "Enter") { e.preventDefault(); pick(); }
  }, true);

  // ---------- first-time tour (map only) ----------
  var STEPS = [
    { el: "#graph-focus", title: "This is your map", text: "Every part of your agency is a circle. Pick one and the map glides to it and opens its choices." },
    { el: ".rail", title: "Your buttons", text: "The same choices as the map, as buttons. Scroll, or use the arrow keys and Enter. Esc goes back." },
    { el: "#card", title: "What matters today", text: "Drafts waiting, money spent and your next step. While the team works, you watch it happen here." },
    { el: '.nav a[href="/queue"]', title: "Approvals", text: "Everything the agents make waits here for your OK. Nothing goes out until you approve it." },
    { el: "#search-btn", title: "Jump anywhere", text: "Press Ctrl+K (or /) and type: a product, a draft, “settings”. Enter takes you there." },
  ];
  function tour() {
    var i = 0, spot = document.createElement("div"), tip = document.createElement("div");
    spot.className = "tour-spot"; tip.className = "tour-tip"; tip.setAttribute("role", "dialog"); tip.setAttribute("aria-label", "Tour");
    document.body.appendChild(spot); document.body.appendChild(tip);
    function end() { spot.remove(); tip.remove(); store("agency-tour-done", "1"); document.removeEventListener("keydown", key, true); }
    function key(e) {
      if (e.key === "Escape") { e.preventDefault(); e.stopImmediatePropagation(); end(); }
      else if (e.key === "ArrowRight" || e.key === "Enter") { e.preventDefault(); e.stopImmediatePropagation(); go(i + 1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); e.stopImmediatePropagation(); go(i - 1); }
    }
    function go(n) {
      if (n < 0) return; if (n >= STEPS.length) return end();
      i = n; var s = STEPS[i], el = document.querySelector(s.el);
      var r = el ? el.getBoundingClientRect() : { left: innerWidth / 2 - 120, top: innerHeight / 2 - 120, width: 240, height: 240 };
      var pad = 8;
      Object.assign(spot.style, { left: r.left - pad + "px", top: r.top - pad + "px", width: r.width + pad * 2 + "px", height: r.height + pad * 2 + "px" });
      tip.innerHTML = "<h3>" + esc(s.title) + "</h3><p>" + esc(s.text) + '</p><div class="tour-row"><span class="tour-count">' + (i + 1) + " of " + STEPS.length + "</span>" +
        (i ? '<button type="button" class="tour-back">Back</button>' : '<button type="button" class="tour-skip">Skip</button>') +
        '<button type="button" class="tour-next">' + (i === STEPS.length - 1 ? "Done" : "Next") + "</button></div>";
      var tw = 320, th = tip.offsetHeight || 170, x, y;
      if (r.left + r.width + 24 + tw < innerWidth) { x = r.left + r.width + 20; y = r.top + r.height / 2 - th / 2; }        // right of it
      else if (r.left - 24 - tw > 0) { x = r.left - tw - 20; y = r.top + r.height / 2 - th / 2; }                             // left of it
      else { x = r.left + r.width / 2 - tw / 2; y = r.top + r.height + 20; if (y + th > innerHeight) y = r.top - th - 20; }    // below / above
      tip.style.left = Math.max(12, Math.min(x, innerWidth - tw - 12)) + "px"; tip.style.top = Math.max(12, Math.min(y, innerHeight - th - 12)) + "px";
      tip.querySelector(".tour-next").onclick = function () { go(i + 1); };
      var b = tip.querySelector(".tour-back"); if (b) b.onclick = function () { go(i - 1); };
      var sk = tip.querySelector(".tour-skip"); if (sk) sk.onclick = end;
      tip.querySelector(".tour-next").focus();
    }
    document.addEventListener("keydown", key, true);
    go(0);
  }

  // ---------- start ----------
  document.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("#search-btn")) open(); });
  window.Agency = { toast: toast, search: open, tour: tour, esc: esc };
  if (document.body.dataset.page === "map") {
    var want = new URLSearchParams(location.search).get("tour");
    if (want === "1" || (want !== "0" && !store("agency-tour-done"))) window.addEventListener("agency:map-ready", function () { setTimeout(tour, 600); }, { once: true });
  }
})();
