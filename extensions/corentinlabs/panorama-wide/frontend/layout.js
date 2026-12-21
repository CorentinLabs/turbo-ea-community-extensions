// Geometry of the map. Pure functions: the result is a list of shapes that
// canvas.js draws on screen and svg.js writes to the exported file, so both are
// the same.

import { countCards, NONE, PLACES, WHITE } from "./model.js";

export const FONT = "Inter, Roboto, 'Helvetica Neue', Arial, sans-serif";
const INK = "#1f2937";
const EMPTY = "#c62828";

export const LIGHT = { paper: "#ffffff", ink: INK, muted: "#6b7280", dark: false };
// The colours of the page the map is drawn on; layoutMap sets it first.
let page = LIGHT;
const GAP = 10;
const PAD = 10;
const ROW_GAP = 14;
const HEADER = 32;
const CHIP = 20;
const BLOCK_WIDTH = 220;
const COLUMN_WIDTH = 176;
const TILE_WIDTH = 140;
const BAND_LABEL = 44;
const MIN_BLOCK = 250;
const MAX_PER_ROW = 6;

// ── Colours ──────────────────────────────────────────────────────────────

function channels(color) {
  let hex = String(color || "").replace("#", "");
  if (hex.length === 3) hex = [...hex].map((c) => c + c).join("");
  const value = /^[0-9a-f]{6}/i.test(hex) ? parseInt(hex.slice(0, 6), 16) : 0x78909c;
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

/** `share` of the page mixed into a colour: 0 keeps it, 1 is the page. */
export function tint(color, share) {
  const paper = channels(page.paper);
  const mixed = channels(color).map((c, i) => Math.round(c + (paper[i] - c) * share));
  return `#${mixed.map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

// A white block is drawn like the page itself, with grey lines around it.
const isWhite = (color) => String(color).toLowerCase() === WHITE;
const edge = (color) => (isWhite(color) ? "#64748b" : color);
const outline = (color) => (isWhite(color) ? tint(edge(color), 0.4) : color);
const wash = (color, share) => (isWhite(color) ? page.paper : tint(color, share));
const titleInk = (color, surface) => (isWhite(color) ? page.ink : readable(color, surface));

function luminance(color) {
  const [r, g, b] = channels(color).map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast between two colours. */
export function contrast(a, b) {
  const [high, low] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (high + 0.05) / (low + 0.05);
}

/** The ink for text on a painted colour: at least 4.5:1, white first. */
export function textOn(color) {
  return ["#ffffff", INK].find((ink) => contrast(ink, color) >= 4.5) || "#000000";
}

/** A colour moved away from the page until it reads as text on `surface`. */
function readable(color, surface = page.paper) {
  const target = page.dark ? 255 : 0;
  let shade = color;
  for (let share = 0.1; contrast(shade, surface) < 4.5 && share <= 1; share += 0.1) {
    shade = `#${channels(color).map((c) => Math.round(c + (target - c) * share).toString(16).padStart(2, "0")).join("")}`;
  }
  return shade;
}

// ── Text ─────────────────────────────────────────────────────────────────

let canvas;
const widths = new Map();

/** Width of a text in px. The margin covers a viewer without the same font. */
export function measure(text, size, weight = 400) {
  const key = `${size}|${weight}|${text}`;
  let width = widths.get(key);
  if (width === undefined) {
    if (typeof document === "undefined") {
      width = text.length * size * 0.56;
    } else {
      canvas = canvas || document.createElement("canvas").getContext("2d");
      canvas.font = `${weight} ${size}px ${FONT}`;
      width = canvas.measureText(text).width * 1.04;
    }
    if (widths.size > 20000) widths.clear();
    widths.set(key, width);
  }
  return width;
}

function cut(text, max, size, weight) {
  if (measure(text, size, weight) <= max) return text;
  let low = 0;
  let high = text.length;
  while (low < high) {
    const mid = Math.ceil((low + high) / 2);
    if (measure(`${text.slice(0, mid)}…`, size, weight) <= max) low = mid;
    else high = mid - 1;
  }
  return `${text.slice(0, low).trimEnd()}…`;
}

