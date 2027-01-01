import { CDT_BLUE_700 } from "../design/colorTokens.js";

/**
 * Gráfica de barras de una tabla de evidencia (RF-503, RF-208). Puro: el
 * editor y el Word dibujan el mismo SVG. La altura de cada barra sale del
 * valor bruto de su claim y el número escrito es siempre su `displayValue`;
 * por eso no hay eje con cifras propias, que nadie habría verificado.
 */

const MIN_BARS = 3;
const MAX_BARS = 30;
const YEAR = /^(?:19|20)\d{2}$/;

/**
 * `{title, caption, bars: [{label, value, display}], yearly}`, o `null` si la
 * tabla no es una sola serie: un indicador y exactamente una condición que
 * cambia, sin categorías repetidas. Lo que no cambia se dice en `caption`.
 */
export function buildChart(table, claims) {
  const { columns, rows } = table ?? {};
  if (!Array.isArray(rows) || !Array.isArray(claims) || rows.length !== claims.length) return null;
  if (rows.length < MIN_BARS || rows.length > MAX_BARS) return null;
  if (!claims.every((claim) => Number.isFinite(claim?.rawValue))) return null;

  const last = columns.length - 1;
  const varying = [];
  const fixed = [];
  for (let index = 0; index < last; index += 1) {
    if (new Set(rows.map((row) => row[index])).size === 1) {
      if (index > 0) fixed.push(`${columns[index]}: ${rows[0][index]}`);
    } else {
      varying.push(index);
    }
  }
  if (varying.length !== 1 || varying[0] === 0) return null;
  const [axis] = varying;
  if (new Set(rows.map((row) => row[axis])).size !== rows.length) return null;

  const bars = rows.map((row, index) => ({
    label: row[axis],
    value: claims[index].rawValue,
    display: row[last],
  }));
  return {
    title: table.title,
    caption: [`${table.title}, por ${columns[axis].toLowerCase()}`, ...fixed].join(". "),
    bars,
    yearly: bars.every((bar) => YEAR.test(bar.label)),
  };
}

/** Los mismos datos en palabras, para quien no ve la imagen. */
export function describeChart(chart) {
  return `${chart.caption}. ${chart.bars.map((bar) => `${bar.label}: ${bar.display}`).join("; ")}.`;
}

const WIDTH = 640;
const FONT = 13;
// Ancho medio por carácter, con holgura: el SVG no puede medir texto.
const CHAR = 7.4;
const INK = "#0f172a";
const BASELINE = "#6b91c0";

function escapeXml(text) {
  return String(text).replace(
    /[&<>"']/g,
    (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char],
  );
}

function text(x, y, value, { anchor = "start", bold = false } = {}) {
  const weight = bold ? ' font-weight="700"' : "";
  return `<text x="${x}" y="${y}" text-anchor="${anchor}"${weight}>${escapeXml(value)}</text>`;
}

function rect(x, y, width, height) {
  return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${width.toFixed(1)}" height="${height.toFixed(1)}" fill="${CDT_BLUE_700}"/>`;
}

/** Hasta dos líneas; lo que no cabe se corta con «…» (el texto completo está
 * en `describeChart`). */
function wrapLabel(label, maxChars) {
  const lines = [""];
  for (const word of label.split(/\s+/)) {
    const current = lines[lines.length - 1];
    const joined = current ? `${current} ${word}` : word;
    if (joined.length <= maxChars || current === "") lines[lines.length - 1] = joined;
    else lines.push(word);
  }
  const kept = lines.slice(0, 2);
  if (lines.length > 2) kept[1] = `${kept[1]} …`;
  return kept.map((line) => (line.length > maxChars ? `${line.slice(0, maxChars - 1).trimEnd()}…` : line));
}

/** Siempre desde cero: una barra recortada exagera las diferencias. */
function scale(bars, size) {
  const max = Math.max(0, ...bars.map((bar) => bar.value));
  const min = Math.min(0, ...bars.map((bar) => bar.value));
  const range = max - min || 1;
  return { zero: (-min / range) * size, length: (value) => (Math.abs(value) / range) * size };
}

function svg(height, body) {
  return {
    width: WIDTH,
    height,
    markup:
      `<svg xmlns="http://www.w3.org/2000/svg" width="${WIDTH}" height="${height}" viewBox="0 0 ${WIDTH} ${height}" ` +
      `font-family="Calibri, Arial, sans-serif" font-size="${FONT}" fill="${INK}">` +
      `<rect width="${WIDTH}" height="${height}" fill="#ffffff"/>${body}</svg>`,
  };
}

function columnChart(bars, slot) {
  const top = 28;
  const plot = 220;
  const hasNegative = bars.some((bar) => bar.value < 0);
  const bottom = hasNegative ? 48 : 28;
  const { zero, length } = scale(bars, plot);
  const axisY = top + plot - zero;
  const width = Math.min(slot * 0.6, 64);
  const body = bars.map((bar, index) => {
    const center = slot * (index + 0.5);
    const size = length(bar.value);
    const negative = bar.value < 0;
    return (
      rect(center - width / 2, negative ? axisY : axisY - size, width, size) +
      text(center, negative ? axisY + size + 16 : axisY - size - 7, bar.display, { anchor: "middle", bold: true }) +
      text(center, top + plot + bottom - 8, bar.label, { anchor: "middle" })
    );
  });
  body.push(`<path d="M0 ${axisY}H${WIDTH}" stroke="${BASELINE}"/>`);
  return svg(top + plot + bottom, body.join(""));
}

function rowChart(bars) {
  const row = 36;
  const labelWidth = 220;
  const valueWidth = Math.max(...bars.map((bar) => bar.display.length)) * CHAR + 12;
  const hasNegative = bars.some((bar) => bar.value < 0);
  const start = labelWidth + (hasNegative ? valueWidth : 0);
  const plot = Math.max(80, WIDTH - start - valueWidth);
  const { zero, length } = scale(bars, plot);
  const axisX = start + zero;
  const maxChars = Math.floor((labelWidth - 12) / CHAR);
  const body = bars.map((bar, index) => {
    const middle = 8 + row * (index + 0.5);
    const size = length(bar.value);
    const negative = bar.value < 0;
    const lines = wrapLabel(bar.label, maxChars);
    const firstLine = middle + 4.5 - (lines.length - 1) * 7.5;
    return (
      lines.map((line, n) => text(labelWidth - 10, firstLine + n * 15, line, { anchor: "end" })).join("") +
      rect(negative ? axisX - size : axisX, middle - 10, size, 20) +
      text(negative ? axisX - size - 6 : axisX + size + 6, middle + 4.5, bar.display, {
        anchor: negative ? "end" : "start",
        bold: true,
      })
    );
  });
  const height = 16 + row * bars.length;
  body.push(`<path d="M${axisX.toFixed(1)} 4V${height - 4}" stroke="${BASELINE}"/>`);
  return svg(height, body.join(""));
}

/** Años en columnas, de izquierda a derecha, si las cifras caben encima;
 * todo lo demás, en barras horizontales, donde se leen los nombres largos. */
export function renderChartSvg(chart) {
  const slot = WIDTH / chart.bars.length;
  const fits = chart.bars.every((bar) => Math.max(bar.display.length, bar.label.length) * CHAR + 6 <= slot);
  return chart.yearly && fits ? columnChart(chart.bars, slot) : rowChart(chart.bars);
}

export function svgDataUrl(markup) {
  return `data:image/svg+xml;charset=utf-8,${encodeURIComponent(markup)}`;
}
