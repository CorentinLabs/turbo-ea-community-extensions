// Moving a card to another block: what has to change, and the requests.
//
// The requests are Turbo EA's own, with the rights of the person signed in, so
// the history, the notifications and the approval follow the usual rules.
// Nothing is removed before its replacement is saved.

import { NONE, STANDALONE, allFields, isStructure, parseDimension } from "./model.js";

/** Can the map's arrangement be changed by moving a card? */
export function canMove(levels, schema) {
  const [first, ...rest] = levels.map(parseDimension);
  if (!first) return false;
  if (first.kind === "rel" || first.kind === "self") return true;
  return [first, ...rest].every((dimension) => !dimension || isEditable(dimension, schema));
}

/** One value per card, which a person may choose. */
function isEditable(dimension, schema) {
  if (dimension.kind === "subtype") return true;
  if (dimension.kind !== "attr") return false;
  const field = allFields(schema).find((entry) => entry.key === dimension.key);
  return ["single_select", "boolean"].includes(field?.type) && !field.readonly && !field.ext_locked;
}

/**
 * The blocks a card can go to: `[{ key, label, node }]`, with their path. The
 * block of the cards without a place is one too: `outside`, the link goes.
 */
export function moveTargets(roots, arrange) {
  const structured = isStructure(arrange);
  const found = [];
  const walk = (node, path) => {
    const here = [...path, node.label];
    const isTarget = structured ? !!node.cardId : !node.children.length && !node.values?.includes(NONE);
    const outside = structured && [NONE, STANDALONE].includes(node.key);
    if (isTarget || outside) found.push({ key: node.key, label: here.join(" › "), node, outside });
    node.children.forEach((child) => walk(child, here));
  };
  roots.forEach((root) => walk(root, []));
  return found;
}

/**
 * The links to replace when a card leaves the block `from` for `to`, or for no
 * block at all (`to` is null).
 * `parents` gives each block card's parent. A block may show the links of the
 * levels folded into it, and hides a link to a level above: both go as well.
 */
export function relationMove({ relations, cardId, from, to, parents }) {
  const above = (id) => {
    const ids = [];
    for (let at = parents.get(id); at && !ids.includes(at); at = parents.get(at)) ids.push(at);
    return ids;
  };
  const keep = new Set(to ? [to, ...above(to)] : []);
  const leaving = new Set(above(from));
  const otherEnd = (relation) => (relation.source_id === cardId ? relation.target_id : relation.source_id);
  const remove = from ? relations.filter((relation) => {
    const id = otherEnd(relation);
    return id !== to && (id === from || ((above(id).includes(from) || leaving.has(id)) && !keep.has(id)));
  }) : [];
  const existing = new Set(relations.filter((relation) => otherEnd(relation) === to).map((relation) => relation.type));
  const create = [];
  for (const relation of to ? remove : []) {
    if (existing.has(relation.type)) continue;
    existing.add(relation.type);
    const { type, attributes, description, lifecycle } = relation;
    create.push({
      type, attributes, description, lifecycle,
      source_id: relation.source_id === cardId ? cardId : to,
      target_id: relation.source_id === cardId ? to : cardId,
    });
  }
  return { create, remove };
}

/** Save the new links, then remove the old ones. Resolves to the way back. */
export async function saveRelations(api, { create, remove }) {
  const created = [];
  const removed = [];
  const undo = async () => {
    for (const relation of removed.splice(0)) {
      const { type, source_id, target_id, attributes, description, lifecycle } = relation;
      await api.post("/relations", { type, source_id, target_id, attributes, description, lifecycle });
    }
    for (const id of created.splice(0)) await api.delete(`/relations/${id}`);
  };
  try {
    for (const relation of create) created.push((await api.post("/relations", relation)).id);
    for (const relation of remove) {
      await api.delete(`/relations/${relation.id}`);
      removed.push(relation);
    }
  } catch (error) {
    await undo().catch(() => {});
    throw error;
  }
  return undo;
}

/** The card's new values in the block with these `values`, level by level. */
export function fieldMove({ card, dimensions, values, schema }) {
  const patch = {};
  dimensions.forEach((dimension, level) => {
    if (dimension.kind === "subtype") {
      patch.subtype = values[level];
      return;
    }
    const field = allFields(schema).find((entry) => entry.key === dimension.key);
    const value = field.type === "boolean" ? values[level] === "true" : values[level];
    patch.attributes = { ...(patch.attributes || card.attributes), [dimension.key]: value };
  });
  return patch;
}

/** Save a change on the card itself. Resolves to the way back. */
export async function saveCard(api, card, patch) {
  const before = Object.fromEntries(Object.keys(patch).map((name) => [name, card[name] ?? null]));
  const saved = await api.patch(`/cards/${card.id}`, patch);
  // A calculated field takes its own value back.
  const lost = Object.entries(patch.attributes || {}).some(([key, value]) =>
    typeof value !== "object" && saved.attributes?.[key] !== value);
  if (lost) throw new Error("");
  return {
    undo: () => api.patch(`/cards/${card.id}`, before),
    reapprove: card.approval_status === "APPROVED" && saved?.approval_status === "BROKEN",
  };
}
