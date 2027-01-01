import { buildChart } from "./evidenceChart.js";

/**
 * Evidencia insertada como texto (RF-103, RF-208). La frase llega redactada
 * por el backend (`claims[].presentation`, `contracts/api-rest.md` §4d): aquí
 * solo se decide si alcanza para insertarla y se reparte entre texto editable
 * y cifra protegida. Nunca se redacta, calcula ni redondea nada.
 */

export const INSERT_MODES = Object.freeze({
  SENTENCE: "sentence",
  SENTENCE_TABLE: "sentence_table",
  SENTENCE_CHART: "sentence_chart",
  TABLE: "table",
  CHART: "chart",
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

function claimsOfEvidence(claims, evidenceId) {
  if (!Array.isArray(claims) || !evidenceId) return [];
  return claims.filter((claim) => claim?.evidence_id === evidenceId);
}

const YEAR = /^(?:19|20)\d{2}$/;

/**
 * Las cifras que se llevan al documento. Una consulta puede devolver también
 * el año como dato: si llega sin redacción y todas las demás ya lo dicen entre
 * sus condiciones, repetirlo no aporta nada. Solo un año se escribe con cuatro
 * dígitos seguidos (`format_claim_value`); un conteo llega como "2.019".
 */
export function insertableClaims(claims, evidenceId) {
  const own = claimsOfEvidence(claims, evidenceId);
  const described = own.filter((claim) => isPresentation(claim.presentation));
  if (described.length === 0) return own;
  const isRepeatedYear = (claim) =>
    !claim.presentation &&
    YEAR.test(claim.display_value) &&
    described.every(({ presentation }) => presentation.conditions.some((item) => item.value === claim.display_value));
  return own.filter((claim) => !isRepeatedYear(claim));
}

function sameLabels(claims) {
  const signature = (claim) => JSON.stringify(claim.presentation.conditions.map((item) => item.label));
  return claims.every((claim) => signature(claim) === signature(claims[0]));
}

/** Cada cifra como `{claim, lead, value}`, o `[]` si alguna no trae redacción. */
export function buildSentences(claims, evidenceId) {
  const own = insertableClaims(claims, evidenceId);
  if (own.length === 0 || own.length > MAX_SENTENCES) return [];
  if (!own.every((claim) => isPresentation(claim.presentation) && isText(claim.display_value))) return [];
  return own.map((claim) => ({ claim, lead: claim.presentation.lead, value: claim.display_value }));
}

/** Tabla de cifras ya presentadas, o `null` si no comparten estructura. */
export function buildFiguresTable(claims, evidenceId) {
  const own = insertableClaims(claims, evidenceId);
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

function hasChart(claims, evidenceId, table) {
  const own = insertableClaims(claims, evidenceId).map((claim) => ({ rawValue: claim.raw_value }));
  return buildChart(table, own) !== null;
}

/** Modos disponibles, del más útil al de respaldo; el primero es el inicial. */
export function availableInsertModes(claims, evidenceId) {
  const hasSentences = buildSentences(claims, evidenceId).length > 0;
  const table = buildFiguresTable(claims, evidenceId);
  const charted = table !== null && hasChart(claims, evidenceId, table);
  if (hasSentences) {
    return [
      INSERT_MODES.SENTENCE,
      ...(table ? [INSERT_MODES.SENTENCE_TABLE] : []),
      ...(charted ? [INSERT_MODES.SENTENCE_CHART] : []),
    ];
  }
  if (table === null) return [INSERT_MODES.CARD];
  return charted ? [INSERT_MODES.TABLE, INSERT_MODES.CHART] : [INSERT_MODES.TABLE];
}
