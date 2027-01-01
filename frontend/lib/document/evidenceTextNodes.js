import { Node } from "@tiptap/core";
import { buildEvidenceCitationAttrs, validateEvidenceCitationDocumentJson } from "./evidenceCitation.js";
import { evidenceAttributeSpec } from "./evidenceCitationNode.js";
import { INSERT_MODES, buildFiguresTable, buildSentences } from "./evidenceSentence.js";

/**
 * Cifra y tabla de evidencia (RF-103). La cifra va dentro de la frase y no se
 * puede editar: el texto alrededor es del usuario, el número conserva su cita.
 * Bases puras; la vista React las extiende en `components/canvas/editor`. La
 * guarda transaccional vive en `evidenceCitationNode.js` y cubre los tres nodos.
 */

const SENTENCE_END = /[.:;!?…]\s*$/;

function newId() {
  return globalThis.crypto?.randomUUID?.() ?? null;
}

function attrsFor(payload, claims) {
  const result = buildEvidenceCitationAttrs({
    ...payload,
    claims,
    citationId: newId(),
    insertedAt: new Date().toISOString(),
    includeRawValue: true,
  });
  return result.ok ? result.attrs : null;
}

function sentenceContent(payload, sentences) {
  const content = [];
  for (const { claim, lead } of sentences) {
    const attrs = attrsFor(payload, [claim]);
    if (attrs === null) return null;
    content.push(
      { type: "text", text: content.length > 0 ? ` ${lead}` : lead },
      { type: "evidenceFigure", attrs },
      { type: "text", text: "." },
    );
  }
  return content;
}

/** La frase sigue al párrafo del cursor si este ya cerró una oración; si no,
 * abre uno propio. Fuera de un párrafo simple, va al final de la sección. */
function insertionPoint(state) {
  const { $to } = state.selection;
  const paragraph = $to.parent;
  if ($to.depth !== 1 || paragraph.type.name !== "paragraph") {
    return { at: state.doc.content.size, inline: false };
  }
  const end = $to.end();
  if (paragraph.content.size === 0) return { at: end, inline: true, prefix: "" };
  if (!SENTENCE_END.test(paragraph.textContent)) return { at: end + 1, inline: false };
  return { at: end, inline: true, prefix: /\s$/.test(paragraph.textContent) ? "" : " " };
}

export const EvidenceFigureNodeBase = Node.create({
  name: "evidenceFigure",
  group: "inline",
  inline: true,
  atom: true,
  selectable: true,
  draggable: false,

  addAttributes() {
    return evidenceAttributeSpec();
  },

  parseHTML() {
    return [];
  },

  renderHTML({ node }) {
    return ["span", { "data-evidence-figure": "true" }, node.attrs.claims?.[0]?.displayValue ?? ""];
  },

  renderText({ node }) {
    return node.attrs.claims?.[0]?.displayValue ?? "";
  },

  addCommands() {
    return {
      insertEvidenceText:
        ({ mode, ...payload } = {}) =>
        ({ state, tr, dispatch }) => {
          // Tiptap despacha `tr` aunque el comando falle: sin esto quedaría
          // una inserción a medias.
          const abort = () => {
            tr.setMeta("preventDispatch", true);
            return false;
          };
          try {
            const evidenceId = payload.evidence?.evidence_id;
            const withSentence = [
              INSERT_MODES.SENTENCE,
              INSERT_MODES.SENTENCE_TABLE,
              INSERT_MODES.SENTENCE_CHART,
            ].includes(mode);
            const asChart = mode === INSERT_MODES.CHART || mode === INSERT_MODES.SENTENCE_CHART;
            const withTable = asChart || mode === INSERT_MODES.TABLE || mode === INSERT_MODES.SENTENCE_TABLE;
            if (!withSentence && !withTable) return abort();

            const { inline, prefix, ...point } = insertionPoint(state);
            let { at } = point;
            const blocks = [];
            if (withSentence) {
              const sentences = buildSentences(payload.claims, evidenceId);
              const content = sentences.length > 0 ? sentenceContent(payload, sentences) : null;
              if (content === null) return abort();
              if (inline) {
                if (prefix) content[0].text = prefix + content[0].text;
                const nodes = content.map((item) => state.schema.nodeFromJSON(item));
                tr.insert(at, nodes);
                at += nodes.reduce((size, node) => size + node.nodeSize, 0) + 1;
              } else {
                blocks.push({ type: "paragraph", content });
              }
            } else if (inline) {
              at += 1;
            }
            if (withTable) {
              const table = buildFiguresTable(payload.claims, evidenceId);
              const claims = payload.claims.filter((claim) => claim?.evidence_id === evidenceId);
              const attrs = table ? attrsFor(payload, claims) : null;
              if (attrs === null) return abort();
              blocks.push({ type: "evidenceTable", attrs: { ...attrs, table, asChart } });
            }
            if (blocks.length > 0) tr.insert(at, blocks.map((block) => state.schema.nodeFromJSON(block)));
            if (!validateEvidenceCitationDocumentJson(tr.doc.toJSON()).ok) return abort();
            dispatch?.(tr);
            return true;
          } catch {
            return abort();
          }
        },
    };
  },
});

export const EvidenceTableNodeBase = Node.create({
  name: "evidenceTable",
  group: "block",
  atom: true,
  selectable: true,
  draggable: false,

  addAttributes() {
    return {
      ...evidenceAttributeSpec(),
      table: { default: null, rendered: false },
      // La misma tabla verificada, mostrada como barras (`evidenceChart.js`).
      asChart: { default: false, rendered: false },
    };
  },

  parseHTML() {
    return [];
  },

  renderHTML() {
    return ["div", { "data-evidence-table": "true", contenteditable: "false" }];
  },
});
