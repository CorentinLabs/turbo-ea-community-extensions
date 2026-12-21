// The Panorama report page.

import { translate } from "./i18n.js";
import { LIGHT, layoutMap, measure } from "./layout.js";
import { MapCanvas, MapPage } from "./canvas.js";
import { useMoveCards } from "./movecards.js";
import { KEY } from "./key.js";
import { BlocksDialog } from "./blocks.js";
import { download, toSvg } from "./svg.js";
import {
  COUNT_SCALE,
  buildTree,
  cardLook,
  dimensionValues,
  facetFields,
  groupingFields,
  isStructure,
  matchesFilters,
  parseDimension,
  readConfig,
  translated,
  treeDepth,
  valueColors,
} from "./model.js";

const sdk = window.TurboEA.sdk;
const {
  React, mui, api, MaterialSymbol, ReportShell, FilterSelect, SaveReportDialog,
  CardDetailSidePanel, ReportLegend, useMetamodel, useSavedReport, useThumbnailCapture,
  useTranslation, useDateFormat, typeLabel,
} = sdk;
const h = React.createElement;

export const REPORT_TYPE = `ext:${KEY}:map`;

const DEFAULTS = {
  cardType: "Application",
  arrange: "",
  then: "",
  third: "",
  layout: "plan",
  depth: 0,
  colorBy: "",
  background: "soft",
  showCounts: true,
  showEmpty: true,
  showUnplaced: true,
  showTimeline: true,
  showSubtype: false,
  fitScreen: false,
  search: "",
  filters: {},
  // The map is the point: the filters start folded, as on the PPM board.
  filtersCollapsed: true,
  colors: "",
  blocks: {},
};

// Above the app bar (1100), below the card panel (1200) and the menus (1300).
const FULLSCREEN_LAYER = 1150;

/** The report's cards, and the cards of the type that gives the levels. */
function useMapData(cardType, arrange) {
  const [state, setState] = React.useState({ key: "", data: null, error: false });
  const dimension = parseDimension(arrange);
  // Nothing chosen yet: the card's own hierarchy tells which default suits.
  const needs = dimension?.kind === "rel" ? dimension.key : !dimension || dimension.kind === "self" ? cardType : "";
  const key = `${cardType}|${needs}`;
  const [attempt, setAttempt] = React.useState(0);

  React.useEffect(() => {
    if (!cardType) return undefined;
    let current = true;
    const list = (type) =>
      api.get(`/cards?type=${encodeURIComponent(type)}&status=ACTIVE&page_size=10000`).then((res) => res.items);
    Promise.all([
      api.get(`/reports/app-portfolio?type=${encodeURIComponent(cardType)}`),
      needs ? list(needs).catch(() => null) : Promise.resolve([]),
    ])
      .then(([portfolio, listed]) => {
        if (!current) return;
        const parents = new Map((needs === cardType && listed ? listed : []).map((c) => [c.id, c.parent_id]));
        const items = portfolio.items.map((item) => ({ ...item, parent_id: parents.get(item.id) || null }));
        // Without the right to list the related type, keep what the report sends.
        const structure = listed || portfolio.groupable_types?.[needs] || [];
        setState({ key, error: false, data: { ...portfolio, items, structure, limited: !listed } });
      })
      .catch(() => current && setState({ key, data: null, error: true }));
    return () => {
      current = false;
    };
  }, [cardType, needs, key, attempt]);

  const reload = React.useCallback(() => setAttempt((n) => n + 1), []);
  const ready = state.key === key;
  return { data: ready ? state.data : null, error: ready && state.error, reload };
}

function useTimelineTools() {
  const [tools, setTools] = React.useState(null);
  React.useEffect(() => {
    let current = true;
    sdk.loadTimeline().then((loaded) => current && setTools(() => loaded)).catch(() => {});
    return () => {
      current = false;
    };
  }, []);
  return tools;
}

function slug(text) {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase();
}