export function wrap(text, max, size, weight, maxLines) {
  const lines = [];
  let line = "";
  for (const word of String(text).split(/\s+/).filter(Boolean)) {
    const next = line ? `${line} ${word}` : word;
    if (!line || measure(next, size, weight) <= max) line = next;
    else {
      lines.push(line);
      line = word;
    }
  }
  if (line) lines.push(line);
  const kept = lines.slice(0, maxLines);
  if (lines.length > maxLines) kept[maxLines - 1] = lines.slice(maxLines - 1).join(" ");
  return (kept.length ? kept : [""]).map((l) => cut(l, max, size, weight));
}

// ── Shapes ───────────────────────────────────────────────────────────────

const rect = (x, y, width, height, style) => ({ tag: "rect", x, y, width, height, ...style });
const label = (x, y, text, size, style) => ({ tag: "text", x, y, text, fontSize: size, ...style });

function group(shapes, extra) {
  return { shapes, ...extra };
}

const BADGE = 16;
const badgeWidth = (text) => Math.max(BADGE, measure(text, 10, 600) + 11);

/** A number in a pill; `right` is where the pill ends. */
function badge(right, y, text, fill, ink) {
  const width = badgeWidth(text);
  return { tag: "badge", x: right - width, y, width, height: BADGE, text, fontSize: 10, fill, ink };
}

/**
 * A block's title, with its card's subtype after it when the user asks for it:
 * on the last line if there is room, else on a line of its own.
 */
function titleLines(node, width, { size, weight, maxLines, ctx, step }) {
  const lines = wrap(node.label, width, size, weight, maxLines);
  const text = ctx.subtypeOf?.(node);
  if (!text) return { count: lines.length, lines, subtype: () => [] };
  const small = size - 2;
  const end = measure(lines[lines.length - 1], size, weight) + 7;
  const fits = end + measure(text, small) <= width;
  const count = lines.length + (fits ? 0 : 1);
  return {
    count,
    lines,
    /** `y`: the baseline of the first line. */
    subtype: (x, y, fill) => [label(x + (fits ? end : 0), y + (count - 1) * step, fits ? text : cut(text, width, small, 400), small, { fill })],
  };
}

/** Title lines with an optional number on the right. */
function titleBlock(node, width, { size, weight, color, tone, maxLines, ctx }) {
  const total = ctx.showCounts ? String(countCards(node)) : "";
  const side = total ? badgeWidth(total) + 6 : 0;
  const step = size + 4;
  const { lines, count, subtype } = titleLines(node, width - side, { size, weight, maxLines, ctx, step });
  return {
    height: count * step,
    draw(x, y, out) {
      const shapes = lines.map((line, i) =>
        label(x, y + size + i * step, line, size, { fontWeight: weight, fill: color }),
      );
      shapes.push(...subtype(x, y + size, readable(page.muted, wash(tone, 0.96))));
      if (total) {
        shapes.push(badge(x + width, y, total, tint(edge(tone), 0.84), page.ink));
      }
      out.push(group(shapes, { cardId: node.cardId, title: node.label }));
    },
  };
}

function cardStyle(card, tone, ctx) {
  const look = ctx.look(card);
  if (!look.color) {
    return { fill: wash(tone, 0.86), stroke: tint(edge(tone), 0.55), ink: page.ink };
  }
  return { fill: look.color, stroke: tint(look.color, 0.25), ink: textOn(look.color), look };
}

function cardTitle(card, look) {
  return look?.label !== undefined ? `${card.name} — ${look.label}` : card.name;
}

