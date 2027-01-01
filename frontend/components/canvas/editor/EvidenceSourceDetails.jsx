import { AlertTriangle, CalendarClock, ExternalLink, FileQuestion, Landmark } from "lucide-react";
import { Disclosure } from "../../ui/Disclosure";
import { formatSpanishDate, getSafeExternalUrl } from "../../../lib/evidence";
import { hasConfirmedCutoff } from "../../../lib/document/documentReadiness.js";

function dateLabel(value) {
  return formatSpanishDate(value) ?? "No disponible";
}

/** La fecha del portal nunca se rotula como corte de los datos. */
function cutoffRow(attrs) {
  if (hasConfirmedCutoff(attrs)) return { label: "Corte de los datos", value: dateLabel(attrs.dataCutoffAt) };
  return {
    label: "Actualización del portal",
    value: `${dateLabel(attrs.dataUpdatedAt)}. Fecha de corte de los datos sin confirmar.`,
  };
}

function MetadataRow({ icon: Icon, label, children }) {
  return (
    <div className="grid min-w-0 gap-cdt-1 sm:grid-cols-[10rem_minmax(0,1fr)] sm:gap-cdt-3">
      <dt className="flex items-start gap-cdt-2 text-cdt-xs font-cdt-bold text-cdt-slate-600">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" focusable="false" />
        {label}
      </dt>
      <dd className="min-w-0 break-words text-cdt-sm text-cdt-slate-900">{children}</dd>
    </div>
  );
}

export function NotRecommendedNotice() {
  return (
    <p className="flex items-start gap-cdt-2 rounded-cdt-md bg-cdt-white p-cdt-3 text-cdt-sm font-cdt-bold text-cdt-warning">
      <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" focusable="false" />
      Evidencia no recomendada: úsala con cautela.
    </p>
  );
}

/** Procedencia de una cita (RF-103), común a la ficha, la cifra y la tabla.
 * Solo usa la lista blanca persistida; nunca vuelca los atributos. */
export function EvidenceSourceDetails({ attrs }) {
  const safeSourceUrl = getSafeExternalUrl(attrs.sourceUrl);
  const cutoff = cutoffRow(attrs);
  return (
    <div className="flex min-w-0 flex-col gap-cdt-3">
      <dl className="flex min-w-0 flex-col gap-cdt-3">
        <MetadataRow icon={Landmark} label="Entidad publicadora">
          {attrs.publisher ?? "No disponible"}
        </MetadataRow>
        <MetadataRow icon={CalendarClock} label="Fecha de consulta">
          {dateLabel(attrs.executedAt)}
        </MetadataRow>
        <MetadataRow icon={CalendarClock} label={cutoff.label}>
          {cutoff.value}
        </MetadataRow>
      </dl>
      <Disclosure summary="Ver cómo se obtuvo">
        <dl>
          <MetadataRow icon={FileQuestion} label="Consulta de origen">
            <span className="whitespace-pre-wrap break-all">{attrs.soqlQuery ?? "No disponible"}</span>
          </MetadataRow>
        </dl>
      </Disclosure>
      {safeSourceUrl ? (
        <a
          href={safeSourceUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-cdt-tap w-fit max-w-full items-center gap-cdt-2 break-words text-cdt-sm font-cdt-bold text-cdt-blue-700 underline underline-offset-4"
        >
          Abrir fuente original
          <ExternalLink className="h-4 w-4 shrink-0" aria-hidden="true" focusable="false" />
        </a>
      ) : null}
    </div>
  );
}
