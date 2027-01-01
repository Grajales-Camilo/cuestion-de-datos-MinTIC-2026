/**
 * Recorrido ProseMirror → árbol `docx` (F6-02A, RF-102/RF-103). Puro: sin
 * React, sin DOM, sin `fetch`. Nunca llamado directamente por UI — solo por
 * `exportDocx.js`, que ya validó el `DocumentModel` completo con la fuente de
 * verdad (`documentModel.js`) antes de invocar este módulo. Este árbol NO
 * repite esa validación de forma, pero sí falla cerrado (lanza
 * `UnsupportedContentError`) ante cualquier nodo que no reconozca — nunca
 * ignora, repara ni completa contenido en silencio.
 *
 * Notas al pie (RF-103): cada `evidenceCitation` recibe un id de nota
 * secuencial asignado en el ORDEN DE RECORRIDO del documento (profundidad,
 * sección por sección) — nunca del orden de iteración de un objeto/mapa —
 * así que dos citas distintas siempre quedan en un orden determinista y
 * reproducible entre corridas.
 *
 * La nota es breve y legible; la cita completa (consulta, fechas exactas,
 * calidad) va en el "Anexo A", que siempre se incluye si hay evidencia: por
 * eso ninguna opción de exportación puede quitar lo que exige RF-103.
 */

import {
  AlignmentType,
  Document,
  ExternalHyperlink,
  Footer,
  FootnoteReferenceRun,
  HeadingLevel,
  ImageRun,
  LevelFormat,
  LineRuleType,
  PageNumber,
  Paragraph,
  ShadingType,
  Table,
  TableCell,
  TableOfContents,
  TableRow,
  TextRun,
  WidthType,
} from "docx";
import { formatSpanishDate } from "../evidence/describeCutoff.js";
import { getSafeExternalUrl } from "../evidence/safeExternalUrl.js";
import { hasConfirmedCutoff, isSectionEmpty } from "./documentReadiness.js";
import { buildChart, describeChart, renderChartSvg } from "./evidenceChart.js";
import { validateManualEntryAttrs } from "./manualEntry.js";
import { getSafeImportedLink } from "./safeImportedLink.js";

const HEADING_LEVELS = Object.freeze({
  2: HeadingLevel.HEADING_2,
  3: HeadingLevel.HEADING_3,
  4: HeadingLevel.HEADING_4,
});

const ORDERED_LIST_REFERENCE = "cdd-export-ordered-list";
const MAX_LIST_LEVELS = 4;
const BLOCKQUOTE_INDENT_TWIPS = 720;

export class UnsupportedContentError extends Error {
  constructor(reason) {
    super("UNSUPPORTED_CONTENT");
    this.name = "UnsupportedContentError";
    this.reason = reason;
  }
}

