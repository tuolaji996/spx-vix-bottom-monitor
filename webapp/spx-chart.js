(() => {
  "use strict";

  const RANGES = [20, 60, 120];
  const LEVELS = [1, 2, 3];
  const STORAGE_KEY = "spx-chart-preferences";
  const ZONE_NAMES = {
    zh: {between: "处于各区间之间", above_D: "高于 D 区"},
    en: {between: "Between zones", above_D: "Above zone D"},
  };
  const STRINGS = {
    zh: {
      settings: "图表设置", range: "交易日", markers: "标记", changes: "仅显示变化", all: "每个有评级的交易日",
      levels: "显示等级", previous: "前一交易日", next: "后一交易日", day: "交易日（美东）",
      chart: "SPX 日 K 线图。用左右方向键逐日查看，Home 和 End 跳到范围首尾。",
      empty: "暂无可用的 SPX 日 K 数据。", stale: "更新失败，显示上一次加载的图表。",
      sources: "实线为实际扫描，虚线为按目前规则和区间回放。",
      levelLegend: ["风险偏高", "筑底待确认", "分批建仓候选"],
      actionLegend: "+ 考虑少量加仓 · 无符号 继续等待 · ! 暂停加仓",
      addRule: "现行规则在评级为 L3 且 SPX 位于 A、B 或 D 区间时显示 +。",
      action: "策略动作",
      waitForConfirmation: "已出现部分筑底迹象，现行规则仍在等待进一步确认。",
      waitForZone: "已达到 L3，目前价格仍在 A、B 或 D 加仓观察区间之外。",
      replay: "收盘回放 · 当前规则与区间", recorded: "实际扫描", et: "美东",
      intraday: "盘中 K 线 · 收盘待确认", noRating: "当日暂无评级",
      positive: "支持信号", negative: "风险信号", zone: "区间",
      open: "开盘", high: "最高", low: "最低", close: "收盘", latest: "暂报",
      add: "考虑少量加仓", wait: "继续等待", suspend: "暂停加仓",
    },
    en: {
      settings: "Chart settings", range: "Sessions", markers: "Markers", changes: "Changes only", all: "Every rated session",
      levels: "Show levels", previous: "Previous session", next: "Next session", day: "Trading day (ET)",
      chart: "SPX daily candlestick chart. Use the left and right arrow keys to browse sessions, or Home and End to jump.",
      empty: "No SPX daily candles available.", stale: "Refresh failed. Showing the last loaded chart.",
      sources: "Solid markers are recorded scans. Dashed markers are replays with current rules and zones.",
      levelLegend: ["Elevated risk", "Bottom formation pending confirmation", "Staged accumulation candidate"],
      actionLegend: "+ Consider a small addition · No symbol Continue waiting · ! Suspend accumulation",
      addRule: "Under the current rules, + appears at L3 when SPX is in zone A, B, or D.",
      action: "Strategy action",
      waitForConfirmation: "Some bottoming signals are present. The current rules still require further confirmation.",
      waitForZone: "The rating is L3. The price is outside the A, B, and D accumulation zones.",
      replay: "Close replay · current rules and zones", recorded: "Recorded scan", et: "ET",
      intraday: "Intraday candle · close pending", noRating: "No rating for this session",
      positive: "Supporting signals", negative: "Risk signals", zone: "Zone",
      open: "Open", high: "High", low: "Low", close: "Close", latest: "Latest",
      add: "Consider adding a small amount", wait: "Continue waiting", suspend: "Suspend accumulation",
    },
  };
  const persist = () => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(preferences)); } catch {}
  };
  function restore() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(STORAGE_KEY)); } catch {}
    return {
      range: RANGES.includes(saved?.range) ? saved.range : 60,
      mode: saved?.mode === "all" ? "all" : "changes",
      levels: Array.isArray(saved?.levels) ? LEVELS.filter(level => saved.levels.includes(level)) : LEVELS.slice(),
      date: typeof saved?.date === "string" ? saved.date : null,
    };
  }

  const preferences = restore();
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const price = new Intl.NumberFormat("en-US", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const axisPrice = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2});
  const eastTime = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });

  let view;
  let resizeObserver;

  function selectedIndex(rows) {
    const index = rows.findIndex(row => row.date === preferences.date);
    return index === -1 ? rows.length - 1 : index;
  }

  function rating(row) {
    const observation = row?.recorded;
    return observation && observation.date === row.date ? observation : row?.signal ?? null;
  }

  function ratedLevel(signal) {
    return LEVELS.includes(signal?.level) ? signal.level : null;
  }

  function actionSymbol(action) {
    return action === "add" ? "+" : action === "suspend" ? "!" : "";
  }

  function actionText(words, action) {
    return ["add", "wait", "suspend"].includes(action) ? words[action] : "";
  }

  function signalMark(row) {
    const signal = rating(row);
    if (!ratedLevel(signal)) return "";
    return [signal.level, signal.action].join("|");
  }

  function checked(level) {
    return preferences.levels.includes(level) ? "checked" : "";
  }

  function mount(root, language) {
    const words = STRINGS[language] || STRINGS.en;
    root.classList.add("spx-chart");
    root.innerHTML = `
      <details class="spx-chart-settings">
        <summary>${words.settings}</summary>
        <div class="spx-chart-options">
          <label>${words.range}
            <select data-chart-pref="range">${RANGES.map(range => `<option value="${range}">${range}</option>`).join("")}</select>
          </label>
          <label>${words.markers}
            <select data-chart-pref="mode"><option value="changes">${words.changes}</option><option value="all">${words.all}</option></select>
          </label>
          <fieldset><legend>${words.levels}</legend>${LEVELS.map(level => `
            <label class="spx-chart-level-${level}"><input type="checkbox" data-chart-level="${level}" ${checked(level)}> L${level}</label>
          `).join("")}</fieldset>
        </div>
      </details>
      <p class="spx-chart-stale" hidden>${words.stale}</p>
      <p class="spx-chart-empty" hidden>${words.empty}</p>
      <div class="spx-chart-body">
        <div class="spx-chart-plot" tabindex="0" role="group" aria-label="${words.chart}"></div>
        <div class="spx-chart-legend">
          <p>${LEVELS.map((level, i) => `<span><b class="spx-chart-level-${level}">L${level}</b> ${words.levelLegend[i]}</span>`).join(" · ")}</p>
          <p><strong>${words.actionLegend}</strong> ${words.addRule}</p>
          <p>${words.sources}</p>
        </div>
        <div class="spx-chart-nav">
          <label>${words.day} <select class="spx-chart-date"></select></label>
          <button type="button" class="spx-chart-prev" aria-label="${words.previous}">‹</button>
          <button type="button" class="spx-chart-next" aria-label="${words.next}">›</button>
        </div>
        <div class="spx-chart-detail" aria-live="polite"></div>
      </div>`;
    const elements = selectors(root);
    elements.range.value = preferences.range;
    elements.mode.value = preferences.mode;
    elements.settings.addEventListener("change", event => {
      const control = event.target;
      switch (control.dataset.chartPref) {
        case "range": preferences.range = Number(control.value); break;
        case "mode": preferences.mode = control.value; break;
        default:
          preferences.levels = Array.from(elements.settings.querySelectorAll("[data-chart-level]:checked"), input => Number(input.dataset.chartLevel));
      }
      persist();
      update(true);
    });
    elements.date.addEventListener("change", () => selectDate(elements.date.value));
    elements.prev.addEventListener("click", () => moveSelection(-1));
    elements.next.addEventListener("click", () => moveSelection(1));
    elements.plot.addEventListener("click", event => {
      const mark = event.target.closest("[data-chart-mark], [data-candle-date]");
      if (mark?.dataset.chartMark || mark?.dataset.candleDate) {
        selectDate(mark.dataset.chartMark || mark.dataset.candleDate);
        return;
      }
      const bounds = elements.plot.getBoundingClientRect();
      const {left, step} = view.geometry;
      const index = Math.floor((event.clientX - bounds.left - left) / step);
      if (view.visible[index]) selectDate(view.visible[index].date);
    });
    elements.plot.addEventListener("keydown", event => {
      const index = selectedIndex(view.visible);
      const target = {
        ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: view.visible.length - 1,
      }[event.key];
      if (target === undefined) return;
      event.preventDefault();
      selectIndex(target);
    });

    resizeObserver?.disconnect();
    if (typeof ResizeObserver === "function") {
      resizeObserver = new ResizeObserver(() => {
        if (view?.elements === elements) drawPlot();
      });
      resizeObserver.observe(elements.plot);
    }
    return elements;
  }

  function selectors(root) {
    const find = name => root.querySelector(".spx-chart-" + name);
    return {
      settings: find("settings"), stale: find("stale"), empty: find("empty"), body: find("body"),
      plot: find("plot"), date: find("date"), prev: find("prev"), next: find("next"), detail: find("detail"),
      range: root.querySelector('[data-chart-pref="range"]'), mode: root.querySelector('[data-chart-pref="mode"]'),
    };
  }

  function render(root, sessions, language, options = {}) {
    if (!root) return;
    const lang = language === "zh" ? "zh" : "en";
    const sameRoot = view?.root === root;
    const shouldMount = !sameRoot || view.lang !== lang;
    const settingsOpen = sameRoot && view.elements.settings.open;
    const elements = shouldMount ? mount(root, lang) : view.elements;
    elements.settings.open = settingsOpen;
    const rows = (Array.isArray(sessions) ? sessions : []).filter(row => row &&
      typeof row.date === "string" && [row.open, row.high, row.low, row.close].every(Number.isFinite));
    const selectedDate = sameRoot ? view.selectedDate : null;
    view = {root, elements, lang, rows, stale: Boolean(options.stale), visible: [], selectedDate};
    update(true);
  }

  function selectDate(date) {
    if (!view) return false;
    const index = view.rows.findIndex(row => row.date === date);
    if (index < 0) return false;
    const required = view.rows.length - index;
    if (required > preferences.range) {
      const expanded = RANGES.find(range => range >= required);
      if (!expanded) return false;
      preferences.range = expanded;
      view.elements.range.value = expanded;
    }
    const expanded = view.visible.length !== Math.min(preferences.range, view.rows.length);
    preferences.date = date;
    persist();
    update(expanded);
    return true;
  }

  function selectIndex(index) {
    if (index >= 0 && index < view.visible.length) selectDate(view.visible[index].date);
  }

  function moveSelection(amount) {
    selectIndex(selectedIndex(view.visible) + amount);
  }

  function update(resetOptions) {
    const {elements, rows, stale} = view;
    view.visible = rows.slice(-preferences.range);
    elements.stale.hidden = !stale || !rows.length;
    elements.empty.hidden = Boolean(rows.length);
    elements.body.hidden = !rows.length;
    if (!rows.length) {
      notifySelection(null);
      return;
    }
    if (resetOptions) {
      elements.date.innerHTML = view.visible.map(row => {
        const level = ratedLevel(rating(row));
        return `<option value="${escapeHtml(row.date)}">${escapeHtml(row.date)}${level ? " · L" + level : ""}</option>`;
      }).join("");
    }
    const index = selectedIndex(view.visible);
    const selected = view.visible[index];
    elements.date.value = selected.date;
    elements.prev.disabled = index === 0;
    elements.next.disabled = index === view.visible.length - 1;
    drawPlot();
    drawDetail(selected);
    notifySelection(selected.date);
  }

  function notifySelection(date) {
    if (view.selectedDate === date) return;
    view.selectedDate = date;
    view.root.dispatchEvent(new CustomEvent("spx-chart-select", {
      bubbles: true, detail: {date},
    }));
  }

  function getScale(rows, top, bottom) {
    const min = Math.min(...rows.map(row => row.low));
    const max = Math.max(...rows.map(row => row.high));
    const padding = Math.max((max - min) * 0.06, 0.1);
    const estimate = (max - min + 2 * padding) / 4;
    const base = 10 ** Math.floor(Math.log10(estimate));
    const step = ([1, 2, 2.5, 5, 10].find(size => size * base >= estimate) || 10) * base;
    const low = Math.floor((min - padding) / step) * step;
    const high = Math.ceil((max + padding) / step) * step;
    return {
      y: value => bottom - (value - low) / (high - low) * (bottom - top),
      ticks: Array.from({length: Math.round((high - low) / step) + 1}, (_, index) => low + index * step),
    };
  }

  const pixel = number => number.toFixed(2);
  function drawPlot() {
    const {elements, visible, rows, lang} = view;
    if (!visible.length) return;
    const width = elements.plot.clientWidth;
    if (width < 1) return;
    const narrow = width < 500;
    const height = narrow ? 242 : 290;
    const left = 8;
    const right = width - (narrow ? 57 : 70);
    const top = 43;
    const bottom = height - 28;
    const step = (right - left) / visible.length;
    view.geometry = {left, step};
    const x = index => left + (index + 0.5) * step;
    const candleWidth = Math.min(13, Math.max(1, step * 0.57));
    const selected = selectedIndex(visible);
    const {y, ticks} = getScale(visible, top, bottom);

    let grid = "";
    for (const tick of ticks) {
      const position = pixel(y(tick));
      grid += `<path d="M${left} ${position}H${right}"/><text x="${right + 7}" y="${position}" dy=".34em">${axisPrice.format(tick)}</text>`;
    }
    const wantedDates = Math.min(narrow ? 4 : 7, visible.length);
    for (let slot = 0; slot < wantedDates; slot += 1) {
      const index = wantedDates === 1 ? 0 : Math.round(slot * (visible.length - 1) / (wantedDates - 1));
      const pos = x(index);
      const anchor = wantedDates === 1 || (index > 0 && index < visible.length - 1)
        ? "middle" : index === 0 ? "start" : "end";
      const labelX = anchor === "start" ? Math.max(left, pos - 15) : anchor === "end" ? Math.min(right, pos + 15) : pos;
      grid += `<text x="${pixel(labelX)}" y="${height - 8}" text-anchor="${anchor}">${escapeHtml(visible[index].date.slice(5))}</text>`;
    }

    let prior = signalMark(rows[rows.length - visible.length - 1]);
    let candles = "";
    const markers = [];
    visible.forEach((row, index) => {
      const center = pixel(x(index));
      const open = y(row.open);
      const close = y(row.close);
      const signal = rating(row);
      const level = ratedLevel(signal);
      const status = signalMark(row);
      const isSelected = index === selected;
      const showMarker = preferences.levels.includes(level) && (preferences.mode === "all" || status !== prior);
      if (level && (isSelected || showMarker)) {
        markers.push({index, level, row, signal});
      }
      prior = status;
      const classes = [row.close >= row.open ? "spx-candle-up" : "spx-candle-down",
        row.is_final ? "" : "spx-candle-open",
        isSelected ? "is-selected" : ""].join(" ");
      candles += `<g class="${classes}" data-candle-date="${escapeHtml(row.date)}">
        <title>${escapeHtml(row.date)} · ${price.format(row.close)}${level ? " · L" + level : ""}</title>
        <path d="M${center} ${pixel(y(row.high))}V${pixel(y(row.low))}"/>
        <rect x="${pixel(x(index) - candleWidth / 2)}" y="${pixel(Math.min(open, close))}"
          width="${pixel(candleWidth)}" height="${pixel(Math.max(1, Math.abs(close - open)))}" rx=".5"/>
      </g>`;
    });

    const labels = markers.sort((a, b) => Number(b.index === selected) - Number(a.index === selected) || a.index - b.index);
    const occupied = [[], []];
    const marks = labels.map(({index, level, row, signal}) => {
      const center = x(index);
      const centerText = pixel(center);
      const symbol = actionSymbol(signal.action);
      const labelWidth = symbol ? 28 : 22;
      const labelX = Math.max(0, Math.min(center - labelWidth / 2, right - labelWidth + 4));
      const lane = occupied.findIndex(boxes => boxes.every(box => labelX + labelWidth + 3 <= box[0] || labelX >= box[1] + 3));
      if (lane !== -1) occupied[lane].push([labelX, labelX + labelWidth]);
      const classNames = ["spx-chart-marker", `spx-chart-level-${level}`,
        signal === row.recorded ? "spx-chart-recorded" : "spx-chart-replay",
        index === selected ? "is-selected" : ""].join(" ");
      const description = [row.date, `L${level}`, actionText(STRINGS[lang], signal.action)].filter(Boolean).join(" · ");
      const marker = `<g class="${classNames}" data-chart-mark="${escapeHtml(row.date)}"><title>${escapeHtml(description)}</title>`;
      const stem = `<path d="M${centerText} 35V${top}"/><circle cx="${centerText}" cy="36" r="${step < 4 ? 1.2 : 2}"/>`;
      if (lane === -1) return `${marker}${stem}</g>`;
      const labelY = 1 + lane * 17;
      return `${marker}${stem}
        <path d="M${pixel(labelX + labelWidth / 2)} ${labelY + 15}L${centerText} 35"/>
        <rect x="${pixel(labelX)}" y="${labelY}" width="${labelWidth}" height="15" rx="4"/>
        <text x="${pixel(labelX + labelWidth / 2)}" y="${labelY + 11}" text-anchor="middle">L${level}${symbol}</text>
      </g>`;
    }).join("");
    const selectedX = pixel(x(selected));
    elements.plot.innerHTML = `<svg viewBox="0 0 ${width} ${height}" aria-hidden="true" focusable="false">
      <g class="spx-chart-grid">${grid}</g>
      <rect class="spx-chart-selection-band" x="${pixel(x(selected) - step / 2)}" y="${top}"
        width="${pixel(step)}" height="${bottom - top}"/>
      <path class="spx-chart-selection-line" d="M${selectedX} ${top}V${bottom}"/>
      ${candles}${marks}
    </svg>`;
  }

  function drawDetail(row) {
    const {elements, lang} = view;
    const words = STRINGS[lang];
    const signal = rating(row);
    const level = ratedLevel(signal);
    const details = [
      [words.open, row.open], [words.high, row.high], [words.low, row.low],
      [row.is_final ? words.close : words.latest, row.close],
    ].map(([key, value]) => `<div><dt>${key}</dt><dd>${price.format(value)}</dd></div>`).join("");
    let assessment = `<strong>${row.is_final ? words.noRating : words.intraday}</strong>`;
    let actionNote = "";
    if (level) {
      const recorded = signal === row.recorded;
      const at = recorded && signal.at ? new Date(signal.at) : null;
      const time = at && Number.isFinite(at.getTime()) ? ` · ${eastTime.format(at)} ${words.et}` : "";
      const source = recorded ? words.recorded + time : words.replay;
      const action = actionText(words, signal.action);
      if (signal.action === "wait" && level === 2) actionNote = words.waitForConfirmation;
      if (signal.action === "wait" && level === 3 && signal.zone && !["A", "B", "D"].includes(signal.zone)) {
        actionNote = words.waitForZone;
      }
      const zoneText = signal.zone ? ZONE_NAMES[lang][signal.zone] || `${words.zone} ${signal.zone}` : "";
      const stats = [
        Number.isFinite(signal.r) ? `R ${signal.r.toFixed(3)}` : "",
        zoneText ? escapeHtml(zoneText) : "",
        !row.is_final ? words.intraday : "",
      ].filter(Boolean).join(" · ");
      assessment = `<strong class="spx-chart-level-${level}">Level ${level}</strong>
        ${action ? `<span class="spx-chart-action">${words.action} <strong>${actionSymbol(signal.action)} ${action}</strong></span>` : ""}
        <small>${source}${stats ? ` · ${stats}` : ""}</small>`;
    }
    const reasons = (items, label, className) => {
      if (!Array.isArray(items) || !items.length) return "";
      const titles = items.map(item => item?.[lang] ?? item?.en).filter(Boolean);
      return titles.length ? `<div class="${className}"><strong>${label}</strong>
        <ul>${titles.map(title => `<li>${escapeHtml(title)}</li>`).join("")}</ul></div>` : "";
    };
    const day = escapeHtml(row.date);
    elements.detail.innerHTML = `<div class="spx-chart-assessment"><time datetime="${day}">${day}</time>${assessment}</div>
      ${actionNote ? `<p class="spx-chart-action-note">${actionNote}</p>` : ""}
      <dl class="spx-chart-ohlc">${details}</dl>
      ${reasons(signal?.positive, words.positive, "spx-chart-positive")}
      ${reasons(signal?.negative, words.negative, "spx-chart-negative")}`;
  }

  window.SPXChart = {render, selectDate};
})();
