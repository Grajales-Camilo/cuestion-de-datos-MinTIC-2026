import { createRef } from "react";
import { act, render, screen, waitFor } from "@testing-library/react";
import { Editor } from "@tiptap/core";
import JSZip from "jszip";
import { afterEach, describe, expect, it } from "vitest";
import { DocumentEditor } from "../../../components/canvas/editor";
import { createTemplateDocument } from "../../../lib/document/documentModel";
import { buildChart, describeChart, renderChartSvg } from "../../../lib/document/evidenceChart";
import { validateEvidenceCitationDocumentJson } from "../../../lib/document/evidenceCitation";
import { availableInsertModes } from "../../../lib/document/evidenceSentence";
import { exportDocumentToDocx } from "../../../lib/document/exportDocx";
import { createDocumentEditorExtensions } from "../../../lib/document/schema.js";

// DOBLES SINTÉTICOS: no son datos reales ni una corrida capturada.
const SERIES = [
  ["2020", 10.5, "10,5"],
  ["2021", 21, "21"],
  ["2022", 5.25, "5,25"],
];

function claims(series = SERIES, axis = "Periodo") {
  return series.map(([label, raw, display], index) => ({
    claim_id: `c${index}`,
    evidence_id: "ev-1",
    label: "Tasa sintética",
    label_status: "verified",
    display_value: display,
    raw_value: raw,
    unit: null,
    source_hash: `sha256:c${index}`,
    presentation: {
      lead: `En ${label}, el promedio de «Tasa sintética» en Departamento Uno fue de `,
      indicator: "Tasa sintética (promedio)",
      conditions: [
        { label: "Departamento", value: "Departamento Uno" },
        { label: axis, value: label },
      ],
    },
  }));
}

function payload(mode = "chart", own = claims()) {
  const citation = {
    dataset_id: "abcd-1234",
    dataset_name: "DATASET_SINTETICO",
    publisher: "Entidad sintética",
    soql_query: "SELECT anno, avg(tasa) AS metric_avg_1 GROUP BY anno",
    executed_at: "2026-07-27T00:00:00Z",
    source_url: "https://www.datos.gov.co/resource/abcd-1234.json",
  };
  return {
    runId: "run-sintetico",
    mode,
    claims: own,
    evidence: {
      ...citation,
      evidence_id: "ev-1",
      citation,
      quality: { eligibility_status: "eligible", classification: "alta", score_total: 90, warnings_user: [] },
    },
  };
}

const editors = [];
function insert(mode, own) {
  const editor = new Editor({
    extensions: createDocumentEditorExtensions(),
    content: { type: "doc", content: [{ type: "paragraph" }] },
  });
  editors.push(editor);
  expect(editor.commands.insertEvidenceText(payload(mode, own))).toBe(true);
  return editor.getJSON();
}
const chartNode = (json) => json.content.find((node) => node.type === "evidenceTable");

afterEach(() => {
  while (editors.length > 0) editors.pop().destroy();
});

async function exportXml(content, options) {
  const doc = createTemplateDocument("mga");
  doc.executiveSummary = "Resumen de prueba.";
  doc.sections[0].content = content;
  const result = await exportDocumentToDocx(doc, options);
  expect(result.ok).toBe(true);
  const buffer = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(result.blob);
  });
  const zip = await JSZip.loadAsync(buffer);
  return { zip, body: await zip.file("word/document.xml").async("string") };
}

