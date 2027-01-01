import { createRef } from "react";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Editor } from "@tiptap/core";
import JSZip from "jszip";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DocumentEditor } from "../../../components/canvas/editor";
import { EvidenceCard } from "../../../components/evidence/EvidenceCard";
import { createDocumentEditorExtensions } from "../../../lib/document/schema.js";
import { validateEvidenceCitationDocumentJson } from "../../../lib/document/evidenceCitation";
import { availableInsertModes } from "../../../lib/document/evidenceSentence";
import { describeReadiness } from "../../../lib/document/documentReadiness";
import { createTemplateDocument } from "../../../lib/document/documentModel";
import { exportDocumentToDocx } from "../../../lib/document/exportDocx";
import { extractSectionText } from "../../../lib/document/sectionContextHint";

// DOBLES SINTÉTICOS: no son datos reales ni una corrida capturada.
const LEAD = "En 2022, el promedio de «Tasa sintética» en Departamento Uno fue de ";

function claim(id, value, overrides = {}) {
  return {
    claim_id: id,
    evidence_id: "ev-1",
    label: "Tasa sintética",
    label_status: "verified",
    display_value: value,
    raw_value: 3.966,
    unit: null,
    source_hash: `sha256:${id}`,
    presentation: {
      lead: LEAD,
      indicator: "Tasa sintética (promedio)",
      conditions: [{ label: "Año", value: "2022" }],
    },
    ...overrides,
  };
}

function payload({ claims = [claim("c1", "3,97")], mode = "sentence", quality = "alta" } = {}) {
  const citation = {
    dataset_id: "abcd-1234",
    dataset_name: "DATASET_SINTETICO",
    publisher: "Entidad sintética",
    soql_query: "SELECT avg(tasa) AS metric_avg_1",
    executed_at: "2026-07-27T00:00:00Z",
    source_url: "https://www.datos.gov.co/resource/abcd-1234.json",
    data_updated_at: "2025-11-13T00:00:00Z",
  };
  return {
    runId: "run-sintetico",
    mode,
    claims,
    evidence: {
      ...citation,
      evidence_id: "ev-1",
      citation,
      data_cutoff_at: "2025-11-13T00:00:00Z",
      data_cutoff_basis: "data_updated_at_fallback",
      quality: { eligibility_status: "eligible", classification: quality, score_total: 90, warnings_user: [] },
    },
  };
}

const editors = [];
function createEditor(text) {
  const paragraph = text ? { type: "paragraph", content: [{ type: "text", text }] } : { type: "paragraph" };
  const editor = new Editor({
    extensions: createDocumentEditorExtensions(),
    content: { type: "doc", content: [paragraph] },
  });
  editors.push(editor);
  return editor;
}

afterEach(() => {
  while (editors.length > 0) editors.pop().destroy();
});

async function exportXml(content, options) {
  const doc = createTemplateDocument("mga");
  doc.executiveSummary = "Resumen de prueba.";
  doc.sections[0].content = content;
  const result = await exportDocumentToDocx(doc, options);
  expect(result.ok).toBe(true);
  const zip = await JSZip.loadAsync(
    await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(reader.error);
      reader.readAsArrayBuffer(result.blob);
    }),
  );
  const read = async (name) => (await zip.file(name)?.async("string")) ?? "";
  return { body: await read("word/document.xml"), notes: await read("word/footnotes.xml"), zip };
}