/** Cards as chips that flow like words. */
function chips({ key, cards }, width, tone, ctx) {
  const placed = [];
  let x = 0;
  let y = 0;
  for (const card of cards) {
    const text = cut(card.name, width - 14, 11, 500);
    const w = Math.min(width, measure(text, 11, 500) + 14);
    if (x > 0 && x + w > width) {
      x = 0;
      y += CHIP + 5;
    }
    placed.push({ card, text, x, y, w });
    x += w + 5;
  }
  return {
    height: cards.length ? y + CHIP : 0,
    draw(ox, oy, out) {
      for (const chip of placed) {
        const { fill, stroke, ink, look } = cardStyle(chip.card, tone, ctx);
        out.push(group([
          rect(ox + chip.x, oy + chip.y, chip.w, CHIP, { rx: CHIP / 2, fill, stroke }),
          label(ox + chip.x + chip.w / 2, oy + chip.y + 14, chip.text, 11, {
            fill: ink, fontWeight: 500, textAnchor: "middle",
          }),
        ], { cardId: chip.card.id, isCard: true, from: key, label: chip.card.name, name: chip.text, title: cardTitle(chip.card, look) }));
      }
    },
  };
}

/** Cards as tiles, in as many columns as the width allows. */
function tiles({ key, cards }, fullWidth, tone, ctx) {
  const count = Math.max(1, Math.min(cards.length, Math.floor((fullWidth + 6) / (TILE_WIDTH + 6))));
  const width = (fullWidth - 6 * (count - 1)) / count;
  const heights = new Array(count).fill(0);
  const placed = cards.map((card) => {
    const style = cardStyle(card, tone, ctx);
    const number = style.look?.count === undefined ? "" : String(style.look.count);
    const side = number ? measure(number, 11, 700) + 8 : 0;
    const lines = wrap(card.name, width - 14 - side, 11, 500, 3);
    const h = lines.length * 14 + 9;
    const column = heights.indexOf(Math.min(...heights));
    const top = heights[column];
    heights[column] += h + 5;
    return { card, style, number, lines, h, top, left: column * (width + 6) };
  });
  return {
    height: Math.max(0, Math.max(...heights) - 5),
    draw(x, oy, out) {
      for (const tile of placed) {
        const ox = x + tile.left;
        const { fill, stroke, ink, look } = tile.style;
        const shapes = [rect(ox, oy + tile.top, width, tile.h, { rx: 4, fill, stroke })];
        tile.lines.forEach((line, i) => {
          shapes.push(label(ox + 7, oy + tile.top + 15 + i * 14, line, 11, { fill: ink, fontWeight: 500 }));
        });
        if (tile.number) {
          shapes.push(label(ox + width - 7, oy + tile.top + 15, tile.number, 11, {
            fill: ink, fontWeight: 700, textAnchor: "end",
          }));
        }
        out.push(group(shapes, {
          cardId: tile.card.id, isCard: true, from: key, label: tile.card.name, name: tile.lines.join("\n"), count: tile.number, title: cardTitle(tile.card, look),
        }));
      }
    },
  };
}

// ── Containers ───────────────────────────────────────────────────────────

/** Children in columns, each one under the shortest column so far. */
function masonry(nodes, width, minWidth, make) {
  const count = Math.max(1, Math.min(nodes.length, Math.floor((width + GAP) / (minWidth + GAP))));
  const columnWidth = (width - GAP * (count - 1)) / count;
  const heights = new Array(count).fill(0);
  const columns = heights.map(() => []);
  for (const node of nodes) {
    const box = make(node, columnWidth);
    const at = heights.indexOf(Math.min(...heights));
    columns[at].push({ box, y: heights[at] });
    heights[at] += box.height + GAP;
  }
  return {
    height: nodes.length ? Math.max(...heights) - GAP : 0,
    /** `full`: the height to fill; without it every box keeps its own. */
    draw(x, y, out, full) {
      columns.forEach((column, c) => {
        column.forEach(({ box, y: top }, i) => {
          const last = full && i === column.length - 1;
          box.draw(x + c * (columnWidth + GAP), y + top, out, last ? full - top : box.height);
        });
      });
    },
  };
}

