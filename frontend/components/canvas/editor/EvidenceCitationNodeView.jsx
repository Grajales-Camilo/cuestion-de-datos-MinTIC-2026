import { NodeViewWrapper } from "@tiptap/react";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  FileQuestion,
  ShieldCheck,
} from "lucide-react";
import { EvidenceSourceDetails, NotRecommendedNotice } from "./EvidenceSourceDetails";

const QUALITY_LABELS = Object.freeze({
  alta: "Calidad alta",
  media: "Calidad media",
  baja: "Calidad baja",
  no_recomendada: "Evidencia no recomendada",
});

const QUALITY_PRESENTATION = Object.freeze({
  alta: {
    className: "bg-cdt-success text-cdt-white",
    icon: ShieldCheck,
  },
  media: {
    className: "bg-cdt-warning text-cdt-white",
    icon: AlertTriangle,
  },
  baja: {
    className: "bg-cdt-warning text-cdt-white",
    icon: AlertTriangle,
  },
  no_recomendada: {
    className: "bg-cdt-warning text-cdt-white",
    icon: AlertTriangle,
  },
});

/**
 * Vista React del nodo atómico `evidenceCitation` (T-504, RF-103/RF-404).
 * Renderiza solo la lista blanca persistida por F5-01. Nunca refleja el
 * objeto de atributos como JSON ni como atributos `data-*`.
 */
export function EvidenceCitationNodeView({ node, selected }) {
  const attrs = node.attrs ?? {};
  const claims = Array.isArray(attrs.claims) ? attrs.claims : [];
  // La clasificación persistida basta para mostrar la advertencia. El
  // validador contractual exige además `warningRequired: true`, pero la vista
  // falla hacia el lado seguro incluso si recibe un nodo aislado mal formado.
  const isNotRecommended = attrs.qualityClassification === "no_recomendada";
  const qualityPresentation = QUALITY_PRESENTATION[attrs.qualityClassification] ?? {
    className: "bg-cdt-blue-900 text-cdt-white",
    icon: FileQuestion,
  };
  const QualityIcon = qualityPresentation.icon;
  const qualityLabel =
    QUALITY_LABELS[attrs.qualityClassification] ?? "Calidad no clasificada";

  return (
    <NodeViewWrapper
      as="aside"
      role="group"
      aria-label={`Cita de evidencia: ${attrs.datasetName ?? "dataset sin nombre"}`}
      data-evidence-citation="true"
      contentEditable={false}
      className={[
        "my-cdt-5 min-w-0 max-w-full rounded-cdt-lg border bg-cdt-blue-50 p-cdt-4",
        selected ? "border-cdt-blue-500" : "border-cdt-blue-100",
      ].join(" ")}
    >
      <div className="flex min-w-0 flex-col gap-cdt-4">
        <div className="flex min-w-0 flex-wrap items-start justify-between gap-cdt-3">
          <div className="min-w-0">
            <p className="flex items-center gap-cdt-2 text-cdt-xs font-cdt-bold text-cdt-blue-900">
              <Database className="h-4 w-4 shrink-0" aria-hidden="true" focusable="false" />
              Cita de evidencia
            </p>
            <p className="mt-cdt-1 break-words text-cdt-base font-cdt-bold text-cdt-slate-900">
              {attrs.datasetName ?? "Dataset sin nombre"}
            </p>
          </div>
          <span
            className={[
              "inline-flex items-center gap-cdt-2 rounded-cdt-full px-cdt-3 py-cdt-1 text-cdt-xs font-cdt-bold",
              qualityPresentation.className,
            ].join(" ")}
          >
            <QualityIcon className="h-4 w-4" aria-hidden="true" focusable="false" />
            {qualityLabel}
          </span>
        </div>

        {isNotRecommended ? <NotRecommendedNotice /> : null}

        <div className="min-w-0">
          <h3 className="flex items-center gap-cdt-2 text-cdt-sm font-cdt-bold text-cdt-blue-900">
            <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" focusable="false" />
            Cifras
          </h3>
          {claims.length > 0 ? (
            <ul className="mt-cdt-2 flex min-w-0 flex-col gap-cdt-2">
              {claims.map((claim) => (
                <li
                  key={claim.claimId}
                  className="min-w-0 break-words rounded-cdt-md bg-cdt-white p-cdt-3 text-cdt-sm text-cdt-slate-900"
                >
                  <span className="font-cdt-bold">{claim.label ?? "Etiqueta no confirmada"}:</span>{" "}
                  {claim.displayValue}
                  {claim.unit ? ` ${claim.unit}` : ""}
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-cdt-2 text-cdt-sm text-cdt-slate-600">No hay cifras asociadas.</p>
          )}
        </div>

        <EvidenceSourceDetails attrs={attrs} />
      </div>
    </NodeViewWrapper>
  );
}

export default EvidenceCitationNodeView;
