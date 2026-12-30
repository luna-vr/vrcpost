"use strict";
/* VRCPost: 期限バッジ判定・並び替え・検索（クライアントJS） */

var HOUR = 60 * 60 * 1000;

/**
 * 期限バッジを判定する純粋関数（nodeからもテスト可能）。
 * @param {{category:string,eventStart:?string,eventEnd:?string,deadline:?string}} d
 * @param {number} nowMs 現在時刻（ミリ秒）
 * @returns {?{label:string,cls:string}} バッジ。なければ null（カテゴリ名表示のまま）
 */
function badgeFor(d, nowMs) {
  function ts(v) {
    if (!v) return null;
    var t = Date.parse(v);
    return isNaN(t) ? null : t;
  }
  if (d.category === "イベント") {
    var start = ts(d.eventStart), end = ts(d.eventEnd);
    if (end !== null && nowMs > end) return { label: "終了", cls: "gray" };
    if (start !== null && nowMs >= start && (end === null || nowMs <= end)) {
      return { label: "開催中", cls: "mint" };
    }
    if (start !== null && start > nowMs && start - nowMs <= 24 * HOUR) {
      return { label: "開催直前！", cls: "" };
    }
    return null;
  }
  if (d.category === "お得情報") {
    var dl = ts(d.deadline);
    if (dl === null) return null;
    if (nowMs > dl) return { label: "終了", cls: "gray" };
    if (dl - nowMs <= 24 * HOUR) return { label: "終了間際！", cls: "orange" };
    if (dl - nowMs <= 72 * HOUR) return { label: "まもなく終了", cls: "yellow" };
    return null;
  }
  return null;
}

function applyBadges(nowMs) {
  var els = document.querySelectorAll(".js-badge");
  els.forEach(function (el) {
    var b = badgeFor({
      category: el.getAttribute("data-category"),
      eventStart: el.getAttribute("data-event-start"),
      eventEnd: el.getAttribute("data-event-end"),
      deadline: el.getAttribute("data-deadline")
    }, nowMs);
    if (!b) return;
    el.textContent = b.label;
    el.className = "stamp js-badge" + (b.cls ? " " + b.cls : "");
    if (b.label === "終了") {
      var note = el.closest(".note, .article-head");
      if (note) note.classList.add("is-ended");
    }
  });
}

function setupSort() {
  var grid = document.querySelector(".grid[data-sortable]");
  var buttons = document.querySelectorAll("[data-sort]");
  if (!grid || !buttons.length) return;
  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      buttons.forEach(function (b) { b.classList.remove("on"); });
      btn.classList.add("on");
      var mode = btn.getAttribute("data-sort");
      var cards = Array.prototype.slice.call(grid.children);
      cards.sort(function (a, b) {
        if (mode === "deadline") {
          var av = a.getAttribute("data-due"), bv = b.getAttribute("data-due");
          var at = av ? Date.parse(av) : Infinity;
          var bt = bv ? Date.parse(bv) : Infinity;
          /* 終わったものは後ろへ */
          var now = Date.now();
          var aPast = at < now, bPast = bt < now;
          if (aPast !== bPast) return aPast ? 1 : -1;
          if (at !== bt) return at - bt;
        }
        return Date.parse(b.getAttribute("data-date")) - Date.parse(a.getAttribute("data-date"));
      });
      cards.forEach(function (c) { grid.appendChild(c); });
    });
  });
}

function setupSearch() {
  var input = document.getElementById("search-input");
  var results = document.getElementById("search-results");
  var dataEl = document.getElementById("search-data");
  if (!input || !results || !dataEl) return;
  var posts = [];
  try { posts = JSON.parse(dataEl.textContent); } catch (e) { posts = []; }

  function render(list, query) {
    results.textContent = "";
    if (!query) {
      var p = document.createElement("p");
      p.className = "search-hint";
      p.textContent = "キーワードを入れると記事を探せます。";
      results.appendChild(p);
      return;
    }
    if (!list.length) {
      var none = document.createElement("p");
      none.className = "search-hint";
      none.textContent = "見つかりませんでした。別の言葉で試してみてください。";
      results.appendChild(none);
      return;
    }
    list.forEach(function (post) {
      var card = document.createElement("article");
      card.className = "note";
      var pin = document.createElement("span"); pin.className = "pin"; card.appendChild(pin);
      var stamp = document.createElement("span");
      stamp.className = "stamp blue"; stamp.textContent = post.category; card.appendChild(stamp);
      var h = document.createElement("h3");
      var a = document.createElement("a");
      a.href = post.url; a.textContent = post.title; h.appendChild(a); card.appendChild(h);
      var meta = document.createElement("p");
      meta.className = "meta"; meta.textContent = post.date; card.appendChild(meta);
      if (post.summary) {
        var s = document.createElement("p");
        s.className = "note-summary"; s.textContent = post.summary; card.appendChild(s);
      }
      results.appendChild(card);
    });
  }

  function run() {
    var q = input.value.trim().toLowerCase();
    if (!q) { render([], ""); return; }
    var terms = q.split(/\s+/);
    var list = posts.filter(function (post) {
      var hay = (post.title + " " + post.summary + " " + post.category + " " +
        post.tags.join(" ") + " " + post.text).toLowerCase();
      return terms.every(function (t) { return hay.indexOf(t) !== -1; });
    });
    render(list, q);
  }
  input.addEventListener("input", run);
  var params = new URLSearchParams(location.search);
  if (params.get("q")) { input.value = params.get("q"); }
  run();
}

if (typeof document !== "undefined") {
  document.addEventListener("DOMContentLoaded", function () {
    applyBadges(Date.now());
    setupSort();
    setupSearch();
  });
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { badgeFor: badgeFor };
}
