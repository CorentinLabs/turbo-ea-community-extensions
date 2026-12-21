// A larger view for core's reports, and full screen for the dependency tree.
//
// Core gives an extension no place on its reports, and no hook to draw one
// with React. The two buttons are therefore copies of core's own buttons next
// to them, kept up to date from outside; the reports themselves stay core's.
// Should its markup change, nothing is found and the reports are as before.

import { translate } from "./i18n.js";
import { style } from "./cardview.js";

const DEPENDENCIES = "/reports/dependencies";
// Each report keeps its own choice, under the last part of its key.
const REPORTS = {
  [DEPENDENCIES]: "dependency",
  "/reports/portfolio": "portfolio",
  "/reports/flexible-portfolio": "flexible-portfolio",
  "/reports/capability-map": "capability-map",
  "/reports/lifecycle": "lifecycle",
  "/reports/cost": "cost",
  "/reports/eol": "eol",
  "/reports/data-quality": "data-quality",
};
const COSTS = "/reports/cost";
const storageKey = () => `turboea-panorama:${REPORTS[window.location.pathname]}-view`;
// Core's own height: the larger view is never the smaller one.
const MIN_HEIGHT = 600;
const PAGE_MARGIN = 24;
// Above the app bar (1100), below the card panel (1200) and the menus (1300).
const FULLSCREEN_LAYER = "1150";

const text = (key) => translate(document.documentElement.lang, key);

// Without storage (private browsing) a choice lasts until the page is reloaded.
const choices = {};
function isLarge() {
  const key = storageKey();
  if (choices[key] === undefined) {
    try {
      choices[key] = localStorage.getItem(key) === "large";
    } catch {
      choices[key] = false;
    }
  }
  return choices[key];
}
function setLarge(large) {
  const key = storageKey();
  choices[key] = large;
  try {
    localStorage.setItem(key, large ? "large" : "default");
  } catch {
    // Kept in `choices` only.
  }
}

/** The tree shown in full screen, with the way back; else null. */
let full = null;
/** The view that is enlarged now, with the way back; else null. */
let enlarged = null;

const hasIcon = (element, name) =>
  [...element.querySelectorAll(".material-symbols-outlined")].some((icon) => icon.textContent.trim() === name);

/** The parts of the report on screen, or null when there is nothing to enlarge. */
function findReport() {
  if (!REPORTS[window.location.pathname]) return null;
  const container = document.querySelector(".report-container");
  const actions = container?.querySelector(".report-actions");
  const view = container?.querySelector(".report-chart-area > :not(style)");
  if (!actions) return null;
  // Most reports only need the width: their content sets its own height.
  if (window.location.pathname !== DEPENDENCIES) {
    // The cost charts have a fixed height, and follow the size they are given.
    const charts = window.location.pathname === COSTS ? [...container.querySelectorAll(".report-chart-area .echart-container")] : [];
    return { container, actions, view: null, tree: false, charts };
  }
  if (!view) return null;
  const parts = { container, actions, view, legend: container.querySelector(".report-legend") };
  if (view.querySelector(".react-flow")) return { ...parts, tree: false };
  const bar = view.firstElementChild;
  // The table and the card picker have no bar with a Home button.
  return bar && hasIcon(bar, "home") && view.querySelector("svg") ? { ...parts, tree: true, bar } : null;
}

/** A copy of one of core's icon buttons, with its current theme. */
function syncButton(id, model, icon, label, onClick) {
  let button = document.querySelector(`[data-panorama="${id}"]`);
  if (!button) {
    button = document.createElement("button");
    button.type = "button";
    button.dataset.panorama = id;
    const symbol = document.createElement("span");
    symbol.style.cssText = "font-size:20px;user-select:none";
    button.append(symbol);
    button.addEventListener("click", onClick);
  }
  const symbol = button.firstElementChild;
  symbol.className = "material-symbols-outlined";
  if (button.className !== model.className) button.className = model.className;
  if (symbol.textContent !== icon) symbol.textContent = icon;
  if (button.title !== label) {
    button.title = label;
    button.setAttribute("aria-label", label);
  }
  return button;
}

/** Fit the diagram to its new size, with core's own "re-center" button. */
let recentering = 0;
function recenter(view) {
  clearTimeout(recentering);
  recentering = setTimeout(() => {
    [...view.querySelectorAll(".react-flow__controls-button")]
      .find((button) => hasIcon(button, "location_on"))?.click();
  }, 350);
}

/** The height left on the screen, down to the legend. */
function roomFor({ view, legend }) {
  const top = view.getBoundingClientRect().top + window.scrollY;
  const below = legend ? legend.getBoundingClientRect().height + 16 : 0;
  return Math.max(MIN_HEIGHT, Math.floor(window.innerHeight - top - below - PAGE_MARGIN));
}