describe("evidencia insertada como texto (RF-103, RF-208)", () => {
  it("la frase sigue al párrafo que ya cerró una oración, con la cifra protegida", () => {
    const editor = createEditor("El problema persiste.");
    expect(editor.commands.insertEvidenceText(payload())).toBe(true);
    expect(editor.state.doc.childCount).toBe(1);
    expect(extractSectionText(editor.getJSON())).toContain(`El problema persiste. ${LEAD}3,97.`);
    const figure = editor.getJSON().content[0].content.find((node) => node.type === "evidenceFigure");
    expect(figure.attrs.claims).toHaveLength(1);
    expect(figure.attrs.claims[0]).toMatchObject({ displayValue: "3,97", rawValue: 3.966 });
  });

  it("no parte una frase a medias: abre un párrafo nuevo", () => {
    const editor = createEditor("Una idea sin terminar");
    expect(editor.commands.insertEvidenceText(payload())).toBe(true);
    expect(editor.state.doc.childCount).toBe(2);
    expect(editor.state.doc.child(0).textContent).toBe("Una idea sin terminar");
  });

  it("frase y tabla: la tabla va después del párrafo y conserva las cadenas del backend", () => {
    const editor = createEditor("Antes.");
    const claims = [claim("c1", "3,97"), claim("c2", "4,10")];
    expect(editor.commands.insertEvidenceText(payload({ claims, mode: "sentence_table" }))).toBe(true);
    const json = editor.getJSON();
    expect(json.content.map((node) => node.type).slice(0, 2)).toEqual(["paragraph", "evidenceTable"]);
    expect(json.content[1].attrs.table.rows.map((row) => row.at(-1))).toEqual(["3,97", "4,10"]);
    expect(validateEvidenceCitationDocumentJson(json)).toEqual({ ok: true });

    const tampered = structuredClone(json);
    tampered.content[1].attrs.table.rows[0][2] = "99";
    expect(validateEvidenceCitationDocumentJson(tampered).ok).toBe(false);
  });

  it("el año que ya dice la frase no impide insertarla ni aparece como cifra", () => {
    // Forma de la consulta real de Salamina: el año llega primero y sin redacción.
    const year = (value) => claim("c0", value, { presentation: null, raw_value: 2022 });
    const claims = [year("2022"), claim("c1", "4,22")];
    expect(availableInsertModes(claims, "ev-1")).toEqual(["sentence", "sentence_table"]);

    const editor = createEditor("Antes.");
    expect(editor.commands.insertEvidenceText(payload({ claims, mode: "sentence_table" }))).toBe(true);
    const json = editor.getJSON();
    expect(extractSectionText(json)).toContain(`Antes. ${LEAD}4,22.`);
    const { table, claims: cited } = json.content[1].attrs;
    expect(table.rows.map((row) => row.at(-1))).toEqual(["4,22"]);
    expect(cited.map((item) => item.claimId)).toEqual(["c1"]);
    expect(validateEvidenceCitationDocumentJson(json)).toEqual({ ok: true });

    // Otro año, o un conteo sin redacción, no se callan.
    expect(availableInsertModes([year("2021"), claims[1]], "ev-1")).toEqual(["card"]);
    expect(availableInsertModes([year("2.022"), claims[1]], "ev-1")).toEqual(["card"]);
  });

  it("sin redacción del backend no inserta nada ni deja cambios a medias", () => {
    const editor = createEditor("Antes.");
    const before = editor.getJSON();
    const claims = [claim("c1", "3,97", { presentation: null })];
    expect(editor.commands.insertEvidenceText(payload({ claims }))).toBe(false);
    expect(editor.commands.insertEvidenceText({ ...payload(), runId: null })).toBe(false);
    expect(editor.getJSON()).toEqual(before);
  });

  it("la tarjeta muestra la frase, deja elegir y envía el modo", async () => {
    const user = userEvent.setup();
    const onInsert = vi.fn();
    const { evidence, claims } = payload();
    render(<EvidenceCard evidence={evidence} claims={claims} presentationWarnings={[]} onInsertEvidence={onInsert} />);
    expect(screen.getByText("3,97", { selector: "strong" }).parentElement).toHaveTextContent(`${LEAD}3,97.`);
    await user.click(screen.getByRole("radio", { name: "La frase y una tabla" }));
    await user.click(screen.getByRole("button", { name: "Insertar en el documento" }));
    expect(onInsert).toHaveBeenCalledWith(expect.objectContaining({ mode: "sentence_table" }));
  });

  it("en el editor, pulsar la cifra muestra de dónde sale", async () => {
    const user = userEvent.setup();
    const ref = createRef();
    render(<DocumentEditor ref={ref} />);
    await screen.findByRole("textbox", { name: "Documento de trabajo" });
    await waitFor(() => expect(ref.current).not.toBeNull());
    act(() => {
      expect(ref.current.insertEvidenceCitation(payload({ mode: "sentence_table" }))).toBe(true);
    });
    await user.click(await screen.findByRole("button", { name: /3,97\. Ver de dónde sale/ }));
    const dialog = screen.getByRole("dialog", { name: "De dónde sale esta cifra" });
    expect(dialog).toHaveTextContent("Entidad sintética");
    expect(dialog).toHaveTextContent("Fecha de corte de los datos sin confirmar");
    expect(within(dialog).getByText("SELECT avg(tasa) AS metric_avg_1")).not.toBeVisible();
    expect(screen.getByRole("group", { name: /Tabla de evidencia/ })).toBeInTheDocument();
  });
});

describe("Word listo para entregar (RF-102, RF-103)", () => {
  it("lleva resumen, índice, página, tabla, nota breve y anexo, sin llamar corte a la fecha del portal", async () => {
    const editor = createEditor("Antes.");
    editor.commands.insertEvidenceText(payload({ mode: "sentence_table" }));
    const { body, notes, zip } = await exportXml(editor.getJSON());

    expect(body).toContain("Resumen ejecutivo");
    expect(body).toContain("Resumen de prueba.");
    expect(body).toContain("TOC ");
    expect(body).toContain("Tabla 1. Tasa sintética (promedio)");
    expect(body).toContain("Pendiente");
    expect(body).toContain("Anexo A. Fuentes y consultas");
    expect(body).toContain("sin redondear: 3,966");
    expect(body.match(/SELECT avg/g)).toHaveLength(1);
    expect(notes).toContain("Actualizado en el portal el 13 de noviembre de 2025; fecha de corte de los datos sin confirmar.");
    expect(notes).not.toMatch(/Datos con corte al|Corte de los datos/);
    const footers = await Promise.all(zip.file(/word\/footer\d+\.xml/).map((file) => file.async("string")));
    expect(footers.join("")).toContain("PAGE");
  });

  it("quitar índice y páginas nunca quita el anexo", async () => {
    const editor = createEditor();
    editor.commands.insertEvidenceText(payload());
    const { body, zip } = await exportXml(editor.getJSON(), { tableOfContents: false, pageNumbers: false });
    expect(body).not.toContain("TOC ");
    expect(zip.file(/word\/footer\d+\.xml/)).toHaveLength(0);
    expect(body).toContain("Anexo A. Fuentes y consultas");
  });

  it("la advertencia de evidencia no recomendada sobrevive en el texto, la nota y el anexo", async () => {
    const editor = createEditor();
    editor.commands.insertEvidenceText(payload({ quality: "no_recomendada" }));
    const { body, notes } = await exportXml(editor.getJSON());
    expect(body).toContain("(Advertencia: evidencia no recomendada)");
    expect(notes).toContain("no es recomendada");
  });

  it("cuenta secciones vacías y fuentes sin corte confirmado", () => {
    const editor = createEditor();
    editor.commands.insertEvidenceText(payload({ mode: "sentence_table" }));
    const doc = createTemplateDocument("mga");
    doc.sections[0].content = editor.getJSON();
    expect(describeReadiness(doc)).toEqual({ emptySections: doc.sections.length - 1, unconfirmedCutoffs: 1 });
  });
});
