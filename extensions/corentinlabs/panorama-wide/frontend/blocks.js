// "Blocks and colours": place, order, colour and width of the first level.

import { NONE, PALETTE, PLACES, WHITE } from "./model.js";
import { placeOf, textOn } from "./layout.js";

const { React, mui, MaterialSymbol } = window.TurboEA.sdk;
const h = React.createElement;

const WIDTHS = [0, 20, 25, 33, 40, 50, 60, 67, 75, 100];

const SWATCHES = [
  ...PALETTE,
  "#dc2626", "#d97706", "#16a34a", "#0891b2", "#2563eb", "#4f46e5", "#7c3aed", "#db2777", "#475569", "#a8a29e",
];

/** Core's colour swatch and popover; its own picker is not in the SDK. */
function BlockColor({ value, label, hexLabel, onChange }) {
  const [anchor, setAnchor] = React.useState(null);
  const [draft, setDraft] = React.useState(value);
  const swatch = (color, title, onClick, selected) => h(mui.ButtonBase, {
    key: color,
    onClick,
    title,
    "aria-label": title,
    sx: {
      width: 24, height: 24, flexShrink: 0, borderRadius: 0.5, bgcolor: color, border: "2px solid",
      borderColor: selected ? "text.primary" : "divider",
      "&:hover, &.Mui-focusVisible": { boxShadow: (theme) => `0 0 0 2px ${theme.palette.primary.main}` },
    },
  });
  return h(React.Fragment, null,
    swatch(value, label, (event) => {
      setDraft(value);
      setAnchor(event.currentTarget);
    }),
    h(mui.Popover, { open: !!anchor, anchorEl: anchor, onClose: () => setAnchor(null), anchorOrigin: { vertical: "bottom", horizontal: "left" } },
      h(mui.Box, { sx: { p: 2, width: 252 } },
        h(mui.Box, { sx: { display: "grid", gridTemplateColumns: "repeat(7, 24px)", gap: 1, mb: 2 } },
          SWATCHES.map((color) => swatch(color, color, () => {
            onChange(color);
            setAnchor(null);
          }, color === value))),
        h(mui.TextField, {
          size: "small",
          fullWidth: true,
          label: hexLabel,
          value: draft,
          onChange: (event) => {
            const text = event.target.value.trim();
            setDraft(text);
            if (/^#[0-9a-f]{6}$/i.test(text)) onChange(text);
          },
        }))));
}

/** A small plan of the screen: blocks are dragged from one area to another. */
function PlaceBoard({ roots, onPlace, t }) {
  const [over, setOver] = React.useState("");
  const dragged = React.useRef(null);
  const anyPlaced = roots.some((root) => root.place);
  const allow = (area) => (event) => {
    event.preventDefault();
    if (over !== area) setOver(area);
  };
  const drop = (area, before) => (event) => {
    event.preventDefault();
    event.stopPropagation();
    setOver("");
    if (dragged.current && dragged.current !== before) onPlace(dragged.current, area, before);
    dragged.current = null;
  };
  const tile = (root, area) => h(mui.Chip, {
    key: root.key,
    size: "small",
    label: root.label,
    draggable: true,
    onDragStart: (event) => {
      dragged.current = root.key;
      event.dataTransfer.effectAllowed = "move";
      event.dataTransfer.setData("text/plain", root.label);
    },
    onDragEnd: () => setOver(""),
    onDragOver: allow(area),
    onDrop: drop(area, root.key),
    sx: { bgcolor: root.color, color: textOn(root.color), border: 1, borderColor: "divider", cursor: "grab", maxWidth: "100%" },
  });
  const area = (name, members) => h(
    mui.Box,
    {
      key: name || "auto",
      "data-area": name || "auto",
      onDragOver: allow(name),
      onDragLeave: () => setOver(""),
      onDrop: drop(name),
      sx: {
        gridArea: name || "auto",
        minHeight: ["left", "center", "right"].includes(name) ? 96 : 56,
        minWidth: 0,
        p: 1,
        border: "1px dashed",
        borderColor: over === name ? "primary.main" : "divider",
        bgcolor: over === name ? "action.hover" : undefined,
        borderRadius: 1,
      },
    },
    h(mui.Typography, { variant: "caption", color: "text.secondary", component: "div", sx: { mb: 0.5 } }, t(name || "placeAuto")),
    h(mui.Box, { sx: { display: "flex", flexWrap: "wrap", gap: 0.5 } }, members.map((root) => tile(root, name))),
  );
  return h(React.Fragment, null,
    !anyPlaced && h(mui.Box, { sx: { mb: 1 } }, area("", roots)),
    h(mui.Box, {
      sx: {
        display: "grid", gap: 1, gridTemplateColumns: "1fr 2fr 1fr",
        gridTemplateAreas: '"top top top" "left center right" "bottom bottom bottom"',
      },
    }, PLACES.map((name) => area(name, anyPlaced ? roots.filter((root) => placeOf(root) === name) : []))));
}

export function BlocksDialog({ open, onClose, roots, config, update, t, hasTimeline, hasSubtypes, onTimeline }) {
  const blocks = config.blocks || {};
  const isPlan = config.layout === "plan";
  const colors = config.colors || "";
  const single = colors.startsWith("#") && colors !== WHITE;
  const colorChoice = colors === WHITE ? "white" : single ? "single" : "varied";

  /** One choice for the whole map: it replaces the colours set block by block. */
  const colorAll = (value) => {
    const next = {};
    for (const [key, { color: _color, ...rest }] of Object.entries(blocks)) next[key] = rest;
    update({ colors: value, blocks: next });
  };

  const change = (key, patch) =>
    update({ blocks: { ...blocks, [key]: { ...blocks[key], ...patch } } });

  const move = (index, step) => {
    const order = roots.map((root) => root.key);
    [order[index], order[index + step]] = [order[index + step], order[index]];
    const next = { ...blocks };
    order.forEach((key, at) => {
      next[key] = { ...next[key], order: at };
    });
    update({ blocks: next });
  };

  /** Put a block in an area, before another one or at the end. */
  const place = (key, area, before) => {
    const order = roots.map((root) => root.key).filter((other) => other !== key);
    // The cards without a place stay last unless they are moved themselves.
    const end = order[order.length - 1] === NONE ? order.length - 1 : order.length;
    order.splice(before ? order.indexOf(before) : end, 0, key);
    const next = { ...blocks };
    order.forEach((other, at) => {
      next[other] = { ...next[other], order: at };
    });
    next[key].place = area;
    update({ blocks: next });
  };

  const setPlaces = (choose) => {
    const next = { ...blocks };
    let n = 0;
    for (const root of roots) {
      next[root.key] = { ...next[root.key], place: choose(root.key === NONE ? -1 : n) };
      if (root.key !== NONE) n += 1;
    }
    update({ blocks: next });
  };

  const arrow = (icon, title, disabled, onClick) =>
    h(mui.IconButton, { size: "small", disabled, onClick, "aria-label": title, title },
      h(MaterialSymbol, { icon, size: 18 }));

  const check = (name, onCheck = (checked) => update({ [name]: checked })) =>
    h(mui.FormControlLabel, {
      label: t(name),
      control: h(mui.Checkbox, {
        size: "small",
        checked: !!config[name],
        onChange: (event) => onCheck(event.target.checked),
      }),
    });

  return h(
    mui.Dialog,
    { open, onClose, maxWidth: "md", fullWidth: true },
    h(mui.DialogTitle, null, t("appearance")),
    h(
      mui.DialogContent,
      { dividers: true },
      isPlan && h(mui.Box, { sx: { mb: 2 } },
        h(mui.Box, { sx: { display: "flex", alignItems: "center", flexWrap: "wrap", gap: 1, mb: 1 } },
          h(mui.Typography, { variant: "body2", sx: { flex: 1, minWidth: 200 } }, t("placeHint")),
          h(mui.Button, { size: "small", startIcon: h(MaterialSymbol, { icon: "view_quilt", size: 18 }), onClick: () => setPlaces((n) => ["top", "left", "center", "right"][n] || "bottom") }, t("placePreset")),
          h(mui.Button, { size: "small", startIcon: h(MaterialSymbol, { icon: "auto_awesome_mosaic", size: 18 }), onClick: () => setPlaces(() => "") }, t("placeClear"))),
        h(PlaceBoard, { roots, onPlace: place, t })),
      h(mui.Box, { sx: { display: "flex", alignItems: "center", flexWrap: "wrap", gap: 1.5, mb: 1 } },
        h(mui.Typography, { variant: "body2" }, t("colors")),
        h(
          mui.ToggleButtonGroup,
          {
            size: "small",
            exclusive: true,
            value: colorChoice,
            "aria-label": t("colors"),
            // Clicking the current choice applies it again to every block.
            onChange: (_event, value) => colorAll({ varied: "", white: WHITE, single: single ? colors : PALETTE[2] }[value || colorChoice]),
          },
          h(mui.ToggleButton, { value: "varied" }, t("colorsVaried")),
          h(mui.ToggleButton, { value: "white" }, t("colorsWhite")),
          h(mui.ToggleButton, { value: "single" }, t("colorsSingle")),
        ),
        single && h(BlockColor, { value: colors, label: t("colorsSingle"), hexLabel: t("hexColor"), onChange: colorAll }),
        h(mui.Button, {
          size: "small",
          startIcon: h(MaterialSymbol, { icon: "shuffle", size: 18 }),
          onClick: () => colorAll(`random:${Math.floor(Math.random() * 1e9)}`),
        }, t("colorsRandom"))),
      h(mui.Box, { sx: { display: "flex", alignItems: "center", gap: 1.5, mb: 1 } },
        h(mui.Typography, { variant: "body2" }, t("backgrounds")),
        h(
          mui.ToggleButtonGroup,
          {
            size: "small",
            exclusive: true,
            value: config.background,
            onChange: (_event, value) => value && update({ background: value }),
          },
          h(mui.ToggleButton, { value: "none" }, t("bgNone")),
          h(mui.ToggleButton, { value: "soft" }, t("bgSoft")),
          h(mui.ToggleButton, { value: "strong" }, t("bgStrong")),
        )),
      h(mui.Box, { sx: { display: "flex", flexWrap: "wrap", mb: 1 } },
        check("showCounts"), check("showEmpty"), check("showUnplaced"),
        hasSubtypes && check("showSubtype"),
        hasTimeline && check("showTimeline", onTimeline)),
      h(mui.Typography, { variant: "caption", color: "text.secondary" }, isPlan && t("blocksHint")),
      roots.map((root, index) =>
        h(
          mui.Box,
          { key: root.key, sx: { display: "flex", alignItems: "center", gap: 1, py: 0.5 } },
          h(BlockColor, {
            value: root.color,
            label: `${t("color")}: ${root.label}`,
            hexLabel: t("hexColor"),
            onChange: (color) => change(root.key, { color }),
          }),
          h(mui.Typography, { variant: "body2", noWrap: true, title: root.label, sx: { flex: 1, minWidth: 0 } }, root.label),
          isPlan && h(
            mui.Select,
            {
              size: "small",
              value: root.place,
              displayEmpty: true,
              onChange: (event) => place(root.key, event.target.value),
              inputProps: { "aria-label": `${t("place")}: ${root.label}` },
              sx: { width: 200 },
            },
            h(mui.MenuItem, { value: "" }, t("placeAuto")),
            PLACES.map((name) => h(mui.MenuItem, { key: name, value: name }, t(name))),
          ),
          isPlan && h(
            mui.Select,
            {
              size: "small",
              value: WIDTHS.includes(root.width) ? root.width : 0,
              onChange: (event) => change(root.key, { width: event.target.value }),
              inputProps: { "aria-label": `${t("width")}: ${root.label}` },
              sx: { width: 175 },
            },
            WIDTHS.map((value) =>
              h(mui.MenuItem, { key: value, value }, value ? `${value} %` : t("auto"))),
          ),
          arrow("arrow_upward", t("moveUp"), index === 0, () => move(index, -1)),
          arrow("arrow_downward", t("moveDown"), index === roots.length - 1, () => move(index, 1)),
        )),
    ),
    h(
      mui.DialogActions,
      null,
      h(mui.Button, { startIcon: h(MaterialSymbol, { icon: "restart_alt", size: 18 }), onClick: () => update({ blocks: {}, colors: "" }) }, t("resetBlocks")),
      h(mui.Button, { variant: "contained", onClick: onClose }, t("close")),
    ),
  );
}
