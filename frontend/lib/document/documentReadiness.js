import { EVIDENCE_NODE_TYPES } from "./evidenceCitation.js";

/** Lo que falta antes de entregar el documento (RF-102). Puro. */

function hasContent(node) {
  if (!node || typeof node !== "object") return false;
  if (node.type === "text") return typeof node.text === "string" && node.text.trim() !== "";
  if (EVIDENCE_NODE_TYPES.has(node.type) || node.type === "manualEntry") return true;
  return Array.isArray(node.content) && node.content.some(hasContent);
}

export function isSectionEmpty(section) {
  return !hasContent(section?.content);
}

/** La fecha del portal no es la fecha hasta la que llegan los datos. */
export function hasConfirmedCutoff(attrs) {
  return Boolean(attrs?.dataCutoffAt) && attrs.dataCutoffBasis !== "data_updated_at_fallback";
}

function collectUnconfirmed(node, evidenceIds) {
  if (!node || typeof node !== "object") return;
  if (EVIDENCE_NODE_TYPES.has(node.type) && !hasConfirmedCutoff(node.attrs)) {
    evidenceIds.add(node.attrs?.evidenceId);
  }
  if (Array.isArray(node.content)) node.content.forEach((child) => collectUnconfirmed(child, evidenceIds));
}

export function describeReadiness(documentModel) {
  const evidenceIds = new Set();
  documentModel.sections.forEach((section) => collectUnconfirmed(section.content, evidenceIds));
  return {
    emptySections: documentModel.sections.filter(isSectionEmpty).length,
    unconfirmedCutoffs: evidenceIds.size,
  };
}
