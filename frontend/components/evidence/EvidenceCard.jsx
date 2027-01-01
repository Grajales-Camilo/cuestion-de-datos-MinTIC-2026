import { Fragment } from "react";
import { Card, CardHeader, CardBody, CardFooter } from "../ui/Card";
import { QualityBadge } from "./QualityBadge";
import { EvidenceNarrative } from "./EvidenceNarrative";
import { ClaimList } from "./ClaimList";
import { PresentationWarnings } from "./PresentationWarnings";
import { EvidenceTable } from "./EvidenceTable";
import { EvidenceChart } from "./EvidenceChart";
import { QualityDetails } from "./QualityDetails";
import { CitationBlock } from "./CitationBlock";
import { DownloadCsvButton } from "./DownloadCsvButton";
import { CopyCitationButton } from "./CopyCitationButton";
import { InsertEvidenceButton } from "./InsertEvidenceButton";
import { Disclosure } from "../ui/Disclosure";
import { buildSentences } from "../../lib/document/evidenceSentence.js";
import { buildQualityViewModel, describeCutoff, isEligibleEvidence } from "../../lib/evidence";

function claimsForEvidence(claims, evidenceId) {
  if (!Array.isArray(claims) || !evidenceId) return [];
  return claims.filter((claim) => claim?.evidence_id === evidenceId);
}

// Un aviso puede referirse a una cifra (`claim_id`) o a la evidencia entera
// (`evidence_id`, sin claim), p. ej. cuando responde otra fuente.
function warningsForEvidence(warnings, claimIds, evidenceId) {
  if (!Array.isArray(warnings)) return [];
  return warnings.filter(
    (warning) =>
      claimIds.has(warning?.claim_id) ||
      (!warning?.claim_id && Boolean(evidenceId) && warning?.evidence_id === evidenceId),
  );
}

/**
 * Tarjeta de evidencia (`implementation-plan.md` §8.2). Orden estable: 1)
 * dataset/publicador/QualityBadge, 2) narrativa, 3) claims, 4) advertencias
 * de presentación, 5) tabla, 5b) gráfica (RF-503, solo si aplica), 6)
 * detalle de calidad, 7) cita, 8) acciones. Recibe la evidencia completa y
 * SOLO los claims/advertencias que le corresponden por
 * `evidence_id`/`claim_id` — nunca la lista completa de la corrida. Sin
 * evidencia válida O sin elegibilidad confirmada (`isEligibleEvidence`,
 * fail-closed, F4-02-R1), no renderiza nada (nunca una tarjeta vacía, nunca
 * dataset/filas/claims/cita bloqueados en el DOM).
 *
 * Si el backend envió la frase redactada (`claims[].presentation`), la frase
 * encabeza la tarjeta y el detalle técnico queda en "Ver cómo se obtuvo".
 */
export function EvidenceCard({ evidence, claims, presentationWarnings, onInsertEvidence }) {
  if (!evidence || typeof evidence !== "object") return null;
  if (!isEligibleEvidence(evidence)) return null;

  const ownClaims = claimsForEvidence(claims, evidence.evidence_id);
  const ownClaimIds = new Set(ownClaims.map((claim) => claim?.claim_id).filter(Boolean));
  const ownWarnings = warningsForEvidence(presentationWarnings, ownClaimIds, evidence.evidence_id);
  const viewModel = buildQualityViewModel(evidence);
  const sentences = buildSentences(ownClaims, evidence.evidence_id);

  return (
    <Card
      as="section"
      aria-label={`Evidencia: ${evidence.dataset_name ?? "dataset sin nombre"}`}
      className="flex flex-col"
    >
      <CardHeader className="flex flex-wrap items-center justify-between gap-cdt-2">
        <div className="flex min-w-0 flex-col">
          <span className="break-words text-cdt-base font-cdt-bold text-cdt-slate-900">
            {evidence.dataset_name ?? "Dataset sin nombre"}
          </span>
          <span className="text-cdt-xs text-cdt-slate-600">{evidence.publisher ?? "Publicador no disponible"}</span>
        </div>
        <QualityBadge classification={viewModel.classification} />
      </CardHeader>
      <CardBody className="flex flex-col gap-cdt-4">
        {sentences.length > 0 ? (
          <>
            <p className="break-words text-cdt-base text-cdt-slate-900">
              {sentences.map(({ claim, lead, value }, index) => (
                <Fragment key={claim.claim_id ?? index}>
                  {index > 0 ? " " : ""}
                  {lead}
                  <strong className="font-cdt-bold text-cdt-blue-900">{value}</strong>.
                </Fragment>
              ))}
            </p>
            <PresentationWarnings warnings={ownWarnings} />
            <EvidenceChart evidence={evidence} claims={ownClaims} />
            <p className="text-cdt-xs text-cdt-slate-600">{describeCutoff(evidence)}</p>
            <Disclosure summary="Ver cómo se obtuvo">
              <div className="mt-cdt-2 flex flex-col gap-cdt-4">
                <ClaimList claims={ownClaims} />
                <EvidenceTable evidence={evidence} claims={ownClaims} />
                <QualityDetails evidence={evidence} />
                <CitationBlock evidence={evidence} />
              </div>
            </Disclosure>
          </>
        ) : (
          <>
            <EvidenceNarrative narrative={evidence.narrative} claims={ownClaims} />
            <ClaimList claims={ownClaims} />
            <PresentationWarnings warnings={ownWarnings} />
            <EvidenceTable evidence={evidence} claims={ownClaims} />
            <EvidenceChart evidence={evidence} claims={ownClaims} />
            <QualityDetails evidence={evidence} />
            <CitationBlock evidence={evidence} />
          </>
        )}
      </CardBody>
      <CardFooter className="flex flex-wrap gap-cdt-2">
        <InsertEvidenceButton
          evidence={evidence}
          claims={claims}
          onInsertEvidence={onInsertEvidence}
        />
        <DownloadCsvButton evidence={evidence} claims={ownClaims} />
        <CopyCitationButton evidence={evidence} />
      </CardFooter>
    </Card>
  );
}
