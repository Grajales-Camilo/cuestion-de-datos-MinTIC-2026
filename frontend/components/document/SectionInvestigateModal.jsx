import { useId, useRef, useState } from "react";
import { Modal } from "../ui/Modal";
import { Button } from "../ui/Button";
import { MAX_QUESTION_LENGTH, MIN_QUESTION_LENGTH, validateQuestion } from "../../lib/agent/questionValidation";
import { SECTION_CONTEXT_HINT_MAX_LENGTH } from "../../lib/document/sectionContextHint";
import { placeAlternatives } from "../../lib/document/repeatedPlaces";
import {
  findPlaceInText,
  findTopicInText,
  suggestSectionQuestions,
  SUBJECT_MAX_LENGTH,
} from "../../lib/document/sectionQuestions";

const LABEL_CLASS = "mb-cdt-1 block text-cdt-sm font-cdt-bold text-cdt-slate-900";
const FIELD_CLASS =
  "min-h-cdt-tap w-full rounded-cdt-md border border-cdt-blue-100 p-cdt-2 text-cdt-base text-cdt-slate-900 placeholder:text-cdt-slate-600";

/**
 * Vista previa y confirmación de "Investigar esta sección" (F5-03A,
 * RF-104). Muestra el `context_hint` LITERAL que se enviaría — nunca lo
 * edita ni lo recalcula — y ofrece preguntas de plantilla según la sección
 * (ESC-01, `lib/document/sectionQuestions.js`). Sin LLM: la persona escribe
 * el tema, elige o redacta la pregunta y siempre puede editarla. Con la
 * sección vacía se envía solo la pregunta.
 *
 * Ningún `POST` ocurre mientras este modal está abierto: `onConfirm` es la
 * única vía hacia `useAgentRun().start`, y solo se invoca tras validar la
 * pregunta en el propio formulario. "Cancelar" (o Escape/cerrar) nunca la
 * invoca.
 */
