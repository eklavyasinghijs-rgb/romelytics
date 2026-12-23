(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const API = "";

  const state = {
    meta: null,
    filters: { q: "", nb: "", rt: "", minr: "", sort: "score_desc" },
    page: 1,
    pageSize: 24,
    list: null,
    listScroll: 0,
    detail: { id: null, sort: "recent", page: 1, pageSize: 10, data: null, explainReview: null },
  };

  /* ---------- helpers ---------- */
  const esc = (v) =>
    String(v == null ? "" : v)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const int = (n) => Number(n || 0).toLocaleString("en-US");
  const score3 = (v) => (v == null ? "—" : Number(v).toFixed(3));
  const pct1 = (v) => (v == null ? "—" : (Number(v) * 100).toFixed(1) + "%");
  const label = (v) => (v == null ? "none" : v >= 0.05 ? "positive" : v <= -0.05 ? "negative" : "neutral");
  const debounce = (fn, ms) => {
    let t = null;
    return function () {
      const args = arguments;
      clearTimeout(t);
      t = setTimeout(() => fn.apply(null, args), ms);
    };
  };
  const distBar = (pos, neu, neg) => {
    const total = (pos || 0) + (neu || 0) + (neg || 0) || 1;
    return '<div class="dist-bar" title="Positive / neutral / negative share">' +
      '<span class="pos" style="width:' + (100 * (pos || 0) / total).toFixed(1) + '%"></span>' +
      '<span class="neu" style="width:' + (100 * (neu || 0) / total).toFixed(1) + '%"></span>' +
      '<span class="neg" style="width:' + (100 * (neg || 0) / total).toFixed(1) + '%"></span></div>';
  };
  const roomClass = (rt) => "rt-" + String(rt || "").toLowerCase().replace(/[^a-z]+/g, "-");
  const photoHtml = (h) => {
    const img = h.picture_url
      ? '<img src="/api/photo/' + esc(h.id) + '" alt="Photo of ' + esc(h.name) + '" loading="lazy" decoding="async" ' +
        "onerror=\"this.parentNode.classList.add('no-photo');this.remove()\">"
      : "";
    return '<div class="hotel-fallback"><span>' + esc(h.room_type || "Stay") + '</span></div>' + img;
  };
  const pagerHtml = (page, pages) => {
    if (pages <= 1) return "";
    let html = '<button type="button" class="btn" data-page="' + (page - 1) + '"' + (page <= 1 ? " disabled" : "") + '>← Previous</button>' +
      '<span>Page ' + page + " of " + int(pages) + '</span>' +
      '<button type="button" class="btn" data-page="' + (page + 1) + '"' + (page >= pages ? " disabled" : "") + '>Next →</button>';
    return html;
  };

  /* ---------- meta / summary ---------- */
  async function loadMeta() {
    try {
      const res = await fetch(API + "/api/meta");
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      state.meta = data;
      const nbSel = $("fNb");
      data.neighbourhoods.forEach((n) => {
        const opt = document.createElement("option");
        opt.value = n.name;
        opt.textContent = n.name + " (" + int(n.hotels) + " hotels)";
        nbSel.appendChild(opt);
      });
      const rtSel = $("fRt");
      data.room_types.forEach((rt) => {
        const opt = document.createElement("option");
        opt.value = rt;
        opt.textContent = rt;
        rtSel.appendChild(opt);
      });
      const t = data.totals;
      $("sumHotels").textContent = int(t.hotels);
      $("sumReviews").textContent = int(t.reviews_scored);
      $("sumHybrid").textContent = score3(t.avg_hybrid);
      const pill = $("dbPill");
      pill.textContent = "● Live · MySQL connected";
      pill.classList.remove("offline");
    } catch (err) {
      const pill = $("dbPill");
      pill.textContent = "● Backend not reachable";
      pill.classList.add("offline");
    }
  }

  /* ---------- hotel list ---------- */
  function hotelCardHtml(h) {
    const cls = h.avg_hybrid == null ? "none" : label(h.avg_hybrid);
    const badge = h.avg_hybrid == null
      ? '<span class="hotel-badge st-none">No scored reviews</span>'
      : '<span class="hotel-badge st-' + cls + '">Hybrid ' + score3(h.avg_hybrid) + " · " + cls + "</span>";
    const meta = [h.neighbourhood, h.room_type, h.host ? "Host: " + h.host : null].filter(Boolean).join(" · ");
    return '<button type="button" class="hotel-card" data-hotel-id="' + esc(h.id) + '">' +
      '<div class="hotel-media ' + roomClass(h.room_type) + '">' + photoHtml(h) + badge + "</div>" +
      '<div class="hotel-body">' +
        '<h3 class="hotel-name" title="' + esc(h.name) + '">' + esc(h.name) + "</h3>" +
        '<p class="hotel-meta">' + esc(meta) + "</p>" +
        '<div class="hotel-scores">' +
          '<div class="score-box"><span>Ranked</span><b>' + score3(h.ranked_score) + "</b></div>" +
          '<div class="score-box"><span>Hybrid</span><b>' + score3(h.avg_hybrid) + "</b></div>" +
          '<div class="score-box"><span>Lexical</span><b>' + score3(h.avg_lexical) + "</b></div>" +
          '<div class="score-box"><span>VADER</span><b>' + score3(h.avg_vader) + "</b></div>" +
        "</div>" +
        distBar(h.positive, h.neutral, h.negative) +
        '<div class="hotel-foot"><span>' +
          (h.review_count ? int(h.review_count) + " reviews · " + pct1(h.pos_share) + " positive" : "No reviews yet") +
        '</span><span class="open-link">View reviews →</span></div>' +
      "</div></button>";
  }

  function renderHotels() {
    const d = state.list;
    const grid = $("hotelGrid");
    if (!d) return;
    $("listCount").textContent = d.total
      ? "Showing " + int((d.page - 1) * d.page_size + 1) + "–" + int(Math.min(d.page * d.page_size, d.total)) +
        " of " + int(d.total) + " hotels"
      : "No hotels match these filters.";
    grid.innerHTML = d.hotels.length
      ? d.hotels.map(hotelCardHtml).join("")
      : '<div class="empty-state">No hotels match these filters. Try another neighbourhood or clear the search.</div>';
    $("pager").innerHTML = pagerHtml(d.page, d.pages);
  }

  async function loadHotels() {
    const f = state.filters;
    const p = new URLSearchParams();
    if (f.q) p.set("q", f.q);
    if (f.nb) p.set("neighbourhood", f.nb);
    if (f.rt) p.set("room_type", f.rt);
    if (f.minr) p.set("min_reviews", f.minr);
    p.set("sort", f.sort);
    p.set("page", state.page);
    p.set("page_size", state.pageSize);
    $("hotelGrid").innerHTML = '<div class="empty-state">Loading hotels…</div>';
    $("pager").innerHTML = "";
    try {
      const res = await fetch(API + "/api/hotels?" + p.toString());
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (data.page > data.pages) {
        state.page = data.pages;
        return loadHotels();
      }
      state.list = data;
      renderHotels();
    } catch (err) {
      $("hotelGrid").innerHTML = '<div class="empty-state">Could not load hotels: ' + esc(err.message) + "</div>";
      $("listCount").textContent = "";
    }
  }

  /* ---------- hotel detail ---------- */
  function reviewRowHtml(rv) {
    const cls = "st-" + (rv.sentiment || label(rv.hybrid_score));
    const active = state.detail.explainReview != null && String(state.detail.explainReview) === String(rv.review_id);
    return '<div class="review-row' + (active ? " active" : "") + '" role="button" tabindex="0" data-review-id="' + esc(rv.review_id) + '">' +
      '<div class="review-top"><span class="sent-badge ' + cls + '">' + esc(rv.sentiment || label(rv.hybrid_score)) + " · hybrid " + score3(rv.hybrid_score) + "</span>" +
      '<span class="review-date">' + esc(rv.date || "—") + "</span></div>" +
      '<p class="review-text">' + esc(rv.comments || "(no text)") + "</p>" +
      '<div class="review-scores"><span>Lexical <b>' + score3(rv.lexical_score) + "</b></span>" +
      (rv.language && rv.language !== "en"
        ? '<span>Model <b>' + score3(rv.model_polarity) + "</b></span><span>Lang <b>" + esc(rv.language) + "</b></span>"
        : '<span>VADER <b>' + score3(rv.vader_compound) + "</b></span>") +
      '<span>Hybrid <b>' + score3(rv.hybrid_score) + '</b></span><span class="review-open-hint">See NLP steps →</span></div></div>';
  }

  function renderDetail() {
    const d = state.detail.data;
    if (!d) return;
    const h = d.hotel, s = d.sentiment, rv = d.reviews;
    const cls = s.avg_hybrid == null ? "neutral" : label(s.avg_hybrid);
    const total = (s.positive || 0) + (s.neutral || 0) + (s.negative || 0) || 1;
    const meta = [
      h.neighbourhood, h.room_type, h.host ? "Host: <b>" + esc(h.host) + "</b>" : null,
      h.rating == null ? null : "<b>" + h.rating.toFixed(2) + " ★</b>",
    ].filter(Boolean).join(" · ");
    const facts = [
      h.accommodates ? "Guests: " + esc(h.accommodates) : null,
      h.bedrooms != null ? "Bedrooms: " + esc(h.bedrooms) : null,
      h.beds != null ? "Beds: " + esc(h.beds) : null,
      h.bathrooms ? esc(h.bathrooms) : null,
    ].filter(Boolean).join(" · ");

    const hotelHtml =
      '<div class="card hotel-panel">' +
        '<div class="hotel-head">' +
          '<div class="hotel-photo hotel-media ' + roomClass(h.room_type) + '">' + photoHtml(h) + "</div>" +
          '<div class="hotel-info">' +
            '<h2>' + esc(h.name) + "</h2>" +
            '<div class="meta">' + meta + "</div>" +
            (facts ? '<div class="meta">' + facts + "</div>" : "") +
            '<div class="hotel-scores4">' +
              '<div class="score-box"><span>Ranked score</span><b class="st-' + cls + '">' + score3(s.ranked_score) + "</b></div>" +
              '<div class="score-box"><span>Avg hybrid</span><b>' + score3(s.avg_hybrid) + "</b></div>" +
              '<div class="score-box"><span>Avg lexical</span><b>' + score3(s.avg_lexical) + "</b></div>" +
              '<div class="score-box"><span>Avg VADER</span><b>' + score3(s.avg_vader) + "</b></div>" +
              '<div class="score-box"><span>NLP rank</span><b>' + (s.rank == null ? "—" : "#" + int(s.rank)) + "</b></div>" +
            "</div>" +
            distBar(s.positive, s.neutral, s.negative) +
            '<div class="dist-legend">' +
              '<span class="st-positive">Positive <b>' + pct1(s.pos_share) + "</b> (" + int(s.positive) + ")</span>" +
              '<span class="st-neutral">Neutral <b>' + pct1(s.neutral / total) + "</b> (" + int(s.neutral) + ")</span>" +
              '<span class="st-negative">Negative <b>' + pct1(s.neg_share) + "</b> (" + int(s.negative) + ")</span>" +
              "<span>" + int(s.review_count) + " scored reviews" + (s.rank == null ? "" : " · rank #" + int(s.rank) + " of " + int(s.rank_total)) + "</span>" +
            "</div>" +
            (h.description ? '<p class="desc">' + esc(h.description) + "</p>" : "") +
            (h.listing_url ? '<div><a class="open-link" href="' + esc(h.listing_url) + '" target="_blank" rel="noopener">View on Airbnb ↗</a></div>' : "") +
          "</div>" +
        "</div>" +
      "</div>";

    const revStart = rv.total ? (rv.page - 1) * rv.page_size + 1 : 0;
    const revEnd = Math.min(rv.page * rv.page_size, rv.total || 0);
    const revNote = !rv.total ? ""
      : rv.total === 1 ? "This hotel has only 1 review in the database."
      : rv.pages > 1 ? "Use the pages below to read the other reviews."
      : "";
    const reviewsHtml =
      '<div class="card reviews-card">' +
        (rv.total ?
          '<div class="reviews-head"><div><h3>Reviews of this hotel (' + int(rv.total) + ")</h3>" +
            '<span class="hint" id="revRange">Showing ' + int(revStart) + "–" + int(revEnd) + " of " + int(rv.total) + " reviews. " +
              "Click a review to see the NLP steps." + (revNote ? " " + revNote : "") + "</span></div>" +
            '<div class="rev-controls">' +
            '<select id="revSort" aria-label="Sort reviews">' +
              '<option value="recent"' + (d.sort === "recent" ? " selected" : "") + ">Newest first</option>" +
              '<option value="best"' + (d.sort === "best" ? " selected" : "") + ">Highest hybrid score</option>" +
              '<option value="worst"' + (d.sort === "worst" ? " selected" : "") + ">Lowest hybrid score</option>" +
            "</select>" +
            '<select id="revSize" aria-label="Reviews per page">' +
              [10, 20, 50, 100].map((n) => '<option value="' + n + '"' + (d.reviews.page_size === n ? " selected" : "") + ">" + n + " per page</option>").join("") +
            "</select></div></div>" +
          '<div class="review-list">' + rv.items.map(reviewRowHtml).join("") + "</div>" +
          '<div class="pager" id="revPager">' + pagerHtml(rv.page, rv.pages) + "</div>"
          : '<div class="empty-state">This hotel has no review text to score yet.</div>') +
      "</div>";

    $("hotelDetail").innerHTML =
      '<div class="detail-top"><button type="button" class="btn" id="backBtn">← All hotels</button>' +
      '<span class="hint">Hotel details and review sentiment</span></div>' +
      hotelHtml + reviewsHtml +
      '<div class="explain" id="explainPanel"><div class="card explain-card"><span class="hint">Pick a review above to see how the NLP scored it.</span></div></div>';
  }

  async function loadHotel() {
    const d = state.detail;
    const p = new URLSearchParams({ sort: d.sort, page: d.page, page_size: d.pageSize });
    try {
      const res = await fetch(API + "/api/hotels/" + encodeURIComponent(d.id) + "?" + p.toString());
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (String(state.detail.id) !== String(d.id)) return;
      state.detail.data = data;
      state.detail.explainReview = null;
      renderDetail();
    } catch (err) {
      $("hotelDetail").innerHTML =
        '<div class="detail-top"><button type="button" class="btn" id="backBtn">← All hotels</button></div>' +
        '<div class="empty-state">Could not load this hotel: ' + esc(err.message) + "</div>";
    }
  }

  function showList() {
    $("detailView").hidden = true;
    $("filterBar").hidden = false;
    $("listView").hidden = false;
    document.querySelector(".list-bar").hidden = false;
    state.detail.id = null;
    window.scrollTo({ top: state.listScroll, behavior: "auto" });
  }

  function openHotel(id) {
    state.listScroll = window.scrollY;
    state.detail = { id: String(id), sort: "recent", page: 1, pageSize: 10, data: null, explainReview: null };
    $("listView").hidden = true;
    $("filterBar").hidden = true;
    document.querySelector(".list-bar").hidden = true;
    $("detailView").hidden = false;
    $("hotelDetail").innerHTML = '<div class="empty-state">Loading hotel…</div>';
    window.scrollTo({ top: 0, behavior: "auto" });
    loadHotel();
  }

  /* ---------- NLP explanation ---------- */
  function wordChips(list, cls) {
    return (list || []).length
      ? list.map((w) => '<span class="word-chip ' + cls + '">' + esc(w) + "</span>").join("")
      : '<span class="muted">None</span>';
  }

  function renderExplain(data) {
    const ex = data.explain, rv = data.review, h = data.hotel;
    const cls = "st-" + (ex.hybrid_sentiment || "neutral");
    const v = ex.vader;
    const m = ex.model;
    const lang = ex.language || "en";
    const bar = (val, c) =>
      '<div class="vader-bar"><span style="width:' + (100 * Math.max(0, Math.min(1, val))).toFixed(1) + "%;background:" + c + '"></span></div>';
    const toks = (list) => (list || []).length
      ? list.map((w) => '<span class="tok">' + esc(w) + "</span>").join("")
      : '<span class="muted">None</span>';
    const clausesHtml = (ex.clauses || []).map((c, i) =>
      '<div class="nlp-clause"><div class="nlp-clause-head"><b>Clause ' + (i + 1) + "</b> · weight " + c.weight + " · score " + score3(c.score) + "</div>" +
      "<p>" + esc(c.text) + "</p>" +
      '<div class="nlp-matches">' + (c.matches.length
        ? c.matches.map((m) =>
            '<span class="word-chip ' + (m.type === "negation" ? "w-negation" : m.type === "positive" ? "w-positive" : m.type === "negative" ? "w-negative" : "w-neutral") + '">' +
            esc(m.word) + (m.negated ? " (negated)" : "") + " <small>×" + m.weight + "</small></span>").join("")
        : '<span class="muted">No lexicon word in this clause</span>') + "</div>" +
      '<div class="nlp-clause-scores">positive hits ' + score3(c.positive_hits) + " · negative hits " + score3(c.negative_hits) + " · neutral hits " + score3(c.neutral_hits) + "</div></div>"
    ).join("");

    $("explainPanel").innerHTML =
      '<div class="card explain-card">' +
        '<div class="explain-head"><h3>How the NLP scored this review</h3>' +
          '<span class="hint">' + esc(h.name || "") + (rv.date ? " · " + esc(rv.date) : "") + "</span></div>" +
        '<div class="nlp-steps">' +
          '<div class="nlp-step span-2"><h5>Step 1 · Review text</h5><p class="nlp-review">' + esc(ex.review || "(no text)") + "</p></div>" +
          '<div class="nlp-step"><h5>Step 2 · Tokens <small>(' + ex.tokens.length + " words, lower case, letters only)</small></h5><div class=\"tok-list\">" + toks(ex.tokens) + "</div></div>" +
          '<div class="nlp-step"><h5>Step 3 · ' + (lang === "en" ? "Stemmed tokens <small>(Porter stemmer)</small>" : "Lower-case tokens") + '</h5><div class="tok-list">' + toks(ex.stemmed) + "</div></div>" +
          '<div class="nlp-step"><h5>Step 4 · Negations <small>(next 4 words flip polarity)</small></h5><div class="tok-list">' +
            (ex.negations.length ? ex.negations.map((w) => '<span class="word-chip w-negation">' + esc(w) + "</span>").join("") : '<span class="muted">None</span>') + "</div></div>" +
          '<div class="nlp-step"><h5>Step 5 · Clauses and lexicon matches <small>(split at but / however / although …; last clause has more weight)</small></h5>' + clausesHtml + "</div>" +
          '<div class="nlp-step"><h5>Step 6 · Lexicon matching</h5>' +
            '<div class="nlp-lexrow"><span>Positive:</span><div>' + wordChips(ex.positive_words, "w-positive") + "</div></div>" +
            '<div class="nlp-lexrow"><span>Negative:</span><div>' + wordChips(ex.negative_words, "w-negative") + "</div></div>" +
            '<div class="nlp-lexrow"><span>Neutral:</span><div>' + wordChips(ex.neutral_words, "w-neutral") + "</div></div>" +
          "</div>" +
          '<div class="nlp-step"><h5>Step 7 · Lexical score</h5><p>(positive hits − negative hits) / all lexicon hits = (' + score3(ex.pos_hits) + " − " + score3(ex.neg_hits) + ") / " + score3(ex.lexicon_hits_total) + " = <b>" + score3(ex.lexical_score) + "</b></p>" +
            (ex.lexicon_hits_total === 0 ? '<p class="muted">No lexicon word matched, so the lexical score is 0.</p>' : "") + "</div>" +
          (v
            ? '<div class="nlp-step"><h5>Step 8 · VADER scores <small>(NLTK SentimentIntensityAnalyzer)</small></h5>' +
                '<div class="vader-grid">' +
                  "<div><span>Positive</span>" + bar(v.pos, "#34d399") + "<b>" + v.pos.toFixed(3) + "</b></div>" +
                  "<div><span>Neutral</span>" + bar(v.neu, "#94a3b8") + "<b>" + v.neu.toFixed(3) + "</b></div>" +
                  "<div><span>Negative</span>" + bar(v.neg, "#fb7185") + "<b>" + v.neg.toFixed(3) + "</b></div>" +
                  "<div><span>Compound</span>" + bar((v.compound + 1) / 2, "#818cf8") + "<b>" + v.compound.toFixed(3) + "</b></div>" +
                "</div></div>"
            : '<div class="nlp-step"><h5>Step 8 · Model polarity <small>(multilingual sentiment model)</small></h5>' +
                (m
                  ? '<p>Language: <b>' + esc(lang) + '</b></p>' +
                    '<div class="vader-grid">' +
                      "<div><span>Polarity</span>" + bar((m.polarity + 1) / 2, "#818cf8") + "<b>" + score3(m.polarity) + "</b></div>" +
                    "</div><p class=\"muted\">VADER does not run on this language.</p>"
                  : '<p class="muted">No model score stored.</p>') +
                "</div>") +
          '<div class="nlp-step span-2"><h5>Step 9 · Hybrid score and final label</h5>' +
            (v
              ? "<p>hybrid = 0.35 × lexical + 0.65 × VADER compound = 0.35 × (" + score3(ex.lexical_score) + ") + 0.65 × (" + score3(v.compound) + ") = <b>" + score3(ex.hybrid_score) + "</b></p>"
              : (m
                ? (lang === "other"
                  ? "<p>hybrid = model polarity = <b>" + score3(ex.hybrid_score) + "</b></p>"
                  : "<p>hybrid = 0.35 × lexical + 0.65 × model polarity = 0.35 × (" + score3(ex.lexical_score) + ") + 0.65 × (" + score3(m.polarity) + ") = <b>" + score3(ex.hybrid_score) + "</b></p>")
                : "<p>hybrid = lexical = <b>" + score3(ex.hybrid_score) + "</b></p>")) +
            '<div class="nlp-final-label"><span class="sent-badge ' + cls + '">' + esc(ex.hybrid_sentiment) + "</span>" +
            '<span class="hint">Thresholds: ≥ 0.05 positive · ≤ −0.05 negative · else neutral.' +
              (lang === "en" ? " VADER-only label: " + esc(ex.vader_sentiment) : "") + "</span></div>" +
          "</div>" +
        "</div></div>";
  }

  async function openExplain(reviewId) {
    state.detail.explainReview = String(reviewId);
    document.querySelectorAll(".review-row").forEach((el) => {
      el.classList.toggle("active", el.getAttribute("data-review-id") === String(reviewId));
    });
    const panel = $("explainPanel");
    if (panel) panel.innerHTML = '<div class="card explain-card"><span class="hint">Running the NLP steps…</span></div>';
    try {
      const res = await fetch(API + "/api/review/" + encodeURIComponent(reviewId));
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      if (String(state.detail.explainReview) !== String(reviewId)) return;
      renderExplain(data);
      const p = $("explainPanel");
      if (p && p.scrollIntoView) p.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (err) {
      if (panel) panel.innerHTML = '<div class="card explain-card"><span class="hint">Could not load this review: ' + esc(err.message) + "</span></div>";
    }
  }

  /* ---------- events ---------- */
  function bindEvents() {
    const setFilter = (key, value) => {
      state.filters[key] = value;
      state.page = 1;
      loadHotels();
    };
    $("fNb").addEventListener("change", (e) => setFilter("nb", e.target.value));
    $("fRt").addEventListener("change", (e) => setFilter("rt", e.target.value));
    $("fMin").addEventListener("change", (e) => setFilter("minr", e.target.value));
    $("fSort").addEventListener("change", (e) => setFilter("sort", e.target.value));
    $("fQ").addEventListener("input", debounce((e) => setFilter("q", e.target.value.trim()), 300));
    $("resetBtn").addEventListener("click", () => {
      $("fQ").value = "";
      $("fNb").value = "";
      $("fRt").value = "";
      $("fMin").value = "";
      $("fSort").value = "score_desc";
      state.filters = { q: "", nb: "", rt: "", minr: "", sort: "score_desc" };
      state.page = 1;
      loadHotels();
    });

    $("hotelGrid").addEventListener("click", (ev) => {
      const card = ev.target.closest("[data-hotel-id]");
      if (card) openHotel(card.getAttribute("data-hotel-id"));
    });
    $("pager").addEventListener("click", (ev) => {
      const btn = ev.target.closest("[data-page]");
      if (!btn || btn.disabled) return;
      state.page = Number(btn.getAttribute("data-page"));
      window.scrollTo({ top: 0, behavior: "auto" });
      loadHotels();
    });

    const detail = $("hotelDetail");
    detail.addEventListener("click", (ev) => {
      if (ev.target.closest("#backBtn")) {
        showList();
        return;
      }
      const revPage = ev.target.closest("#revPager [data-page]");
      if (revPage && !revPage.disabled) {
        state.detail.page = Number(revPage.getAttribute("data-page"));
        loadHotel();
        return;
      }
      const row = ev.target.closest("[data-review-id]");
      if (row) openExplain(row.getAttribute("data-review-id"));
    });
    detail.addEventListener("keydown", (ev) => {
      if ((ev.key === "Enter" || ev.key === " ") && ev.target.classList && ev.target.classList.contains("review-row")) {
        ev.preventDefault();
        openExplain(ev.target.getAttribute("data-review-id"));
      }
    });
    detail.addEventListener("change", (ev) => {
      if (ev.target && ev.target.id === "revSort") {
        state.detail.sort = ev.target.value;
        state.detail.page = 1;
        loadHotel();
      }
      if (ev.target && ev.target.id === "revSize") {
        state.detail.pageSize = Number(ev.target.value) || 10;
        state.detail.page = 1;
        loadHotel();
      }
    });
  }

  async function init() {
    bindEvents();
    await loadMeta();
    await loadHotels();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
