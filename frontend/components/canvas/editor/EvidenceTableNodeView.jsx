import { useState } from "react";
import { NodeViewWrapper } from "@tiptap/react";
import { Info } from "lucide-react";
import { Button } from "../../ui/Button";
import { Modal } from "../../ui/Modal";
import { Table } from "../../ui/Table";
import { formatSpanishDate } from "../../../lib/evidence";
import { EvidenceSourceDetails, NotRecommendedNotice } from "./EvidenceSourceDetails";

/** Tabla de cifras ya presentadas por el backend; no se edita ni recalcula. */
export function EvidenceTableNodeView({ node, selected }) {
  const [open, setOpen] = useState(false);
  const { table, ...attrs } = node.attrs ?? {};
  if (!table) return <NodeViewWrapper />;
  const isNotRecommended = attrs.qualityClassification === "no_recomendada";
  const consulted = formatSpanishDate(attrs.executedAt);

  return (
    <NodeViewWrapper
      as="div"
      role="group"
      aria-label={`Tabla de evidencia: ${table.title}`}
      data-evidence-table="true"
      contentEditable={false}
      className={[
        "my-cdt-4 flex min-w-0 max-w-full flex-col gap-cdt-2 rounded-cdt-md border p-cdt-3",
        selected ? "border-cdt-blue-500" : "border-cdt-blue-100",
      ].join(" ")}
    >
      {isNotRecommended ? <NotRecommendedNotice /> : null}
      <Table
        caption={table.title}
        columns={table.columns.map((header, index) => ({ key: String(index), header }))}
        rows={table.rows}
      />
      <div className="flex flex-wrap items-center justify-between gap-cdt-2">
        <span className="min-w-0 break-words text-cdt-xs text-cdt-slate-600">
          Fuente: {attrs.publisher}
          {consulted ? `. Consultado el ${consulted}` : ""}.
        </span>
        <Button type="button" variant="quiet" onClick={() => setOpen(true)}>
          <Info className="h-4 w-4" aria-hidden="true" focusable="false" />
          Ver de dónde sale
        </Button>
      </div>
      <Modal open={open} onClose={() => setOpen(false)} title="De dónde sale esta tabla" className="max-w-lg">
        <div className="flex flex-col gap-cdt-4">
          <p className="break-words text-cdt-sm text-cdt-slate-900">{attrs.datasetName ?? "Dataset sin nombre"}</p>
          <EvidenceSourceDetails attrs={attrs} />
        </div>
      </Modal>
    </NodeViewWrapper>
  );
}

export default EvidenceTableNodeView;
