/* GridReserve Agent — Interactive Controller (Taiwan Dot-Map, Single-Stage Telemetry, Plant Map N-1 & AI Chat) */
(function () {
  "use strict";

  const DATA = window.GRIDRESERVE_DATA || {};
  let apiOnline = false;
  let currentRateNum = 6.13;

  const LIGHT_META = {
    GREEN: { label: "綠燈", status: "供電充裕", color: "#00e476", glow: "rgba(0, 228, 118, 0.18)" },
    YELLOW: { label: "黃燈", status: "供電吃緊", color: "#facc15", glow: "rgba(250, 204, 21, 0.16)" },
    ORANGE: { label: "橘燈", status: "供電警戒", color: "#ff6a3d", glow: "rgba(255, 106, 61, 0.22)" },
    RED: { label: "紅燈", status: "限電警戒", color: "#ff3d40", glow: "rgba(255, 61, 64, 0.24)" },
    BLACK: { label: "黑燈", status: "限電準備", color: "#737373", glow: "rgba(140, 140, 140, 0.18)" },
  };

  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function classifyLight(rCap, rPct) {
    let code = "GREEN";
    let reason = `備轉 ${rCap.toFixed(1)} 萬瓩 > 90 且備轉率 ${rPct.toFixed(2)}% ≥ 10%`;
    if (rCap <= 50) {
      code = "BLACK";
      reason = `備轉 ${rCap.toFixed(1)} 萬瓩 ≤ 50 萬瓩（絕對容量門檻優先）`;
    } else if (rCap <= 90) {
      code = "RED";
      reason = `備轉 ${rCap.toFixed(1)} 萬瓩 ≤ 90 萬瓩（絕對容量門檻優先）`;
    } else if (rPct <= 6) {
      code = "ORANGE";
      reason = `備轉率 ${rPct.toFixed(2)}% ≤ 6%（供電警戒）`;
    } else if (rPct < 10) {
      code = "YELLOW";
      reason = `6% < 備轉率 ${rPct.toFixed(2)}% < 10%（供電吃緊）`;
    }
    return {
      code,
      label_zh: LIGHT_META[code].label,
      status_zh: LIGHT_META[code].status,
      reason,
      n1_ratio: Number((rCap / 130.0).toFixed(2)),
    };
  }

  function animateValue(el, start, end, duration, formatter) {
    const startTs = performance.now();
    const step = (now) => {
      const p = Math.min((now - startTs) / duration, 1);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = formatter(start + (end - start) * eased);
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  }

  const API_BASE = typeof window.GRIDRESERVE_API_BASE === "string"
    ? window.GRIDRESERVE_API_BASE.replace(/\/+$/, "")
    : "";

  async function checkApi() {
    if (window.location.protocol === "file:") return;
    if (!API_BASE && window.location.hostname.endsWith(".github.io")) return;
    try {
      const res = await fetch(`${API_BASE}/api/health`);
      if (res.ok) {
        apiOnline = true;
        const badge = document.getElementById("api-badge");
        if (badge) badge.classList.add("online");
        const txt = document.getElementById("api-text");
        if (txt) txt.textContent = "LIVE API";
      }
    } catch (_) {
      apiOnline = false;
    }
  }

  /* =========================================================================
     0 & 1. ADAPTIVE GLASS NAVBAR, REVEALS & DOT-MATRIX TAIWAN HERO CANVAS
     ========================================================================= */
  function initChromeAndHero() {
    const progressEl = document.getElementById("scroll-progress");
    const navbar = document.getElementById("navbar");
    const themedSections = Array.from(document.querySelectorAll("[data-theme]"));
    const revealEls = Array.from(document.querySelectorAll(".reveal"));
    const wordmark = document.getElementById("monumental-word");

    const burger = document.getElementById("nav-burger");
    const drawer = document.getElementById("nav-drawer");
    if (burger && drawer) {
      burger.addEventListener("click", () => {
        const open = drawer.classList.toggle("open");
        burger.setAttribute("aria-expanded", open ? "true" : "false");
        drawer.setAttribute("aria-hidden", open ? "false" : "true");
      });
      drawer.querySelectorAll("a").forEach((a) => {
        a.addEventListener("click", () => {
          drawer.classList.remove("open");
          burger.setAttribute("aria-expanded", "false");
        });
      });
    }

    const updateChrome = () => {
      const scrollTop = window.scrollY || window.pageYOffset || 0;
      const docH = Math.max(document.documentElement.scrollHeight - window.innerHeight, 1);
      progressEl.style.width = `${Math.min(100, (scrollTop / docH) * 100)}%`;

      let theme = "dark";
      for (const sec of themedSections) {
        const r = sec.getBoundingClientRect();
        if (r.top <= 42 && r.bottom >= 42) {
          theme = sec.dataset.theme;
          break;
        }
      }
      navbar.classList.remove("nav--dark", "nav--light", "nav--brand");
      navbar.classList.add(`nav--${theme}`);

      const vh = window.innerHeight || 900;
      revealEls.forEach((el) => {
        if (el.classList.contains("visible")) return;
        const rect = el.getBoundingClientRect();
        if (rect.top <= vh * 0.96 && rect.bottom >= 0) el.classList.add("visible");
      });

      if (wordmark && !wordmark.classList.contains("risen")) {
        const wr = wordmark.getBoundingClientRect();
        if (wr.top <= vh * 0.96) wordmark.classList.add("risen");
      }
    };

    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((e) => {
          if (e.isIntersecting) {
            e.target.classList.add("visible");
            io.unobserve(e.target);
          }
        });
      },
      { threshold: 0.04, rootMargin: "0px 0px -20px 0px" }
    );
    revealEls.forEach((el) => io.observe(el));

    window.addEventListener("scroll", updateChrome, { passive: true });
    window.addEventListener("hashchange", () => setTimeout(updateChrome, 80));
    updateChrome();

    initHeroTaiwanDotMap();

    // Cross-fade cycle on bottom 5-column strip
    const subs = Array.from(document.querySelectorAll(".logo-sub[data-alt]"));
    let toggled = false;
    setInterval(() => {
      toggled = !toggled;
      subs.forEach((el) => {
        if (!el.dataset.orig) el.dataset.orig = el.textContent;
        el.style.opacity = "0";
        setTimeout(() => {
          el.textContent = toggled ? el.dataset.alt : el.dataset.orig;
          el.style.opacity = "1";
        }, 280);
      });
    }, 4600);
  }

  function pointInPoly(x, y, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i][0], yi = poly[i][1];
      const xj = poly[j][0], yj = poly[j][1];
      const intersect = (yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-9) + xi;
      if (intersect) inside = !inside;
    }
    return inside;
  }

  function initHeroTaiwanDotMap() {
    const canvas = document.getElementById("hero-taiwan-canvas");
    const hero = document.getElementById("hero");
    const nodes = Array.from(document.querySelectorAll(".hero-node"));
    if (!canvas || !hero) return;
    const ctx = canvas.getContext("2d");
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Exact Taiwan Main Island outer coastline extracted from web/tw.svg (true aspect 0.5291)
    const taiwanPoly = [
      [0.4708, 0.1005], [0.5157, 0.0710], [0.5759, 0.0560], [0.6834, 0.0383], [0.7120, 0.0452],
      [0.6896, 0.0286], [0.7212, 0.0076], [0.7615, 0.0000], [0.7912, 0.0049], [0.8177, 0.0270],
      [0.8355, 0.0260], [0.8379, 0.0353], [0.8093, 0.0437], [0.8379, 0.0636], [0.8811, 0.0653],
      [0.8749, 0.0433], [0.9422, 0.0520], [0.9557, 0.0795], [1.0000, 0.0855], [0.9489, 0.1009],
      [0.9022, 0.1362], [0.9025, 0.1921], [0.9365, 0.2059], [0.9157, 0.2082], [0.9152, 0.2407],
      [0.8847, 0.2551], [0.8809, 0.2918], [0.8244, 0.3264], [0.7961, 0.3609], [0.8074, 0.3792],
      [0.7523, 0.4848], [0.7218, 0.5780], [0.6945, 0.6040], [0.6899, 0.6361], [0.6610, 0.6569],
      [0.6386, 0.6910], [0.5827, 0.7252], [0.5759, 0.7442], [0.5000, 0.7796], [0.4587, 0.8181],
      [0.4244, 0.8711], [0.4233, 0.9558], [0.4011, 0.9760], [0.4036, 1.0000], [0.3660, 0.9841],
      [0.3506, 0.9821], [0.3455, 0.9913], [0.3317, 0.9873], [0.3223, 0.9656], [0.3301, 0.9391],
      [0.2882, 0.8829], [0.2353, 0.8479], [0.1683, 0.8306], [0.1191, 0.8023], [0.1440, 0.8182],
      [0.1413, 0.8108], [0.0991, 0.7841], [0.0994, 0.7643], [0.0459, 0.6849], [0.0583, 0.6697],
      [0.0316, 0.6767], [0.0286, 0.6647], [0.0073, 0.6687], [0.0000, 0.6626], [0.0246, 0.6504],
      [0.0038, 0.6464], [0.0189, 0.6444], [0.0038, 0.6346], [0.0178, 0.6254], [0.0330, 0.5854],
      [0.0494, 0.5841], [0.0351, 0.5785], [0.0575, 0.5724], [0.0400, 0.5461], [0.0540, 0.5341],
      [0.0373, 0.5347], [0.0367, 0.5257], [0.0702, 0.4503], [0.1229, 0.4097], [0.1526, 0.3724],
      [0.1842, 0.3549], [0.1894, 0.3386], [0.2258, 0.3153], [0.2590, 0.2691], [0.3055, 0.2400],
      [0.3328, 0.2032], [0.3717, 0.1858], [0.3965, 0.1857],
    ];

    // Exact Mercator-calibrated station coordinates matching web/tw.svg
    const stations = [
      { x: 0.6381, y: 0.0499, color: "#00e476" }, // 林口 (121.30E, 25.12N)
      { x: 0.5105, y: 0.0783, color: "#6172ff" }, // 大潭 (121.05E, 25.03N)
      { x: 0.2195, y: 0.3206, color: "#6172ff" }, // 台中 (120.48E, 24.21N)
      { x: 0.0742, y: 0.7214, color: "#ff6a3d" }, // 興達 (120.20E, 22.86N)
      { x: 0.3582, y: 0.9844, color: "#00e476" }, // 核三 (120.75E, 21.96N)
    ];

    // Precompute isotropic dot-matrix grid points inside exact Taiwan polygon
    const dots = [];
    const stepX = 0.036;
    const stepY = 0.019;
    for (let gy = 0.01; gy <= 0.99; gy += stepY) {
      for (let gx = 0.01; gx <= 0.99; gx += stepX) {
        if (pointInPoly(gx, gy, taiwanPoly)) {
          const jitter = Math.sin(gx * 37 + gy * 53) * 0.5;
          dots.push({
            nx: gx,
            ny: gy,
            phase: gx * 8 + gy * 11,
            tone: jitter > 0.36 ? "indigo" : jitter < -0.4 ? "orange" : "white",
          });
        }
      }
    }

    let w = 0, h = 0, mx = 0, my = 0;
    const resize = () => {
      const r = hero.getBoundingClientRect();
      w = r.width;
      h = r.height;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.max(1, Math.floor(w * dpr));
      canvas.height = Math.max(1, Math.floor(h * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    window.addEventListener("resize", resize);

    hero.addEventListener("mousemove", (e) => {
      const r = hero.getBoundingClientRect();
      mx = ((e.clientX - r.left) / Math.max(r.width, 1) - 0.5) * 2;
      my = ((e.clientY - r.top) / Math.max(r.height, 1) - 0.5) * 2;
      if (!reduced) {
        nodes.forEach((n) => {
          const d = Number(n.dataset.depth || 1) * 8;
          n.style.transform = `translate3d(${(mx * d).toFixed(1)}px, ${(my * d).toFixed(1)}px, 0)`;
        });
      }
    });

    let t = 0;
    const draw = () => {
      ctx.clearRect(0, 0, w, h);
      const mapH = Math.min(h * 0.76, 540);
      const mapW = mapH * 0.5291;
      const ox = w * 0.53 - mapW * 0.5 + mx * 10;
      const oy = h * 0.44 - mapH * 0.5 + my * 7;

      // Subtle Taiwan contour outline
      ctx.beginPath();
      taiwanPoly.forEach(([px, py], i) => {
        const sx = ox + px * mapW;
        const sy = oy + py * mapH;
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.closePath();
      ctx.strokeStyle = "rgba(173, 182, 255, 0.22)";
      ctx.lineWidth = 1.2;
      ctx.stroke();

      // 345kV Transmission Spine
      ctx.beginPath();
      stations.forEach((s, i) => {
        const sx = ox + s.x * mapW;
        const sy = oy + s.y * mapH;
        if (i === 0) ctx.moveTo(sx, sy);
        else ctx.lineTo(sx, sy);
      });
      ctx.strokeStyle = "rgba(97, 114, 255, 0.35)";
      ctx.setLineDash([4, 4]);
      ctx.stroke();
      ctx.setLineDash([]);

      // Animated Dot-Matrix Interior
      for (const d of dots) {
        const wave = Math.sin(t * 1.4 + d.phase);
        const sx = ox + d.nx * mapW + wave * 1.2;
        const sy = oy + d.ny * mapH;
        const alpha = 0.22 + (wave + 1) * 0.22;
        if (d.tone === "indigo") ctx.fillStyle = `rgba(97, 114, 255, ${(alpha + 0.15).toFixed(2)})`;
        else if (d.tone === "orange") ctx.fillStyle = `rgba(255, 106, 61, ${(alpha + 0.1).toFixed(2)})`;
        else ctx.fillStyle = `rgba(255, 253, 250, ${alpha.toFixed(2)})`;
        ctx.beginPath();
        ctx.arc(sx, sy, 1.85, 0, Math.PI * 2);
        ctx.fill();
      }

      // Pulsing Power Station Beacons
      stations.forEach((s, idx) => {
        const sx = ox + s.x * mapW;
        const sy = oy + s.y * mapH;
        const pulse = 6 + ((t * 10 + idx * 4) % 12);
        ctx.beginPath();
        ctx.arc(sx, sy, pulse, 0, Math.PI * 2);
        ctx.strokeStyle = s.color;
        ctx.globalAlpha = Math.max(0, 0.55 - (pulse - 6) / 22);
        ctx.lineWidth = 1.2;
        ctx.stroke();
        ctx.globalAlpha = 1;

        ctx.beginPath();
        ctx.arc(sx, sy, 3.8, 0, Math.PI * 2);
        ctx.fillStyle = s.color;
        ctx.fill();
      });

      if (!reduced) {
        t += 0.018;
        requestAnimationFrame(draw);
      }
    };
    draw();
  }

  /* =========================================================================
     2. THREE-PILLAR SCHEMATICS (UNCHANGED)
     ========================================================================= */
  function initPillars() {
    const anomalies = (DATA.cleaning_report && DATA.cleaning_report.anomalous_reserve_rows) || [];
    const strip = document.getElementById("bento-anomalies");
    const preview = document.getElementById("bento-anomaly-preview");

    const showAnomaly = (idx) => {
      const a = anomalies[idx];
      if (!a) return;
      strip.querySelectorAll(".anom-chip").forEach((c, i) => c.classList.toggle("active", i === idx));
      preview.innerHTML = `
        <div style="font-size:10.5px;color:rgba(255,253,250,0.58)">DATE ${a.date} · FORMULA RECOMPUTE</div>
        <div><span class="anom-before">${a.raw_reserve_rate_pct}%</span> <span style="opacity:.45">→</span> <span class="anom-after">${a.recomputed_reserve_rate_pct}%</span></div>
        <div style="font-size:11px;color:rgba(255,253,250,0.72)">${a.reserve_capacity_wan_kw} ÷ ${a.peak_load_wan_kw} 萬瓩</div>`;
    };

    if (strip && preview) {
      strip.innerHTML = anomalies
        .map((a, idx) => `<button type="button" class="anom-chip ${idx === 0 ? "active" : ""}" data-idx="${idx}">${a.date}</button>`)
        .join("");
      strip.addEventListener("click", (e) => {
        const btn = e.target.closest(".anom-chip");
        if (btn) showAnomaly(Number(btn.dataset.idx));
      });
      if (anomalies.length) showAnomaly(0);
    }

    const kb = DATA.kb_summary || { fast_capacity_wan_kw: 1580, slow_capacity_wan_kw: 2033 };
    const totCap = (kb.fast_capacity_wan_kw || 1580) + (kb.slow_capacity_wan_kw || 2033);
    const fastPct = Math.round(((kb.fast_capacity_wan_kw || 1580) / totCap) * 100);
    const kbEl = document.getElementById("bento-kb-visual");
    if (kbEl) {
      kbEl.innerHTML = `
        <div class="kb-bar">
          <div class="kb-seg-fast" style="width:${fastPct}%"></div>
          <div class="kb-seg-slow" style="width:${100 - fastPct}%"></div>
        </div>
        <div class="kb-legend">
          <span><strong style="color:#475bff">■ FAST</strong> ${kb.fast_capacity_wan_kw || "—"} 萬 (${fastPct}%)</span>
          <span><strong>■ SLOW</strong> ${kb.slow_capacity_wan_kw || "—"} 萬</span>
        </div>`;
    }

    const orbSpecs = [
      { code: "GREEN", color: "#00e476", text: "GREEN · 供電充裕：備轉 > 90 萬瓩 且 備轉率 ≥ 10%" },
      { code: "YELLOW", color: "#facc15", text: "YELLOW · 供電吃緊：備轉 > 90 萬瓩 且 6% < 備轉率 < 10%" },
      { code: "ORANGE", color: "#ff6a3d", text: "ORANGE · 供電警戒：備轉 > 90 萬瓩 且 備轉率 ≤ 6%" },
      { code: "RED", color: "#ff3d40", text: "RED · 限電警戒：絕對容量優先 50 < 備轉 ≤ 90 萬瓩" },
      { code: "BLACK", color: "#262626", text: "BLACK · 限電準備：絕對容量優先 備轉 ≤ 50 萬瓩" },
    ];
    const orbWrap = document.getElementById("bento-orbs");
    const orbRule = document.getElementById("bento-orb-rule");
    if (orbWrap && orbRule) {
      orbWrap.innerHTML = orbSpecs
        .map((o, idx) => `<button type="button" class="mini-orb ${idx === 0 ? "active" : ""}" data-idx="${idx}" style="background:${o.color}" title="${o.code}"></button>`)
        .join("");
      orbRule.textContent = orbSpecs[0].text;
      orbWrap.addEventListener("click", (e) => {
        const btn = e.target.closest(".mini-orb");
        if (!btn) return;
        const idx = Number(btn.dataset.idx);
        orbWrap.querySelectorAll(".mini-orb").forEach((b, i) => b.classList.toggle("active", i === idx));
        orbRule.textContent = orbSpecs[idx].text;
      });
    }
  }

  /* =========================================================================
     3. HIGH-CONTRAST LIGHT SINGLE-CHART SCROLLYTELLING (#discovery)
     ========================================================================= */
  function drawLightScatter(container, pts, xKey, yKey, xLabel, yLabel, color, refY) {
    if (!pts.length || !container) return;
    const W = 700, H = 365, pL = 60, pR = 26, pT = 24, pB = 48;
    const pw = W - pL - pR, ph = H - pT - pB;
    const xs = pts.map((p) => p[xKey]);
    const ys = pts.map((p) => p[yKey]);
    const minX = Math.min(...xs), maxX = Math.max(...xs);
    const minY = Math.min(...ys) * 0.96, maxY = Math.max(...ys) * 1.04;
    const xAt = (v) => pL + ((v - minX) / Math.max(maxX - minX, 1e-5)) * pw;
    const yAt = (v) => pT + ph - ((v - minY) / Math.max(maxY - minY, 1e-5)) * ph;

    let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">`;
    for (let i = 0; i <= 4; i++) {
      const yv = minY + ((maxY - minY) * i) / 4;
      const y = yAt(yv);
      svg += `<line x1="${pL}" y1="${y}" x2="${W - pR}" y2="${y}" stroke="#e5e7eb" stroke-width="1"/>`;
      svg += `<text x="${pL - 10}" y="${y + 4}" fill="#374151" font-family="var(--font-mono)" font-size="11" text-anchor="end">${yv.toFixed(0)}</text>`;
    }
    for (let i = 0; i <= 4; i++) {
      const xv = minX + ((maxX - minX) * i) / 4;
      const x = xAt(xv);
      svg += `<text x="${x}" y="${pT + ph + 18}" fill="#374151" font-family="var(--font-mono)" font-size="11" text-anchor="middle">${xv.toFixed(xKey === "tmax" ? 1 : 0)}</text>`;
    }
    if (refY !== undefined) {
      const ry = yAt(refY);
      svg += `<line x1="${pL}" y1="${ry}" x2="${W - pR}" y2="${ry}" stroke="#ea580c" stroke-dasharray="5 4" stroke-width="1.8"/>`;
      svg += `<text x="${W - pR - 4}" y="${ry - 6}" fill="#c2410c" font-family="var(--font-mono)" font-size="11" font-weight="600" text-anchor="end">10% 黃燈門檻</text>`;
    }
    pts.forEach((p) => {
      svg += `<circle cx="${xAt(p[xKey]).toFixed(1)}" cy="${yAt(p[yKey]).toFixed(1)}" r="3.8" fill="${color}" opacity="0.68"><title>${p.date}: ${xLabel}=${p[xKey]}, ${yLabel}=${p[yKey]}</title></circle>`;
    });
    svg += `<text x="${pL + pw / 2}" y="${H - 6}" fill="#111827" font-family="var(--font-mono)" font-size="11.5" font-weight="600" text-anchor="middle">${xLabel}</text>`;
    svg += `<text x="${pL}" y="14" fill="#111827" font-family="var(--font-mono)" font-size="11.5" font-weight="600">${yLabel}</text>`;
    svg += `</svg>`;
    container.innerHTML = svg;
  }

  function drawLightConformal(container, pts) {
    if (!pts.length || !container) return;
    const W = 700, H = 365, pL = 60, pR = 42, pT = 24, pB = 42;
    const pw = W - pL - pR, ph = H - pT - pB;
    const vals = pts.flatMap((p) => [p.actual, p.q10, p.q90]);
    const minY = Math.floor((Math.min(...vals) - 100) / 100) * 100;
    const maxY = Math.ceil((Math.max(...vals) + 100) / 100) * 100;
    const xAt = (i) => pL + (i / Math.max(pts.length - 1, 1)) * pw;
    const yAt = (v) => pT + ph - ((v - minY) / Math.max(maxY - minY, 1)) * ph;

    let svg = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;height:auto;display:block">`;
    for (let i = 0; i <= 4; i++) {
      const yv = minY + ((maxY - minY) * i) / 4;
      const y = yAt(yv);
      svg += `<line x1="${pL}" y1="${y}" x2="${W - pR}" y2="${y}" stroke="#e5e7eb" stroke-width="1"/>`;
      svg += `<text x="${pL - 10}" y="${y + 4}" fill="#374151" font-family="var(--font-mono)" font-size="11" text-anchor="end">${Math.round(yv)}</text>`;
    }
    const upper = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.q90).toFixed(1)}`).join(" ");
    const lower = [...pts].reverse().map((p, i) => `${xAt(pts.length - 1 - i).toFixed(1)},${yAt(p.q10).toFixed(1)}`).join(" ");
    svg += `<polygon points="${upper} ${lower}" fill="rgba(71,91,255,0.16)"/>`;
    const q50 = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.q50).toFixed(1)}`).join(" ");
    const act = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.actual).toFixed(1)}`).join(" ");
    svg += `<path d="${q50}" fill="none" stroke="#475bff" stroke-width="2" stroke-dasharray="5 3"/>`;
    svg += `<path d="${act}" fill="none" stroke="#ea580c" stroke-width="2.3"/>`;
    for (let k = 0; k < 5; k++) {
      const idx = Math.floor((k / 4) * (pts.length - 1));
      svg += `<text x="${xAt(idx)}" y="${H - 10}" fill="#374151" font-family="var(--font-mono)" font-size="11" text-anchor="middle">${pts[idx].date}</text>`;
    }
    svg += `<text x="${pL}" y="14" fill="#111827" font-family="var(--font-mono)" font-size="11.5" font-weight="600">橘線：實際尖峰負載（萬瓩） ｜ 藍帶：Conformal 80% 預測區間</text>`;
    svg += `</svg>`;
    container.innerHTML = svg;
  }

  function initDiscovery() {
    const steps = Array.from(document.querySelectorAll("#story-steps .disc-step"));
    const tabs = Array.from(document.querySelectorAll("#discovery-tabs .lcc-tab"));
    const eyebrowEl = document.getElementById("discovery-eyebrow");
    const titleEl = document.getElementById("discovery-title");
    const captionEl = document.getElementById("discovery-caption");
    const chartEl = document.getElementById("discovery-chart");
    const daily = DATA.daily_series || [];
    const sampled = daily.filter((_, i) => i % 4 === 0);
    const conformalPts = ((DATA.experiments && DATA.experiments.e1 && DATA.experiments.e1.test_series) || []).filter((_, i) => i % 2 === 0);

    let activeView = "";
    const META = {
      "temp-load": {
        eyebrow: "STEP 01 / 04 · LOAD × TEMPERATURE",
        title: "三測站最高氣溫 vs 尖峰負載（r = +0.77）",
        caption: "高溫顯著推升用電需求，呈現清晰正向關係，適合以氣象與日曆特徵進行預測建模。",
      },
      "supply-load": {
        eyebrow: "STEP 02 / 04 · SUPPLY × PEAK LOAD",
        title: "尖峰負載 vs 淨尖峰供電能力（r = +0.91）",
        caption: "台電依每日預估負載動態排程機組併聯，使供給與需求高度連動。",
      },
      "temp-rate": {
        eyebrow: "STEP 03 / 04 · RESERVE RATE × TEMPERATURE",
        title: "最高氣溫 vs 備轉容量率（r = −0.07）",
        caption: "供需相減後的備轉率幾乎與氣溫無關，無法直接從天氣預測備轉率。",
      },
      conformal: {
        eyebrow: "STEP 04 / 04 · CONFORMAL QUANTILE BAND",
        title: "365 天滾動負載預測區間（MAE 72.99 萬瓩）",
        caption: "2025-09 至 2026-08 滾動測試期實際尖峰負載與 10% / 50% / 90% 預測區間。",
      },
    };

    const setView = (view) => {
      if (view === activeView) return;
      activeView = view;
      steps.forEach((s) => s.classList.toggle("active", s.dataset.view === view));
      tabs.forEach((t) => t.classList.toggle("active", t.dataset.view === view));
      const m = META[view] || META["temp-load"];
      if (eyebrowEl) eyebrowEl.textContent = m.eyebrow;
      if (titleEl) titleEl.textContent = m.title;
      if (captionEl) captionEl.textContent = m.caption;

      if (view === "temp-load") drawLightScatter(chartEl, sampled, "tmax", "load", "三站平均最高氣溫 (℃)", "尖峰負載 (萬瓩)", "#475bff");
      else if (view === "supply-load") drawLightScatter(chartEl, sampled, "load", "supply", "尖峰負載 (萬瓩)", "淨尖峰供電能力 (萬瓩)", "#0f7b3e");
      else if (view === "temp-rate") drawLightScatter(chartEl, sampled, "tmax", "rate", "三站平均最高氣溫 (℃)", "備轉容量率 (%)", "#ea580c", 10);
      else drawLightConformal(chartEl, conformalPts);
    };

    steps.forEach((s) => s.addEventListener("click", () => setView(s.dataset.view)));
    tabs.forEach((t) => t.addEventListener("click", () => setView(t.dataset.view)));

    // Reliable scroll sync: choose the step whose center is closest to 42% viewport height
    const onScrollSync = () => {
      const sec = document.getElementById("discovery");
      if (!sec) return;
      const sr = sec.getBoundingClientRect();
      if (sr.bottom < 0 || sr.top > window.innerHeight) return;
      const targetY = window.innerHeight * 0.42;
      let bestStep = null;
      let bestDist = Infinity;
      for (const s of steps) {
        const r = s.getBoundingClientRect();
        const center = (r.top + r.bottom) / 2;
        const d = Math.abs(center - targetY);
        if (d < bestDist) {
          bestDist = d;
          bestStep = s;
        }
      }
      if (bestStep) setView(bestStep.dataset.view);
    };

    window.addEventListener("scroll", onScrollSync, { passive: true });
    setView("temp-load");
  }

  /* =========================================================================
     4. E1-E4 BENCHMARK PROOF STAGE
     ========================================================================= */
  function renderExperiment(key) {
    const exps = DATA.experiments || {};
    const stage = document.getElementById("exp-stage");
    if (!stage) return;

    if (key === "e3") {
      const rows = (exps.e3 && exps.e3.summary_table) || [];
      stage.innerHTML = `
        <div class="proof-hero-stat">100% 數字正確 · 0.0% 幻覺</div>
        <p class="proof-lead">40 題跨意圖基準（預測 10 / 情境 10 / 歸因 8 / 解釋 6 / 拒答陷阱 6）之數字正確率比較。</p>
        <div class="proof-bars">
          ${rows
            .map((r) => {
              const bg = r.hallucination_rate_pct === 0 ? "#00e476" : "#adb6ff";
              return `
                <div class="proof-row">
                  <strong>${esc(r.system)}</strong>
                  <div class="proof-track"><div class="proof-fill" style="width:${r.numerical_accuracy_pct}%;background:${bg}"></div></div>
                  <span>正確 ${r.numerical_accuracy_pct}% · 幻覺 ${r.hallucination_rate_pct}%</span>
                </div>`;
            })
            .join("")}
        </div>
        <details class="proof-drawer"><summary>檢視四項完整指標數據 +</summary>
          <div class="proof-chips">${rows
            .map(
              (r) =>
                `<div class="proof-chip"><strong>${esc(r.system)}</strong><div>正確 ${r.numerical_accuracy_pct}%｜溯源 ${r.traceability_rate_pct}%｜拒答 ${r.safe_refusal_accuracy_pct}%｜幻覺 ${r.hallucination_rate_pct}%</div></div>`
            )
            .join("")}</div>
        </details>`;
    } else if (key === "e1") {
      const rows = (exps.e1 && exps.e1.models_comparison) || [];
      const maxMae = Math.max(...rows.map((r) => r.mae), 320);
      stage.innerHTML = `
        <div class="proof-hero-stat">MAE 72.99 萬瓩</div>
        <p class="proof-lead">365 天滾動測試期（2025-09 ~ 2026-08）平均絕對誤差（越短越準確）。</p>
        <div class="proof-bars">
          ${rows
            .map((r) => {
              const bg = r.mae < 90 ? "#00e476" : "rgba(255,253,250,0.4)";
              return `
                <div class="proof-row">
                  <span>${esc(r.desc || r.model)}</span>
                  <div class="proof-track"><div class="proof-fill" style="width:${(r.mae / maxMae) * 100}%;background:${bg}"></div></div>
                  <span>${r.mae} 萬 (${r.coverage_80_pct}%)</span>
                </div>`;
            })
            .join("")}
        </div>`;
    } else if (key === "e2") {
      const e2 = exps.e2 || {};
      stage.innerHTML = `
        <div class="proof-hero-stat">283.5 → 207.4 萬瓩</div>
        <p class="proof-lead">2025-09 興達新#2 與林口#2 事故回測：情境引擎顯著降低誤差並提升燈號一致率。</p>
        <div class="proof-bars">
          <div class="proof-row"><span>無停機基準</span><div class="proof-track"><div class="proof-fill" style="width:100%;background:rgba(255,253,250,0.4)"></div></div><span>MAE ${e2.baseline_no_outage_mae_wan_kw} 萬</span></div>
          <div class="proof-row"><strong>GridReserve 情境引擎</strong><div class="proof-track"><div class="proof-fill" style="width:${(e2.scenario_engine_mae_wan_kw / e2.baseline_no_outage_mae_wan_kw) * 100}%;background:#00e476"></div></div><span>MAE ${e2.scenario_engine_mae_wan_kw} 萬</span></div>
        </div>`;
    } else {
      const e4 = exps.e4 || {};
      const cases = (e4.cases || []).slice(0, 8);
      stage.innerHTML = `
        <div class="proof-hero-stat">${e4.passed_cases}/${e4.total_cases} 邊界全數通過</div>
        <p class="proof-lead">Algorithm 2 雙邏輯燈號程式化邊界測試（含 50 / 90 萬瓩絕對值優先覆蓋）。</p>
        <div class="proof-chips">
          ${cases.map((c) => `<div class="proof-chip"><strong>PASS · ${c.actual}</strong> · ${esc(c.description)}</div>`).join("")}
        </div>`;
    }

    stage.querySelectorAll(".proof-fill").forEach((bar) => {
      const targetW = bar.style.width;
      bar.style.width = "0%";
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          bar.style.width = targetW;
        });
      });
    });
  }

  /* =========================================================================
     6A. INTERACTIVE TAIWAN POWER GRID MAP SIMULATOR (#simulator)
     ========================================================================= */
  const simSelected = new Set(["興達新#2"]);
  const PLANT_GROUPS = [
    { key: "linkou", region: "北部 · 新北", name: "林口電廠", unitIds: ["林口#2"] },
    { key: "datan", region: "北部 · 桃園", name: "大潭電廠", unitIds: ["大潭#8"] },
    { key: "taichung", region: "中部 · 台中", name: "台中電廠新機組", unitIds: ["台中新#1", "台中新#2"] },
    { key: "hsinta", region: "南部 · 高雄", name: "興達電廠新機組", unitIds: ["興達新#1", "興達新#2", "興達新#3"] },
    { key: "maanshan", region: "南部 · 屏東", name: "核三廠", unitIds: ["核三#2"] },
  ];
  let switchboardUnits = [];
  let soundEnabled = true;
  let audioCtx = null;

  function playBreakerSound(isTripping) {
    if (!soundEnabled) return;
    try {
      const AudioCtor = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtor) return;
      if (!audioCtx) audioCtx = new AudioCtor();
      if (audioCtx.state === "suspended") audioCtx.resume();
      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = isTripping ? "triangle" : "sine";
      osc.frequency.setValueAtTime(isTripping ? 155 : 520, now);
      osc.frequency.exponentialRampToValueAtTime(isTripping ? 48 : 260, now + 0.045);
      gain.gain.setValueAtTime(0.14, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.055);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + 0.06);
    } catch (_) {}
  }

  function updateTaiwanMapVisuals() {
    const totalCount = switchboardUnits.length || 8;
    const trippedUnits = switchboardUnits.filter((u) => simSelected.has(u.unit_id));
    const onlineCount = totalCount - trippedUnits.length;
    const totalCap = switchboardUnits.reduce((a, u) => a + u.capacity_wan_kw, 0);
    const trippedCap = trippedUnits.reduce((a, u) => a + u.capacity_wan_kw, 0);
    const onlineCap = totalCap - trippedCap;
    const onlinePct = totalCap > 0 ? Math.round((onlineCap / totalCap) * 100) : 100;

    const statusEl = document.getElementById("sim-switch-status");
    if (statusEl) {
      statusEl.textContent = trippedCap > 0
        ? `併聯 ${onlineCount} / ${totalCount} 部 · 跳機 −${trippedCap.toFixed(1)} 萬瓩`
        : `併聯 ${onlineCount} / ${totalCount} 部 · 全機在線供電`;
    }
    const barFill = document.getElementById("busbar-fill");
    const barLabel = document.getElementById("busbar-label");
    if (barFill) {
      barFill.style.width = `${onlinePct}%`;
      barFill.style.background =
        onlinePct < 70
          ? "linear-gradient(90deg, #ff3d40, #ff6a3d)"
          : onlinePct < 90
          ? "linear-gradient(90deg, #facc15, #475bff)"
          : "linear-gradient(90deg, #00e476, #475bff)";
    }
    if (barLabel) barLabel.textContent = `${onlineCap.toFixed(1)} / ${totalCap.toFixed(1)} 萬瓩 (${onlinePct}%)`;

    // Sync SVG Taiwan map hubs
    PLANT_GROUPS.forEach((g) => {
      const hub = document.querySelector(`#tw-map-svg .map-hub[data-plant="${g.key}"]`);
      if (!hub) return;
      const trippedCount = g.unitIds.filter((id) => simSelected.has(id)).length;
      hub.classList.remove("tripped", "partial");
      if (trippedCount === g.unitIds.length) hub.classList.add("tripped");
      else if (trippedCount > 0) hub.classList.add("partial");
    });
  }

  function computeScenarioLocal(dateStr, unitIds, tempDelta, loadDeltaPct) {
    const units = (DATA.selectable_units || []).filter((u) => unitIds.includes(u.unit_id));
    const outageSum = units.reduce((acc, u) => acc + u.capacity_wan_kw, 0);

    let sRef, baseLoad, q10, q90, sourceDesc;
    if (dateStr >= "2026-11-01" && dateStr <= "2026-12-21") {
      const futs = (DATA.future_2m || []).filter((f) => f.date <= dateStr);
      const row = futs.length ? futs[futs.length - 1] : DATA.future_2m[0];
      sRef = row.supply;
      baseLoad = row.load;
      q10 = baseLoad - 135;
      q90 = baseLoad + 140;
      sourceDesc = `官方未來二個月預測 (${row.label})`;
    } else {
      const row = (DATA.daily_series || []).find((d) => d.date === dateStr);
      if (!row) return { error: `日期 ${dateStr} 超出資料涵蓋範圍` };
      if (dateStr >= "2025-09-09" && dateStr <= "2025-09-25") {
        const incidentStart = new Date("2025-09-09T00:00:00Z");
        const windowStart = new Date(incidentStart);
        windowStart.setUTCDate(windowStart.getUTCDate() - 42);
        const weekday = new Date(`${dateStr}T00:00:00Z`).getUTCDay();
        const sameWeekdaySupplies = (DATA.daily_series || [])
          .filter((d) => {
            const date = new Date(`${d.date}T00:00:00Z`);
            return date >= windowStart && date < incidentStart && date.getUTCDay() === weekday;
          })
          .map((d) => d.supply)
          .sort((a, b) => a - b);
        let median = row.supply;
        if (sameWeekdaySupplies.length > 0) {
          const middle = Math.floor(sameWeekdaySupplies.length / 2);
          median = sameWeekdaySupplies.length % 2
            ? sameWeekdaySupplies[middle]
            : (sameWeekdaySupplies[middle - 1] + sameWeekdaySupplies[middle]) / 2;
        }
        sRef = Number(median.toFixed(1));
        sourceDesc = "事故前同星期供電中位數";
      } else {
        sRef = row.supply;
        sourceDesc = "歷史供需實績";
      }
      const p = ((DATA.experiments && DATA.experiments.e1 && DATA.experiments.e1.test_series) || []).find((x) => x.date === dateStr);
      baseLoad = p ? p.q50 : row.load;
      q10 = p ? p.q10 : row.load - 140;
      q90 = p ? p.q90 : row.load + 145;
    }

    const shift = tempDelta * 46.0;
    const scale = 1.0 + loadDeltaPct / 100.0;
    const l50 = Number(((baseLoad + shift) * scale).toFixed(1));
    const l10 = Number(((q10 + shift) * scale).toFixed(1));
    const l90 = Number(((q90 + shift) * scale).toFixed(1));

    const baseRCap = sRef - baseLoad;
    const baseRPct = (baseRCap / baseLoad) * 100.0;
    const sAdj = sRef - outageSum;
    const rCap = sAdj - l50;
    const rPct = (rCap / l50) * 100.0;
    const rCapW = sAdj - l90;
    const rPctW = (rCapW / l90) * 100.0;

    const lStar = sAdj / 1.1;
    let prob10 = 50;
    if (lStar <= l10) prob10 = 92;
    else if (lStar >= l90) prob10 = 6;
    else if (lStar <= l50) prob10 = 90 - ((lStar - l10) / Math.max(l50 - l10, 1)) * 40;
    else prob10 = 50 - ((lStar - l50) / Math.max(l90 - l50, 1)) * 40;

    return {
      supply: { s_ref_wan_kw: sRef, total_outage_wan_kw: Number(outageSum.toFixed(1)), source: sourceDesc },
      baseline: { reserve_rate_pct: Number(baseRPct.toFixed(2)), light: classifyLight(baseRCap, baseRPct) },
      scenario: {
        reserve_capacity_wan_kw: Number(rCap.toFixed(1)),
        reserve_rate_pct: Number(rPct.toFixed(2)),
        light: classifyLight(rCap, rPct),
        worst_case_rate_pct: Number(rPctW.toFixed(2)),
        worst_case_light: classifyLight(rCapW, rPctW),
        prob_below_10pct: Number(prob10.toFixed(1)),
        n1_ratio: Number((rCap / 130.0).toFixed(2)),
      },
    };
  }

  function renderSimulator(sc) {
    if (sc.error) {
      document.getElementById("sim-light-title").textContent = "超出涵蓋範圍";
      document.getElementById("sim-light-reason").textContent = sc.error;
      return;
    }
    const post = sc.scenario;
    const base = sc.baseline;
    const light = post.light;
    const meta = LIGHT_META[light.code] || LIGHT_META.GREEN;

    document.getElementById("sim-orb").className = `pro-orb orb-${light.code}`;
    document.getElementById("sim-ambient").style.background = `radial-gradient(circle, ${meta.glow}, transparent 68%)`;
    document.getElementById("sim-light-title").textContent = `${light.label_zh} · ${light.status_zh}`;
    document.getElementById("sim-light-reason").textContent = light.reason;

    const rateEl = document.getElementById("sim-rate-val");
    animateValue(rateEl, currentRateNum, post.reserve_rate_pct, 340, (v) => `${v.toFixed(2)}%`);
    currentRateNum = post.reserve_rate_pct;

    document.getElementById("sim-cap-val").textContent = `${post.reserve_capacity_wan_kw.toFixed(1)} 萬瓩`;
    document.getElementById("sim-n1-val").textContent = `${post.n1_ratio.toFixed(2)}x`;
    document.getElementById("sim-prob-val").textContent = `${post.prob_below_10pct.toFixed(1)}%`;

    const maxR = Math.max(20, base.reserve_rate_pct + 2, post.reserve_rate_pct + 2);
    const rows = [
      { name: "停機前基準", val: base.reserve_rate_pct, code: base.light.code },
      { name: "情境推演 (q50)", val: post.reserve_rate_pct, code: light.code },
      { name: "最壞情境 (q90)", val: post.worst_case_rate_pct, code: post.worst_case_light.code },
    ];
    document.getElementById("sim-bars").innerHTML = rows
      .map((r) => {
        const w = Math.max(4, Math.min(100, (Math.max(r.val, 0) / maxR) * 100));
        const col = (LIGHT_META[r.code] || LIGHT_META.GREEN).color;
        return `
          <div class="sim-bar-row">
            <span>${r.name}</span>
            <div class="sim-bar-track"><div class="sim-bar-fill" style="width:${w}%;background:${col}"></div></div>
            <span class="inst-mono">${r.val.toFixed(2)}%</span>
          </div>`;
      })
      .join("");

    document.getElementById("sim-footnote").textContent =
      `已扣除停機 ${sc.supply.total_outage_wan_kw} 萬瓩 | 參考供電 ${sc.supply.s_ref_wan_kw} 萬瓩（${sc.supply.source}）| 日間尖峰口徑`;
  }

  async function refreshSimulator() {
    const dateStr = document.getElementById("sim-date").value;
    const tempD = Number(document.getElementById("sim-temp").value);
    const loadD = Number(document.getElementById("sim-load").value);
    document.getElementById("sim-temp-readout").textContent = `${tempD >= 0 ? "+" : ""}${tempD.toFixed(1)} ℃`;
    document.getElementById("sim-load-readout").textContent = `${loadD >= 0 ? "+" : ""}${loadD.toFixed(1)} %`;

    const units = Array.from(simSelected);
    if (apiOnline) {
      try {
        const res = await fetch(`${API_BASE}/api/scenario`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ date: dateStr, outage_units: units, temp_delta_c: tempD, load_delta_pct: loadD }),
        });
        const data = await res.json();
        if (data.status === "ok") { renderSimulator(data.scenario); return; }
      } catch (_) {}
    }
    renderSimulator(computeScenarioLocal(dateStr, units, tempD, loadD));
  }

  function initSimulator() {
    const wrap = document.getElementById("sim-units");
    const allUnits = DATA.selectable_units || [];
    const unitMap = new Map(allUnits.map((u) => [u.unit_id, u]));
    switchboardUnits = PLANT_GROUPS.flatMap((g) => g.unitIds.map((id) => unitMap.get(id)).filter(Boolean));

    const renderMapSwitches = () => {
      wrap.innerHTML = PLANT_GROUPS.map((g) => {
        const btns = g.unitIds
          .map((id) => {
            const u = unitMap.get(id);
            if (!u) return "";
            const isTripped = simSelected.has(id);
            return `
              <button type="button" class="map-unit-btn ${isTripped ? "tripped" : ""}" data-id="${esc(id)}" data-plant="${g.key}" aria-pressed="${isTripped ? "true" : "false"}">
                <div class="mu-left">
                  <span class="mu-dot"></span>
                  <div>
                    <span class="mu-name">${esc(id)}</span>
                    <span class="mu-cap">${u.capacity_wan_kw} 萬 · ${u.ramp_class}</span>
                  </div>
                </div>
                <span class="mu-state">${isTripped ? "跳機" : "併聯"}</span>
              </button>`;
          })
          .join("");
        return `
          <div class="plant-cluster" data-plant="${g.key}">
            <div class="plant-cluster-head">
              <strong>${esc(g.name)}</strong>
              <span class="plant-region-tag">${esc(g.region)}</span>
            </div>
            <div class="plant-unit-row">${btns}</div>
          </div>`;
      }).join("");
      updateTaiwanMapVisuals();
    };

    const syncUnitBtn = (id) => {
      const btn = wrap.querySelector(`.map-unit-btn[data-id="${CSS.escape(id)}"]`);
      if (!btn) return;
      const isTripped = simSelected.has(id);
      btn.classList.toggle("tripped", isTripped);
      btn.setAttribute("aria-pressed", isTripped ? "true" : "false");
      const st = btn.querySelector(".mu-state");
      if (st) st.textContent = isTripped ? "跳機" : "併聯";
    };

    const pulseReadout = () => {
      const card = document.querySelector(".inst-readout");
      if (!card) return;
      card.classList.remove("flash");
      void card.offsetWidth;
      card.classList.add("flash");
    };

    renderMapSwitches();

    // Hovering a plant cluster highlights its beacon on the SVG Taiwan map
    wrap.addEventListener("mouseover", (e) => {
      const cl = e.target.closest("[data-plant]");
      if (!cl) return;
      document.querySelectorAll("#tw-map-svg .map-hub").forEach((h) => h.classList.toggle("highlight", h.dataset.plant === cl.dataset.plant));
    });
    wrap.addEventListener("mouseleave", () => {
      document.querySelectorAll("#tw-map-svg .map-hub").forEach((h) => h.classList.remove("highlight"));
    });

    // Clicking a unit button toggles TRIP / ON
    wrap.addEventListener("click", (e) => {
      const btn = e.target.closest(".map-unit-btn");
      if (!btn) return;
      const id = btn.dataset.id;
      const willTrip = !simSelected.has(id);
      if (willTrip) simSelected.add(id);
      else simSelected.delete(id);
      syncUnitBtn(id);
      updateTaiwanMapVisuals();
      playBreakerSound(willTrip);
      pulseReadout();
      refreshSimulator();
    });

    // Clicking a plant beacon directly on the SVG Taiwan map toggles its primary unit
    const mapSvg = document.getElementById("tw-map-svg");
    if (mapSvg) {
      mapSvg.style.cursor = "pointer";
      mapSvg.addEventListener("click", (e) => {
        const hub = e.target.closest(".map-hub");
        if (!hub) return;
        const g = PLANT_GROUPS.find((x) => x.key === hub.dataset.plant);
        if (!g) return;
        const anyTripped = g.unitIds.some((id) => simSelected.has(id));
        const targetId = anyTripped ? g.unitIds.find((id) => simSelected.has(id)) : g.unitIds[0];
        const willTrip = !simSelected.has(targetId);
        if (willTrip) simSelected.add(targetId);
        else simSelected.delete(targetId);
        syncUnitBtn(targetId);
        updateTaiwanMapVisuals();
        playBreakerSound(willTrip);
        pulseReadout();
        refreshSimulator();
      });
    }

    document.querySelectorAll(".sim-preset-trip").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targets = Array.from(new Set((btn.dataset.units || "").split(",").filter(Boolean)));
        if (btn.dataset.date) {
          document.getElementById("sim-date").value = btn.dataset.date;
          document.querySelectorAll(".sim-date-btn").forEach((x) => x.classList.toggle("active", x.dataset.date === btn.dataset.date));
        }
        simSelected.clear();
        switchboardUnits.forEach((u) => syncUnitBtn(u.unit_id));
        targets.forEach((id, idx) => {
          setTimeout(() => {
            simSelected.add(id);
            syncUnitBtn(id);
            updateTaiwanMapVisuals();
            playBreakerSound(true);
            pulseReadout();
            if (idx === targets.length - 1) refreshSimulator();
          }, idx * 120);
        });
      });
    });

    const soundBtn = document.getElementById("sim-sound-btn");
    if (soundBtn) {
      soundBtn.addEventListener("click", () => {
        soundEnabled = !soundEnabled;
        soundBtn.setAttribute("aria-pressed", soundEnabled ? "true" : "false");
        soundBtn.textContent = soundEnabled ? "🔊 聲效" : "🔇 靜音";
        if (soundEnabled) playBreakerSound(false);
      });
    }

    document.querySelectorAll(".sim-date-btn").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll(".sim-date-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        document.getElementById("sim-date").value = b.dataset.date;
        refreshSimulator();
      });
    });

    document.getElementById("sim-date").addEventListener("change", refreshSimulator);
    document.getElementById("sim-temp").addEventListener("input", refreshSimulator);
    document.getElementById("sim-load").addEventListener("input", refreshSimulator);
    document.getElementById("sim-reset-btn").addEventListener("click", () => {
      const prev = Array.from(simSelected);
      simSelected.clear();
      document.getElementById("sim-temp").value = 0;
      document.getElementById("sim-load").value = 0;
      if (!prev.length) { updateTaiwanMapVisuals(); refreshSimulator(); return; }
      prev.forEach((id, idx) => {
        setTimeout(() => {
          syncUnitBtn(id);
          updateTaiwanMapVisuals();
          playBreakerSound(false);
          if (idx === prev.length - 1) { pulseReadout(); refreshSimulator(); }
        }, idx * 90);
      });
    });

    refreshSimulator();
  }

  /* =========================================================================
     6B. CLEAN MODERN AI CHAT INTERFACE (#agent) & 6C. QUICKSTART
     ========================================================================= */
  function clientFallbackAgent(q) {
    if (DATA.sample_responses && DATA.sample_responses[q]) return DATA.sample_responses[q];
    if (/夜尖峰|晚上/.test(q) && /明天|今日|安全|多少/.test(q)) {
      return {
        status: "SAFE_REFUSAL",
        intent: "FORECAST",
        explanation: "台電公開每日備轉資料僅涵蓋【日間尖峰】，不含無光電支撐之【夜尖峰】備轉容量率，因此無法評估明日夜尖峰安全性。",
        evidence_trace: [],
      };
    }
    const priv = ["國光", "星元", "森霸", "嘉惠"].find((k) => q.includes(k));
    if (priv) {
      return {
        status: "SAFE_REFUSAL",
        intent: "WHATIF",
        explanation: `公開設備清單未收錄民營電廠（${priv}）逐機組裝置容量，為避免編造數據，系統已拒絕推演。`,
        evidence_trace: [],
      };
    }
    const mDate = q.match(/(20\d{2})[-/](\d{1,2})[-/](\d{1,2})/);
    const dateStr = mDate ? `${mDate[1]}-${mDate[2].padStart(2, "0")}-${mDate[3].padStart(2, "0")}` : "2026-11-19";
    const matched = (DATA.selectable_units || []).filter((u) => q.includes(u.unit_id) || q.includes(u.unit_id.replace("#", "")));
    const sc = computeScenarioLocal(dateStr, matched.map((u) => u.unit_id), 0, 0);
    if (sc.error) {
      return { status: "SAFE_REFUSAL", intent: "FORECAST", explanation: sc.error, evidence_trace: [] };
    }
    const post = sc.scenario;
    return {
      status: "SUCCESS",
      intent: matched.length ? "WHATIF" : "FORECAST",
      payload: { scenario: sc },
      explanation: `- 參考供電 ${sc.supply.s_ref_wan_kw} 萬瓩，扣除停機 ${sc.supply.total_outage_wan_kw} 萬瓩。\n- 情境後備轉容量 ${post.reserve_capacity_wan_kw} 萬瓩（${post.reserve_rate_pct}%），亮「${post.light.label_zh}」。`,
      evidence_trace: [
        { id: "T1", label: "參考供電", value: sc.supply.s_ref_wan_kw, unit: "萬瓩", source: "RefSupply", date: dateStr },
        { id: "T2", label: "停機容量", value: sc.supply.total_outage_wan_kw, unit: "萬瓩", source: "UnitKB", date: dateStr },
        { id: "T3", label: "情境後備轉率", value: post.reserve_rate_pct, unit: "%", source: "ScenarioCalc", date: dateStr },
      ],
    };
  }

  function extractConcisePlainBullets(md) {
    return String(md || "")
      .split("\n")
      .map((l) => l.trim())
      .filter((l) => {
        if (!l || l.startsWith("### ")) return false;
        const stripped = l.replace(/^[-•*]\s+/, "").replace(/^\d+\.\s+/, "").replace(/\*\*/g, "").trim();
        return stripped.length > 0 && !/[：:]$/.test(stripped);
      })
      .slice(0, 3)
      .map((l) => l.replace(/^[-•*]\s+/, "").replace(/^\d+\.\s+/, "").replace(/\*\*/g, "").trim());
  }

  function buildBotPayload(res) {
    const isRefusal = res.status === "SAFE_REFUSAL";
    const traces = res.evidence_trace || [];
    const plainBullets = extractConcisePlainBullets(res.explanation);
    let headline = "分析摘要";
    let chips = [];

    if (isRefusal) {
      headline = "超出資料涵蓋範圍";
    } else if (res.payload && res.payload.scenario) {
      const sc = res.payload.scenario;
      const post = res.intent === "WHATIF" ? sc.scenario : sc.baseline;
      headline = `${post.light.label_zh} · ${post.light.status_zh}`;
      chips = [
        { k: "備轉率", v: `${post.reserve_rate_pct}%` },
        { k: "備轉容量", v: `${post.reserve_capacity_wan_kw} 萬瓩` },
        { k: "尖峰負載", v: `${sc.load ? sc.load.q50_wan_kw : "—"} 萬瓩` },
      ];
    } else if (res.payload && res.payload.diagnosis) {
      const dg = res.payload.diagnosis;
      headline = `${dg.date || "事件日"} 低備轉歸因`;
      chips = [
        { k: "當日備轉", v: `${dg.system_comparison.actual_reserve_rate_pct}%` },
        { k: "7週基準", v: `${dg.system_comparison.baseline_reserve_rate_pct}%` },
        { k: "最大減發", v: `${dg.top_drops[0].unit_group} (${dg.top_drops[0].delta_wan_kw})` },
      ];
    } else {
      headline = "電網領域說明";
    }
    return { isRefusal, traces, plainBullets, headline, chips };
  }

  let activeChatSeq = 0;

  function sleepMs(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  async function typeTextIntoElement(el, text, msPerChar, seqId, stage) {
    el.textContent = "";
    for (let i = 0; i < text.length; i++) {
      if (seqId !== activeChatSeq) {
        el.textContent = text;
        return false;
      }
      el.textContent += text[i];
      if (stage) stage.scrollTop = stage.scrollHeight;
      await sleepMs(msPerChar);
    }
    return true;
  }

  function renderBotContent(botBubble, info, animateBullets, seqId, stage) {
    const chipsHtml = info.chips.length
      ? `<div class="bot-metrics">${info.chips.map((c) => `<span class="bot-metric-pill"><b>${esc(c.k)}</b>${esc(c.v)}</span>`).join("")}</div>`
      : "";
    const sourcesHtml = info.traces.length
      ? `<details class="bot-sources">
           <summary>查看數字來源（${info.traces.length} 筆工具算式）+</summary>
           <div class="bot-source-list">${info.traces
             .map((t) => `<span class="bot-source-chip">${esc(t.label)}: ${t.value}${esc(t.unit || "")} (${esc(t.source)})</span>`)
             .join("")}</div>
         </details>`
      : "";

    botBubble.innerHTML = `
      <div class="bot-headline">
        <span>${esc(info.headline)}</span>
        ${info.isRefusal ? '<span class="bot-refusal-tag">安全拒答</span>' : ""}
      </div>
      ${chipsHtml}
      <ul class="bot-bullets"></ul>
      ${sourcesHtml}`;

    const ul = botBubble.querySelector(".bot-bullets");
    if (!info.plainBullets.length) {
      ul.remove();
      return Promise.resolve();
    }

    if (!animateBullets) {
      ul.innerHTML = info.plainBullets.map((b) => `<li>${esc(b)}</li>`).join("");
      return Promise.resolve();
    }

    return (async () => {
      for (const b of info.plainBullets) {
        const li = document.createElement("li");
        ul.appendChild(li);
        const ok = await typeTextIntoElement(li, b, 11, seqId, stage);
        if (!ok) {
          ul.innerHTML = info.plainBullets.map((x) => `<li>${esc(x)}</li>`).join("");
          break;
        }
      }
      if (stage) stage.scrollTop = stage.scrollHeight;
    })();
  }

  async function fetchAgentResponse(query) {
    if (apiOnline) {
      try {
        const r = await fetch(`${API_BASE}/api/query`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query }),
        });
        return await r.json();
      } catch (_) {}
    }
    return clientFallbackAgent(query);
  }

  async function submitAgentQuery(q, options = {}) {
    const query = String(q || "").trim();
    if (!query) return;
    const seqId = ++activeChatSeq;
    const stage = document.getElementById("agent-stage");
    const inputEl = document.getElementById("agent-input");
    const reduced = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const instant = Boolean(options.instant || reduced);

    // 1. Optional fast typewriter into input composer when clicking a quick-question chip
    const submitBtn = document.getElementById("agent-submit");
    if (!instant && options.typeIntoInput && inputEl) {
      inputEl.value = "";
      for (let i = 0; i < query.length; i++) {
        if (seqId !== activeChatSeq) return;
        inputEl.value += query[i];
        await sleepMs(16);
      }
      if (submitBtn) submitBtn.classList.add("sending");
      await sleepMs(140);
      if (submitBtn) submitBtn.classList.remove("sending");
      if (seqId !== activeChatSeq) return;
    }
    if (inputEl) inputEl.value = "";

    // 2. Append user bubble + thinking (...) bot bubble immediately
    const turn = document.createElement("div");
    turn.className = "chat-turn";
    const userRow = document.createElement("div");
    userRow.className = "msg-row user";
    userRow.innerHTML = `<div class="msg-bubble">${esc(query)}</div>`;

    const botRow = document.createElement("div");
    botRow.className = "msg-row bot";
    const botBubble = document.createElement("div");
    botBubble.className = "msg-bubble";
    botBubble.innerHTML = `
      <div class="typing-indicator">
        <span class="typing-dots"><span></span><span></span><span></span></span>
        <span>正在查證台電資料與推演計算...</span>
      </div>`;
    botRow.appendChild(botBubble);
    turn.appendChild(userRow);
    turn.appendChild(botRow);
    stage.appendChild(turn);
    stage.scrollTop = stage.scrollHeight;

    // 3. Fetch response while showing (...) indicator for 650-850ms
    const minWait = instant ? 0 : 720;
    const [res] = await Promise.all([fetchAgentResponse(query), sleepMs(minWait)]);
    const info = buildBotPayload(res);
    if (info.isRefusal) botRow.classList.add("refusal");

    // 4. Stream answer smoothly
    await renderBotContent(botBubble, info, !instant, seqId, stage);
  }

  function initAgentAndQuickstart() {
    const presetBtns = document.querySelectorAll(".preset-q");
    presetBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        presetBtns.forEach((b) => b.classList.toggle("active", b === btn));
        submitAgentQuery(btn.dataset.q, { typeIntoInput: true });
      });
    });
    const clearBtn = document.getElementById("chat-clear-btn");
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        activeChatSeq++;
        const st = document.getElementById("agent-stage");
        if (st) st.innerHTML = "";
        const inp = document.getElementById("agent-input");
        if (inp) inp.value = "";
        const sub = document.getElementById("agent-submit");
        if (sub) sub.classList.remove("sending");
      });
    }
    // Seed 1 clean welcome turn instantly on load
    submitAgentQuery("若興達新2號機跳機，2025-09-18 備轉容量率會變成多少、亮什麼燈？", { instant: true });

    const cmds = {
      local: "python -m app.web_server --host 127.0.0.1 --port 8080",
      pages: "git subtree push --prefix web origin gh-pages",
      eval: "python -m unittest discover -s tests -v && python experiments/run_all_experiments.py",
    };
    const cmdEl = document.getElementById("cli-cmd-text");
    document.querySelectorAll("#qs-tabs .seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll("#qs-tabs .seg-btn").forEach((b) => {
          const on = b === btn;
          b.classList.toggle("active", on);
          b.setAttribute("aria-selected", on ? "true" : "false");
        });
        if (cmdEl) cmdEl.textContent = cmds[btn.dataset.qs] || cmds.local;
      });
    });

    const copyBtn = document.getElementById("copy-cli-btn");
    const copyLabel = document.getElementById("copy-cli-label");
    if (copyBtn && cmdEl) {
      copyBtn.addEventListener("click", async () => {
        try { if (navigator.clipboard) await navigator.clipboard.writeText(cmdEl.textContent.trim()); } catch (_) {}
        if (copyLabel) copyLabel.textContent = "COPIED";
        setTimeout(() => { if (copyLabel) copyLabel.textContent = "COPY"; }, 1400);
      });
    }
  }

  /* =========================================================================
     7. INCIDENT CARDS, ATTRIBUTION & FOOTER
     ========================================================================= */
  function renderAttribution(diag) {
    const cmp = diag.system_comparison;
    document.getElementById("attr-summary").innerHTML = `
      <div><span>EVENT RESERVE RATE</span><strong>${cmp.actual_reserve_rate_pct}% (${diag.light.label_zh})</strong></div>
      <div><span>7-WEEK BASELINE</span><strong>${cmp.baseline_reserve_rate_pct}%</strong></div>
      <div><span>SUPPLY DELTA</span><strong>${cmp.supply_delta_wan_kw >= 0 ? "+" : ""}${cmp.supply_delta_wan_kw} 萬瓩</strong></div>
      <div><span>PEAK LOAD DELTA</span><strong>${cmp.load_delta_wan_kw >= 0 ? "+" : ""}${cmp.load_delta_wan_kw} 萬瓩</strong></div>
    `;
    const drops = (diag.top_drops || []).slice(0, 6);
    const maxMag = Math.max(80, ...drops.map((d) => Math.abs(d.delta_wan_kw)));
    document.getElementById("attr-bars").innerHTML = drops
      .map((d) => {
        const w = Math.max(3, (Math.abs(d.delta_wan_kw) / maxMag) * 100);
        return `
          <div class="attr-row">
            <span class="attr-name">${esc(d.unit_group)}</span>
            <div class="attr-track"><div class="attr-fill" style="width:0%" data-w="${w}%"></div></div>
            <span class="attr-val"><strong>${d.delta_wan_kw} 萬瓩</strong> (${d.actual_wan_kw} vs ${d.baseline_7w_mean_wan_kw})</span>
          </div>`;
      })
      .join("");
    document.getElementById("attr-caveat").textContent = diag.caveat || "";

    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        document.querySelectorAll("#attr-bars .attr-fill").forEach((el) => { el.style.width = el.dataset.w; });
      });
    });
  }

  async function selectIncidentDate(dateStr) {
    document.querySelectorAll(".rail-node").forEach((n) => n.classList.toggle("active", n.dataset.date === dateStr));
    document.getElementById("diag-select").value = dateStr;

    if (apiOnline) {
      try {
        const r = await fetch(`${API_BASE}/api/attribution?date=${encodeURIComponent(dateStr)}`);
        const data = await r.json();
        if (data.status === "ok") { renderAttribution(data.diagnosis); return; }
      } catch (_) {}
    }
    const cached = DATA.attributions_cache && DATA.attributions_cache[dateStr];
    if (cached) renderAttribution(cached);
    else {
      document.getElementById("attr-summary").innerHTML = `<div>離線快取未收錄此日；請執行 <code>python -m app.web_server</code> 查詢全部 35 天。</div>`;
      document.getElementById("attr-bars").innerHTML = "";
    }
  }

  function initIncidentAndFooter() {
    const lowDays = DATA.low_reserve_days || [];
    const sel = document.getElementById("diag-select");
    sel.innerHTML = lowDays.map((d) => `<option value="${d.date}">${d.date} (${d.reserve_rate_pct}%)</option>`).join("");
    sel.addEventListener("change", () => selectIncidentDate(sel.value));
    document.querySelectorAll(".rail-node").forEach((node) => {
      node.addEventListener("click", () => selectIncidentDate(node.dataset.date));
    });
    selectIncidentDate("2025-09-23");

    const btns = document.querySelectorAll("#exp-tabs .pf-btn");
    btns.forEach((b) => {
      b.addEventListener("click", () => {
        btns.forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        renderExperiment(b.dataset.exp);
      });
    });
    renderExperiment("e1");

    const mms = (DATA.domain_notes && DATA.domain_notes.mental_models) || [];
    const acc = document.getElementById("mm-accordion");
    acc.innerHTML = mms
      .map(
        (m, idx) => `
        <div class="mm-item ${idx === 0 ? "open" : ""}">
          <button type="button" class="mm-trigger">
            <span>[${esc(m.id)}] ${esc(m.title)}</span>
            <span class="mm-icon">+</span>
          </button>
          <div class="mm-panel">
            <p><strong>核心意義：</strong>${esc(m.meaning)}</p>
            <p><strong>實證依據：</strong>${esc(m.evidence)}</p>
            <p style="margin:0"><strong>系統設計影響：</strong>${esc(m.design_impact)}</p>
          </div>
        </div>`
      )
      .join("");

    acc.addEventListener("click", (e) => {
      const trig = e.target.closest(".mm-trigger");
      if (!trig) return;
      const item = trig.closest(".mm-item");
      const wasOpen = item.classList.contains("open");
      acc.querySelectorAll(".mm-item").forEach((x) => x.classList.remove("open"));
      if (!wasOpen) item.classList.add("open");
    });

    const toggle = document.getElementById("view-mode-toggle");
    const drawer = document.getElementById("machine-drawer");
    const jsonBox = document.getElementById("machine-json");
    if (toggle && drawer && jsonBox) {
      jsonBox.textContent = JSON.stringify(
        {
          service: "GridReserve Agent v1.0",
          corpus_days: (DATA.daily_series || []).length || 1339,
          units_indexed: 180,
          correlations: { load_temp: 0.768, supply_load: 0.9136, rate_temp: -0.0726 },
          benchmarks: { e1_ridge_mae: 72.99, e2_sep_mae: 207.4, e3_accuracy_pct: 100.0, e4_boundary_pass: "16/16" },
        },
        null,
        2
      );
      toggle.addEventListener("click", (e) => {
        const btn = e.target.closest(".mode-btn");
        if (!btn) return;
        const mode = btn.dataset.mode;
        document.documentElement.dataset.viewMode = mode;
        toggle.querySelectorAll(".mode-btn").forEach((b) => b.classList.toggle("active", b === btn));
        drawer.hidden = mode !== "machine";
      });
    }
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await checkApi();
    initChromeAndHero();
    initPillars();
    initDiscovery();
    initSimulator();
    initAgentAndQuickstart();
    initIncidentAndFooter();
  });
})();
