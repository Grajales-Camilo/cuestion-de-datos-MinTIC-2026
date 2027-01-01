import { ReactNodeViewRenderer } from "@tiptap/react";
import { EvidenceFigureNodeBase, EvidenceTableNodeBase } from "../../../../lib/document/evidenceTextNodes.js";
import { EvidenceFigureNodeView } from "../EvidenceFigureNodeView.jsx";
import { EvidenceTableNodeView } from "../EvidenceTableNodeView.jsx";

/** Capa React de la cifra y la tabla: solo añade la vista. */
export const EvidenceFigureNode = EvidenceFigureNodeBase.extend({
  addNodeView() {
    return ReactNodeViewRenderer(EvidenceFigureNodeView, { as: "span" });
  },
});

export const EvidenceTableNode = EvidenceTableNodeBase.extend({
  addNodeView() {
    return ReactNodeViewRenderer(EvidenceTableNodeView);
  },
});
