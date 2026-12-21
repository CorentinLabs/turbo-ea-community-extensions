// Dragging a card of the map onto another block, with a mouse or a pen. A
// finger scrolls: on touch, and with the keyboard, the card's dialog is used.

import { FONT } from "./layout.js";

const { React, ReactDOM, mui } = window.TurboEA.sdk;
const h = React.createElement;

const EDGE = 90;
const APP_BAR = 64;

/** The innermost block under a point: later blocks are drawn on top. */
function blockAt(x, y) {
  return document.elementsFromPoint(x, y).find((element) => element.dataset?.block)?.dataset.block || "";
}

/**
 * `onMove(group, key)` runs when a card is dropped on the block `key`, one of
 * `targets`. Returns the props of the map's box, what to draw in the map and
 * whether a drag has just ended (the click that follows is not a click).
 */
export function useCardDrag({ groups, targets, onMove }) {
  const [held, setHeld] = React.useState(null);
  const [over, setOver] = React.useState("");
  const justDragged = React.useRef(false);
  const ghost = React.useRef(null);

  const start = (event) => {
    justDragged.current = false;
    const chip = event.target.closest?.("[data-index]");
    if (!targets || !chip || event.button !== 0 || event.pointerType === "touch") return false;
    setHeld({ group: groups[Number(chip.dataset.index)], x: event.clientX, y: event.clientY });
    return true;
  };

  React.useEffect(() => {
    if (!held) return undefined;
    let moved = false;
    let target = "";
    let x = held.x;
    let y = held.y;
    let frame = 0;
    const show = () => {
      if (ghost.current) Object.assign(ghost.current.style, { display: "", left: `${x + 10}px`, top: `${y + 10}px` });
      const key = blockAt(x, y);
      target = key !== held.group.from && targets.has(key) ? key : "";
      setOver(target);
    };
    // The page is often longer than the screen: scroll near its edges.
    const scroll = () => {
      const low = y - (window.innerHeight - EDGE);
      const high = APP_BAR + EDGE - y;
      if (low > 0 || high > 0) {
        window.scrollBy(0, low > 0 ? low / 5 : -high / 5);
        show();
      }
      frame = requestAnimationFrame(scroll);
    };
    const onPointerMove = (event) => {
      x = event.clientX;
      y = event.clientY;
      if (!moved && Math.hypot(x - held.x, y - held.y) < 5) return;
      if (!moved) {
        moved = true;
        justDragged.current = true;
        frame = requestAnimationFrame(scroll);
      }
      show();
    };
    const stop = () => {
      setHeld(null);
      setOver("");
    };
    const onPointerUp = () => {
      if (moved && target) onMove(held.group, target);
      stop();
    };
    const onKey = (event) => {
      if (event.key !== "Escape") return;
      // Escape gives the drag up; it must not leave the full screen as well.
      event.preventDefault();
      event.stopPropagation();
      stop();
    };
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    window.addEventListener("pointercancel", stop);
    window.addEventListener("keydown", onKey, true);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      window.removeEventListener("pointercancel", stop);
      window.removeEventListener("keydown", onKey, true);
    };
  }, [held, targets, onMove]);

  const box = over && groups.find((group) => group.block === over)?.shapes[0];
  const overlay = h(React.Fragment, null,
    box && h(mui.Box, {
      "data-testid": "panorama-target",
      // In `sx`, right-to-left languages would mirror `left`; the map is not.
      style: { left: box.x, top: box.y, width: box.width, height: box.height },
      sx: {
        position: "absolute", borderRadius: 1,
        outline: "3px solid", outlineColor: "primary.main", bgcolor: "action.hover", pointerEvents: "none",
      },
    }),
    held && ReactDOM.createPortal(h(mui.Chip, {
      ref: ghost,
      size: "small",
      color: "primary",
      label: held.group.name.replace(/\n/g, " "),
      style: { display: "none" },
      sx: { position: "fixed", zIndex: "tooltip", pointerEvents: "none", boxShadow: 4, fontFamily: FONT },
    }), document.body));
  return { start, overlay, justDragged };
}
