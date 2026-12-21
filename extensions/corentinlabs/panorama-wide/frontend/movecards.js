// The "Move cards" mode of the map: who may use it, the dialog, the messages.

import { NONE, isStructure, parseDimension } from "./model.js";
import { canMove, fieldMove, moveTargets, relationMove, saveCard, saveRelations } from "./moves.js";

const { React, mui, api, MaterialSymbol, relationLabel, useMetamodel } = window.TurboEA.sdk;
const h = React.createElement;

/** The rights of the person signed in; none until they are known. */
function useRights() {
  const [rights, setRights] = React.useState({});
  React.useEffect(() => {
    let current = true;
    api.get("/auth/me").then((me) => current && setRights(me.permissions || {})).catch(() => {});
    return () => {
      current = false;
    };
  }, []);
  return (name) => !!(rights["*"] || rights[name]);
}

/**
 * Everything the report needs to move cards. `available`: the button is shown.
 * `move(group, key)` moves at once, or opens the dialog when a choice is left.
 */
export function useMoveCards({ on, setOn, roots, arrange, config, type, data, isAlive, reload, t, locale }) {
  const can = useRights();
  const { relationTypes = [] } = useMetamodel();
  const [dialog, setDialog] = React.useState(null);
  const [busy, setBusy] = React.useState(false);
  const [message, setMessage] = React.useState(null);

  const kind = parseDimension(arrange)?.kind;
  const levels = [arrange, config.then, config.third];
  const available = canMove(levels, type?.fields_schema)
    && can(kind === "rel" ? "relations.manage" : "inventory.edit");
  const active = on && available;
  const list = React.useMemo(() => (active ? moveTargets(roots, arrange) : []), [active, roots, arrange]);
  const targets = React.useMemo(() => (active ? new Map(list.map((entry) => [entry.key, entry])) : null), [active, list]);

  /** The links a card can have with the blocks, for a card without a place. */
  const links = React.useMemo(() => {
    const other = parseDimension(arrange)?.key;
    return kind !== "rel" ? [] : (data?.relation_types || []).filter((entry) => entry.other_type_key === other);
  }, [kind, arrange, data]);

  const save = async (group, target, link) => {
    const to = target ? target.node : { cardId: null };
    if (kind === "rel") {
      const all = await api.get(`/relations?card_id=${group.cardId}`);
      const placed = group.from !== NONE;
      const change = relationMove({
        relations: all.filter((relation) => isAlive(relation.lifecycle)),
        cardId: group.cardId,
        from: placed ? group.from : null,
        to: to.cardId,
        parents: new Map(data.structure.map((card) => [card.id, card.parent_id])),
      });
      if (!placed) {
        const isSource = link.source_type_key === type.key;
        change.create.push({
          type: link.key,
          source_id: isSource ? group.cardId : to.cardId,
          target_id: isSource ? to.cardId : group.cardId,
        });
      }
      // Without the right to see costs, the copy of a link would lose its own.
      const hidden = change.remove.some((relation) => relationTypes
        .find((entry) => entry.key === relation.type)?.attributes_schema?.some((field) => field.type === "cost"));
      if (hidden && !can("costs.view")) throw new Error(t("moveCosts"));
      if (!change.create.length && !change.remove.length) throw new Error(t("moveNothing"));
      const gone = new Set(change.remove);
      const ends = (relation) => [relation.source_id, relation.target_id];
      const blocks = new Set(data.structure.map((card) => card.id));
      const stays = !target && all.some((relation) => !gone.has(relation) && isAlive(relation.lifecycle)
        && ends(relation).some((id) => id !== group.cardId && blocks.has(id)));
      return { undo: await saveRelations(api, change), stays };
    }
    const card = await api.get(`/cards/${group.cardId}`);
    return saveCard(api, card, kind === "self" ? { parent_id: to.cardId } : fieldMove({
      card, dimensions: levels.map(parseDimension).filter(Boolean), values: to.values, schema: type.fields_schema,
    }));
  };

  const run = async (work, done) => {
    setBusy(true);
    try {
      setMessage({ id: Date.now(), severity: "success", ...done(await work()) });
    } catch (error) {
      setMessage({ id: Date.now(), severity: "error", text: t("moveFailed", { reason: error?.message || "" }) });
    }
    setBusy(false);
    reload();
  };

  /** Remove the link between a card and its block. */
  const unlink = (group) => {
    if (busy) return;
    setDialog(null);
    run(() => save(group, null), ({ undo, reapprove, stays }) => ({
      text: [
        t("moveUnlinked", { card: group.label, block: targets?.get(group.from)?.node.label || "" }),
        stays && t("moveStays"),
        reapprove && t("moveReapprove"),
      ].filter(Boolean).join(" "),
      undo,
    }));
  };

  const move = (group, key, link = links[0]) => {
    const target = targets?.get(key);
    if (!target || busy) return;
    if (target.outside) {
      unlink(group);
      return;
    }
    // Several kinds of link are possible: the person says which one.
    if (kind === "rel" && group.from === NONE && links.length > 1 && !dialog) {
      setDialog({ group, target: key });
      return;
    }
    setDialog(null);
    run(() => save(group, target, link), ({ undo, reapprove }) => ({
      text: t("moved", { card: group.label, block: target.node.label }) + (reapprove ? ` ${t("moveReapprove")}` : ""),
      undo,
    }));
  };
  const onMove = React.useRef(move);
  onMove.current = move;

  return {
    available,
    active,
    busy,
    targets,
    toggle: () => setOn(!on),
    move: React.useCallback((group, key) => onMove.current(group, key), []),
    pick: React.useCallback((group) => setDialog({ group, target: "" }), []),
    isOpen: !!dialog,
    parts: h(React.Fragment, null,
      dialog && h(MoveDialog, {
        ...dialog, t, locale, busy,
        list: list.filter((entry) => !entry.outside && entry.key !== dialog.group.from),
        // Only a card drawn in another card's block has a link to remove.
        onUnlink: isStructure(arrange) && targets?.get(dialog.group.from)?.outside === false
          ? () => unlink(dialog.group) : null,
        links: dialog.group.from === NONE ? links : [],
        outgoing: (link) => link.source_type_key === type.key,
        onClose: () => setDialog(null),
        onMove: move,
      }),
      h(mui.Snackbar, {
        // A new message gets its full time, whatever is left of the last one.
        key: message?.id,
        open: !!message,
        autoHideDuration: message?.severity === "error" ? null : 12000,
        onClose: (_event, reason) => reason !== "clickaway" && setMessage(null),
        anchorOrigin: { vertical: "bottom", horizontal: "center" },
      }, message ? h(mui.Alert, {
        severity: message.severity,
        variant: "filled",
        onClose: () => setMessage(null),
        action: message.undo && h(React.Fragment, null,
          h(mui.Button, {
            color: "inherit", size: "small", disabled: busy,
            onClick: () => run(message.undo, () => ({ text: t("moveUndone") })),
          }, t("undo")),
          h(mui.IconButton, { color: "inherit", size: "small", "aria-label": t("close"), onClick: () => setMessage(null) },
            h(MaterialSymbol, { icon: "close", size: 18 }))),
      }, message.text) : undefined)),
  };
}