/** Own cards, then children: the inside of every container. */
function inside(node, width, depth, tone, ctx, drawCards) {
  const cards = drawCards(node, width, tone, ctx);
  const children = masonry(node.children, width, ctx.childWidth || BLOCK_WIDTH, (child, w) =>
    container(child, w, depth + 1, tone, ctx, drawCards),
  );
  const between = cards.height && children.height ? GAP : 0;
  const isEmpty = !node.cards.length && !node.children.length;
  return {
    isEmpty,
    height: isEmpty ? 14 : cards.height + between + children.height,
    draw(x, y, out, full) {
      if (isEmpty) {
        out.push(group([label(x, y + 10, ctx.t("empty"), 10, { fill: readable(EMPTY, tint(EMPTY, 0.95)) })]));
        return;
      }
      cards.draw(x, y, out);
      const top = cards.height + between;
      // Main blocks fill the one around them; the blocks inside them keep their size.
      children.draw(x, y + top, out, depth === 0 ? full - top : 0);
    },
  };
}

/** A main block (depth 1) or one inside it (depth 2 and more). */
function container(node, width, depth, tone, ctx, drawCards) {
  const main = depth === 1;
  const pad = main ? 9 : 7;
  const inner = width - pad * 2;
  const title = titleBlock(node, inner, {
    size: main ? 13 : 12,
    weight: main ? 700 : 600,
    color: main ? titleInk(tone) : page.ink,
    tone,
    maxLines: 3,
    ctx,
  });
  const body = inside(node, inner, depth, tone, ctx, drawCards);
  return {
    height: pad + title.height + 6 + body.height + pad,
    draw(x, y, out, full) {
      const style = body.isEmpty
        ? { fill: tint(EMPTY, 0.95), stroke: EMPTY, strokeDasharray: "3 2" }
        : { fill: main ? page.paper : wash(tone, 0.96), stroke: tint(edge(tone), main ? 0.4 : 0.7) };
      out.push(group([rect(x, y, width, full, { rx: main ? 8 : 6, ...style })], { block: node.key }));
      title.draw(x + pad, y + pad, out);
      const top = pad + title.height + 6;
      body.draw(x + pad, y + top, out, full - top - pad);
    },
  };
}

const BACKGROUND = { none: 1, soft: 0.92, strong: 0.76 };

function blockBox(node, width, ctx) {
  const inner = width - PAD * 2;
  const total = ctx.showCounts ? String(countCards(node)) : "";
  const body = inside(node, inner, 0, node.color, ctx, chips);
  const { lines, count, subtype } = titleLines(node, inner - 4 - (total ? badgeWidth(total) + 8 : 0), { size: 14, weight: 700, maxLines: 2, ctx, step: 18 });
  const header = HEADER + (count - 1) * 18;
  return {
    width,
    height: header + PAD + body.height + PAD,
    draw(x, y, out, full) {
      const white = isWhite(node.color);
      const ink = white ? page.ink : textOn(node.color);
      out.push(group([
        rect(x, y, width, full, {
          rx: 8, fill: wash(node.color, BACKGROUND[ctx.background] ?? 0.92),
          stroke: outline(node.color),
        }),
      ], { block: node.key }));
      const shapes = [
        ...(white ? [] : [{ tag: "header", x, y, width, height: header, r: 8, fill: node.color }]),
        ...lines.map((line, i) => label(x + PAD + 2, y + 21 + i * 18, line, 14, { fontWeight: 700, fill: ink })),
        ...subtype(x + PAD + 2, y + 21, ink),
      ];
      if (total) shapes.push(badge(x + width - PAD, y + 8, total, white ? tint(edge(node.color), 0.84) : page.paper, page.ink));
      out.push(group(shapes, { cardId: node.cardId, title: node.label }));
      body.draw(x + PAD, y + header + PAD, out, full - header - PAD * 2);
    },
  };
}

// ── Block view ──────────────────────────────────────────────────────────

function rowHeight(boxes) {
  return Math.max(...boxes.map((box) => box.height));
}

function weightOf(node) {
  const blocks = (n) => 1 + n.children.reduce((sum, child) => sum + blocks(child), 0);
  return Math.sqrt(blocks(node) + countCards(node) / 2);
}

/** Share `width` between blocks by weight, never under the minimum. */
function shareWidth(weights, width) {
  const total = weights.reduce((a, b) => a + b, 0);
  const raw = weights.map((w) => Math.max(MIN_BLOCK, (width * w) / total));
  const excess = raw.reduce((a, b) => a + b, 0) - width;
  if (excess <= 0) return raw;
  const slack = raw.reduce((sum, w) => sum + (w - MIN_BLOCK), 0);
  if (slack <= 0) return weights.map(() => width / weights.length);
  return raw.map((w) => w - ((w - MIN_BLOCK) * excess) / slack);
}