function Pick({ label, value, options, onChange, width = 190 }) {
  // A saved value the metamodel no longer offers shows as empty.
  const known = options.some((option) => option.value === value);
  return h(
    mui.TextField,
    {
      select: true,
      size: "small",
      label,
      value: known ? value : "",
      onChange: (event) => onChange(event.target.value),
      sx: { minWidth: width },
      slotProps: { inputLabel: { shrink: true }, select: { displayEmpty: true } },
    },
    options.map((option) =>
      option.header
        ? h(mui.ListSubheader, { key: `h:${option.header}` }, option.header)
        : h(mui.MenuItem, { key: option.value, value: option.value },
            option.icon
              ? h(mui.Box, { component: "span", sx: { display: "flex", alignItems: "center", gap: 1 } },
                  h(MaterialSymbol, { icon: option.icon, size: 18, color: option.color }), option.label)
              : option.label)),
  );
}

/** A hand that grips: Material Symbols only has open ones. */
function GrabIcon() {
  return h(mui.SvgIcon, { sx: { fontSize: 20 } }, h("path", {
    d: "M7 13V8.9a1.6 1.6 0 0 1 3.2 0V7.6a1.6 1.6 0 0 1 3.2 0V8a1.6 1.6 0 0 1 3.2 0v1.2a1.6 1.6 0 0 1 3.2 0V14a6.2 6.2 0 0 1-6.2 6.2h-1.2a6.2 6.2 0 0 1-4.7-2.2l-3-3.4a1.6 1.6 0 0 1 2.3-2.2zM10.2 8.9v2.6M13.4 8v3.5M16.6 9.2v2.3",
    fill: "none", stroke: "currentColor", strokeWidth: 1.7, strokeLinecap: "round", strokeLinejoin: "round",
  }));
}

function MapTable({ roots, colorLabel, look, onOpen, t }) {
  const depth = Math.max(1, treeDepth(roots));
  const rows = [];
  const walk = (node, path) => {
    const here = [...path, node.label];
    for (const card of node.cards) rows.push({ path: here, card });
    if (!node.cards.length && !node.children.length) rows.push({ path: here });
    node.children.forEach((child) => walk(child, here));
  };
  roots.forEach((root) => walk(root, []));
  const levels = Array.from({ length: depth }, (_, i) => i);
  return h(
    mui.TableContainer,
    { component: mui.Paper, variant: "outlined" },
    h(
      mui.Table,
      { size: "small" },
      h(mui.TableHead, null, h(mui.TableRow, null,
        levels.map((i) => h(mui.TableCell, { key: i }, t("level", { n: i + 1 }))),
        h(mui.TableCell, null, t("card")),
        colorLabel && h(mui.TableCell, null, colorLabel))),
      h(mui.TableBody, null, rows.map(({ path, card }, index) =>
        h(mui.TableRow, { key: index, hover: true },
          levels.map((i) => h(mui.TableCell, { key: i }, path[i] || "")),
          h(mui.TableCell, null, card
            ? h(mui.Link, { component: "button", type: "button", variant: "body2", sx: { textAlign: "left" }, onClick: () => onOpen(card.id) }, card.name)
            : ""),
          colorLabel && h(mui.TableCell, null, (card && look(card).label) || "")))),
    ),
  );
}