export function SectionInvestigateModal({
  sectionId,
  sectionTitle,
  contextHint,
  contextSource = "section",
  initialSubject = null,
  onCancel,
  onConfirm,
}) {
  const questionId = useId();
  const topicRef = useRef(null);
  const placeRef = useRef(null);
  const questionRef = useRef(null);
  const [topic, setTopic] = useState(() => initialSubject?.topic || findTopicInText(contextHint.value));
  const [place, setPlace] = useState(() => initialSubject?.place || findPlaceInText(contextHint.value));
  const [question, setQuestion] = useState("");
  const [touched, setTouched] = useState(false);

  const { trimmed, tooShort, isValid } = validateQuestion(question);

  const { ready, questions } = suggestSectionQuestions(sectionId, { topic, place });
  const alternatives = placeAlternatives(place);
  const hasContext = contextHint.value.length > 0;

  function handlePickSuggestion(suggestion) {
    setQuestion(suggestion);
    questionRef.current?.focus();
  }

  function handlePickPlace(alternative) {
    // La pregunta ya elegida nombra el lugar ambiguo: se actualiza con él,
    // salvo que la persona la haya editado.
    const picked = questions.indexOf(question);
    if (picked >= 0) setQuestion(suggestSectionQuestions(sectionId, { topic, place: alternative }).questions[picked]);
    setPlace(alternative);
    placeRef.current?.focus();
  }

  function handleSubmit(event) {
    event.preventDefault();
    setTouched(true);
    if (!isValid) return;
    onConfirm(trimmed, { topic, place });
  }

  return (
    <Modal
      open
      onClose={onCancel}
      title={`Investigar esta sección: ${sectionTitle}`}
      initialFocusRef={topicRef}
      className="max-w-xl"
    >
      <form onSubmit={handleSubmit} className="flex flex-col gap-cdt-3" noValidate>
        <div className="grid gap-cdt-3 sm:grid-cols-2">
          <div>
            <label htmlFor={`${questionId}-topic`} className={LABEL_CLASS}>
              Tema
            </label>
            <input
              ref={topicRef}
              id={`${questionId}-topic`}
              type="text"
              value={topic}
              onChange={(event) => setTopic(event.target.value)}
              maxLength={SUBJECT_MAX_LENGTH}
              placeholder="Ej.: deserción escolar"
              className={FIELD_CLASS}
            />
          </div>
          <div>
            <label htmlFor={`${questionId}-place`} className={LABEL_CLASS}>
              Lugar <span className="font-cdt-normal text-cdt-slate-600">(opcional)</span>
            </label>
            <input
              ref={placeRef}
              id={`${questionId}-place`}
              type="text"
              value={place}
              onChange={(event) => setPlace(event.target.value)}
              maxLength={SUBJECT_MAX_LENGTH}
              placeholder="Ej.: Antioquia"
              className={FIELD_CLASS}
            />
          </div>
        </div>

        {/* Siempre montado: un lector de pantalla anuncia el aviso al aparecer. */}
        <div role="status" className={alternatives.length > 0 ? undefined : "sr-only"}>
          {alternatives.length > 0 ? (
            <p id={`${questionId}-alternatives`} className="text-cdt-sm text-cdt-slate-900">
              Hay varios lugares con ese nombre. Elige cuál para que la cifra no sea de otro.
            </p>
          ) : null}
        </div>
        {alternatives.length > 0 ? (
          <div role="group" aria-labelledby={`${questionId}-alternatives`} className="flex flex-wrap gap-cdt-2">
            {alternatives.map((alternative) => (
              <button
                key={alternative}
                type="button"
                onClick={() => handlePickPlace(alternative)}
                className="min-h-cdt-tap border border-cdt-blue-100 bg-cdt-white px-cdt-3 py-cdt-2 text-left text-cdt-sm text-cdt-blue-700 hover:bg-cdt-blue-50"
              >
                {alternative.startsWith("el departamento") ? alternative.replace("el d", "D") : alternative}
              </button>
            ))}
          </div>
        ) : null}

        <div role="group" aria-labelledby={`${questionId}-suggestions`}>
          <p id={`${questionId}-suggestions`} className={LABEL_CLASS}>
            Preguntas sugeridas
          </p>
          <p className="mb-cdt-2 text-cdt-xs text-cdt-slate-600">
            {ready
              ? "Elige una para usarla. Puedes cambiarla antes de investigar."
              : "Escribe el tema para completarlas, o redacta tu propia pregunta abajo."}
          </p>
          <ul className="flex flex-col gap-cdt-2">
            {questions.map((suggestion) => (
              <li key={suggestion}>
                {ready ? (
                  <button
                    type="button"
                    aria-pressed={question === suggestion}
                    onClick={() => handlePickSuggestion(suggestion)}
                    className="min-h-cdt-tap w-full break-words border border-cdt-blue-100 bg-cdt-white px-cdt-3 py-cdt-2 text-left text-cdt-sm text-cdt-blue-700 hover:bg-cdt-blue-50 aria-pressed:border-cdt-blue-700 aria-pressed:bg-cdt-blue-50"
                  >
                    {suggestion}
                  </button>
                ) : (
                  <p className="text-cdt-sm text-cdt-slate-600">{suggestion}</p>
                )}
              </li>
            ))}
          </ul>
        </div>

        <div>
          <label htmlFor={questionId} className="mb-cdt-1 block text-cdt-sm font-cdt-bold text-cdt-slate-900">
            Pregunta para investigar
          </label>
          <textarea
            ref={questionRef}
            id={questionId}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onBlur={() => setTouched(true)}
            maxLength={MAX_QUESTION_LENGTH}
            rows={3}
            required
            aria-describedby={`${questionId}-count`}
            aria-invalid={touched && !isValid ? "true" : undefined}
            className="w-full rounded-cdt-md border border-cdt-blue-100 p-cdt-2 text-cdt-base text-cdt-slate-900"
          />
          <p id={`${questionId}-count`} className="mt-cdt-1 text-cdt-xs text-cdt-slate-600">
            {trimmed.length}/{MAX_QUESTION_LENGTH} caracteres (mínimo {MIN_QUESTION_LENGTH})
          </p>
          {touched && tooShort ? (
            <p role="alert" className="text-cdt-xs text-cdt-error">
              La pregunta debe tener al menos {MIN_QUESTION_LENGTH} caracteres.
            </p>
          ) : null}
          {touched && trimmed.length === 0 ? (
            <p role="alert" className="text-cdt-xs text-cdt-error">
              La pregunta es obligatoria.
            </p>
          ) : null}
        </div>

        {hasContext ? (
          <div>
            <p id={`${questionId}-context-label`} className="mb-cdt-1 text-cdt-sm font-cdt-bold text-cdt-slate-900">
              {contextSource === "selection"
                ? "Contexto que se enviará (texto seleccionado en la sección)"
                : "Contexto que se enviará (texto literal de la sección)"}
            </p>
            <div
              role="region"
              aria-labelledby={`${questionId}-context-label`}
              className="max-h-40 overflow-y-auto whitespace-pre-wrap rounded-cdt-md border border-cdt-blue-100 bg-cdt-blue-50 p-cdt-2 text-cdt-sm text-cdt-slate-900"
            >
              {contextHint.value}
            </div>
            <p className="mt-cdt-1 text-cdt-xs text-cdt-slate-600">
              {contextHint.value.length}/{SECTION_CONTEXT_HINT_MAX_LENGTH} caracteres
            </p>
            {contextHint.truncated ? (
              <p role="status" className="mt-cdt-1 text-cdt-xs text-cdt-warning">
                El contexto de esta sección se acortó a {SECTION_CONTEXT_HINT_MAX_LENGTH} caracteres.
              </p>
            ) : null}
          </div>
        ) : (
          <p className="text-cdt-xs text-cdt-slate-600">
            Esta sección está vacía, así que se enviará solo la pregunta.
          </p>
        )}

        <div className="flex justify-end gap-cdt-2">
          <Button type="button" variant="secondary" onClick={onCancel}>
            Cancelar
          </Button>
          <Button type="submit" variant="primary">
            {hasContext ? "Investigar con este contexto" : "Investigar"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