describe("gráfica de evidencia (RF-208, RF-503)", () => {
  it("se ofrece solo cuando las cifras forman una serie", () => {
    expect(availableInsertModes(claims(), "ev-1")).toEqual(["sentence", "sentence_table", "sentence_chart"]);
    const four = claims([...SERIES, ["2023", 7, "7"]]);
    expect(availableInsertModes(four, "ev-1")).toEqual(["table", "chart"]);
    expect(availableInsertModes(claims(SERIES.slice(0, 2)), "ev-1")).not.toContain("sentence_chart");
    const withoutRaw = claims().map((claim) => ({ ...claim, raw_value: null }));
    expect(availableInsertModes(withoutRaw, "ev-1")).not.toContain("sentence_chart");
    const twoAxes = claims();
    twoAxes[0].presentation.conditions[0].value = "Departamento Dos";
    expect(availableInsertModes(twoAxes, "ev-1")).not.toContain("sentence_chart");
    const repeated = claims([SERIES[0], SERIES[0], SERIES[1]]);
    expect(availableInsertModes(repeated, "ev-1")).not.toContain("sentence_chart");
  });

  it("escribe las cifras del backend y dibuja alturas proporcionales desde cero", () => {
    const { table, claims: own } = chartNode(insert("chart")).attrs;
    const chart = buildChart(table, own);
    expect(chart.caption).toBe("Tasa sintética (promedio), por periodo. Departamento: Departamento Uno");
    expect(describeChart(chart)).toContain("2020: 10,5; 2021: 21; 2022: 5,25.");
    const svg = new DOMParser().parseFromString(renderChartSvg(chart).markup, "image/svg+xml");
    const heights = [...svg.querySelectorAll("rect")].slice(1).map((bar) => Number(bar.getAttribute("height")));
    expect(heights).toEqual([110, 220, 55]);
    expect([...svg.querySelectorAll("text")].map((node) => node.textContent)).toEqual([
      "10,5", "2020", "21", "2021", "5,25", "2022",
    ]);
  });

  it("categorías con nombres largos, signos y valores negativos: barras horizontales válidas", () => {
    const own = claims(
      [["Municipio <uno> & compañía con un nombre larguísimo para una etiqueta", -4, "-4"], ["B", 8, "8"], ["C", 0, "0"]],
      "Municipio",
    );
    const attrs = chartNode(insert("chart", own)).attrs;
    const { markup } = renderChartSvg(buildChart(attrs.table, attrs.claims));
    const svg = new DOMParser().parseFromString(markup, "image/svg+xml");
    expect(svg.querySelector("parsererror")).toBeNull();
    const [, negative, positive, zero] = [...svg.querySelectorAll("rect")];
    const box = (bar) => ["x", "width"].map((name) => Number(bar.getAttribute(name)));
    expect(box(negative)[0] + box(negative)[1]).toBeCloseTo(box(positive)[0], 0);
    expect(box(positive)[1]).toBeCloseTo(box(negative)[1] * 2, 0);
    expect(box(zero)[1]).toBe(0);
  });

  it("rechaza una gráfica restaurada cuyo número o serie no respalda su cita", () => {
    const json = insert("sentence_chart");
    expect(validateEvidenceCitationDocumentJson(json)).toEqual({ ok: true });
    const wrongValue = structuredClone(json);
    chartNode(wrongValue).attrs.table.rows[0][3] = "99";
    expect(validateEvidenceCitationDocumentJson(wrongValue).ok).toBe(false);
    const wrongFlag = structuredClone(json);
    chartNode(wrongFlag).attrs.asChart = "sí";
    expect(validateEvidenceCitationDocumentJson(wrongFlag).ok).toBe(false);
  });

  it("una tabla guardada antes de existir la gráfica sigue siendo válida", () => {
    const json = insert("table");
    delete chartNode(json).attrs.asChart;
    expect(validateEvidenceCitationDocumentJson(json)).toEqual({ ok: true });
  });

  it("en el editor es una imagen con las cifras en su texto alternativo", async () => {
    const ref = createRef();
    render(<DocumentEditor ref={ref} />);
    await waitFor(() => expect(ref.current).not.toBeNull());
    act(() => {
      expect(ref.current.insertEvidenceCitation(payload())).toBe(true);
    });
    expect(await screen.findByRole("img", { name: /2020: 10,5; 2021: 21; 2022: 5,25/ })).toBeInTheDocument();
  });

  it("el Word lleva la imagen con título, nota al pie, fuente y texto alternativo", async () => {
    const rasterize = async () => new Uint8Array([137, 80, 78, 71]);
    const { zip, body } = await exportXml(insert("chart"), { rasterize });
    expect(Object.keys(zip.files).filter((name) => /^word\/media\/.+\.png$/.test(name))).toHaveLength(1);
    expect(body).toContain("Gráfica 1. Tasa sintética (promedio), por periodo");
    expect(body).toMatch(/descr="[^"]*2021: 21/);
    expect(body).toContain("Fuente: Entidad sintética.");
    expect(body).toContain("w:footnoteReference");
  });

  it("una gráfica de 30 barras cabe en una página del Word", async () => {
    const own = claims(Array.from({ length: 30 }, (_, n) => [`Lugar ${n}`, n + 1, String(n + 1)]), "Municipio");
    const { body } = await exportXml(insert("chart", own), { rasterize: async () => new Uint8Array([1]) });
    const [, cx, cy] = body.match(/<wp:extent cx="(\d+)" cy="(\d+)"/).map(Number);
    expect(cy / 9525).toBeLessThanOrEqual(721);
    expect(cx / cy).toBeCloseTo(640 / 1096, 2);
  });

  it("si la imagen falla, el Word conserva las cifras en una tabla", async () => {
    const rasterize = async () => {
      throw new Error("sin canvas");
    };
    const { body } = await exportXml(insert("chart"), { rasterize });
    expect(body).toContain("Tabla 1.");
    expect(body).toContain("10,5");
    expect(body).not.toContain("Gráfica 1");
  });
});
