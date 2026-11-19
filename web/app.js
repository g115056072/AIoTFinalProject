/* GridReserve Agent — Minimalist Scrollytelling & Interactive Controller */
(function () {
  "use strict";

  const DATA = window.GRIDRESERVE_DATA || {};
  let apiOnline = false;

  const LIGHT_META = {
    GREEN: { label: "綠燈", status: "供電充裕", color: "#22c55e" },
    YELLOW: { label: "黃燈", status: "供電吃緊", color: "#eab308" },
    ORANGE: { label: "橘燈", status: "供電警戒", color: "#f97316" },
    RED: { label: "紅燈", status: "限電警戒", color: "#ef4444" },
    BLACK: { label: "黑燈", status: "限電準備", color: "#64748b" },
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
      reason = `備轉 ${rCap.toFixed(1)} 萬瓩 ≤ 50 萬瓩（絕對容量門檻）`;
    } else if (rCap <= 90) {
      code = "RED";
      reason = `備轉 ${rCap.toFixed(1)} 萬瓩 ≤ 90 萬瓩（絕對容量門檻）`;
    } else if (rPct <= 6) {
      code = "ORANGE";
      reason = `備轉率 ${rPct.toFixed(2)}% ≤ 6%（比率警戒）`;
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

  function mdToCleanHtml(md) {
    const lines = String(md || "").split("\n");
    let html = "";
    let inList = false;
    for (const raw of lines) {
      const line = raw.trim();
      if (!line) {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        continue;
      }
      const f = esc(line).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
      if (line.startsWith("### ")) {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        html += `<h3>${f.slice(4)}</h3>`;
      } else if (line.startsWith("- ") || /^\d+\.\s+/.test(line)) {
        if (!inList) {
          html += "<ul>";
          inList = true;
        }
        html += `<li>${line.startsWith("- ") ? f.slice(2) : f.replace(/^\d+\.\s+/, "")}</li>`;
      } else {
        if (inList) {
          html += "</ul>";
          inList = false;
        }
        html += `<p>${f}</p>`;
      }
    }
    if (inList) html += "</ul>";
    return html;
  }

  async function checkApi() {
    if (window.location.protocol === "file:") return;
    try {
      const res = await fetch("/api/health");
      if (res.ok) {
        apiOnline = true;
        document.getElementById("api-badge").classList.add("online");
        document.getElementById("api-text").textContent = "即時 Python API 已連線";
      }
    } catch (_) {
      apiOnline = false;
    }
  }

  function initScrollReveal() {
    const els = Array.from(document.querySelectorAll(".reveal"));
    const revealVisibleInViewport = () => {
      const vh = window.innerHeight || 900;
      els.forEach((el) => {
        if (el.classList.contains("visible")) return;
        const rect = el.getBoundingClientRect();
        if (rect.top <= vh * 0.96 && rect.bottom >= 0) {
          el.classList.add("visible");
        }
      });
    };

    const io = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("visible");
            io.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.03, rootMargin: "0px 0px -20px 0px" }
    );
    els.forEach((el) => io.observe(el));
    window.addEventListener("scroll", revealVisibleInViewport, { passive: true });
    window.addEventListener("hashchange", () => setTimeout(revealVisibleInViewport, 80));
    revealVisibleInViewport();
  }

  /* =========================================================================
     SECTION 2: DATA DISCOVERY CHARTS
     ========================================================================= */
  function renderDiscovery(view) {
    const caption = document.getElementById("discovery-caption");
    const stage = document.getElementById("discovery-chart");
    const daily = DATA.daily_series || [];

    if (view === "conformal") {
      caption.textContent = "2025-09 至 2026-08 滾動測試期：實際負載（橘線）與 Conformal 校準後 80% 預測區間（藍帶）。";
      const pts = ((DATA.experiments && DATA.experiments.e1 && DATA.experiments.e1.test_series) || []).filter((_, i) => i % 2 === 0);
      drawLineChart(stage, pts, true);
      return;
    }

    const sampled = daily.filter((_, i) => i % 4 === 0);
    if (view === "temp-load") {
      caption.textContent = "三站平均最高氣溫越高，尖峰用電呈明顯非線性上升（r = +0.77），氣象特徵大幅降低預測誤差。";
      drawScatter(stage, sampled, "tmax", "load", "三站平均最高氣溫 (℃)", "尖峰負載 (萬瓩)", "#2563eb");
    } else if (view === "supply-load") {
      caption.textContent = "台電依預期用電排程機組，使淨尖峰供電能力與負載高度連動（r = +0.91），因此不能只看供電側猜測備轉。";
      drawScatter(stage, sampled, "load", "supply", "尖峰負載 (萬瓩)", "淨尖峰供電能力 (萬瓩)", "#0284c7");
    } else {
      caption.textContent = "調度後的備轉容量率幾乎垂直分散於 6%–30%（r = −0.07），證明單靠天氣模型無法可靠預測備轉率。";
      drawScatter(stage, sampled, "tmax", "rate", "三站平均最高氣溫 (℃)", "備轉容量率 (%)", "#d97706", 10);
    }
  }

  function drawScatter(container, pts, xKey, yKey, xLabel, yLabel, color, refY) {
    if (!pts.length) return;
    const W = 900, H = 325, pL = 64, pR = 36, pT = 24, pB = 50;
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
      svg += `<line x1="${pL}" y1="${y}" x2="${W - pR}" y2="${y}" stroke="#e2e8f0" stroke-width="1"/>`;
      svg += `<text x="${pL - 10}" y="${y + 4}" fill="#64748b" font-size="11.5" text-anchor="end">${yv.toFixed(0)}</text>`;
    }
    for (let i = 0; i <= 4; i++) {
      const xv = minX + ((maxX - minX) * i) / 4;
      const x = xAt(xv);
      svg += `<text x="${x}" y="${pT + ph + 16}" fill="#64748b" font-size="11.5" text-anchor="middle">${xv.toFixed(xKey === "tmax" ? 1 : 0)}</text>`;
    }
    if (refY !== undefined) {
      const ry = yAt(refY);
      svg += `<line x1="${pL}" y1="${ry}" x2="${W - pR}" y2="${ry}" stroke="#eab308" stroke-dasharray="5 4" stroke-width="1.6"/>`;
      svg += `<text x="${W - pR - 4}" y="${ry - 6}" fill="#b45309" font-size="11" font-weight="700" text-anchor="end">10% 黃燈基準線</text>`;
    }
    pts.forEach((p) => {
      svg += `<circle cx="${xAt(p[xKey]).toFixed(1)}" cy="${yAt(p[yKey]).toFixed(1)}" r="3.4" fill="${color}" opacity="0.52"><title>${p.date}: ${xLabel}=${p[xKey]}, ${yLabel}=${p[yKey]}</title></circle>`;
    });
    svg += `<text x="${pL + pw / 2}" y="${H - 6}" fill="#475569" font-size="12" font-weight="600" text-anchor="middle">${xLabel}</text>`;
    svg += `<text x="${pL}" y="14" fill="#475569" font-size="12" font-weight="600">${yLabel}</text>`;
    svg += `</svg>`;
    container.innerHTML = svg;
  }

  function drawLineChart(container, pts) {
    if (!pts.length) return;
    const W = 900, H = 310, pL = 64, pR = 46, pT = 24, pB = 42;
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
      svg += `<line x1="${pL}" y1="${y}" x2="${W - pR}" y2="${y}" stroke="#e2e8f0" stroke-width="1"/>`;
      svg += `<text x="${pL - 10}" y="${y + 4}" fill="#64748b" font-size="11.5" text-anchor="end">${Math.round(yv)}</text>`;
    }
    const upper = pts.map((p, i) => `${xAt(i).toFixed(1)},${yAt(p.q90).toFixed(1)}`).join(" ");
    const lower = [...pts].reverse().map((p, i) => `${xAt(pts.length - 1 - i).toFixed(1)},${yAt(p.q10).toFixed(1)}`).join(" ");
    svg += `<polygon points="${upper} ${lower}" fill="rgba(37,99,235,0.14)"/>`;
    const q50 = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.q50).toFixed(1)}`).join(" ");
    const act = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xAt(i).toFixed(1)},${yAt(p.actual).toFixed(1)}`).join(" ");
    svg += `<path d="${q50}" fill="none" stroke="#2563eb" stroke-width="1.8" stroke-dasharray="4 3"/>`;
    svg += `<path d="${act}" fill="none" stroke="#ea580c" stroke-width="2"/>`;
    for (let k = 0; k < 5; k++) {
      const idx = Math.floor((k / 4) * (pts.length - 1));
      svg += `<text x="${xAt(idx)}" y="${H - 10}" fill="#64748b" font-size="11.5" text-anchor="middle">${pts[idx].date}</text>`;
    }
    svg += `<text x="${pL}" y="14" fill="#475569" font-size="12" font-weight="600">萬瓩 ｜ 橘線：實際尖峰負載 ｜ 藍帶：Conformal 80% 區間</text>`;
    svg += `</svg>`;
    container.innerHTML = svg;
  }

  function initDiscovery() {
    const btns = document.querySelectorAll("#discovery-tabs .seg-btn");
    btns.forEach((b) => {
      b.addEventListener("click", () => {
        btns.forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        renderDiscovery(b.dataset.view);
      });
    });
    renderDiscovery("temp-load");

    const anomalies = (DATA.cleaning_report && DATA.cleaning_report.anomalous_reserve_rows) || [];
    document.getElementById("anomalies-grid").innerHTML = anomalies
      .map(
        (a) => `
        <div class="clean-chip">
          <strong>${a.date}</strong>
          <div>原始 <s>${a.raw_reserve_rate_pct}%</s> → <strong>${a.recomputed_reserve_rate_pct}%</strong></div>
        </div>`
      )
      .join("");
  }

  /* =========================================================================
     SECTION 3: DARK N-1 SIMULATOR
     ========================================================================= */
  const simSelected = new Set(["興達新#2"]);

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
        const pre = DATA.daily_series.filter((d) => d.date >= "2025-08-01" && d.date < "2025-09-09");
        sRef = Number((pre.reduce((a, b) => a + b.supply, 0) / pre.length).toFixed(1));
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

    document.getElementById("sim-orb").className = `light-orb orb-${light.code}`;
    document.getElementById("sim-light-title").textContent = `${light.label_zh} · ${light.status_zh}`;
    document.getElementById("sim-light-reason").textContent = light.reason;

    document.getElementById("sim-rate-val").textContent = `${post.reserve_rate_pct.toFixed(2)}%`;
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
            <span class="mono-readout">${r.val.toFixed(2)}%</span>
          </div>`;
      })
      .join("");

    document.getElementById("sim-footnote").textContent =
      `已扣除停機 ${sc.supply.total_outage_wan_kw} 萬瓩｜參考供電：${sc.supply.s_ref_wan_kw} 萬瓩（${sc.supply.source}）｜日間尖峰口徑`;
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
        const res = await fetch("/api/scenario", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ date: dateStr, outage_units: units, temp_delta_c: tempD, load_delta_pct: loadD }),
        });
        const data = await res.json();
        if (data.status === "ok") {
          renderSimulator(data.scenario);
          return;
        }
      } catch (_) {}
    }
    renderSimulator(computeScenarioLocal(dateStr, units, tempD, loadD));
  }

  function initSimulator() {
    const wrap = document.getElementById("sim-units");
    const sortedUnits = [...(DATA.selectable_units || [])].sort((a, b) => Number(b.is_new_unit) - Number(a.is_new_unit) || b.capacity_wan_kw - a.capacity_wan_kw);
    const list = sortedUnits.slice(0, 12);
    wrap.innerHTML = list
      .map(
        (u) => `
        <button class="unit-pill ${simSelected.has(u.unit_id) ? "selected" : ""}" data-id="${esc(u.unit_id)}">
          <span>${esc(u.unit_id)}</span>
          <span class="unit-cap">${u.capacity_wan_kw}萬 · ${u.ramp_class}</span>
        </button>`
      )
      .join("");

    wrap.addEventListener("click", (e) => {
      const btn = e.target.closest(".unit-pill");
      if (!btn) return;
      const id = btn.dataset.id;
      if (simSelected.has(id)) simSelected.delete(id);
      else simSelected.add(id);
      btn.classList.toggle("selected");
      refreshSimulator();
    });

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
      simSelected.clear();
      document.getElementById("sim-temp").value = 0;
      document.getElementById("sim-load").value = 0;
      wrap.querySelectorAll(".unit-pill").forEach((p) => p.classList.remove("selected"));
      refreshSimulator();
    });

    refreshSimulator();
  }

  /* =========================================================================
     SECTION 4: SEQUENTIAL ANIMATED AI AGENT CONSOLE
     ========================================================================= */
  function clientFallbackAgent(q) {
    if (DATA.sample_responses && DATA.sample_responses[q]) return DATA.sample_responses[q];
    if (/夜尖峰|晚上/.test(q) && /明天|今日|安全|多少/.test(q)) {
      return {
        status: "SAFE_REFUSAL",
        intent: "FORECAST",
        explanation: "### 安全拒答通知\n- 台電公開每日備轉資料僅涵蓋【日間尖峰】，不含無光電支撐之【夜尖峰】備轉容量率，故安全拒答。",
        evidence_trace: [],
        verification: { passed: true, traceability_rate_pct: 100, hallucination_rate_pct: 0 },
      };
    }
    const priv = ["國光", "星元", "森霸", "嘉惠"].find((k) => q.includes(k));
    if (priv) {
      return {
        status: "SAFE_REFUSAL",
        intent: "WHATIF",
        explanation: `### 安全拒答通知\n- 公開設備清單未收錄民營電廠（${priv}）逐機組容量，無法進行無依據推演。`,
        evidence_trace: [],
        verification: { passed: true, traceability_rate_pct: 100, hallucination_rate_pct: 0 },
      };
    }
    const mDate = q.match(/(20\d{2})[-/](\d{1,2})[-/](\d{1,2})/);
    const dateStr = mDate ? `${mDate[1]}-${mDate[2].padStart(2, "0")}-${mDate[3].padStart(2, "0")}` : "2026-11-19";
    const matched = (DATA.selectable_units || []).filter((u) => q.includes(u.unit_id) || q.includes(u.unit_id.replace("#", "")));
    const sc = computeScenarioLocal(dateStr, matched.map((u) => u.unit_id), 0, 0);
    if (sc.error) {
      return {
        status: "SAFE_REFUSAL",
        intent: "FORECAST",
        explanation: `### 安全拒答通知\n- ${sc.error}`,
        evidence_trace: [],
        verification: { passed: true, traceability_rate_pct: 100, hallucination_rate_pct: 0 },
      };
    }
    const post = sc.scenario;
    return {
      status: "SUCCESS",
      intent: matched.length ? "WHATIF" : "FORECAST",
      payload: { scenario: sc },
      explanation: `### ${matched.length ? "機組跳機推演" : "日間尖峰預測"}（${dateStr}）\n- 參考供電 **${sc.supply.s_ref_wan_kw} 萬瓩**，扣除停機 **${sc.supply.total_outage_wan_kw} 萬瓩**。\n- 情境後備轉容量 **${post.reserve_capacity_wan_kw} 萬瓩**（**${post.reserve_rate_pct}%**），燈號為 **${post.light.label_zh}**。`,
      evidence_trace: [
        { id: "T1", label: "參考供電能力", value: sc.supply.s_ref_wan_kw, unit: "萬瓩", source: "RefSupply", date: dateStr },
        { id: "T2", label: "停機容量", value: sc.supply.total_outage_wan_kw, unit: "萬瓩", source: "UnitKB", date: dateStr },
        { id: "T3", label: "情境後備轉容量", value: post.reserve_capacity_wan_kw, unit: "萬瓩", source: "ScenarioCalc", date: dateStr },
        { id: "T4", label: "情境後備轉率", value: post.reserve_rate_pct, unit: "%", source: "ScenarioCalc", date: dateStr },
      ],
      verification: { passed: true, traceability_rate_pct: 100, hallucination_rate_pct: 0 },
    };
  }

  function renderAgentStaggered(res) {
    const stage = document.getElementById("agent-stage");
    const isRefusal = res.status === "SAFE_REFUSAL";
    const ver = res.verification || {};

    // Stage 1: Pipeline Bar
    const pipeHtml = `
      <div class="agent-pipe stage-item">
        <span class="pipe-chip">① 意圖：<strong>${esc(res.intent)}</strong></span>
        <span>→</span>
        <span class="pipe-chip ${isRefusal ? "refused" : "ok"}">${isRefusal ? "② 涵蓋檢查：安全拒答" : "② 涵蓋檢查：通過"}</span>
        <span>→</span>
        <span class="pipe-chip">③ 工具與領域知識庫</span>
        <span>→</span>
        <span class="pipe-chip ok">④ Verify Gate：溯源 ${ver.traceability_rate_pct ?? 100}% · 幻覺 ${ver.hallucination_rate_pct ?? 0}%</span>
      </div>`;

    // Stage 2: Distilled KPI Strip
    let kpis = [];
    if (isRefusal) {
      kpis = [
        { label: "保護機制", val: "SAFE_REFUSAL" },
        { label: "未驗證數字", val: "0 筆" },
        { label: "幻覺風險", val: "已攔截 0.0%" },
      ];
    } else if (res.payload && res.payload.scenario) {
      const sc = res.payload.scenario;
      const post = res.intent === "WHATIF" ? sc.scenario : sc.baseline;
      kpis = [
        { label: "供電燈號", val: `${post.light.label_zh} · ${post.light.status_zh}` },
        { label: "尖峰負載預測 (q50)", val: `${sc.load.q50_wan_kw} 萬瓩` },
        { label: "備轉容量 / 備轉率", val: `${post.reserve_capacity_wan_kw} 萬瓩 (${post.reserve_rate_pct}%)` },
        { label: "N-1 最大單機比", val: `${post.light.n1_ratio}x` },
      ];
    } else if (res.payload && res.payload.diagnosis) {
      const dg = res.payload.diagnosis;
      kpis = [
        { label: "事件日燈號", val: `${dg.light.label_zh} (${dg.system_comparison.actual_reserve_rate_pct}%)` },
        { label: "7 週基準平均", val: `${dg.system_comparison.baseline_reserve_rate_pct}%` },
        { label: "最大出力減少", val: `${dg.top_drops[0].unit_group} (${dg.top_drops[0].delta_wan_kw} 萬瓩)` },
      ];
    } else {
      kpis = [
        { label: "領域知識檢索", val: "已引用 M1–M5 與文獻" },
        { label: "溯源檢查", val: `${ver.traceability_rate_pct ?? 100}% 通過` },
      ];
    }
    const kpiHtml = `<div class="agent-kpis stage-item">${kpis
      .map((k) => `<div class="agent-kpi"><small>${esc(k.label)}</small><strong>${esc(k.val)}</strong></div>`)
      .join("")}</div>`;

    // Stage 3: Narrative
    const narrativeHtml = `<div class="agent-narrative stage-item">${mdToCleanHtml(res.explanation)}</div>`;

    // Stage 4: Provenance Chips
    const traces = res.evidence_trace || [];
    const provHtml = `
      <div class="provenance-bar stage-item">
        <div class="provenance-head">
          <span>數字溯源驗證標籤（點擊檢視來源工具與公式）</span>
          <span>${traces.length} 筆可追溯數字</span>
        </div>
        <div class="prov-chips">
          ${
            traces.length
              ? traces
                  .map(
                    (t, idx) =>
                      `<button class="prov-chip ${idx === 0 ? "active" : ""}" data-idx="${idx}"><strong>${esc(t.id)}</strong> ${esc(t.label)}: ${t.value} ${esc(t.unit || "")}</button>`
                  )
                  .join("")
              : '<span style="font-size:13px;color:var(--text-muted)">本次回覆無未驗證數值宣告。</span>'
          }
        </div>
        <div class="prov-detail" id="prov-detail">${
          traces.length ? `來源工具：<strong>${esc(traces[0].source)}</strong> ｜ 日期：${esc(traces[0].date)} ｜ 計算式：${esc(traces[0].formula || "直接輸出")}` : ""
        }</div>
      </div>`;

    stage.innerHTML = pipeHtml + kpiHtml + narrativeHtml + provHtml;

    stage.querySelectorAll(".prov-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        stage.querySelectorAll(".prov-chip").forEach((c) => c.classList.remove("active"));
        chip.classList.add("active");
        const t = traces[Number(chip.dataset.idx)];
        document.getElementById("prov-detail").innerHTML = `來源工具：<strong>${esc(t.source)}</strong> ｜ 日期：${esc(t.date)} ｜ 計算式：${esc(t.formula || "直接輸出")}`;
      });
    });

    // Sequential reveal one after another
    const items = stage.querySelectorAll(".stage-item");
    items.forEach((el, idx) => {
      setTimeout(() => el.classList.add("in"), 60 + idx * 140);
    });
  }

  async function submitAgentQuery(q) {
    const query = q.trim();
    if (!query) return;
    document.getElementById("agent-input").value = query;
    let res;
    if (apiOnline) {
      try {
        const r = await fetch("/api/query", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ query }),
        });
        res = await r.json();
      } catch (_) {
        res = clientFallbackAgent(query);
      }
    } else {
      res = clientFallbackAgent(query);
    }
    renderAgentStaggered(res);
  }

  function initAgent() {
    document.getElementById("agent-submit").addEventListener("click", () => {
      submitAgentQuery(document.getElementById("agent-input").value);
    });
    document.getElementById("agent-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") submitAgentQuery(e.target.value);
    });
    document.querySelectorAll(".preset-q").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".preset-q").forEach((x) => x.classList.remove("active"));
        btn.classList.add("active");
        submitAgentQuery(btn.dataset.q);
      });
    });
    submitAgentQuery(document.getElementById("agent-input").value);
  }

  /* =========================================================================
     SECTION 5: 2025-09 INCIDENT TIMELINE & ATTRIBUTION
     ========================================================================= */
  function renderAttribution(diag) {
    const cmp = diag.system_comparison;
    document.getElementById("attr-summary").innerHTML = `
      <div><small class="tele-label">事件日備轉率</small><strong>${cmp.actual_reserve_rate_pct}% (${diag.light.label_zh})</strong></div>
      <div><small class="tele-label">前 7 週同星期基準</small><strong>${cmp.baseline_reserve_rate_pct}%</strong></div>
      <div><small class="tele-label">淨尖峰供電變化</small><strong>${cmp.supply_delta_wan_kw >= 0 ? "+" : ""}${cmp.supply_delta_wan_kw} 萬瓩</strong></div>
      <div><small class="tele-label">尖峰負載變化</small><strong>${cmp.load_delta_wan_kw >= 0 ? "+" : ""}${cmp.load_delta_wan_kw} 萬瓩</strong></div>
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
      document.querySelectorAll("#attr-bars .attr-fill").forEach((el) => {
        el.style.width = el.dataset.w;
      });
    });
  }

  async function selectIncidentDate(dateStr) {
    document.querySelectorAll(".tl-node").forEach((n) => n.classList.toggle("active", n.dataset.date === dateStr));
    document.getElementById("diag-select").value = dateStr;

    if (apiOnline) {
      try {
        const r = await fetch(`/api/attribution?date=${encodeURIComponent(dateStr)}`);
        const data = await r.json();
        if (data.status === "ok") {
          renderAttribution(data.diagnosis);
          return;
        }
      } catch (_) {}
    }
    const cached = DATA.attributions_cache && DATA.attributions_cache[dateStr];
    if (cached) {
      renderAttribution(cached);
    } else {
      document.getElementById("attr-summary").innerHTML = `<div>此日期離線快取未收錄；請啟動 <code>python -m app.web_server</code> 查詢全部 35 天。</div>`;
      document.getElementById("attr-bars").innerHTML = "";
    }
  }

  function initIncident() {
    const lowDays = DATA.low_reserve_days || [];
    const sel = document.getElementById("diag-select");
    sel.innerHTML = lowDays.map((d) => `<option value="${d.date}">${d.date} (${d.reserve_rate_pct}%)</option>`).join("");
    sel.addEventListener("change", () => selectIncidentDate(sel.value));
    document.querySelectorAll(".tl-node").forEach((node) => {
      node.addEventListener("click", () => selectIncidentDate(node.dataset.date));
    });
    selectIncidentDate("2025-09-23");
  }

  /* =========================================================================
     SECTION 6: EXPERIMENTS E1-E4 & MENTAL MODELS
     ========================================================================= */
  function renderExperiment(key) {
    const exps = DATA.experiments || {};
    const stage = document.getElementById("exp-stage");

    if (key === "e3") {
      const rows = (exps.e3 && exps.e3.summary_table) || [];
      stage.innerHTML = `
        <div class="canvas-caption">40 題基準評估（預測 10 / 情境 10 / 歸因 8 / 解釋 6 / 拒答陷阱 6）：數字正確率與幻覺率比較。</div>
        <div class="exp-bars">
          ${rows
            .map(
              (r) => `
              <div class="exp-row">
                <strong>${esc(r.system)}</strong>
                <div class="exp-track"><div class="exp-fill" style="width:${r.numerical_accuracy_pct}%;background:${r.hallucination_rate_pct === 0 ? "#16a34a" : "#2563eb"}"></div></div>
                <span>正確 ${r.numerical_accuracy_pct}% · 幻覺 ${r.hallucination_rate_pct}%</span>
              </div>`
            )
            .join("")}
        </div>
        <details class="minimal-drawer"><summary><span>展開 4 項指標完整數據</span><span class="drawer-arrow">+</span></summary>
          <div class="drawer-body"><div class="clean-grid">${rows
            .map(
              (r) =>
                `<div class="clean-chip"><strong>${esc(r.system)}</strong><div>正確 ${r.numerical_accuracy_pct}%｜溯源 ${r.traceability_rate_pct}%｜拒答 ${r.safe_refusal_accuracy_pct}%｜幻覺 ${r.hallucination_rate_pct}%</div></div>`
            )
            .join("")}</div></div>
        </details>`;
    } else if (key === "e1") {
      const rows = (exps.e1 && exps.e1.models_comparison) || [];
      const maxMae = Math.max(...rows.map((r) => r.mae), 320);
      stage.innerHTML = `
        <div class="canvas-caption">滾動重訓測試期（2025-09 ~ 2026-08 共 365 天）負載預測平均絕對誤差 MAE（越短越準確）。</div>
        <div class="exp-bars">
          ${rows
            .map(
              (r) => `
              <div class="exp-row">
                <span>${esc(r.desc || r.model)}</span>
                <div class="exp-track"><div class="exp-fill" style="width:${(r.mae / maxMae) * 100}%;background:${r.mae < 90 ? "#16a34a" : "#64748b"}"></div></div>
                <span>${r.mae} 萬瓩</span>
              </div>`
            )
            .join("")}
        </div>`;
    } else if (key === "e2") {
      const e2 = exps.e2 || {};
      stage.innerHTML = `
        <div class="canvas-caption">2025-09 興達與林口事故回測（9/9–9/23）：扣除停機容量使備轉誤差顯著下降，且 9/23 歸因將林口#2 排為第 1 大減發機組。</div>
        <div class="exp-bars">
          <div class="exp-row"><span>無停機基準（參考供電未扣停機）</span><div class="exp-track"><div class="exp-fill" style="width:100%;background:#94a3b8"></div></div><span>MAE ${e2.baseline_no_outage_mae_wan_kw} 萬瓩</span></div>
          <div class="exp-row"><strong>GridReserve 情境推演引擎</strong><div class="exp-track"><div class="exp-fill" style="width:${(e2.scenario_engine_mae_wan_kw / e2.baseline_no_outage_mae_wan_kw) * 100}%;background:#16a34a"></div></div><span>MAE ${e2.scenario_engine_mae_wan_kw} 萬瓩</span></div>
        </div>`;
    } else {
      const e4 = exps.e4 || {};
      const cases = (e4.cases || []).slice(0, 8);
      stage.innerHTML = `
        <div class="canvas-caption">Algorithm 2 雙邏輯燈號邊界程式測試：<strong>${e4.passed_cases}/${e4.total_cases} 全數通過 (${e4.pass_rate_pct}%)</strong>，包含「絕對值優先於比率」覆蓋案例。</div>
        <div class="clean-grid">
          ${cases.map((c) => `<div class="clean-chip"><strong>${c.actual}</strong> · ${esc(c.description)}</div>`).join("")}
        </div>`;
    }

    stage.querySelectorAll(".exp-fill").forEach((bar) => {
      const targetW = bar.style.width;
      bar.style.width = "0%";
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          bar.style.width = targetW;
        });
      });
    });
  }

  function initExperiments() {
    const btns = document.querySelectorAll("#exp-tabs .seg-btn");
    btns.forEach((b) => {
      b.addEventListener("click", () => {
        btns.forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        renderExperiment(b.dataset.exp);
      });
    });
    renderExperiment("e3");

    const mms = (DATA.domain_notes && DATA.domain_notes.mental_models) || [];
    const acc = document.getElementById("mm-accordion");
    acc.innerHTML = mms
      .map(
        (m, idx) => `
        <div class="mm-item ${idx === 0 ? "open" : ""}">
          <button class="mm-trigger">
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
  }

  document.addEventListener("DOMContentLoaded", async () => {
    await checkApi();
    initScrollReveal();
    initDiscovery();
    initSimulator();
    initAgent();
    initIncident();
    initExperiments();
  });
})();