/** The filter block of the core reports, which the SDK does not share. */
function FilterBlock({ label, clearLabel, count, collapsed, onToggle, onClear, children }) {
  const id = React.useId();
  const grey = sdk.tokens.STATUS_COLORS.neutral;
  return h(mui.Box, { sx: { width: "100%", pt: 0.5 } },
    h(mui.Box, { sx: { display: "flex", alignItems: "center", gap: 1 } },
      h(mui.ButtonBase, {
        id: `${id}-header`,
        onClick: onToggle,
        "aria-expanded": !collapsed,
        "aria-controls": `${id}-body`,
        sx: {
          display: "flex", alignItems: "center", gap: 1, px: 0.5, py: 0.25, borderRadius: 1,
          "&:hover": { bgcolor: "action.hover" },
          "&.Mui-focusVisible": { outline: "2px solid", outlineColor: "primary.main", outlineOffset: 2 },
        },
      },
      h(MaterialSymbol, { icon: collapsed ? "chevron_right" : "expand_more", size: 16, color: grey }),
      h(MaterialSymbol, { icon: "filter_alt", size: 16, color: grey }),
      h(mui.Typography, { variant: "caption", color: "text.secondary", sx: { fontWeight: 600 } }, label),
      !!count && h(mui.Chip, { component: "span", size: "small", color: "primary", label: count, sx: { height: 18, fontSize: 11 } })),
      !!count && h(mui.Chip, { size: "small", variant: "outlined", label: clearLabel, onDelete: onClear, sx: { fontSize: "0.7rem", height: 22 } })),
    h(mui.Collapse, { in: !collapsed, id: `${id}-body`, role: "region", "aria-labelledby": `${id}-header` },
      h(mui.Box, { sx: { pt: 1, display: "flex", gap: 2, flexWrap: "wrap" } }, children)));
}

export function PanoramaReport() {
  const tools = useTimelineTools();
  const { types, loading } = useMetamodel();
  if (!tools || loading) return h(mui.LinearProgress, null);
  return h(Report, { tools, types });
}

