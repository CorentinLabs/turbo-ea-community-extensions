// "Default view / Full-screen view" on a card.
//
// Core gives an extension one place on a card: its header row, shown on the
// card page and in the panel the Inventory and the reports open. From there
// this component widens what is around it and lays the card's own sections out
// in columns. The sections stay core's: editing, permissions and live updates
// are untouched. If core changes its markup, the card is only wider, or as
// before.

import { translate } from "./i18n.js";

const { React, ReactDOM, mui, MaterialSymbol, useTranslation } = window.TurboEA.sdk;
const h = React.createElement;

const STORAGE_KEY = "turboea-panorama:card-view";
const COLUMN_WIDTH = 480;
const GAP = 16;
const ROW = 4;

function storedWide() {
  try {
    return localStorage.getItem(STORAGE_KEY) === "wide";
  } catch {
    return false;
  }
}

// One choice for every card page, kept for the next visit. The side panel has
// no memory: it always opens in the default view.
let wide = storedWide();
const listeners = new Set();
function setWide(next) {
  wide = next;
  try {
    localStorage.setItem(STORAGE_KEY, next ? "wide" : "default");
  } catch {
    // Private browsing: the choice lasts until the page is reloaded.
  }
  listeners.forEach((listener) => listener());
}
function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Set inline styles and return a function that puts the old ones back. */
export function style(element, values) {
  const before = {};
  for (const [name, value] of Object.entries(values)) {
    before[name] = element.style[name];
    element.style[name] = value;
  }
  return () => Object.assign(element.style, before);
}

/** The panel's sheet, or the card page's centred column. */
function findFrame(anchor) {
  return anchor.closest(".MuiDrawer-paper") || anchor.closest("[data-testid=card-detail-page]");
}

/** The list of sections: what follows the tab strip on the Card tab. */
function findSections(anchor) {
  let row = anchor;
  while (row.parentElement) {
    const tabs = [...row.parentElement.children].find((child) => child.classList.contains("MuiTabs-root"));
    if (tabs) {
      const next = tabs.nextElementSibling;
      const isList = next && !next.classList.contains("MuiPaper-root") && next.children.length > 1;
      return { parent: row.parentElement, list: isList ? next : null };
    }
    row = row.parentElement;
  }
  return { parent: null, list: null };
}

/**
 * Lay `list` out in columns. Each section keeps the column it was given, so
 * opening one never sends another to the other side of the screen.
 */
function arrangeInColumns(list) {
  const restore = new Map();
  const column = new Map();
  let count = 0;
  const undoList = style(list, {
    display: "grid", gridAutoRows: `${ROW}px`, gridAutoFlow: "dense", columnGap: `${GAP}px`, rowGap: "0px",
  });

  const isWide = (child) => !!child.querySelector(".react-flow") || child.classList.contains("MuiAlert-root");
  const place = () => {
    const next = Math.max(1, Math.floor((list.clientWidth + GAP) / (COLUMN_WIDTH + GAP)));
    const columns = Math.min(next, 4);
    if (columns !== count) {
      count = columns;
      column.clear();
      list.style.gridTemplateColumns = `repeat(${count}, minmax(0, 1fr))`;
    }
    const heights = new Array(count).fill(0);
    for (const child of list.children) {
      if (!restore.has(child)) {
        restore.set(child, style(child, { alignSelf: "start", minWidth: "0" }));
        sizes.observe(child);
      }
      const { marginTop, marginBottom } = getComputedStyle(child);
      const margins = (parseFloat(marginTop) || 0) + (parseFloat(marginBottom) || 0);
      const height = child.getBoundingClientRect().height + margins + GAP / 2;
      const rows = Math.ceil(height / ROW);
      if (isWide(child)) {
        child.style.gridColumn = "1 / -1";
        child.style.gridRowEnd = `span ${rows}`;
        continue;
      }
      if (!column.has(child)) column.set(child, heights.indexOf(Math.min(...heights)));
      const at = column.get(child);
      heights[at] += height;
      child.style.gridColumn = String(at + 1);
      child.style.gridRowEnd = `span ${rows}`;
    }
  };
  let frame = 0;
  const schedule = () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(place);
  };
  const sizes = new ResizeObserver(schedule);
  const children = new MutationObserver(schedule);
  sizes.observe(list);
  children.observe(list, { childList: true });
  place();

  return () => {
    cancelAnimationFrame(frame);
    sizes.disconnect();
    children.disconnect();
    for (const [child, undo] of restore) {
      undo();
      child.style.gridColumn = "";
      child.style.gridRowEnd = "";
    }
    undoList();
    list.style.gridTemplateColumns = "";
  };
}

function widen(anchor) {
  const frame = findFrame(anchor);
  if (!frame) return () => {};
  const undoFrame = style(frame, frame.classList.contains("MuiDrawer-paper")
    ? { width: "100vw", maxWidth: "100vw" }
    : { maxWidth: "none" });

  const { parent } = findSections(anchor);
  let list = null;
  let undoList = () => {};
  const follow = () => {
    const found = findSections(anchor).list;
    if (found === list) return;
    undoList();
    list = found;
    undoList = list ? arrangeInColumns(list) : () => {};
  };
  follow();
  // Another tab replaces the list; coming back brings a new one.
  const tabs = new MutationObserver(follow);
  if (parent) tabs.observe(parent, { childList: true });

  return () => {
    tabs.disconnect();
    undoList();
    undoFrame();
  };
}