function automaticRows(nodes, width, ctx) {
  const weights = nodes.map(weightOf);
  const cache = new Map();
  const row = (from, to) => {
    const key = `${from}-${to}`;
    if (!cache.has(key)) {
      const usable = width - ROW_GAP * (to - from - 1);
      const shares = shareWidth(weights.slice(from, to), usable);
      cache.set(key, nodes.slice(from, to).map((node, i) => blockBox(node, shares[i], ctx)));
    }
    return cache.get(key);
  };
  const best = [{ height: 0, from: 0 }];
  for (let to = 1; to <= nodes.length; to += 1) {
    best[to] = { height: Infinity, from: to - 1 };
    for (let from = to - 1; from >= Math.max(0, to - MAX_PER_ROW); from -= 1) {
      if (to - from > 1 && width < (to - from) * (MIN_BLOCK + ROW_GAP)) break;
      const height = best[from].height + rowHeight(row(from, to)) + ROW_GAP;
      if (height < best[to].height) best[to] = { height, from };
    }
  }
  const rows = [];
  for (let to = nodes.length; to > 0; to = best[to].from) rows.unshift(row(best[to].from, to));
  return rows;
}

/** Rows that follow the widths the user chose (in % of the map). */
function chosenRows(nodes, width, ctx) {
  const rows = [];
  let current = [];
  let used = 0;
  for (const node of nodes) {
    const share = node.width || 25;
    if (current.length && used + share > 101) {
      rows.push(current);
      current = [];
      used = 0;
    }
    current.push(node);
    used += share;
  }
  if (current.length) rows.push(current);
  return rows.map((row) => {
    const usable = width - ROW_GAP * (row.length - 1);
    const fixed = row.reduce((sum, node) => sum + (node.width || 0), 0);
    const automatic = row.filter((node) => !node.width).length;
    const rest = automatic ? Math.max(0, 100 - fixed) / automatic : 0;
    return row.map((node) => blockBox(node, (usable * (node.width || rest)) / 100, ctx));
  });
}

/** Blocks in rows, over a given width; the last row fills the height. */
function stack(nodes, width, ctx, oneByOne) {
  let rows;
  if (oneByOne) rows = nodes.map((node) => [blockBox(node, width, ctx)]);
  else rows = (nodes.some((node) => node.width) ? chosenRows : automaticRows)(nodes, width, ctx);
  const height = rows.reduce((sum, row) => sum + rowHeight(row) + ROW_GAP, -ROW_GAP);
  return {
    width,
    height,
    draw(x0, y0, out, full = height) {
      let y = y0;
      rows.forEach((row, i) => {
        const tall = i === rows.length - 1 ? y0 + full - y : rowHeight(row);
        let x = x0;
        for (const box of row) {
          box.draw(x, y, out, tall);
          x += box.width + ROW_GAP;
        }
        y += tall + ROW_GAP;
      });
    },
  };
}

/** Where a block stands once at least one block has been given a place. */
export function placeOf(node) {
  return node.place || (node.key === NONE ? "bottom" : "center");
}

/** Left, centre and right side by side, all as tall as the tallest. */
function middle(areas, width, ctx) {
  const names = ["left", "center", "right"].filter((name) => areas[name].length);
  if (!names.length) return null;
  const hasCenter = areas.center.length > 0;
  const usable = width - ROW_GAP * (names.length - 1);
  const chosen = (name) => Math.max(0, ...areas[name].map((node) => node.width));
  let best = null;
  // Sides without a chosen width take the share that gives the lowest plan.
  for (const share of hasCenter ? [20, 26, 32] : [50]) {
    const sides = names.filter((name) => name !== "center");
    const wanted = sides.map((name) => Math.max(MIN_BLOCK, (usable * (chosen(name) || share)) / 100));
    const total = wanted.reduce((sum, w) => sum + w, 0);
    // The sides never take more than their part when a centre needs room.
    const limit = hasCenter ? usable - Math.max(MIN_BLOCK, usable * 0.2) : usable;
    const ratio = total > limit || !hasCenter ? limit / total : 1;
    const widths = Object.fromEntries(sides.map((name, i) => [name, wanted[i] * ratio]));
    widths.center = usable - total * ratio;
    const columns = names.map((name) => stack(areas[name], widths[name], ctx, name !== "center"));
    const height = Math.max(...columns.map((column) => column.height));
    if (!best || height < best.height) best = { height, columns };
  }
  return {
    height: best.height,
    draw(x0, y, out) {
      let x = x0;
      for (const column of best.columns) {
        column.draw(x, y, out, best.height);
        x += column.width + ROW_GAP;
      }
    },
  };
}

