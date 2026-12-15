(function () {
  "use strict";
  var state = { project: null, view: "read", id: null, ref: { from: null, to: "WORKTREE" } };
  var $ = function (s) { return document.querySelector(s); };

  function el(tag, attrs, kids) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") e.textContent = attrs[k];
      else if (k.indexOf("on") === 0) e.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] !== false && attrs[k] != null) e.setAttribute(k, attrs[k] === true ? "" : attrs[k]);
    });
    (kids || []).forEach(function (c) { e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return e;
  }
  function setStatus(t) { $("#status").textContent = t || ""; }
  function api(path, opts) {
    return fetch(path, opts).then(function (r) {
      return r.json().then(function (j) {
        if (!r.ok) throw new Error(j.error || r.statusText);
        return j;
      });
    });
  }
  function store(key, val) {
    try {
      if (val === undefined) return localStorage.getItem("draftline:" + key);
      if (val === null) localStorage.removeItem("draftline:" + key);
      else localStorage.setItem("draftline:" + key, val);
    } catch (e) { /* storage unavailable */ }
    return null;
  }

  function route() {
    var parts = (location.hash || "").replace(/^#\/?/, "").split("/");
    var view = ["read", "edit", "review", "stats"].indexOf(parts[0]) >= 0 ? parts[0] : "read";
    var id = parts[1] ? decodeURIComponent(parts[1]) : null;
    var secs = state.project.sections;
    if (!id || !secs.some(function (s) { return s.id === id; })) id = store("last") || (secs[0] && secs[0].id);
    if (!secs.some(function (s) { return s.id === id; })) id = secs[0] && secs[0].id;
    state.view = view; state.id = id;
    render();
  }
  function go(view, id) { location.hash = "#/" + view + "/" + encodeURIComponent(id || state.id || ""); }

  function renderChrome() {
    var p = state.project;
    $("#title").textContent = p.title;
    document.title = p.title + " - Draftline";
    var d = $("#disclaimer");
    if (p.disclaimer) { d.hidden = false; d.textContent = p.disclaimer; } else d.hidden = true;
    var toc = $("#toc");
    toc.textContent = "";
    p.sections.forEach(function (s) {
      var a = el("a", { href: "#/" + state.view + "/" + encodeURIComponent(s.id) }, [
        el("span", { class: "words", text: s.words + " w" })
      ]);
      if (s.number) a.appendChild(el("span", { class: "num", text: s.number }));
      a.appendChild(document.createTextNode(s.title));
      if (s.id === state.id) a.setAttribute("aria-current", "page");
      a.addEventListener("click", closeDrawer);
      toc.appendChild(a);
    });
    document.querySelectorAll(".tab").forEach(function (t) {
      t.setAttribute("aria-selected", String(t.dataset.view === state.view));
    });
  }

  function render() {
    renderChrome();
    store("last", state.id);
    var v = $("#view");
    v.textContent = "";
    window.scrollTo(0, 0);
    var fn = { read: viewRead, edit: viewEdit, review: viewReview, stats: viewStats }[state.view];
    fn(v).catch(function (e) { v.appendChild(el("p", { class: "muted", text: "Could not load: " + e.message })); });
  }

  function neighbours() {
    var secs = state.project.sections;
    var i = secs.findIndex(function (s) { return s.id === state.id; });
    return { prev: secs[i - 1], next: secs[i + 1] };
  }

  function viewRead(v) {
    return api("/api/sections/" + encodeURIComponent(state.id)).then(function (s) {
      var size = parseFloat(store("fontsize")) || 1.05;
      var box = el("article", { class: "reader" });
      box.style.setProperty("--reader", size + "rem");
      box.innerHTML = s.html; // server-rendered from escaped Markdown
      function bump(d) {
        size = Math.min(1.8, Math.max(.85, size + d));
        store("fontsize", String(size));
        box.style.setProperty("--reader", size + "rem");
      }
      v.appendChild(el("div", { class: "toolbar" }, [
        el("button", { class: "btn", "aria-label": "Smaller text", text: "A-", onclick: function () { bump(-.1); } }),
        el("button", { class: "btn", "aria-label": "Larger text", text: "A+", onclick: function () { bump(.1); } }),
        el("span", { class: "muted", text: s.words + " words" })
      ]));
      v.appendChild(box);
      var n = neighbours();
      v.appendChild(el("div", { class: "pager" }, [
        n.prev ? el("button", { class: "btn", text: "\u2190 " + n.prev.title, onclick: function () { go("read", n.prev.id); } }) : el("span"),
        n.next ? el("button", { class: "btn", text: n.next.title + " \u2192", onclick: function () { go("read", n.next.id); } }) : el("span")
      ]));
    });
  }

  function viewEdit(v) {
    return api("/api/sections/" + encodeURIComponent(state.id)).then(function (s) {
      var draft = store("draft:" + s.id);
      var ta = el("textarea", { "aria-label": "Markdown for " + s.title, spellcheck: "true" });
      ta.value = draft != null ? draft : s.markdown;
      var count = el("span", { class: "muted" });
      function update() {
        count.textContent = (ta.value.trim() ? ta.value.trim().split(/\s+/).length : 0) + " words" +
          (draft != null || ta.value !== s.markdown ? " \u00b7 unsaved changes" : "");
      }
      ta.addEventListener("input", function () {
        store("draft:" + s.id, ta.value); draft = ta.value; update();
      });
      var save = el("button", { class: "btn primary", text: "Save", onclick: function () {
        save.disabled = true;
        api("/api/sections/" + encodeURIComponent(s.id), {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ content: ta.value })
        }).then(function () {
          store("draft:" + s.id, null); draft = null; s.markdown = ta.value;
          setStatus("Saved"); setTimeout(setStatus, 2500); update();
          return api("/api/project").then(function (p) { state.project = p; renderChrome(); });
        }).catch(function (e) {
          setStatus("Not saved: draft kept on this device");
          v.appendChild(el("p", { class: "muted", text: "Save failed (" + e.message + "). Your draft is stored locally; try again when you are back online." }));
        }).then(function () { save.disabled = false; });
      } });
      var discard = el("button", { class: "btn", text: "Discard draft", onclick: function () {
        store("draft:" + s.id, null); render();
      } });
      v.appendChild(el("div", { class: "toolbar" }, [save, discard, count]));
      v.appendChild(ta);
      update();
    });
  }

  function refSelect(label, value, onchange) {
    var sel = el("select", { "aria-label": label });
    state.project.refs.forEach(function (r) {
      var o = el("option", { value: r, text: r });
      if (r === value) o.selected = true;
      sel.appendChild(o);
    });
    sel.addEventListener("change", function () { onchange(sel.value); });
    return sel;
  }

  function viewReview(v) {
    var refs = state.project.refs;
    if (!state.ref.from) state.ref.from = refs[2] || "HEAD";
    var result = el("div", { class: "redline" });
    function compare() {
      result.textContent = "Comparing\u2026";
      api("/api/diff?from=" + encodeURIComponent(state.ref.from) + "&to=" + encodeURIComponent(state.ref.to))
        .then(function (d) { result.innerHTML = d.html; }) // server-escaped redline markup
        .catch(function (e) { result.textContent = "Could not compare: " + e.message; });
    }
    v.appendChild(el("div", { class: "toolbar" }, [
      refSelect("Older version", state.ref.from, function (x) { state.ref.from = x; }),
      el("span", { text: "\u2192" }),
      refSelect("Newer version", state.ref.to, function (x) { state.ref.to = x; }),
      el("button", { class: "btn primary", text: "Compare", onclick: compare })
    ]));
    v.appendChild(result);
    var current = state.project.sections.find(function (s) { return s.id === state.id; });
    var notes = el("textarea", { "aria-label": "Review notes", placeholder: "Notes on this section (kept on this device)" });
    notes.value = store("notes:" + state.id) || "";
    notes.addEventListener("input", function () { store("notes:" + state.id, notes.value || null); });
    var box = el("div", { class: "notes" }, [
      el("h3", { text: "Review notes: " + (current ? current.title : "") }), notes,
      el("div", { class: "toolbar" }, [
        el("button", { class: "btn", text: "Copy all notes for a PR", onclick: function () {
          var out = state.project.sections.map(function (s) {
            var n = store("notes:" + s.id);
            return n ? "### " + s.title + "\n" + n : "";
          }).filter(Boolean).join("\n\n");
          if (!out) { setStatus("No notes yet"); return; }
          (navigator.clipboard ? navigator.clipboard.writeText(out) : Promise.reject()).then(
            function () { setStatus("Copied"); setTimeout(setStatus, 2000); },
            function () { notes.value = out; setStatus("Copy manually"); });
        } })
      ])
    ]);
    v.appendChild(box);
    compare();
    return Promise.resolve();
  }

  function viewStats(v) {
    return api("/api/stats").then(function (st) {
      v.appendChild(el("p", {}, [el("strong", { text: st.total_words + " words" }),
        document.createTextNode(" \u00b7 about " + st.reading_minutes + " min read \u00b7 " + st.section_count + " sections")]));
      var table = el("table", {}, [el("thead", {}, [el("tr", {}, [
        el("th", { text: "Section" }), el("th", { class: "n", text: "Words" }), el("th", { class: "n", text: "Min" })])])]);
      var body = el("tbody");
      st.sections.forEach(function (s) {
        body.appendChild(el("tr", {}, [el("td", { text: s.title }),
          el("td", { class: "n", text: String(s.words) }), el("td", { class: "n", text: String(s.reading_minutes) })]));
      });
      table.appendChild(body);
      v.appendChild(table);
    });
  }

  function openDrawer() { $("#drawer").classList.add("open"); $("#scrim").hidden = false; $("#menu").setAttribute("aria-expanded", "true"); }
  function closeDrawer() { $("#drawer").classList.remove("open"); $("#scrim").hidden = true; $("#menu").setAttribute("aria-expanded", "false"); }

  $("#menu").addEventListener("click", openDrawer);
  $("#scrim").addEventListener("click", closeDrawer);
  document.querySelectorAll(".tab").forEach(function (t) {
    t.addEventListener("click", function () { go(t.dataset.view); });
  });
  window.addEventListener("hashchange", function () { if (state.project) route(); });
  window.addEventListener("online", function () { setStatus("Back online"); setTimeout(setStatus, 2000); });
  window.addEventListener("offline", function () { setStatus("Offline"); });

  api("/api/project").then(function (p) { state.project = p; route(); }).catch(function (e) {
    $("#view").textContent = "Could not load the project: " + e.message;
  });

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
  }
})();
