/**
 * Preguntas sugeridas para "Investigar esta sección" (RF-104, ESC-01).
 * Plantillas fijas y puras: sin LLM, sin red y sin cifras. La persona
 * escribe el tema, elige una pregunta y puede editarla antes de enviarla.
 *
 * Cada pregunta nombra el tema y el lugar por sí misma: el runtime
 * determinista responde a partir de la pregunta, no del `context_hint`.
 */

import { DEPARTMENTS } from "./repeatedPlaces";

const QUESTION_BUILDERS = Object.freeze({
  latest: ({ topic, inPlace }) => `¿Cuál es la cifra más reciente de ${topic}${inPlace}?`,
  trend: ({ topic, inPlace }) => `¿Cuáles son las cifras de ${topic} por año${inPlace}?`,
  // Compara departamentos sin usar el lugar: con un municipio escrito en
  // "Lugar", preguntar por sus municipios no tendría sentido.
  comparison: ({ topic }) => `¿Qué departamentos registran las cifras más altas de ${topic}?`,
  bySex: ({ topic, inPlace }) => `¿Cómo se distribuyen por sexo las cifras de ${topic}${inPlace}?`,
  projects: ({ topic, inPlace }) => `¿Qué proyectos de inversión sobre ${topic} se registran${inPlace}?`,
  resources: ({ topic, inPlace }) => `¿Qué recursos públicos se reportan para ${topic}${inPlace}?`,
});

const DEFAULT_KINDS = ["latest", "trend", "comparison"];

/** Claves: `sectionId` aprobados en ADR-0005 (MGA) y ADR-0004 (plan de desarrollo). */
const KINDS_BY_SECTION = new Map([
  ["problematica", ["latest", "trend", "comparison"]],
  ["participantes_poblacion_localizacion", ["bySex", "latest", "comparison"]],
  ["objetivos", ["latest", "trend"]],
  ["alternativas", ["projects", "comparison"]],
  ["preparacion", ["resources", "projects"]],
  ["evaluacion_ex_ante", ["resources", "latest"]],
  ["programacion", ["latest", "trend"]],
  ["diagnostico", ["latest", "trend", "comparison"]],
  ["vision_articulacion", ["latest", "comparison"]],
  ["programas_metas", ["latest", "trend"]],
  ["ppi", ["resources", "projects"]],
  ["seguimiento_evaluacion", ["trend", "latest"]],
]);

export const SUBJECT_MAX_LENGTH = 120;
const TOPIC_PLACEHOLDER = "[tema]";

function clean(text) {
  return typeof text === "string" ? text.replace(/\s+/g, " ").replace(/[¿?]/g, "").trim() : "";
}

/**
 * @param {string} sectionId
 * @param {{topic?: string, place?: string}} [subject]
 * @returns {{ready: boolean, questions: string[]}} `ready` es false mientras
 *   falte el tema; las preguntas muestran entonces "[tema]" y no se envían.
 */
export function suggestSectionQuestions(sectionId, { topic, place } = {}) {
  const cleanTopic = clean(topic);
  const cleanPlace = clean(place);
  const subject = {
    topic: cleanTopic || TOPIC_PLACEHOLDER,
    inPlace: cleanPlace ? ` en ${cleanPlace}` : "",
  };
  const kinds = KINDS_BY_SECTION.get(sectionId) ?? DEFAULT_KINDS;
  return { ready: cleanTopic.length > 0, questions: kinds.map((kind) => QUESTION_BUILDERS[kind](subject)) };
}

const NAME = "\\p{Lu}\\p{Ll}+";
const PLACE_PATTERN = new RegExp(
  `(?<!\\p{L})(?:[Ee]n|[Mm]unicipio de|[Dd]epartamento de|[Dd]epartamento del|[Cc]iudad de)\\s+((?:el |la |los |las )?${NAME}(?:\\s+(?:(?:de|del|la|las|los|y)\\s+){0,2}${NAME})*)(?:\\s*[,(]\\s*(${DEPARTMENTS.join("|")})(?!\\p{L}))?`,
  "gu",
);

/**
 * Lugar que ya nombra el texto ("en Salamina, Magdalena"). Solo prellena un
 * campo visible y editable, y solo si hay un único candidato.
 */
export function findPlaceInText(text) {
  const found = new Set(
    Array.from(String(text ?? "").matchAll(PLACE_PATTERN), ([, name, department]) =>
      department ? `${name}, ${department}` : name,
    ),
  );
  found.delete("Colombia");
  // "Salamina" a secas repite a "Salamina, Magdalena" si ambas aparecen.
  const places = [...found].filter((place) => ![...found].some((other) => other.startsWith(`${place}, `)));
  return places.length === 1 ? places[0] : "";
}

/** Temas frecuentes en datos.gov.co; no pretende cubrirlos todos. */
const TOPICS = [
  "deserción escolar",
  "reprobación escolar",
  "repitencia escolar",
  "cobertura educativa",
  "matrícula escolar",
  "analfabetismo",
  "mortalidad infantil",
  "mortalidad materna",
  "desnutrición infantil",
  "embarazo adolescente",
  "vacunación",
  "dengue",
  "afiliación en salud",
  "homicidios",
  "hurto",
  "violencia intrafamiliar",
  "delitos sexuales",
  "lesiones personales",
  "extorsión",
  "secuestro",
  "accidentes de tránsito",
  "desplazamiento forzado",
  "minas antipersonal",
  "pobreza",
  "desempleo",
  "déficit de vivienda",
  "acueducto",
  "alcantarillado",
  "energía eléctrica",
  "acceso a internet",
  "calidad del agua",
  "calidad del aire",
  "deforestación",
  "residuos sólidos",
  "producción agrícola",
  "turismo",
];

function fold(text) {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ");
}

const TOPIC_PATTERNS = TOPICS.map((topic) => [topic, new RegExp(`(?<!\\p{L})${fold(topic)}(?!\\p{L})`, "u")]);

/** Tema conocido que nombra el texto; como el lugar, solo si hay uno. */
export function findTopicInText(text) {
  const folded = fold(String(text ?? ""));
  const topics = TOPIC_PATTERNS.filter(([, pattern]) => pattern.test(folded));
  return topics.length === 1 ? topics[0][0] : "";
}