function planLayout(roots, width, ctx) {
  let parts;
  if (roots.some((node) => node.place)) {
    const areas = Object.fromEntries(PLACES.map((name) => [name, roots.filter((node) => placeOf(node) === name)]));
    parts = [
      areas.top.length && stack(areas.top, width, ctx),
      middle(areas, width, ctx),
      areas.bottom.length && stack(areas.bottom, width, ctx),
    ].filter(Boolean);
  } else {
    parts = [stack(roots, width, ctx)];
  }
  return {
    height: parts.reduce((sum, part) => sum + part.height + ROW_GAP, -ROW_GAP),
    draw(out) {
      let y = 0;
      for (const part of parts) {
        part.draw(0, y, out);
        y += part.height + ROW_GAP;
      }
    },
  };
}

// ── Capability map ───────────────────────────────────────────────────────

function columnBox(node, width, color, ctx) {
  const pad = 7;
  const inner = width - pad * 2;
  const lines = wrap(node.label, inner, 12, 700, 3);
  const subtype = ctx.subtypeOf?.(node);
  const top = pad + (lines.length + (subtype ? 1 : 0)) * 16 + 5;
  const body = inside(node, inner, 1, color, ctx, tiles);
  return {
    height: top + body.height + pad,
    draw(x, y, out, full) {
      out.push(group([
        rect(x, y, width, full, {
          rx: 8, fill: wash(color, BACKGROUND[ctx.background] ?? 0.92), stroke: outline(color),
        }),
      ], { block: node.key }));
      const under = wash(color, BACKGROUND[ctx.background] ?? 0.92);
      const line = (text, i, size, style) =>
        label(x + width / 2, y + pad + 12 + i * 16, text, size, { textAnchor: "middle", ...style });
      out.push(group(
        [
          ...lines.map((text, i) => line(text, i, 12, { fontWeight: 700, fill: titleInk(color, under) })),
          ...(subtype ? [line(cut(subtype, inner, 10, 400), lines.length, 10, { fill: readable(page.muted, under) })] : []),
        ],
        { cardId: node.cardId, title: node.label },
      ));
      body.draw(x + pad, y + top, out, full - top - pad);
    },
  };
}

/** Columns side by side: the tallest ones get the room that is left. */
function columnRow(nodes, usable, color, ctx) {
  const units = Math.max(nodes.length, Math.floor((usable + GAP) / (COLUMN_WIDTH + GAP)));
  const unit = (usable - GAP * (nodes.length - 1)) / units;
  const make = (node, span) => columnBox(node, unit * span, color || node.color, ctx);
  const spans = nodes.map(() => 1);
  const boxes = nodes.map((node) => make(node, 1));
  let left = units - nodes.length;
  while (left > 0) {
    const tallest = boxes.reduce((at, box, i) => (box.height > boxes[at].height ? i : at), 0);
    let used = 0;
    // One more unit can be too little for one more column of cards.
    for (let extra = 1; extra <= Math.min(left, 3) && !used; extra += 1) {
      const wider = make(nodes[tallest], spans[tallest] + extra);
      if (wider.height < boxes[tallest].height - 1) {
        used = extra;
        spans[tallest] += extra;
        boxes[tallest] = wider;
      }
    }
    if (!used) break;
    left -= used;
  }
  // Nothing gets shorter any more: spread the rest over the whole row.
  const stretch = units / (units - left);
  let x = 0;
  return nodes.map((node, i) => {
    const box = left ? make(node, spans[i] * stretch) : boxes[i];
    const placed = { ...box, x };
    x += unit * spans[i] * stretch + GAP;
    return placed;
  });
}

