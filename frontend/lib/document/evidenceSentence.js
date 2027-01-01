/**
 * Evidencia insertada como texto (RF-103, RF-208). La frase llega redactada
 * por el backend (`claims[].presentation`, `contracts/api-rest.md` §4d): aquí
 * solo se decide si alcanza para insertarla y se reparte entre texto editable
 * y cifra protegida. Nunca se redacta, calcula ni redondea nada.
 */

export const INSERT_MODES = Object.freeze({
  SENTENCE: "sentence",
  SENTENCE_TABLE: "sentence_table",
  TABLE: "table",
  CARD: "card",
});

const MAX_SENTENCES = 3;
export const MAX_TABLE_ROWS = 50;

function isText(value) {
  return typeof value === "string" && value.trim() !== "";
}

function isPresentation(value) {
  return (
    value !== null &&
    typeof value === "object" &&
    isText(value.lead) &&
    isText(value.indicator) &&
    Array.isArray(value.conditions) &&
    value.conditions.every((item) => isText(item?.label) && isText(item?.value))
  );
}

export function claimsOfEvidence(claims, evidenceId) {
  if (!Array.isArray(claims) || !evidenceId) return [];
  return claims.filter((claim) => claim?.evidence_id === evidenceId);
}

function sameLabels(claims) {
  const signature = (claim) => JSON.stringify(claim.presentation.conditions.map((item) => item.label));
  return claims.every((claim) => signature(claim) === signature(claims[0]));
}

/** Cada cifra como `{claim, lead, value}`, o `[]` si alguna no trae redacción. */
export function buildSentences(claims, evidenceId) {
  const own = claimsOfEvidence(claims, evidenceId);
  if (own.length === 0 || own.length > MAX_SENTENCES) return [];
  if (!own.every((claim) => isPresentation(claim.presentation) && isText(claim.display_value))) return [];
  return own.map((claim) => ({ claim, lead: claim.presentation.lead, value: claim.display_value }));
}

/** Tabla de cifras ya presentadas, o `null` si no comparten estructura. */
export function buildFiguresTable(claims, evidenceId) {
  const own = claimsOfEvidence(claims, evidenceId);
  if (own.length === 0 || own.length > MAX_TABLE_ROWS) return null;
  if (!own.every((claim) => isPresentation(claim.presentation) && isText(claim.display_value))) return null;
  if (!sameLabels(own)) return null;

  const indicators = new Set(own.map((claim) => claim.presentation.indicator));
  return {
    title: indicators.size === 1 ? own[0].presentation.indicator : "Cifras consultadas",
    columns: ["Indicador", ...own[0].presentation.conditions.map((item) => item.label), "Valor"],
    rows: own.map((claim) => [
      claim.presentation.indicator,
      ...claim.presentation.conditions.map((item) => item.value),
      claim.display_value,
    ]),
  };
}

/** Modos disponibles, del más útil al de respaldo; el primero es el inicial. */
export function availableInsertModes(claims, evidenceId) {
  const hasSentences = buildSentences(claims, evidenceId).length > 0;
  const hasTable = buildFiguresTable(claims, evidenceId) !== null;
  if (hasSentences) {
    return hasTable ? [INSERT_MODES.SENTENCE, INSERT_MODES.SENTENCE_TABLE] : [INSERT_MODES.SENTENCE];
  }
  return hasTable ? [INSERT_MODES.TABLE] : [INSERT_MODES.CARD];
}