/** Choose the block, and the kind of link when the card has none yet. */
function MoveDialog({ group, target: first, list, links, outgoing, busy, onClose, onMove, onUnlink, t, locale }) {
  const [target, setTarget] = React.useState(list.find((entry) => entry.key === first) || null);
  const { relationTypes = [] } = useMetamodel();
  const [link, setLink] = React.useState(links[0]?.key || "");
  return h(mui.Dialog, { open: true, onClose, maxWidth: "sm", fullWidth: true },
    h(mui.DialogTitle, null, t("moveCard", { card: group.label })),
    h(mui.DialogContent, { dividers: true },
      h(mui.Stack, { spacing: 2, sx: { pt: 1 } },
        h(mui.Autocomplete, {
          options: list,
          value: target,
          onChange: (_event, value) => setTarget(value),
          getOptionKey: (entry) => entry.key,
          getOptionLabel: (entry) => entry.label,
          isOptionEqualToValue: (a, b) => a.key === b.key,
          renderInput: (params) => h(mui.TextField, { ...params, size: "small", label: t("moveTo"), autoFocus: true }),
        }),
        links.length > 1 && h(mui.TextField, {
          select: true, size: "small", label: t("moveLink"), value: link, onChange: (event) => setLink(event.target.value),
        }, links.map((entry) => h(mui.MenuItem, { key: entry.key, value: entry.key },
          relationLabel(relationTypes.find((known) => known.key === entry.key) || entry, locale, !outgoing(entry))))))),
    h(mui.DialogActions, null,
      onUnlink && h(mui.Button, {
        color: "error", disabled: busy, onClick: onUnlink, sx: { mr: "auto" },
        startIcon: h(MaterialSymbol, { icon: "link_off", size: 18 }),
      }, t("moveUnlink")),
      h(mui.Button, { onClick: onClose }, t("cancel")),
      h(mui.Button, {
        variant: "contained", disabled: !target || busy,
        onClick: () => onMove(group, target.key, links.find((entry) => entry.key === link)),
      }, t("moveAction"))));
}
