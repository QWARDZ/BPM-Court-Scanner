(() => {
  const INTERN = "Bearneza, John Edward";
  const Q_KEY = "ks_helper_queue_v3";
  const R_KEY = "ks_helper_rows_v3";

  const today = () => {
    const n = new Date();
    return `${n.getMonth() + 1}/${n.getDate()}/${n.getFullYear()}`;
  };

  const loadQ = () => {
    try {
      const q = JSON.parse(localStorage.getItem(Q_KEY) || '{"list":[],"idx":0}');
      return { list: Array.isArray(q.list) ? q.list : [], idx: Number(q.idx) >= 0 ? Number(q.idx) : 0 };
    } catch (_) {
      return { list: [], idx: 0 };
    }
  };
  const saveQ = (q) => localStorage.setItem(Q_KEY, JSON.stringify(q));
  const loadRows = () => {
    try { return JSON.parse(localStorage.getItem(R_KEY) || "{}"); }
    catch (_) { return {}; }
  };
  const saveRow = (cn, jur, count, notes, status) => {
    const rows = loadRows();
    rows[cn] = { intern: INTERN, assign: "", jur, cov: "", cn, count, date: today(), notes: notes || "", status: status || (count > 0 ? "briefs" : "empty") };
    localStorage.setItem(R_KEY, JSON.stringify(rows));
    return rows;
  };

  const allTsv = () => {
    const rows = loadRows();
    const q = loadQ();
    const out = [];
    const seen = new Set();
    q.list.forEach((cn) => { if (rows[cn]) { out.push(rows[cn]); seen.add(cn); } });
    Object.keys(rows).forEach((cn) => { if (!seen.has(cn)) out.push(rows[cn]); });
    return out.map((r) => [r.intern, r.assign, r.jur, r.cov, r.cn, r.count, r.date, r.notes].join("\t")).join("\n");
  };

  const cp = (t, b) => {
    const done = () => {
      if (!b) return;
      const o = b.textContent;
      b.textContent = "Copied!";
      b.style.background = "rgb(22,163,74)";
      setTimeout(() => { b.textContent = o; b.style.background = ""; }, 1100);
    };
    const fb = () => {
      const a = document.createElement("textarea");
      a.value = t;
      a.style.cssText = "position:fixed;opacity:0";
      document.body.appendChild(a);
      a.select();
      try { document.execCommand("copy"); } catch (_) {}
      a.remove();
      done();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(t).then(done).catch(fb);
    else fb();
  };

  const classify = (raw) => {
    const u = raw.toUpperCase().replace(/\s+/g, " ");
    const pfr = /PETITION\s+FOR\s+REVIEW/.test(u);
    if (!pfr && /\b(ORDER|MOTION|OPINION|CALENDAR|NOTICE|CLERK NOTE|DENIED|GRANTED|DISMISSED|MANDATE|TRANSCRIPT|CERTIFICATE|EXTENSION|SUMMARY CALENDAR|RECORD ON APPEAL)\b/.test(u)) return null;
    if (pfr) return "PetitionforReview";
    if (!/\bBRIEF\b/.test(u)) return null;
    if (/AMICUS/.test(u)) return "AmicusBrief";
    if (/SUPPLEMENTAL/.test(u)) return "SupplementalBrief";
    if (/CROSS[\s-]*APPELLANT/.test(u) && /REPLY/.test(u)) return "CrossAppellantReplyBrief";
    if (/CROSS[\s-]*APPELLANT/.test(u)) return "CrossAppellantBrief";
    if (/CROSS[\s-]*APPELLEE/.test(u)) return "CrossAppelleeBrief";
    if (/REPLY/.test(u) && /APPELLEE/.test(u) && !/APPELLANT/.test(u)) return "AppelleeReplyBrief";
    if (/REPLY/.test(u)) return "AppellantReplyBrief";
    if (/APPELLEE/.test(u)) return "AppelleeBrief";
    if (/APPELLANT/.test(u)) return "AppellantBrief";
    return "Brief";
  };

  if (/CaseDetail/i.test(location.pathname)) {
    (async () => {
      const wait = (ms) => new Promise((r) => setTimeout(r, ms));
      const expand = async (name) => {
        const tab = Array.from(document.querySelectorAll("a,button,li")).find((e) => (e.textContent || "").trim() === name);
        if (tab) tab.click();
        await wait(380);
        const sels = Array.from(document.querySelectorAll('select[name*="length"],.dataTables_length select')).filter((s) => s.offsetParent !== null);
        let ch = false;
        sels.forEach((s) => {
          const opt = Array.from(s.options).find((o) => o.value === "100" || o.text === "100" || o.value === "-1");
          if (opt && s.value !== opt.value) { s.value = opt.value; s.dispatchEvent(new Event("change", { bubbles: true })); ch = true; }
        });
        if (ch) await wait(320);
      };

      const bt = document.body.innerText || "";
      const cm = bt.match(/Case Number\s+(\d{5,7})/i) || bt.match(/\b(\d{6})\b/);
      const cn = cm ? cm[1] : "UNKNOWN";
      const sup = /Supreme Court/i.test(bt) && !/Court of Appeals/i.test(bt);
      const px = sup ? "KSSUP" : "KSAPP";
      const jur = sup ? "KS Supreme Court" : "KS Court of Appeals";

      await expand("Events");
      await expand("Documents");

      const collect = [];
      const seen = new Set();
      const rows = Array.from(document.querySelectorAll("tr")).filter((r) => r.querySelector("td"));

      rows.forEach((r) => {
        const btn = Array.from(r.querySelectorAll("button,a")).find((e) => /View Document/i.test(e.textContent || ""));
        if (!btn) return;
        const full = (r.innerText || "").replace(/\s+/g, " ").trim();
        const lines = (r.innerText || "").split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        const dm = full.match(/\b(\d{2}\/\d{2}\/\d{4})\b/);
        const dt = dm ? dm[1] : "";
        const im = full.match(/Index:\s*(\d+)/i);
        const key = im ? im[1] : full.slice(0, 80);
        const desc = lines.filter((l) => !/^\d{2}\/\d{2}\/\d{4}$/.test(l) && !/^View Document/i.test(l) && !/^Index:/i.test(l) && !/^Pages:/i.test(l));
        const ttl = desc.join(" - ");
        const type = classify(ttl);
        if (type) {
          r.style.background = "rgba(22,163,74,0.16)";
          r.style.outline = "2px solid rgb(22,163,74)";
          if (!seen.has(key)) { seen.add(key); collect.push({ dt, type, raw: ttl, btn, row: r }); }
        } else {
          r.style.opacity = "0.42";
        }
      });

      const tc = {};
      collect.forEach((c) => { tc[c.type] = (tc[c.type] || 0) + 1; });
      const ts = {};
      collect.forEach((c) => {
        ts[c.type] = (ts[c.type] || 0) + 1;
        c.fn = `${px}${cn}${c.type}${tc[c.type] > 1 ? ts[c.type] : ""}`;
      });

      const fr = rows.find((r) => r.offsetParent !== null);
      const tb = fr ? fr.parentElement : null;
      if (tb) collect.slice().reverse().forEach((c) => { if (c.row.parentElement === tb) tb.insertBefore(c.row, tb.firstChild); });

      const allSaved = saveRow(cn, jur, collect.length, collect.length ? "" : "No collectible briefs", collect.length ? "briefs" : "no_briefs");

      document.getElementById("ks-helper-hud")?.remove();
      const hud = document.createElement("div");
      hud.id = "ks-helper-hud";
      hud.style.cssText = "position:fixed;bottom:16px;right:16px;z-index:999999;width:410px;max-height:80vh;overflow:auto;background:rgb(15,23,42);color:rgb(248,250,252);border:2px solid rgb(34,197,94);border-radius:10px;padding:12px 14px;font-family:Segoe UI,sans-serif;font-size:12px;box-shadow:0 12px 30px rgba(0,0,0,0.5);";
      hud.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;border-bottom:1px solid rgb(51,65,85);padding-bottom:6px;">
          <strong style="font-size:13px;color:rgb(74,222,128);">${px} ${cn} - ${collect.length} Brief(s) Found!</strong>
          <button id="ks-x" style="background:none;border:none;color:rgb(148,163,184);font-size:15px;cursor:pointer;">X</button>
        </div>
        <div style="background:rgb(20,83,45);color:rgb(187,247,208);padding:6px 8px;border-radius:6px;margin-bottom:8px;font-size:11px;">
          Auto-saved (${collect.length} briefs)! You can close this tab and continue searching.
        </div>
        <div id="ks-l" style="display:flex;flex-direction:column;gap:6px;margin-bottom:10px;"></div>
        <button id="ks-all-r" style="box-sizing:border-box;width:382px;padding:7px;border:none;border-radius:6px;background:rgb(37,99,235);color:white;font-weight:600;cursor:pointer;">Copy ALL Excel Rows (${Object.keys(allSaved).length})</button>
      `;
      document.body.appendChild(hud);
      const l = document.getElementById("ks-l");
      if (!collect.length) {
        l.innerHTML = `<div style="color:rgb(250,204,21);padding:6px;background:rgb(30,41,59);border-radius:6px;">0 Briefs found in this case. You can close this tab!</div>`;
      } else {
        collect.forEach((c) => {
          const it = document.createElement("div");
          it.style.cssText = "background:rgb(30,41,59);padding:7px;border-radius:6px;display:flex;flex-direction:column;gap:4px;";
          it.innerHTML = `<div style="color:rgb(56,189,248);font-weight:700;word-break:break-all;">${c.fn}</div><div style="color:rgb(148,163,184);font-size:11px;">${c.dt} - ${c.raw}</div>`;
          const ac = document.createElement("div");
          ac.style.cssText = "display:flex;gap:6px;margin-top:2px;";
          const cb = document.createElement("button");
          cb.textContent = "1. Copy Name";
          cb.style.cssText = "flex:1;padding:5px;border:none;border-radius:4px;background:rgb(37,99,235);color:white;cursor:pointer;font-size:11px;font-weight:600;";
          cb.onclick = () => cp(c.fn, cb);
          const ob = document.createElement("button");
          ob.textContent = "2. Copy & View PDF";
          ob.style.cssText = "flex:1;padding:5px;border:none;border-radius:4px;background:rgb(22,163,74);color:white;cursor:pointer;font-size:11px;font-weight:600;";
          ob.onclick = () => { cp(c.fn, ob); c.btn.click(); };
          ac.append(cb, ob);
          it.appendChild(ac);
          l.appendChild(it);
        });
      }
      document.getElementById("ks-x").onclick = () => hud.remove();
      document.getElementById("ks-all-r").onclick = (e) => cp(allTsv(), e.target);
    })();
    return;
  }

  const findInp = () =>
    document.querySelector('input[placeholder*="123456"]') ||
    Array.from(document.querySelectorAll('input[type="text"],input:not([type])')).find((i) => i.offsetParent !== null && !i.closest('[id="ks-helper-hud"]'));

  const fillInp = (val) => {
    try {
      const inp = findInp();
      if (!inp || !val) return;
      const d = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value");
      if (d && d.set) d.set.call(inp, val);
      else inp.value = val;
      inp.dispatchEvent(new Event("input", { bubbles: true }));
      inp.dispatchEvent(new Event("change", { bubbles: true }));
      inp.focus();
      inp.select();
    } catch (_) {}
  };

  let showPaste = false;

  const render = () => {
    const q = loadQ();
    const rows = loadRows();
    const cur = q.list[q.idx] || "";

    let hud = document.getElementById("ks-helper-hud");
    if (!hud) {
      hud = document.createElement("div");
      hud.id = "ks-helper-hud";
      hud.style.cssText = "position:fixed;bottom:16px;right:16px;z-index:999999;width:390px;max-height:85vh;display:flex;flex-direction:column;background:rgb(15,23,42);color:rgb(248,250,252);border:1px solid rgb(51,65,85);border-radius:12px;padding:12px 14px;font-family:Segoe UI,sans-serif;font-size:12px;box-shadow:0 16px 36px rgba(0,0,0,0.55);";
      document.body.appendChild(hud);
    }

    let doneCnt = 0;
    let okCnt = 0;
    let zeroCnt = 0;
    q.list.forEach((d) => {
      const r = rows[d];
      if (r) { doneCnt += 1; if (r.count > 0) okCnt += 1; else zeroCnt += 1; }
    });

    const curRow = rows[cur];
    let curStatusHtml = "";
    if (curRow) {
      if (curRow.count > 0) {
        curStatusHtml = `<span style="color:rgb(74,222,128);font-weight:700;">MAY LAMAN (${curRow.count} Briefs)</span>`;
      } else {
        curStatusHtml = `<span style="color:rgb(248,113,113);font-weight:700;">WALA (Not Found / 0 Records)</span>`;
      }
    } else {
      curStatusHtml = `<span style="color:rgb(250,204,21);font-weight:600;">Ready to search - Click Search on site</span>`;
    }

    hud.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <div>
          <strong style="font-size:14px;color:rgb(74,222,128);">KS Checklist Helper</strong>
          <div style="font-size:11px;color:rgb(148,163,184);">Progress: <b style="color:white;">${doneCnt} / ${q.list.length}</b> done (${okCnt} May Laman, ${zeroCnt} Wala)</div>
        </div>
        <div style="display:flex;gap:6px;align-items:center;">
          <button id="ks-tp" style="padding:4px 8px;border:1px solid rgb(71,85,105);border-radius:5px;background:rgb(30,41,59);color:rgb(203,213,225);font-size:11px;cursor:pointer;">${q.list.length ? "Paste / Edit" : "Paste Dockets"}</button>
          <button id="ks-x" style="background:none;border:none;color:rgb(148,163,184);font-size:15px;cursor:pointer;">X</button>
        </div>
      </div>

      <div style="display:${!q.list.length || showPaste ? "block" : "none"};margin-bottom:8px;">
        <textarea id="ks-paste" rows="3" placeholder="Paste all docket numbers here (e.g. from Lexis Extractor)..." style="box-sizing:border-box;width:362px;display:block;background:rgb(30,41,59);color:white;border:1px solid rgb(71,85,105);border-radius:6px;padding:6px;font-size:12px;margin-bottom:6px;"></textarea>
        <div style="display:flex;gap:6px;">
          <button id="ks-start" style="flex:1;padding:7px;border:none;border-radius:6px;background:rgb(22,163,74);color:white;font-weight:600;cursor:pointer;">Load &amp; Start at 1.</button>
          <button id="ks-clr-q" style="padding:7px 10px;border:none;border-radius:6px;background:rgb(153,27,27);color:white;cursor:pointer;font-size:11px;">Reset All</button>
        </div>
      </div>

      <div style="display:${q.list.length ? "block" : "none"};">
        <div style="background:rgb(30,41,59);border:2px solid rgb(56,189,248);padding:10px;border-radius:8px;margin-bottom:8px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;">
            <span style="font-size:11px;color:rgb(148,163,184);">CURRENT TARGET (${q.idx + 1} of ${q.list.length}):</span>
            <span style="font-size:11px;">${curStatusHtml}</span>
          </div>
          <div style="font-size:18px;font-weight:700;color:rgb(125,211,252);margin-bottom:8px;">${q.idx + 1}. ${cur}</div>
          <div style="display:flex;gap:6px;">
            <button id="ks-prev" style="padding:7px 12px;border:none;border-radius:6px;background:rgb(51,65,85);color:white;cursor:pointer;font-weight:700;">&lt; Prev</button>
            <button id="ks-next" style="flex:1;padding:7px;border:none;border-radius:6px;background:rgb(14,165,233);color:white;font-weight:700;font-size:12px;cursor:pointer;">Next Docket &gt;</button>
          </div>
        </div>

        <div style="font-size:11px;color:rgb(148,163,184);margin-bottom:4px;">Click any docket below to jump &amp; fill:</div>
        <div id="ks-cl" style="max-height:220px;overflow-y:auto;display:flex;flex-direction:column;gap:4px;margin-bottom:8px;"></div>
      </div>

      <button id="ks-copy-all" style="box-sizing:border-box;width:362px;display:block;padding:8px;border:none;border-radius:6px;background:rgb(37,99,235);color:white;font-weight:600;cursor:pointer;">Copy Excel Rows (${Object.keys(rows).length})</button>
    `;

    const cl = document.getElementById("ks-cl");
    if (cl) {
      q.list.forEach((d, i) => {
        const r = rows[d];
        const isCur = i === q.idx;
        const hasB = r && r.count > 0;
        const isE = r && r.count === 0;

        let badge = `<span style="color:rgb(148,163,184);">Pending</span>`;
        let bg = "rgb(30,41,59)";
        let brd = "transparent";

        if (hasB) {
          badge = `<span style="color:rgb(74,222,128);font-weight:700;">MAY LAMAN (${r.count})</span>`;
          bg = "rgba(20,83,45,0.4)";
        } else if (isE) {
          badge = `<span style="color:rgb(248,113,113);font-weight:600;">WALA (Not Found)</span>`;
          bg = "rgba(127,29,29,0.35)";
        }

        if (isCur) {
          brd = "rgb(56,189,248)";
          bg = "rgb(30,58,138)";
          badge = `<span style="color:rgb(125,211,252);font-weight:700;">&gt; CURRENT</span> ` + badge;
        }

        const row = document.createElement("div");
        if (isCur) row.id = "ks-cur-row";
        row.style.cssText = `display:flex;justify-content:space-between;align-items:center;padding:5px 8px;border-radius:6px;background:${bg};border:1px solid ${brd};cursor:pointer;font-size:11px;`;
        row.innerHTML = `<div><span style="color:rgb(148,163,184);display:inline-block;width:24px;">${i + 1}.</span><b style="color:${isCur ? "rgb(125,211,252)" : "white"};font-size:12px;">${d}</b></div><div>${badge}</div>`;
        row.onclick = () => {
          const cq = loadQ();
          cq.idx = i;
          saveQ(cq);
          fillInp(d);
          render();
        };
        cl.appendChild(row);
      });
      const cr = document.getElementById("ks-cur-row");
      if (cr && cr.scrollIntoView) cr.scrollIntoView({ block: "nearest" });
    }

    document.getElementById("ks-x").onclick = () => hud.remove();
    document.getElementById("ks-tp").onclick = () => { showPaste = !showPaste; render(); };
    document.getElementById("ks-start").onclick = () => {
      const raw = document.getElementById("ks-paste").value || "";
      const nums = Array.from(new Set(raw.replace(/,/g, "").match(/\b\d{5,7}\b/g) || []));
      if (!nums.length) return alert("No 5-7 digit docket numbers found.");
      saveQ({ list: nums, idx: 0 });
      showPaste = false;
      fillInp(nums[0]);
      render();
    };
    document.getElementById("ks-clr-q").onclick = () => {
      if (confirm("Reset queue and clear saved Excel results?")) {
        saveQ({ list: [], idx: 0 });
        localStorage.removeItem(R_KEY);
        render();
      }
    };
    document.getElementById("ks-prev").onclick = () => {
      const cq = loadQ();
      if (cq.idx > 0) {
        cq.idx -= 1;
        saveQ(cq);
        fillInp(cq.list[cq.idx]);
        render();
      }
    };
    document.getElementById("ks-next").onclick = () => {
      const cq = loadQ();
      const currentDoc = cq.list[cq.idx];
      const r = loadRows();
      if (currentDoc && !r[currentDoc]) {
        saveRow(currentDoc, "KS Court of Appeals", 0, "No records found", "no_record");
      }
      if (cq.idx + 1 < cq.list.length) {
        cq.idx += 1;
        saveQ(cq);
        fillInp(cq.list[cq.idx]);
      }
      render();
    };
    document.getElementById("ks-copy-all").onclick = (e) => {
      const tsv = allTsv();
      if (!tsv) return alert("No scanned rows yet.");
      cp(tsv, e.target);
    };
  };

  const hookLinks = () => {
    document.querySelectorAll("table a, .dataTable a, a[href*='CaseDetail']").forEach((a) => {
      if (!a.getAttribute("data-ks-tab")) {
        a.setAttribute("data-ks-tab", "1");
        a.setAttribute("target", "_blank");
        a.setAttribute("rel", "noopener noreferrer");
      }
    });
  };

  if (window.__ksPoll) clearInterval(window.__ksPoll);

  window.__ksPoll = setInterval(() => {
    hookLinks();
    if (!document.getElementById("ks-helper-hud")) return;
    const q = loadQ();
    const cur = q.list[q.idx];
    if (!cur) return;

    const noEls = Array.from(document.querySelectorAll(".dataTables_empty, td, div, p, span")).filter((el) => {
      if (el.closest && el.closest('[id="ks-helper-hud"]')) return false;
      if (el.offsetParent === null) return false;
      const t = (el.textContent || "").trim();
      return t.length < 120 && /No (?:matching )?records? found|Showing 0 records|Showing 0 to 0 of 0|No cases found|Cases\s*\(0\)/i.test(t);
    });

    if (noEls.length > 0) {
      const rows = loadRows();
      if (!rows[cur]) {
        saveRow(cur, "KS Court of Appeals", 0, "No records found", "no_record");
        render();
      }
    }

    const mc = Array.from(document.querySelectorAll("table td, table a")).find((el) => (el.textContent || "").replace(/[,\s]/g, "") === cur);
    if (mc) {
      const row = mc.closest("tr");
      if (row && !row.getAttribute("data-ks-hl")) {
        row.setAttribute("data-ks-hl", "1");
        row.style.outline = "2px solid rgb(74,222,128)";
        row.style.background = "rgba(22,163,74,0.18)";
      }
    }
  }, 500);

  render();
  const q = loadQ();
  if (q.list[q.idx]) fillInp(q.list[q.idx]);
})();