/** The card's own controls above its tabs: the "⋮" menu, or the panel's icons. */
function findCoreButton(anchor, icon) {
  const frame = findFrame(anchor);
  return [...(frame?.querySelectorAll("button") || [])].find((button) =>
    button.textContent.trim() === icon
    && button.compareDocumentPosition(anchor) & Node.DOCUMENT_POSITION_FOLLOWING);
}

/** The list of core's "⋮" menu while it is open, else null. */
function useCoreMenu(anchorRef) {
  const [list, setList] = React.useState(null);
  React.useEffect(() => {
    const frame = findFrame(anchorRef.current);
    if (!frame) return undefined;
    const onClick = (event) => {
      const button = findCoreButton(anchorRef.current, "more_vert");
      if (!button?.contains(event.target)) return;
      // Core opens its menu while it handles this click.
      setTimeout(() => {
        const lists = document.querySelectorAll(".MuiMenu-root:not([aria-hidden=true]) .MuiMenu-list");
        setList(lists[lists.length - 1] || null);
      });
    };
    frame.addEventListener("click", onClick, true);
    return () => frame.removeEventListener("click", onClick, true);
  }, [anchorRef]);
  React.useEffect(() => {
    if (!list) return undefined;
    const closed = new MutationObserver(() => !list.isConnected && setList(null));
    closed.observe(document.body, { childList: true });
    return () => closed.disconnect();
  }, [list]);
  return list;
}

/** A place among the panel's icons, just before "open the full page". */
function usePanelPlace(anchorRef) {
  const [place, setPlace] = React.useState(null);
  React.useLayoutEffect(() => {
    if (!anchorRef.current.closest(".MuiDrawer-paper")) return undefined;
    const button = findCoreButton(anchorRef.current, "open_in_new");
    if (!button) return undefined;
    const span = document.createElement("span");
    button.before(span);
    setPlace(span);
    return () => span.remove();
  }, [anchorRef]);
  return place;
}

/** The slot's row keeps a margin; hide it when nothing else is in it. */
function useNoEmptyRow(anchorRef, needed) {
  React.useLayoutEffect(() => {
    const anchor = anchorRef.current;
    const row = anchor.parentElement;
    if (needed || !row) return undefined;
    let undo = () => {};
    const check = () => {
      undo();
      undo = row.children.length === 1 ? style(row, { display: "none" }) : () => {};
    };
    check();
    const others = new MutationObserver(check);
    others.observe(row, { childList: true });
    return () => {
      others.disconnect();
      undo();
    };
  }, [anchorRef, needed]);
}

export function CardViewSwitch() {
  const { i18n } = useTranslation();
  const t = (key) => translate(i18n.language, key);
  const pageWide = React.useSyncExternalStore(subscribe, () => wide);
  const [panelWide, setPanelWide] = React.useState(false);
  const [inPanel, setInPanel] = React.useState(null);
  const isWide = inPanel === null ? false : inPanel ? panelWide : pageWide;
  const anchorRef = React.useRef(null);
  React.useLayoutEffect(() => setInPanel(!!anchorRef.current.closest(".MuiDrawer-paper")), []);
  // Core offers no place in its menu to extensions. Should its markup change,
  // the control falls back to the row core gives us.
  const [fallback, setFallback] = React.useState(false);
  const menu = useCoreMenu(anchorRef);
  const panelPlace = usePanelPlace(anchorRef);
  useNoEmptyRow(anchorRef, fallback);

  React.useLayoutEffect(() => (isWide ? widen(anchorRef.current) : undefined), [isWide]);
  React.useEffect(() => {
    if (inPanel !== null) setFallback(!findCoreButton(anchorRef.current, inPanel ? "open_in_new" : "more_vert"));
  }, [inPanel]);

  const icon = isWide ? "close_fullscreen" : "open_in_full";
  const text = t(isWide ? "viewDefault" : "viewWide");
  const toggle = () => (inPanel ? setPanelWide : setWide)(!isWide);
  const button = h(mui.Tooltip, { title: text },
    h(mui.IconButton, { size: "small", "aria-label": text, onClick: toggle }, h(MaterialSymbol, { icon, size: 20 })));

  // A portal adds at the end, after "Delete": move up to the viewing actions.
  const itemRef = React.useRef(null);
  React.useLayoutEffect(() => {
    const divider = menu?.querySelector(":scope > .MuiDivider-root");
    if (divider && itemRef.current) divider.before(itemRef.current);
  }, [menu]);

  const item = h(mui.MenuItem, {
    ref: itemRef,
    onClick: () => {
      toggle();
      // The menu is core's: close it the way a click beside it does.
      menu.closest(".MuiMenu-root")?.querySelector(".MuiBackdrop-root")?.click();
    },
  },
  h(mui.ListItemIcon, null, h(MaterialSymbol, { icon, size: 20 })),
  h(mui.ListItemText, null, text));

  return h("span", { ref: anchorRef },
    menu && ReactDOM.createPortal(item, menu),
    panelPlace && ReactDOM.createPortal(button, panelPlace),
    fallback && button);
}