function isPlainObject(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function runsFromInline(content, ctx) {
  if (content === undefined) return [];
  if (!Array.isArray(content)) throw new UnsupportedContentError("inline_content_not_array");

  return content.flatMap((node) => {
    if (isPlainObject(node) && node.type === "evidenceFigure") return buildFigureRuns(node.attrs, ctx);
    if (!isPlainObject(node) || node.type !== "text" || typeof node.text !== "string") {
      throw new UnsupportedContentError(`inline_node:${node?.type ?? "unknown"}`);
    }
    const marks = Array.isArray(node.marks) ? node.marks : [];
    const linkMark = marks.find((mark) => mark?.type === "link");
    const textRun = new TextRun({
      text: node.text,
      bold: marks.some((mark) => mark?.type === "bold"),
      italics: marks.some((mark) => mark?.type === "italic"),
      style: linkMark ? "Hyperlink" : undefined,
    });
    if (!linkMark) return textRun;

    const safeUrl = getSafeImportedLink(linkMark.attrs?.href);
    if (safeUrl === null) throw new UnsupportedContentError("unsafe_imported_link");
    return new ExternalHyperlink({ children: [textRun], link: safeUrl });
  });
}

function paragraphOptionsForContext(ctx) {
  const options = {};
  if (ctx.list) {
    if (ctx.list.kind === "bullet") {
      options.bullet = { level: ctx.list.level };
    } else {
      options.numbering = { reference: ORDERED_LIST_REFERENCE, level: ctx.list.level };
    }
  }
  if (ctx.blockquote) {
    options.indent = { left: BLOCKQUOTE_INDENT_TWIPS };
  }
  return options;
}

function buildParagraph(inlineContent, ctx, extra = {}) {
  const runs = runsFromInline(inlineContent, ctx);
  return new Paragraph({
    children: runs.length > 0 ? runs : [new TextRun("")],
    ...paragraphOptionsForContext(ctx),
    ...extra,
  });
}

function buildList(node, ctx, kind) {
  const items = Array.isArray(node.content) ? node.content : [];
  const level = (ctx.list?.level ?? -1) + 1;
  if (level >= MAX_LIST_LEVELS) throw new UnsupportedContentError("list_nesting_too_deep");

  return items.flatMap((item) => {
    if (!isPlainObject(item) || item.type !== "listItem") {
      throw new UnsupportedContentError(`list_item:${item?.type ?? "unknown"}`);
    }
    const children = Array.isArray(item.content) ? item.content : [];
    return children.flatMap((child) => buildParagraphsForBlock(child, { ...ctx, list: { kind, level } }));
  });
}

function labeledParagraph(label, value, ctx) {
  return new Paragraph({
    children: [new TextRun({ text: `${label}: `, bold: true }), new TextRun(String(value))],
    ...paragraphOptionsForContext(ctx),
  });
}

/** Construye un párrafo de URL con hipervínculo. El atributo YA fue validado
 * por la fuente de verdad correspondiente antes de invocar este módulo; esta
 * llamada a `getSafeExternalUrl` es una segunda barrera defensiva. Si no pasa,
 * la construcción entera del documento se aborta, nunca se degrada a texto
 * plano con una URL insegura. */
function sourceUrlParagraph(sourceUrl, label = "Fuente") {
  const safeUrl = getSafeExternalUrl(sourceUrl);
  if (safeUrl === null) throw new UnsupportedContentError("unsafe_source_url");

  return new Paragraph({
    children: [
      new TextRun(`${label}: `),
      new ExternalHyperlink({ children: [new TextRun({ text: safeUrl, style: "Hyperlink" })], link: safeUrl }),
    ],
  });
}

const WARNING_TEXT =
  "Advertencia: esta evidencia no es recomendada. Revísela con especial cuidado antes de citarla.";

function dateText(value) {
  return formatSpanishDate(value) ?? value;
}

function readableName(attrs) {
  return attrs.datasetName.replace(/_+/g, " ").trim();
}

/** Página pública del conjunto de datos si la fuente es datos.gov.co; en otro
 * caso, la URL de la consulta. */
function datasetPageUrl(attrs) {
  const safeUrl = getSafeExternalUrl(attrs.sourceUrl);
  if (safeUrl === null) throw new UnsupportedContentError("unsafe_source_url");
  const isPortal = new URL(safeUrl).hostname === "www.datos.gov.co";
  return isPortal && /^[a-z0-9]{4}-[a-z0-9]{4}$/.test(attrs.datasetId)
    ? `https://www.datos.gov.co/d/${attrs.datasetId}`
    : safeUrl;
}

/** Una fecha de actualización del portal nunca se presenta como corte. */
function cutoffSentence(attrs) {
  if (hasConfirmedCutoff(attrs)) return `Datos con corte al ${dateText(attrs.dataCutoffAt)}.`;
  return attrs.dataUpdatedAt
    ? `Actualizado en el portal el ${dateText(attrs.dataUpdatedAt)}; fecha de corte de los datos sin confirmar.`
    : "Fecha de corte de los datos sin confirmar.";
}

function buildFootnoteBody(attrs) {
  const url = datasetPageUrl(attrs);
  const paragraphs = [
    new Paragraph({
      children: [
        new TextRun(` ${attrs.publisher}, «${readableName(attrs)}», `),
        new ExternalHyperlink({
          children: [new TextRun({ text: attrs.datasetId, style: "Hyperlink" })],
          link: url,
        }),
        new TextRun(
          `. Consultado el ${dateText(attrs.executedAt)}. ${cutoffSentence(attrs)} Detalle en el Anexo A.`,
        ),
      ],
    }),
  ];
  if (attrs.warningRequired === true) {
    paragraphs.push(new Paragraph({ children: [new TextRun({ text: WARNING_TEXT, bold: true })] }));
  }
  return paragraphs;
}

/** Registra la nota y agrupa por evidencia lo que irá al anexo. */
function addFootnote(attrs, ctx) {
  ctx.footnoteCounter.value += 1;
  const footnoteId = ctx.footnoteCounter.value;
  ctx.footnotes[String(footnoteId)] = { children: buildFootnoteBody(attrs) };

  const key = JSON.stringify([attrs.runId, attrs.evidenceId]);
  const entry = ctx.annex.get(key) ?? { attrs, notes: [], claims: new Map() };
  entry.notes.push(footnoteId);
  for (const claim of attrs.claims ?? []) {
    const previous = entry.claims.get(claim.claimId);
    if (previous?.rawValue === undefined) entry.claims.set(claim.claimId, claim);
  }
  ctx.annex.set(key, entry);
  return new FootnoteReferenceRun(footnoteId);
}

function buildFigureRuns(attrs, ctx) {
  const runs = [new TextRun(attrs.claims[0].displayValue), addFootnote(attrs, ctx)];
  if (attrs.warningRequired === true) {
    runs.push(new TextRun({ text: " (Advertencia: evidencia no recomendada)", bold: true }));
  }
  return runs;
}

const CELL_MARGINS = { top: 80, bottom: 80, left: 120, right: 120 };
const BORDER = { style: "single", size: 4, color: "6B91C0" };
const TABLE_BORDERS = {
  top: BORDER,
  bottom: BORDER,
  left: { style: "nil" },
  right: { style: "nil" },
  insideVertical: { style: "nil" },
  insideHorizontal: BORDER,
};

function cell(text, { bold = false, header = false, width, end = false } = {}) {
  return new TableCell({
    width: { size: width, type: WidthType.DXA },
    shading: header ? { type: ShadingType.CLEAR, fill: "DEE5ED", color: "auto" } : undefined,
    children: [
      new Paragraph({
        alignment: end ? AlignmentType.END : undefined,
        spacing: { after: 0 },
        children: [new TextRun({ text, bold: bold || header })],
      }),
    ],
  });
}

const PAGE = { width: 12240, height: 15840, margin: 1440 };
const TEXT_WIDTH = PAGE.width - 2 * PAGE.margin;

function buildTable(rows, widths, { header = false, boldFirst = false, endLast = false } = {}) {
  return new Table({
    width: { size: TEXT_WIDTH, type: WidthType.DXA },
    columnWidths: widths,
    margins: CELL_MARGINS,
    borders: TABLE_BORDERS,
    rows: rows.map(
      (values, rowIndex) =>
        new TableRow({
          tableHeader: header && rowIndex === 0,
          cantSplit: true,
          children: values.map((text, index) =>
            cell(text, {
              width: widths[index],
              header: header && rowIndex === 0,
              bold: boldFirst && index === 0,
              end: endLast && index === values.length - 1,
            }),
          ),
        }),
    ),
  });
}

/** El SVG de cada gráfica del documento, para convertirlo en imagen antes de
 * armar el árbol (`docx` es síncrono y el navegador no). */
export function collectCharts(documentModel) {
  const charts = new Map();
  (function visit(nodes) {
    for (const node of nodes ?? []) {
      if (node?.type === "evidenceTable" && node.attrs?.asChart === true) {
        const chart = buildChart(node.attrs.table, node.attrs.claims);
        if (chart !== null) charts.set(node.attrs.citationId, renderChartSvg(chart));
      }
      visit(node?.content);
    }
  })(documentModel.sections.flatMap((section) => section.content?.content ?? []));
  return charts;
}

const MAX_CHART_HEIGHT = 720;

function buildEvidenceChart({ table, attrs, image }, ctx) {
  const chart = buildChart(table, attrs.claims);
  ctx.chartCounter.value += 1;
  const number = ctx.chartCounter.value;
  // Ancho del texto, o menos si así no cabría en una página con su título.
  const width = Math.round(Math.min(TEXT_WIDTH / 15, (MAX_CHART_HEIGHT * image.width) / image.height));
  return [
    new Paragraph({
      keepNext: true,
      spacing: { before: 200, after: 80 },
      children: [
        new TextRun({ text: `Gráfica ${number}. ${chart.caption}`, bold: true }),
        addFootnote(attrs, ctx),
      ],
    }),
    new Paragraph({
      keepNext: true,
      spacing: { after: 0 },
      children: [
        new ImageRun({
          type: "png",
          data: image.data,
          transformation: { width, height: Math.round((width * image.height) / image.width) },
          altText: { name: `Gráfica ${number}`, title: chart.title, description: describeChart(chart) },
        }),
      ],
    }),
    sourceLine(attrs),
  ];
}

function sourceLine(attrs) {
  return new Paragraph({
    spacing: { before: 80 },
    children: [
      new TextRun({ text: `Fuente: ${attrs.publisher}. Consultado el ${dateText(attrs.executedAt)}.`, size: 20 }),
      ...(attrs.warningRequired === true ? [new TextRun({ text: ` ${WARNING_TEXT}`, bold: true, size: 20 })] : []),
    ],
  });
}

function buildEvidenceTable(node, ctx) {
  const { table, asChart, ...attrs } = node.attrs;
  // Sin imagen (el navegador no pudo dibujarla) van las mismas cifras en tabla.
  const image = asChart ? ctx.chartImages.get(attrs.citationId) : undefined;
  if (image) return buildEvidenceChart({ table, attrs, image }, ctx);

  ctx.tableCounter.value += 1;
  const first = Math.round(TEXT_WIDTH * 0.4);
  const rest = Math.floor((TEXT_WIDTH - first) / (table.columns.length - 1));
  const widths = table.columns.map((_, index) => (index === 0 ? first : rest));
  return [
    new Paragraph({
      keepNext: true,
      spacing: { before: 200, after: 80 },
      children: [
        new TextRun({ text: `Tabla ${ctx.tableCounter.value}. ${table.title}`, bold: true }),
        addFootnote(attrs, ctx),
      ],
    }),
    buildTable([table.columns, ...table.rows], widths, { header: true, endLast: true }),
    sourceLine(attrs),
  ];
}

function rawValueText(claim) {
  return claim.rawValue === undefined ? "" : ` (sin redondear: ${String(claim.rawValue).replace(".", ",")})`;
}

/** Cita completa de cada evidencia (RF-103), con los valores tal como están
 * almacenados. Los opcionales solo aparecen si existen. */
function buildAnnex(ctx) {
  if (ctx.annex.size === 0) return [];
  const labelWidth = Math.round(TEXT_WIDTH * 0.3);
  const blocks = [
    new Paragraph({ text: ANNEX_TITLE, heading: HeadingLevel.HEADING_1, pageBreakBefore: true }),
    new Paragraph({ text: "Esta información permite repetir cada consulta y comprobar las cifras." }),
  ];
  for (const { attrs, notes, claims } of ctx.annex.values()) {
    const figures = [...claims.values()].map((claim) => `${formatClaimText(claim)}${rawValueText(claim)}`);
    const rows = [
      ["Conjunto de datos", `${attrs.datasetName} (${attrs.datasetId})`],
      ["Entidad publicadora", attrs.publisher],
      ...(figures.length > 0 ? [["Cifras", figures.join("; ")]] : []),
      ["Consulta ejecutada", attrs.soqlQuery],
      ["Fecha de consulta", attrs.executedAt],
      ...(attrs.dataUpdatedAt ? [["Actualización en el portal", attrs.dataUpdatedAt]] : []),
      ["Corte de los datos", hasConfirmedCutoff(attrs) ? attrs.dataCutoffAt : "Sin confirmar"],
      ...(attrs.qualityClassification
        ? [["Calidad", `${attrs.qualityClassification.replace(/_/g, " ")}${attrs.qualityScore == null ? "" : `, ${attrs.qualityScore} de 100`}`]]
        : []),
      ...(attrs.warningRequired === true ? [["Advertencia", WARNING_TEXT]] : []),
    ];
    blocks.push(
      new Paragraph({
        text: `${notes.length === 1 ? "Nota" : "Notas"} ${notes.join(", ")}`,
        heading: HeadingLevel.HEADING_2,
      }),
      buildTable(rows, [labelWidth, TEXT_WIDTH - labelWidth], { boldFirst: true }),
      new Paragraph({ spacing: { after: 0 } }),
      sourceUrlParagraph(attrs.sourceUrl, "Consulta en línea"),
    );
  }
  return blocks;
}

const ANNEX_TITLE = "Anexo A. Fuentes y consultas";

/** `claim.label === null` es un estado LEGÍTIMO (evidenceCitation.js:
 * `claim.label === null || isNonEmptyString(claim.label)`), no un error ni
 * un dato ausente que haya que rellenar. F6-02A-R1: nunca se fabrica una
 * etiqueta ("Etiqueta no confirmada", "Sin etiqueta", ni ninguna
 * reconstrucción desde `claimId`/columnas/dataset/SoQL) — se muestra
 * `displayValue`/`unit` tal cual, sin prefijo, cuando no hay `label`. */
function formatClaimText(claim) {
  const value = `${claim.displayValue}${claim.unit ? ` ${claim.unit}` : ""}`;
  return claim.label !== null ? `${claim.label}: ${value}` : value;
}

/** Párrafo(s) del cuerpo para un `evidenceCitation` + registro de su nota al
 * pie asociada (RF-103). `ctx.footnotes`/`ctx.footnoteCounter` son
 * compartidos por referencia durante todo el recorrido del documento. */
function buildCitationParagraphs(node, ctx) {
  const attrs = isPlainObject(node.attrs) ? node.attrs : {};
  const claims = Array.isArray(attrs.claims) ? attrs.claims : [];
  const claimsText =
    claims.length > 0
      ? claims.map((claim) => formatClaimText(claim)).join("; ")
      : `Evidencia citada: ${attrs.datasetName ?? "conjunto de datos"}`;

  const bodyRuns = [];
  if (attrs.warningRequired === true) {
    bodyRuns.push(new TextRun({ text: "Advertencia — evidencia no recomendada: ", bold: true }));
  }
  bodyRuns.push(new TextRun(claimsText));
  bodyRuns.push(addFootnote(attrs, ctx));

  return [new Paragraph({ children: bodyRuns, ...paragraphOptionsForContext(ctx) })];
}

function manualEntryValueText(attrs) {
  const values = [];
  if (attrs.value !== undefined && attrs.value !== null) values.push(String(attrs.value));
  if (attrs.text !== undefined && attrs.text !== null) values.push(attrs.text);
  return values.join(" — ");
}

function buildManualEntryFootnoteBody(attrs) {
  const validation = validateManualEntryAttrs(attrs);
  if (!validation.ok) throw new UnsupportedContentError("invalid_manual_entry");

  const lines = [labeledParagraph("Fuente declarada", attrs.source, {})];
  if (attrs.url !== undefined && attrs.url !== null) {
    lines.push(sourceUrlParagraph(attrs.url, "URL declarada"));
  }
  if (attrs.date !== undefined && attrs.date !== null) {
    lines.push(labeledParagraph("Fecha declarada", attrs.date, {}));
  }
  return lines;
}

function buildManualEntryParagraphs(node, ctx) {
  const attrs = isPlainObject(node.attrs) ? node.attrs : {};
  const validation = validateManualEntryAttrs(attrs);
  if (!validation.ok) throw new UnsupportedContentError("invalid_manual_entry");

  ctx.footnoteCounter.value += 1;
  const footnoteId = ctx.footnoteCounter.value;
  const bodyRuns = [
    new TextRun({ text: "Aporte manual — no verificado por el agente", bold: true }),
    new TextRun(" — "),
    new TextRun(manualEntryValueText(attrs)),
    new FootnoteReferenceRun(footnoteId),
  ];

  ctx.footnotes[String(footnoteId)] = {
    children: buildManualEntryFootnoteBody(attrs),
  };
  return [new Paragraph({ children: bodyRuns, ...paragraphOptionsForContext(ctx) })];
}

function buildParagraphsForBlock(node, ctx) {
  if (!isPlainObject(node) || typeof node.type !== "string") {
    throw new UnsupportedContentError("invalid_node");
  }

  switch (node.type) {
    case "paragraph":
      return [buildParagraph(node.content, ctx)];
    case "heading": {
      const heading = HEADING_LEVELS[node.attrs?.level];
      if (!heading) throw new UnsupportedContentError(`heading_level:${node.attrs?.level}`);
      return [buildParagraph(node.content, ctx, { heading })];
    }
    case "blockquote": {
      const children = Array.isArray(node.content) ? node.content : [];
      return children.flatMap((child) => buildParagraphsForBlock(child, { ...ctx, blockquote: true }));
    }
    case "bulletList":
      return buildList(node, ctx, "bullet");
    case "orderedList":
      return buildList(node, ctx, "number");
    case "evidenceCitation":
      return buildCitationParagraphs(node, ctx);
    case "evidenceTable":
      return buildEvidenceTable(node, ctx);
    case "manualEntry":
      return buildManualEntryParagraphs(node, ctx);
    default:
      throw new UnsupportedContentError(`node_type:${node.type}`);
  }
}

/**
 * Construye el `docx.Document` completo a partir de un `DocumentModel` YA
 * VALIDADO por `validateDocumentModel` (F6-02A: esta función no vuelve a
 * validar forma, solo construye). Lanza `UnsupportedContentError` ante
 * cualquier nodo que no reconozca — el llamador debe tratar cualquier
 * excepción como un rechazo completo, nunca como una construcción parcial.
 */
export function buildDocxDocument(documentModel, { tableOfContents = true, pageNumbers = true, chartImages = new Map() } = {}) {
  const ctx = {
    footnotes: {},
    footnoteCounter: { value: 0 },
    tableCounter: { value: 0 },
    chartCounter: { value: 0 },
    chartImages,
    annex: new Map(),
    list: null,
    blockquote: false,
  };

  const sectionBlocks = documentModel.sections.flatMap((section, index) => {
    const heading = new Paragraph({
      text: section.title,
      heading: HeadingLevel.HEADING_1,
      pageBreakBefore: index === 0 && tableOfContents,
    });
    // `section.description` orienta a quien escribe; no es texto del documento.
    if (isSectionEmpty(section)) {
      return [heading, new Paragraph({ children: [new TextRun({ text: "Pendiente", italics: true })] })];
    }
    const nodes = Array.isArray(section.content?.content) ? section.content.content : [];
    return [heading, ...nodes.flatMap((node) => buildParagraphsForBlock(node, ctx))];
  });
  const annexBlocks = buildAnnex(ctx);

  const front = [new Paragraph({ text: documentModel.title, heading: HeadingLevel.TITLE })];
  const summary = documentModel.executiveSummary?.trim();
  if (summary) {
    front.push(
      frontHeading("Resumen ejecutivo"),
      ...summary.split(/\n+/).map((text) => new Paragraph({ text: text.trim() })),
    );
  }
  if (tableOfContents) {
    const titles = documentModel.sections.map((section) => section.title);
    if (annexBlocks.length > 0) titles.push(ANNEX_TITLE);
    front.push(
      frontHeading("Contenido"),
      // Las entradas guardadas se ven aunque el lector no actualice el campo;
      // los números de página los calcula Word al abrir.
      new TableOfContents("Contenido", {
        hyperlink: true,
        headingStyleRange: "1-1",
        cachedEntries: titles.map((title) => ({ title, level: 1 })),
      }),
    );
  }

  return new Document({
    title: documentModel.title,
    features: { updateFields: tableOfContents },
    styles: DOCUMENT_STYLES,
    footnotes: ctx.footnotes,
    numbering: {
      config: [
        {
          reference: ORDERED_LIST_REFERENCE,
          levels: Array.from({ length: MAX_LIST_LEVELS }, (_, level) => ({
            level,
            format: LevelFormat.DECIMAL,
            text: `%${level + 1}.`,
            alignment: AlignmentType.START,
          })),
        },
      ],
    },
    sections: [
      {
        properties: {
          page: {
            size: { width: PAGE.width, height: PAGE.height },
            margin: { top: PAGE.margin, right: PAGE.margin, bottom: PAGE.margin, left: PAGE.margin },
          },
        },
        footers: pageNumbers
          ? {
              default: new Footer({
                children: [
                  new Paragraph({
                    alignment: AlignmentType.CENTER,
                    children: [new TextRun({ children: [PageNumber.CURRENT] })],
                  }),
                ],
              }),
            }
          : undefined,
        children: [...front, ...sectionBlocks, ...annexBlocks],
      },
    ],
  });
}

/** Título visible que no entra en el índice. */
function frontHeading(text) {
  return new Paragraph({
    keepNext: true,
    spacing: { before: 360, after: 120 },
    children: [new TextRun({ text, bold: true, size: 32, color: "001C40" })],
  });
}

const HEADING_RUN = { bold: true, color: "001C40", font: "Calibri" };
const DOCUMENT_STYLES = {
  default: {
    document: {
      run: { font: "Calibri", size: 24, language: { value: "es-CO" } },
      paragraph: { spacing: { after: 160, line: 300, lineRule: LineRuleType.AUTO } },
    },
    title: { run: { ...HEADING_RUN, size: 52 }, paragraph: { spacing: { after: 240 } } },
    heading1: { run: { ...HEADING_RUN, size: 32 }, paragraph: { spacing: { before: 360, after: 120 }, keepNext: true } },
    heading2: { run: { ...HEADING_RUN, size: 28 }, paragraph: { spacing: { before: 280, after: 100 }, keepNext: true } },
    heading3: { run: { ...HEADING_RUN, size: 26 }, paragraph: { spacing: { before: 240, after: 80 }, keepNext: true } },
    heading4: { run: { ...HEADING_RUN, size: 24 }, paragraph: { spacing: { before: 200, after: 80 }, keepNext: true } },
    footnoteText: { run: { size: 20 }, paragraph: { spacing: { after: 60, line: 240, lineRule: LineRuleType.AUTO } } },
  },
};