function Report({ tools, types }) {
  const { i18n } = useTranslation();
  const locale = i18n.language;
  const t = React.useCallback((key, values) => translate(locale, key, values), [locale]);
  const { formatDate } = useDateFormat();
  const saved = useSavedReport(REPORT_TYPE);
  const timeline = tools.useTimeline();
  const [config, setConfig] = React.useState(DEFAULTS);
  const [table, setTable] = React.useState(false);
  const [openCard, setOpenCard] = React.useState(null);
  const [blocksOpen, setBlocksOpen] = React.useState(false);
  const [saveOpen, setSaveOpen] = React.useState(false);
  const [full, setFull] = React.useState(false);
  const [moving, setMoving] = React.useState(false);
  const [aspect, setAspect] = React.useState(16 / 8);
  const [pageWidth, setPageWidth] = React.useState(0);
  const { chartRef, thumbnail, captureAndSave } = useThumbnailCapture(() => setSaveOpen(true));

  const visibleTypes = React.useMemo(() => types.filter((type) => !type.is_hidden), [types]);
  const update = React.useCallback((patch) => setConfig((old) => ({ ...old, ...patch })), []);

  // ── Saved settings ─────────────────────────────────────────────────────
  const { consumeConfig, persistConfig } = saved;
  React.useEffect(() => {
    const stored = consumeConfig();
    if (!stored) return;
    setConfig(readConfig(stored, DEFAULTS));
    timeline.restore(stored.timelineDate);
    // `restore` is a new function on each render; the config is read once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [consumeConfig]);
  const toSave = { ...config, timelineDate: timeline.persistValue };
  const serialized = JSON.stringify(toSave);
  React.useEffect(() => persistConfig(JSON.parse(serialized)), [persistConfig, serialized]);

  const cardType = visibleTypes.some((type) => type.key === config.cardType)
    ? config.cardType
    : visibleTypes[0]?.key || "";
  const type = visibleTypes.find((entry) => entry.key === cardType);

  // ── What the pickers offer ─────────────────────────────────────────────
  const { data, error, reload } = useMapData(cardType, config.arrange);

  const contextOf = React.useCallback((entry, tagGroups) => ({
    schema: entry?.fields_schema || [],
    subtypes: entry?.subtypes || [],
    tagGroups: tagGroups || [],
    locale,
    t,
  }), [locale, t]);
  const ctx = React.useMemo(() => contextOf(type, data?.tag_groups), [contextOf, type, data]);

  const plain = React.useCallback((entry, tagGroups) => [
    ...(entry?.subtypes?.length ? [{ value: "subtype", label: t("subtype") }] : []),
    ...groupingFields(entry?.fields_schema).map((field) => ({ value: `attr:${field.key}`, label: translated(field, locale) })),
    ...(tagGroups || []).map((group) => ({ value: `tag:${group.id}`, label: group.name })),
  ], [locale, t]);

  const relatedTypes = React.useMemo(() => {
    const keys = new Set((data?.relation_types || []).map((rel) => rel.other_type_key));
    keys.delete(cardType);
    return visibleTypes.filter((entry) => keys.has(entry.key));
  }, [data, cardType, visibleTypes]);

  const typeOptions = visibleTypes.map((entry) => ({
    value: entry.key, label: typeLabel(entry, locale), icon: entry.icon, color: entry.color,
  }));
  const cardOptions = plain(type, data?.tag_groups);
  const arrangeOptions = [
    ...(type?.has_hierarchy ? [{ value: "self", label: t("ownHierarchy") }] : []),
    ...relatedTypes.map((entry) => ({
      value: `rel:${entry.key}`, label: typeLabel(entry, locale), icon: entry.icon, color: entry.color,
    })),
    ...cardOptions,
  ];
  const arrange = config.arrange || "";
  // Until the user picks one: the hierarchy most cards are already placed in.
  React.useEffect(() => {
    if (arrange || !data) return;
    const placed = (entry) =>
      data.items.filter((item) => item.relations.some((rel) => rel.related_type === entry.key)).length;
    const [best] = relatedTypes
      .filter((entry) => entry.has_hierarchy)
      .map((entry) => ({ value: `rel:${entry.key}`, count: placed(entry) }))
      .sort((x, y) => y.count - x.count);
    // Cards that mostly have a parent, such as capabilities, read best by themselves.
    const nested = data.items.filter((item) => item.parent_id).length;
    const useSelf = type.has_hierarchy && (nested >= data.items.length / 2 || !best?.count);
    const value = useSelf ? "self" : best?.count ? best.value : arrangeOptions[0]?.value;
    if (value) update({ arrange: value });
    // The options follow `data`; running on it alone is enough.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [arrange, data]);

  const structured = isStructure(arrange);
  const structureType = arrange.startsWith("rel:")
    ? visibleTypes.find((entry) => `rel:${entry.key}` === arrange)
    : type;
  const none = { value: "", label: t("none") };
  // The list of a related type carries no tag ids: attributes and subtype only.
  const thenOptions = [none, ...(structured
    ? plain(structureType, arrange === "self" ? data?.tag_groups : [])
    : cardOptions.filter((option) => option.value !== arrange))];
  const thirdOptions = [none, ...cardOptions.filter((option) => ![arrange, config.then].includes(option.value))];

  const colorOptions = [
    { value: "", label: t("blockColor") },
    ...cardOptions,
    ...relatedTypes.map((entry) => ({ value: `count:${entry.key}`, label: t("countOf", { name: typeLabel(entry, locale) }) })),
  ];

  // ── Time travel ────────────────────────────────────────────────────────
  const date = timeline.timelineDate;
  const lifecycles = React.useMemo(() => (data?.items || []).map((item) => item.lifecycle), [data]);
  const range = React.useMemo(
    () => tools.computeTimelineRange(lifecycles, timeline.todayMs),
    [tools, lifecycles, timeline.todayMs],
  );
  const milestones = React.useMemo(() => tools.computeTimelineMilestones(lifecycles), [tools, lifecycles]);

  const alive = React.useMemo(() => {
    const visible = { persistRetired: false, previewPlanned: false };
    const isThere = (lifecycle) => tools.isVisibleAtDate(lifecycle || {}, date, visible);
    return {
      items: (data?.items || []).filter((item) => isThere(item.lifecycle)).map((item) => ({
        ...item,
        relations: (item.relations || []).filter((rel) => !rel.lifecycle || isThere(rel.lifecycle)),
      })),
      structure: (data?.structure || []).filter((card) => isThere(card.lifecycle)),
    };
  }, [data, date, tools]);

  const delta = React.useMemo(() => {
    let arriving = 0;
    let retiring = 0;
    if (date > timeline.todayMs) {
      for (const lifecycle of lifecycles) {
        const now = sdk.isAliveAtDate(lifecycle || {}, timeline.todayMs);
        const then = sdk.isAliveAtDate(lifecycle || {}, date);
        if (then && !now) arriving += 1;
        if (now && !then) retiring += 1;
      }
    }
    return { arriving, retiring };
  }, [lifecycles, date, timeline.todayMs]);

  // ── Tree, colours, geometry ────────────────────────────────────────────
  const items = React.useMemo(
    () => alive.items.filter((item) => matchesFilters(item, config.search.trim(), config.filters, ctx)),
    [alive, config.search, config.filters, ctx],
  );
  const roots = React.useMemo(() => {
    if (!data || !arrange) return [];
    return buildTree({
      items,
      allItems: alive.items,
      structure: alive.structure,
      // While cards are moved, those without a place are in reach.
      config: { ...config, arrange, moving, showUnplaced: config.showUnplaced || moving },
      ctx,
      structureCtx: contextOf(structureType, data.tag_groups),
    });
  }, [data, arrange, items, alive, config, moving, ctx, contextOf, structureType]);

  const colors = React.useMemo(() => valueColors(data?.items || [], config.colorBy, ctx), [data, config.colorBy, ctx]);
  const look = React.useCallback((card) => cardLook(card, config.colorBy, ctx, colors), [config.colorBy, ctx, colors]);
  const hasBands = !!config.then;
  const { palette } = mui.useTheme();
  const isDark = palette.mode === "dark";
  const paper = palette.background.paper;
  const structureSubtypes = structured ? structureType?.subtypes : undefined;
  const subtypeOf = React.useCallback((node) => {
    const key = config.showSubtype && node.card?.subtype;
    return key ? translated(structureSubtypes?.find((s) => s.key === key), locale) || key : "";
  }, [config.showSubtype, structureSubtypes, locale]);
  const draw = React.useCallback((colors) => layoutMap(roots, {
    ...(full || config.fitScreen ? { aspect } : { width: pageWidth || 1400 }), subtypeOf,
    layout: config.layout, colors, background: config.background, showCounts: config.showCounts, hasBands, look, t,
  }), [roots, config.layout, full, config.fitScreen, aspect, pageWidth, subtypeOf, config.background, config.showCounts, hasBands, look, t]);
  const map = React.useMemo(
    () => draw(isDark ? { paper, ink: "#e5e7eb", muted: "#9ca3af", dark: true } : LIGHT),
    [draw, isDark, paper],
  );
  const onSize = React.useCallback((size) => {
    // Small changes (a scrollbar, a chip row) keep the current arrangement.
    setAspect((old) => {
      const next = size.width / size.height;
      return Math.abs(next / old - 1) > 0.04 ? next : old;
    });
  }, []);

  const legend = React.useMemo(() => {
    const dimension = parseDimension(config.colorBy);
    if (!dimension) return [];
    if (dimension.kind === "count") return COUNT_SCALE.map(({ color, label }) => ({ color, label }));
    const found = new Map();
    for (const item of items) {
      const { color, label } = cardLook(item, config.colorBy, ctx, colors);
      const rank = dimensionValues(item, dimension, ctx)[0].rank;
      found.set(label, { color, label, rank });
    }
    return [...found.values()].sort((a, b) => a.rank - b.rank).slice(0, 24);
  }, [config.colorBy, items, ctx, colors]);

  // ── Moving cards ───────────────────────────────────────────────────────
  const moves = useMoveCards({
    on: moving, setOn: setMoving, roots, arrange, config, type, data, reload, t, locale,
    isAlive: (lifecycle) => tools.isVisibleAtDate(lifecycle || {}, timeline.todayMs, { persistRetired: false, previewPlanned: false }),
  });
  const moveButton = () => moves.available && icon(h(GrabIcon), t("moveCards"), () => {
    // The change is made to the cards of today, whatever date was shown.
    timeline.reset();
    setTable(false);
    moves.toggle();
  }, moves.active);
  const moveHint = moves.active && !table && h(
    mui.Alert,
    { severity: "info", sx: { mb: full ? 0 : 1, py: 0 }, onClose: moves.toggle },
    structured ? `${t("moveHint")} ${t("moveHintUnlink")}` : t("moveHint"),
  );

  // ── Actions ────────────────────────────────────────────────────────────
  const heading = `${typeLabel(type, locale)} · ${arrangeOptions.find((o) => o.value === arrange)?.label || ""}`;
  const pageTitle = saved.name || `${t("title")} — ${heading}`;
  const exportSvg = () => {
    // The file is read on a white page, whatever the theme on screen.
    const content = toSvg(isDark ? draw(LIGHT) : map, {
      title: saved.name || heading,
      subtitle: `${t("asOf", { date: formatDate(new Date(date).toISOString()) })} · ${t("cardCount", { n: items.length })}`,
      legend: legend.map((entry) => ({ ...entry, width: measure(entry.label, 12) })),
    });
    const day = new Date(date).toISOString().slice(0, 10);
    download(content, `${slug(`panorama ${saved.name || heading}`)}-${day}.svg`);
  };

  const enterFull = () => {
    setTable(false);
    setFull(true);
    // The whole document: the card panel and the menus live outside the map.
    document.documentElement.requestFullscreen?.().catch(() => {});
  };
  const leaveFull = React.useCallback(() => {
    setFull(false);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }, []);
  React.useEffect(() => {
    if (!full) return undefined;
    const onChange = () => !document.fullscreenElement && setFull(false);
    const onKey = (event) => {
      if (event.key === "Escape" && !event.defaultPrevented && !openCard && !blocksOpen && !moves.isOpen) leaveFull();
    };
    document.addEventListener("fullscreenchange", onChange);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("fullscreenchange", onChange);
      document.removeEventListener("keydown", onKey);
    };
  }, [full, openCard, blocksOpen, moves.isOpen, leaveFull]);
  // Leaving the page must not leave the browser in full screen.
  React.useEffect(() => () => {
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }, []);

  const reset = () => {
    saved.resetAll();
    setConfig(DEFAULTS);
    timeline.reset();
  };

  const icon = (name, title, onClick, active) =>
    h(mui.Tooltip, { key: title, title },
      h(mui.IconButton, { size: "small", onClick, "aria-label": title, color: active ? "primary" : "default" },
        typeof name === "string" ? h(MaterialSymbol, { icon: name, size: 20 }) : name));

  // Beside core's chart / table switch, and built the same way.
  const layoutSwitch = h(
    mui.ToggleButtonGroup,
    {
      size: "small",
      exclusive: true,
      "aria-label": t("layout"),
      value: table ? null : config.layout,
      onChange: (_event, value) => {
        setTable(false);
        if (value) update({ layout: value });
      },
    },
    [["plan", "view_quilt", "layoutPlan"], ["columns", "view_column", "layoutColumns"]].map(([value, name, text]) =>
      h(mui.Tooltip, { key: value, title: t(text) },
        h(mui.ToggleButton, {
          value, "aria-label": t(text), selected: !table && config.layout === value,
        }, h(MaterialSymbol, { icon: name, size: 18 })))),
  );
  const settings = icon("tune", t("appearance"), () => setBlocksOpen(true));

  // ── Page ───────────────────────────────────────────────────────────────
  const filterCount = Object.values(config.filters).filter((values) => values.length).length;
  const slider = range.hasLifecycleData && config.showTimeline && !moves.active && h(tools.TimelineSlider, {
    value: date,
    onChange: timeline.setTimelineDate,
    dateRange: range.dateRange,
    yearMarks: range.yearMarks,
    todayMs: timeline.todayMs,
    milestones,
    delta,
  });

  const facets = [
    ...(type?.subtypes?.length
      ? [{ key: "subtype", label: t("subtype"), options: type.subtypes.map((s) => ({ key: s.key, label: translated(s, locale) })) }]
      : []),
    ...facetFields(type?.fields_schema).map((field) => ({
      key: `attr:${field.key}`,
      label: translated(field, locale),
      options: field.type === "boolean"
        ? [{ key: "true", label: t("yes") }, { key: "false", label: t("no") }]
        : (field.options || []).map((o) => ({ key: o.key, label: translated(o, locale), color: o.color })),
    })),
    ...(data?.tag_groups || []).map((group) => ({
      key: `tag:${group.id}`,
      label: group.name,
      options: group.tags.map((tag) => ({ key: tag.id, label: tag.name, color: tag.color })),
    })),
  ];

  const toolbar = h(
    React.Fragment,
    null,
    h(Pick, {
      label: t("cards"),
      value: cardType,
      options: typeOptions,
      onChange: (value) => update({ cardType: value, arrange: "", then: "", third: "", colorBy: "", filters: {}, blocks: {}, depth: 0 }),
    }),
    h(Pick, {
      label: t("arrangeBy"),
      value: arrange,
      options: arrangeOptions,
      onChange: (value) => update({ arrange: value, then: "", third: "", blocks: {}, depth: 0 }),
    }),
    h(Pick, {
      label: t(structured ? "bandBy" : "thenBy"),
      value: config.then,
      options: thenOptions,
      onChange: (value) => update({ then: value, third: "", blocks: {} }),
    }),
    !structured && config.then && h(Pick, {
      label: t("thenBy"),
      value: config.third,
      options: thirdOptions,
      onChange: (value) => update({ third: value }),
    }),
    structured && h(Pick, {
      label: t("levels"),
      value: config.depth,
      width: 90,
      options: [{ value: 0, label: t("allLevels") }, ...[1, 2, 3, 4].map((n) => ({ value: n, label: String(n) }))],
      onChange: (value) => update({ depth: value }),
    }),
    h(Pick, { label: t("colorBy"), value: config.colorBy, options: colorOptions, onChange: (value) => update({ colorBy: value }) }),
    h(mui.TextField, {
      size: "small",
      label: t("search"),
      value: config.search,
      onChange: (event) => update({ search: event.target.value }),
      sx: { width: 200 },
      slotProps: { input: { startAdornment: h(MaterialSymbol, { icon: "search", size: 18, color: sdk.tokens.STATUS_COLORS.neutral, style: { marginInlineEnd: 6 } }) } },
    }),
    slider && !full && h(mui.Box, { sx: { width: "100%" } }, slider),
    h(FilterBlock, {
      label: t("filters"),
      clearLabel: t("clearFilters"),
      count: filterCount,
      collapsed: config.filtersCollapsed,
      onToggle: () => update({ filtersCollapsed: !config.filtersCollapsed }),
      onClear: () => update({ filters: {} }),
    }, facets.map((facet) => h(FilterSelect, {
      key: facet.key,
      label: facet.label,
      options: facet.options,
      value: config.filters[facet.key] || [],
      onChange: (values) => update({ filters: { ...config.filters, [facet.key]: values } }),
    }))),
  );

  let content;
  if (error) {
    content = h(mui.Alert, {
      severity: "error",
      action: h(mui.IconButton, { size: "small", color: "inherit", onClick: reload, "aria-label": t("retry"), title: t("retry") }, h(MaterialSymbol, { icon: "refresh", size: 18 })),
    }, t("loadError"));
  } else if (!data) {
    content = h(mui.LinearProgress, { "aria-label": t("loading") });
  } else if (table) {
    content = h(MapTable, {
      roots, look, t, onOpen: setOpenCard,
      colorLabel: config.colorBy && colorOptions.find((o) => o.value === config.colorBy)?.label,
    });
  } else {
    content = h(
      mui.Box,
      {
        sx: full
          ? {
              position: "fixed", inset: 0, zIndex: FULLSCREEN_LAYER, p: 1.5, gap: 1,
              bgcolor: "background.default", display: "flex", flexDirection: "column",
            }
          : {},
      },
      full && h(mui.Box, { sx: { display: "flex", alignItems: "center", gap: 1 } },
        h(mui.Typography, { variant: "h6", noWrap: true, sx: { flex: 1, minWidth: 0 } }, pageTitle),
        layoutSwitch,
        moveButton(),
        settings,
        icon("download", t("exportSvg"), exportSvg),
        icon("fullscreen_exit", t("exitFullscreen"), leaveFull)),
      full && slider && h(mui.Box, null, slider),
      moveHint,
      moves.busy && h(mui.LinearProgress, { sx: { position: "fixed", top: 0, left: 0, right: 0, zIndex: "tooltip" } }),
      h(mui.Box, {
        sx: { position: "relative", ...(full ? { flex: 1, minHeight: 0, display: "flex", flexDirection: "column" } : {}) },
      },
        full || config.fitScreen
          ? h(MapCanvas, { key: full ? "full" : "page", map, moves, inPage: !full, t, onSize, onOpen: setOpenCard })
          : h(MapPage, { map, moves, onWidth: setPageWidth, onOpen: setOpenCard }),
        !roots.length && h(mui.Box, { sx: { position: "absolute", inset: 0, display: "grid", placeItems: "center", pointerEvents: "none" } },
          h(mui.Typography, { color: "text.secondary" }, t("nothing")))),
      full && legend.length > 0 && h(ReportLegend, { items: legend }),
    );
  }

  return h(
    mui.Box,
    { sx: { p: { xs: 1, sm: 2 } } },
    h(
      ReportShell,
      {
        title: t("title"),
        icon: "map",
        maxWidth: "100%",
        toolbar,
        legend: legend.length > 0 && !full ? h(ReportLegend, { items: legend, title: colorOptions.find((o) => o.value === config.colorBy)?.label }) : undefined,
        view: table ? "table" : "chart",
        onViewChange: (view) => setTable(view === "table"),
        chartRef,
        onSaveReport: captureAndSave,
        savedReportName: saved.name || undefined,
        onResetSavedReport: saved.resetSavedReport,
        onReset: reset,
        printParams: [
          { label: t("cards"), value: heading },
          ...(timeline.printParam ? [timeline.printParam] : []),
        ],
        // On a phone they wrap instead of pushing core's own icons out.
        actions: h(mui.Box, { sx: { display: "flex", flexWrap: "wrap", alignItems: "center", justifyContent: "flex-end", gap: 0.5 } },
          moveButton(),
          settings,
          icon("download", t("exportSvg"), exportSvg),
          icon("fit_screen", t(config.fitScreen ? "realSize" : "fitScreen"), () => {
            setTable(false);
            update({ fitScreen: !config.fitScreen });
          }, config.fitScreen),
          icon("fullscreen", t("fullscreen"), enterFull),
          layoutSwitch),
      },
      data?.limited && structured && h(mui.Alert, { severity: "info", sx: { mb: 1 } }, t("structureLimited")),
      content,
    ),
    h(BlocksDialog, { open: blocksOpen, onClose: () => setBlocksOpen(false), roots, config, update, t,
      hasTimeline: range.hasLifecycleData,
      hasSubtypes: !!structureSubtypes?.length,
      onTimeline: (shown) => {
        update({ showTimeline: shown });
        // Without the slider nothing says which date is shown: back to today.
        if (!shown) timeline.reset();
      },
    }),
    moves.parts,
    h(SaveReportDialog, {
      open: saveOpen,
      onClose: () => setSaveOpen(false),
      reportType: REPORT_TYPE,
      config: toSave,
      thumbnail,
    }),
    h(CardDetailSidePanel, {
      cardId: openCard,
      open: !!openCard,
      onClose: () => {
        setOpenCard(null);
        reload();
      },
    }),
  );
}