/** Share the height left on the screen between the rows of cost charts. */
function fillCharts(charts, sizes) {
  for (const chart of [...sizes.keys()]) if (!charts.includes(chart)) sizes.delete(chart);
  if (!charts.length) return;
  for (const chart of charts) {
    // Core sets another height when a drill-down shows more or fewer charts.
    if (sizes.get(chart)?.set !== chart.style.height) sizes.set(chart, { core: chart.style.height });
  }
  const grid = charts[0].closest(".MuiPaper-root")?.parentElement;
  if (!grid) return;
  const box = grid.getBoundingClientRect();
  const rows = new Set(charts.map((chart) => Math.round(chart.getBoundingClientRect().top)));
  // Titles, borders and gaps around the charts: one chart of each row counts.
  const drawn = [...rows].reduce((sum, top) =>
    sum + charts.find((chart) => Math.round(chart.getBoundingClientRect().top) === top).getBoundingClientRect().height, 0);
  const room = window.innerHeight - (box.top + window.scrollY) - PAGE_MARGIN - (box.height - drawn);
  for (const chart of charts) {
    const size = sizes.get(chart);
    size.set = `${Math.max(parseFloat(size.core) || 0, Math.floor(room / rows.size))}px`;
    if (chart.style.height !== size.set) chart.style.height = size.set;
  }
}

function shrink() {
  enlarged?.undo();
  enlarged = null;
}

function enlarge(report) {
  if (enlarged?.view !== report.view || enlarged.container !== report.container) {
    shrink();
    // The width first: the filters may then need fewer rows.
    const undoWidth = style(report.container, { maxWidth: "none" });
    const undoHeight = report.view ? style(report.view, { height: report.view.style.height }) : () => {};
    const charts = new Map();
    enlarged = {
      view: report.view,
      container: report.container,
      height: 0,
      charts,
      undo: () => {
        for (const [chart, size] of charts) if (chart.style.height === size.set) chart.style.height = size.core;
        undoHeight();
        undoWidth();
      },
    };
  }
  if (report.charts) fillCharts(report.charts, enlarged.charts);
  if (!report.view) return;
  const height = roomFor(report);
  if (height === enlarged.height) return;
  enlarged.height = height;
  report.view.style.height = `${height}px`;
  if (!report.tree) recenter(report.view);
}

function leaveFull() {
  if (!full) return;
  full.undo();
  full = null;
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  update();
}

function enterFull(view) {
  shrink();
  full = {
    view,
    undo: style(view, {
      position: "fixed", inset: "0", zIndex: FULLSCREEN_LAYER, height: "100vh", borderRadius: "0",
      backgroundColor: getComputedStyle(document.body).backgroundColor,
    }),
  };
  // The whole document: the card panel and the menus live outside the tree.
  document.documentElement.requestFullscreen?.().catch(() => {});
  update();
}

function update() {
  const report = findReport();
  if (full && full.view !== report?.view) {
    leaveFull();
    return;
  }
  if (!report) {
    shrink();
    document.querySelectorAll("[data-panorama]").forEach((button) => button.remove());
    return;
  }

  const model = [...report.actions.querySelectorAll("button")].find((button) => hasIcon(button, "print"));
  if (model) {
    const button = syncButton("report-size", model, isLarge() ? "close_fullscreen" : "open_in_full",
      text(isLarge() ? "viewDefault" : "viewLarge"), () => {
        setLarge(!isLarge());
        update();
      });
    if (button.parentElement !== report.actions) report.actions.prepend(button);
  }

  const home = report.tree && report.bar.querySelector("button");
  if (home) {
    const button = syncButton("tree-fullscreen", home, full ? "fullscreen_exit" : "fullscreen",
      text(full ? "exitFullscreen" : "fullscreen"), () => {
        const view = findReport()?.view;
        if (full) leaveFull();
        else if (view) enterFull(view);
      });
    button.style.marginInlineStart = "auto";
    if (report.bar.lastElementChild !== button) report.bar.append(button);
  } else {
    document.querySelector('[data-panorama="tree-fullscreen"]')?.remove();
  }

  if (full) return;
  if (isLarge()) {
    enlarge(report);
  } else if (enlarged) {
    shrink();
    if (report.view && !report.tree) recenter(report.view);
  }
}

/** Follow the reports for as long as the application is open. */
export function watchReports() {
  let frame = 0;
  const schedule = () => {
    if (frame || (!REPORTS[window.location.pathname] && !enlarged && !full)) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      update();
    });
  };
  new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true });
  new MutationObserver(schedule).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
  window.addEventListener("resize", schedule);
  document.addEventListener("fullscreenchange", () => {
    if (!document.fullscreenElement) leaveFull();
  });
  document.addEventListener("keydown", (event) => {
    // Escape closes the card panel or a menu first.
    if (event.key === "Escape" && full && !document.querySelector(".MuiModal-root:not([aria-hidden=true])")) leaveFull();
  });
  schedule();
}
