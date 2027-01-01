import { useId, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileDown } from "lucide-react";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { describeReadiness } from "../../lib/document/documentReadiness.js";

const FIELD_CLASS =
  "w-full min-w-0 rounded-cdt-md border border-cdt-slate-600 bg-cdt-white px-cdt-3 py-cdt-2 text-cdt-base text-cdt-slate-900";

function pendingItems({ emptySections, unconfirmedCutoffs }) {
  const items = [];
  if (emptySections > 0) {
    items.push(
      emptySections === 1
        ? "1 sección sin contenido. En el Word dirá «Pendiente»."
        : `${emptySections} secciones sin contenido. En el Word dirán «Pendiente».`,
    );
  }
  if (unconfirmedCutoffs > 0) {
    items.push(
      unconfirmedCutoffs === 1
        ? "1 fuente sin fecha de corte confirmada. La nota al pie lo aclara."
        : `${unconfirmedCutoffs} fuentes sin fecha de corte confirmada. Las notas al pie lo aclaran.`,
    );
  }
  return items;
}

/** Último paso antes de descargar (RF-102): título, resumen y lo que falta.
 * Se monta al abrir, así que siempre parte del documento actual. */
export function ExportDocumentDialog({ documentModel, exporting, errorMessage, onClose, onDownload }) {
  const id = useId();
  const titleRef = useRef(null);
  const [title, setTitle] = useState(documentModel.title);
  const [summary, setSummary] = useState(documentModel.executiveSummary ?? "");
  const [tableOfContents, setTableOfContents] = useState(true);
  const [pageNumbers, setPageNumbers] = useState(true);
  const [titleMissing, setTitleMissing] = useState(false);
  const pending = useMemo(() => pendingItems(describeReadiness(documentModel)), [documentModel]);

  function handleSubmit(event) {
    event.preventDefault();
    if (title.trim() === "") {
      setTitleMissing(true);
      titleRef.current?.focus();
      return;
    }
    onDownload({ title: title.trim(), executiveSummary: summary.trim() }, { tableOfContents, pageNumbers });
  }

  return (
    <Modal
      open
      onClose={onClose}
      title="Preparar el documento para Word"
      initialFocusRef={titleRef}
      className="max-w-xl"
    >
      <form noValidate onSubmit={handleSubmit} className="flex flex-col gap-cdt-4">
        <div className="flex flex-col gap-cdt-1">
          <label htmlFor={`${id}-title`} className="text-cdt-sm font-cdt-bold text-cdt-slate-900">
            Título
          </label>
          <input
            ref={titleRef}
            id={`${id}-title`}
            type="text"
            value={title}
            aria-invalid={titleMissing || undefined}
            aria-describedby={titleMissing ? `${id}-title-error` : undefined}
            onChange={(event) => {
              setTitle(event.target.value);
              setTitleMissing(false);
            }}
            className={`min-h-cdt-tap ${FIELD_CLASS}`}
          />
          {titleMissing ? (
            <p id={`${id}-title-error`} role="alert" className="text-cdt-xs text-cdt-error">
              Escribe un título para el documento.
            </p>
          ) : null}
        </div>

        <div className="flex flex-col gap-cdt-1">
          <label htmlFor={`${id}-summary`} className="text-cdt-sm font-cdt-bold text-cdt-slate-900">
            Resumen ejecutivo (opcional)
          </label>
          <textarea
            id={`${id}-summary`}
            rows={4}
            value={summary}
            aria-describedby={`${id}-summary-help`}
            onChange={(event) => setSummary(event.target.value)}
            className={FIELD_CLASS}
          />
          <p id={`${id}-summary-help`} className="text-cdt-xs text-cdt-slate-600">
            Lo escribes tú. Si lo dejas vacío, no aparece en el Word.
          </p>
        </div>

        <fieldset className="flex flex-col">
          <legend className="text-cdt-sm font-cdt-bold text-cdt-slate-900">Incluir</legend>
          <label className="flex min-h-cdt-tap items-center gap-cdt-2 text-cdt-sm text-cdt-slate-900">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={tableOfContents}
              onChange={(event) => setTableOfContents(event.target.checked)}
            />
            Índice
          </label>
          <label className="flex min-h-cdt-tap items-center gap-cdt-2 text-cdt-sm text-cdt-slate-900">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={pageNumbers}
              onChange={(event) => setPageNumbers(event.target.checked)}
            />
            Números de página
          </label>
          {tableOfContents ? (
            <p className="text-cdt-xs text-cdt-slate-600">
              Al abrir el archivo, Word puede preguntar si quieres actualizar los campos. Responde «Sí» para ver las
              páginas en el índice.
            </p>
          ) : null}
        </fieldset>

        <section aria-labelledby={`${id}-pending`} className="rounded-cdt-lg bg-cdt-blue-50 p-cdt-4">
          <h3 id={`${id}-pending`} className="text-cdt-sm font-cdt-bold text-cdt-slate-900">
            Antes de entregar
          </h3>
          {pending.length > 0 ? (
            <ul className="mt-cdt-2 flex flex-col gap-cdt-2">
              {pending.map((item) => (
                <li key={item} className="flex items-start gap-cdt-2 text-cdt-sm text-cdt-slate-900">
                  <AlertTriangle
                    className="mt-0.5 h-4 w-4 shrink-0 text-cdt-warning"
                    aria-hidden="true"
                    focusable="false"
                  />
                  {item}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-cdt-2 flex items-start gap-cdt-2 text-cdt-sm text-cdt-slate-900">
              <CheckCircle2
                className="mt-0.5 h-4 w-4 shrink-0 text-cdt-success"
                aria-hidden="true"
                focusable="false"
              />
              Todas las secciones tienen contenido.
            </p>
          )}
        </section>

        {errorMessage ? (
          <p role="alert" className="text-cdt-sm text-cdt-error">
            {errorMessage}
          </p>
        ) : null}

        <div className="flex flex-col-reverse gap-cdt-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" variant="primary" loading={exporting}>
            <FileDown className="h-4 w-4" aria-hidden="true" focusable="false" />
            {exporting ? "Preparando documento…" : "Descargar Word"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
