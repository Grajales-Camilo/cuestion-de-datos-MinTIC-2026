import { useId, useMemo, useRef, useState } from "react";
import { AlertTriangle, FileInput } from "lucide-react";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { INSERT_MODES, availableInsertModes } from "../../lib/document/evidenceSentence.js";

const MODE_LABELS = {
  [INSERT_MODES.SENTENCE]: "Solo la frase",
  [INSERT_MODES.SENTENCE_TABLE]: "La frase y una tabla",
  [INSERT_MODES.SENTENCE_CHART]: "La frase y una gráfica",
  [INSERT_MODES.TABLE]: "Una tabla",
  [INSERT_MODES.CHART]: "Una gráfica",
};

function userWarnings(evidence) {
  const warnings = evidence?.quality?.warnings_user;
  if (!Array.isArray(warnings)) return [];
  return warnings.filter((warning) => typeof warning === "string" && warning.trim() !== "");
}

/**
 * Única acción visual de inserción desde `EvidenceCard`. Para RF-404, una
 * evidencia `no_recomendada` abre confirmación y no llama al callback antes
 * del segundo clic explícito.
 */
export function InsertEvidenceButton({ evidence, claims, onInsertEvidence }) {
  const [confirmationOpen, setConfirmationOpen] = useState(false);
  const [inserting, setInserting] = useState(false);
  const cancelButtonRef = useRef(null);
  const groupName = useId();
  const modes = useMemo(() => availableInsertModes(claims, evidence?.evidence_id), [claims, evidence?.evidence_id]);
  const [selectedMode, setSelectedMode] = useState(null);
  const mode = modes.includes(selectedMode) ? selectedMode : modes[0];

  if (typeof onInsertEvidence !== "function") return null;

  const requiresWarning = evidence?.quality?.classification === "no_recomendada";
  const warnings = userWarnings(evidence);

  async function insert() {
    setInserting(true);
    try {
      await onInsertEvidence({ evidence, claims, mode });
    } finally {
      setInserting(false);
      setConfirmationOpen(false);
    }
  }

  function handlePrimaryAction() {
    if (requiresWarning) {
      setConfirmationOpen(true);
      return;
    }
    void insert();
  }

  return (
    <>
      {modes.length > 1 ? (
        <fieldset className="w-full">
          <legend className="text-cdt-sm font-cdt-bold text-cdt-slate-900">Agregar al documento</legend>
          <div className="flex flex-wrap gap-x-cdt-5">
            {modes.map((option) => (
              <label
                key={option}
                className="flex min-h-cdt-tap items-center gap-cdt-2 text-cdt-sm text-cdt-slate-900"
              >
                <input
                  type="radio"
                  name={groupName}
                  className="h-4 w-4"
                  checked={mode === option}
                  onChange={() => setSelectedMode(option)}
                />
                {MODE_LABELS[option]}
              </label>
            ))}
          </div>
        </fieldset>
      ) : null}
      <Button variant="primary" onClick={handlePrimaryAction} loading={inserting}>
        <FileInput className="h-4 w-4" aria-hidden="true" focusable="false" />
        Insertar en el documento
      </Button>

      <Modal
        open={confirmationOpen}
        onClose={() => setConfirmationOpen(false)}
        title="Insertar evidencia no recomendada"
        initialFocusRef={cancelButtonRef}
      >
        <div className="flex flex-col gap-cdt-4">
          <p className="flex items-start gap-cdt-3 text-cdt-sm text-cdt-slate-900">
            <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-cdt-warning" aria-hidden="true" focusable="false" />
            Esta evidencia puede usarse, pero requiere cautela. La advertencia quedará visible dentro del documento.
          </p>
          {warnings.length > 0 ? (
            <ul className="list-disc space-y-cdt-2 pl-cdt-6 text-cdt-sm text-cdt-slate-600">
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          ) : null}
          <div className="flex flex-col-reverse gap-cdt-2 sm:flex-row sm:justify-end">
            <Button
              ref={cancelButtonRef}
              variant="secondary"
              onClick={() => setConfirmationOpen(false)}
              disabled={inserting}
            >
              Cancelar
            </Button>
            <Button variant="primary" onClick={() => void insert()} loading={inserting}>
              Insertar con advertencia
            </Button>
          </div>
        </div>
      </Modal>
    </>
  );
}
