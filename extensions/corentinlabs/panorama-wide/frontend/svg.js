// Writes the shapes of layout.js to a standalone SVG file.

import { FONT } from "./layout.js";

const ATTRIBUTE = {
  fontSize: "font-size",
  fontWeight: "font-weight",
  textAnchor: "text-anchor",
  strokeWidth: "stroke-width",
  strokeDasharray: "stroke-dasharray",
};

export function escapeXml(value) {
  return String(value)
    // Characters XML 1.0 does not allow would make the file unreadable.
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function headerPath({ x, y, width: w, height, r }) {
  return `M${x} ${y + height}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + height}Z`;
}

function shapeToString(shape) {
  if (shape.tag === "header") return shapeToString({ tag: "path", d: headerPath(shape), fill: shape.fill });
  if (shape.tag === "badge") {
    const { x, y, width, height, text, fontSize, fill, ink } = shape;
    return shapeToString({ tag: "rect", x, y, width, height, rx: height / 2, fill })
      + shapeToString({ tag: "text", x: x + width / 2, y: y + height / 2 + fontSize * 0.36, text, fontSize, fontWeight: 600, fill: ink, textAnchor: "middle" });
  }
  if (shape.vertical) {
    const { vertical, ...rest } = shape;
    return shapeToString({ ...rest, transform: `rotate(-90 ${rest.x} ${rest.y})`, dy: 5 });
  }
  const { tag, text, ...attributes } = shape;
  const list = Object.entries(attributes)
    .filter(([, value]) => value !== undefined)
    .map(([name, value]) => {
      const shown = typeof value === "number" ? Math.round(value * 100) / 100 : value;
      return ` ${ATTRIBUTE[name] || name}="${escapeXml(shown)}"`;
    })
    .join("");
  return text === undefined ? `<${tag}${list}/>` : `<${tag}${list}>${escapeXml(text)}</${tag}>`;
}

/** The exported file: title, date line, map, legend. */
export function toSvg(map, { title, subtitle, legend }) {
  const margin = 24;
  const top = 74;
  const legendHeight = legend.length ? 34 : 0;
  const width = Math.max(map.width, 480) + margin * 2;
  const height = map.height + top + legendHeight + margin;
  const parts = [
    `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" font-family="${escapeXml(FONT)}">`,
    `<title>${escapeXml(title)}</title>`,
    `<rect width="${width}" height="${height}" fill="#ffffff"/>`,
    shapeToString({ tag: "text", x: margin, y: 38, text: title, fontSize: 22, fontWeight: 700, fill: "#1f2937" }),
    shapeToString({ tag: "text", x: margin, y: 58, text: subtitle, fontSize: 12, fill: "#6b7280" }),
    `<g transform="translate(${margin} ${top})">`,
  ];
  for (const { shapes, title: tip } of map.groups) {
    const body = shapes.map(shapeToString).join("");
    parts.push(tip ? `<g><title>${escapeXml(tip)}</title>${body}</g>` : body);
  }
  parts.push("</g>");
  let x = margin;
  const y = top + map.height + 14;
  for (const entry of legend) {
    parts.push(shapeToString({ tag: "rect", x, y, width: 14, height: 14, rx: 3, fill: entry.color, stroke: "#9ca3af" }));
    parts.push(shapeToString({ tag: "text", x: x + 20, y: y + 11, text: entry.label, fontSize: 12, fill: "#1f2937" }));
    x += 20 + entry.width + 18;
  }
  parts.push("</svg>");
  return parts.join("\n");
}

export function download(content, filename) {
  const url = URL.createObjectURL(new Blob([content], { type: "image/svg+xml;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
