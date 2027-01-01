import { useState } from "react";
import { NodeViewWrapper } from "@tiptap/react";
import { AlertTriangle } from "lucide-react";
import { Modal } from "../../ui/Modal";
import { EvidenceSourceDetails, NotRecommendedNotice } from "./EvidenceSourceDetails";

/** Cifra dentro de una frase: se lee como texto y al pulsarla muestra de
 * dónde sale. El valor no se puede editar (Art. I). */
export function EvidenceFigureNodeView({ node, selected }) {
  const [open, setOpen] = useState(false);
  const attrs = node.attrs ?? {};
  const value = attrs.claims?.[0]?.displayValue ?? "";
  const isNotRecommended = attrs.qualityClassification === "no_recomendada";

  return (
    <NodeViewWrapper as="span" data-evidence-figure="true" contentEditable={false}>
      <button
        type="button"
        aria-haspopup="dialog"
        aria-label={`${value}${isNotRecommended ? ", evidencia no recomendada" : ""}. Ver de dónde sale`}
        onClick={() => setOpen(true)}
        className={[
          "inline cursor-pointer rounded-cdt-sm px-0.5 font-cdt-bold text-cdt-blue-900 underline decoration-dotted underline-offset-4 hover:bg-cdt-blue-100",
          selected ? "bg-cdt-blue-100" : "bg-cdt-blue-50",
        ].join(" ")}
      >
        {value}
        {isNotRecommended ? (
          <AlertTriangle className="ml-0.5 inline h-4 w-4 text-cdt-warning" aria-hidden="true" focusable="false" />
        ) : null}
      </button>
      <Modal open={open} onClose={() => setOpen(false)} title="De dónde sale esta cifra" className="max-w-lg">
        <div className="flex flex-col gap-cdt-4">
          <div className="min-w-0">
            <p className="text-cdt-title font-cdt-bold text-cdt-blue-900">{value}</p>
            <p className="break-words text-cdt-sm text-cdt-slate-900">{attrs.datasetName ?? "Dataset sin nombre"}</p>
          </div>
          {isNotRecommended ? <NotRecommendedNotice /> : null}
          <EvidenceSourceDetails attrs={attrs} />
        </div>
      </Modal>
    </NodeViewWrapper>
  );
}

export default EvidenceFigureNodeView;