const stackHeight = (rows) => rows.reduce((sum, row) => sum + rowHeight(row) + GAP, -GAP);

function bandBox(band, columns, width, ctx) {
  const left = band ? BAND_LABEL + GAP : 0;
  const usable = width - left;
  const perRow = Math.max(1, Math.floor((usable + GAP) / (COLUMN_WIDTH + GAP)));
  const fewest = Math.max(1, Math.ceil(columns.length / perRow));
  let rows = [];
  let height = Infinity;
  for (let count = fewest; count <= Math.min(columns.length, fewest + 2); count += 1) {
    const attempt = [];
    for (let r = 0, from = 0; r < count; r += 1) {
      const to = from + Math.ceil((columns.length - from) / (count - r));
      attempt.push(columnRow(columns.slice(from, to), usable, band?.color, ctx));
      from = to;
    }
    if (stackHeight(attempt) < height) {
      rows = attempt;
      height = stackHeight(attempt);
    }
  }
  height = Math.max(band ? 90 : 0, rows.length ? height : 0);
  return {
    height,
    draw(y0, out) {
      if (band) {
        const size = 15;
        const text = cut(band.label.toUpperCase(), height - 12, size, 700);
        out.push(group([
          rect(0, y0, BAND_LABEL, height, isWhite(band.color)
            ? { rx: 6, fill: page.paper, stroke: outline(band.color) }
            : { rx: 6, fill: band.color }),
          label(BAND_LABEL / 2, y0 + height / 2, text, size, {
            fontWeight: 700, fill: isWhite(band.color) ? page.ink : textOn(band.color), textAnchor: "middle",
            vertical: true,
          }),
        ], { cardId: band.cardId, title: band.label }));
      }
      let y = y0;
      rows.forEach((row, r) => {
        const full = r === rows.length - 1 ? y0 + height - y : rowHeight(row);
        row.forEach((box) => box.draw(left + box.x, y, out, full));
        y += full + GAP;
      });
    },
  };
}

function columnsLayout(roots, width, base) {
  const ctx = { ...base, childWidth: COLUMN_WIDTH - 14 };
  const bands = ctx.hasBands
    ? roots.map((root) => {
        // Cards directly under the band keep a column of their own.
        const loose = root.cards.length
          ? [{ ...root, children: [], cardId: undefined }]
          : [];
        return bandBox(root, [...loose, ...root.children], width, ctx);
      })
    : [bandBox(null, roots, width, ctx)];
  return {
    height: bands.reduce((sum, band) => sum + band.height + ROW_GAP, -ROW_GAP),
    draw(out) {
      let y = 0;
      for (const band of bands) {
        band.draw(y, out);
        y += band.height + ROW_GAP;
      }
    },
  };
}

// ── Whole map ────────────────────────────────────────────────────────────

/**
 * Lay the map out for a page of `width`, as high as it needs; or for a screen
 * of `aspect` (width / height), where the width that shows the whole map at
 * the largest scale wins.
 */
export function layoutMap(roots, { layout, width: pageWidth, aspect, colors = LIGHT, ...ctx }) {
  page = colors;
  if (!roots.length) return { width: 0, height: 0, groups: [] };
  const arrange = layout === "columns" ? columnsLayout : planLayout;
  let best = null;
  if (pageWidth) best = { ...arrange(roots, pageWidth, ctx), width: pageWidth };
  else for (let width = 700; width <= 14000; width *= 1.18) {
    const result = arrange(roots, Math.round(width), ctx);
    const scale = Math.min(aspect / width, 1 / result.height);
    if (!best || scale > best.scale) best = { ...result, width: Math.round(width), scale };
    else if (scale < best.scale * 0.7) break;
  }
  const groups = [];
  best.draw(groups);
  return { width: best.width, height: Math.ceil(best.height), groups };
}
