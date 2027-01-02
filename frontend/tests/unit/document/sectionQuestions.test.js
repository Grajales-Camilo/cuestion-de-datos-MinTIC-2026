import { describe, expect, it } from "vitest";
import {
  createTemplateDocument,
  MGA_TEMPLATE_ID,
  PLAN_DE_DESARROLLO_TEMPLATE_ID,
} from "../../../lib/document/documentModel";
import { validateQuestion } from "../../../lib/agent/questionValidation";
import { placeAlternatives } from "../../../lib/document/repeatedPlaces";
import { findPlaceInText, findTopicInText, suggestSectionQuestions } from "../../../lib/document/sectionQuestions";

describe("suggestSectionQuestions — ESC-01", () => {
  it("nombra el tema y el lugar dentro de la pregunta", () => {
    const { ready, questions } = suggestSectionQuestions("problematica", {
      topic: "  deserción   escolar ",
      place: "Sonsón",
    });
    expect(ready).toBe(true);
    expect(questions).toEqual([
      "¿Cuál es la cifra más reciente de deserción escolar en Sonsón?",
      "¿Cuáles son las cifras de deserción escolar por año en Sonsón?",
      "¿Qué departamentos registran las cifras más altas de deserción escolar?",
    ]);
  });

  it("sin tema no está lista; sin lugar omite el lugar", () => {
    expect(suggestSectionQuestions("problematica", { topic: " " }).ready).toBe(false);
    expect(suggestSectionQuestions("problematica", { topic: "homicidios" }).questions[0]).toBe(
      "¿Cuál es la cifra más reciente de homicidios?",
    );
  });

  it("toda sección de las plantillas recibe preguntas distintas y válidas para el contrato", () => {
    for (const templateId of [MGA_TEMPLATE_ID, PLAN_DE_DESARROLLO_TEMPLATE_ID]) {
      for (const { sectionId } of createTemplateDocument(templateId).sections) {
        const { questions } = suggestSectionQuestions(sectionId, { topic: "x".repeat(120), place: "y".repeat(120) });
        expect(questions.length, sectionId).toBeGreaterThanOrEqual(2);
        expect(new Set(questions).size).toBe(questions.length);
        expect(questions.every((question) => validateQuestion(question).isValid)).toBe(true);
      }
    }
  });
});

describe("findPlaceInText", () => {
  it.each([
    ["La deserción escolar en Sonsón aumentó.", "Sonsón"],
    ["Los homicidios en el Valle del Cauca bajaron.", "el Valle del Cauca"],
    ["En 2022, en San Andrés y Providencia hubo lluvias.", "San Andrés y Providencia"],
    ["El municipio de Salamina tiene tres colegios.", "Salamina"],
    ["En Salamina, Magdalena, la deserción escolar preocupa.", "Salamina, Magdalena"],
    ["En Salamina (Caldas) hay tres colegios; en Salamina faltan más.", "Salamina, Caldas"],
    ["En Colombia baja, pero en Sonsón sube.", "Sonsón"],
  ])("%s", (text, place) => expect(findPlaceInText(text)).toBe(place));

  it.each(["", "La cobertura en el municipio bajó.", "Aumentó en Caldas y bajó en Antioquia y en Sonsón."])(
    "sin un único lugar no propone nada: «%s»",
    (text) => expect(findPlaceInText(text)).toBe(""),
  );
});

describe("findTopicInText", () => {
  it.each([
    ["En Salamina, Magdalena, la deserción escolar preocupa.", "deserción escolar"],
    ["La DESERCION ESCOLAR crece.", "deserción escolar"],
    ["Suben los homicidios y el hurto.", ""],
    ["La situación es difícil.", ""],
  ])("%s", (text, topic) => expect(findTopicInText(text)).toBe(topic));
});

describe("placeAlternatives", () => {
  it("nombra el departamento cuando el municipio se repite", () => {
    expect(placeAlternatives(" salamina ")).toEqual(["Salamina, Caldas", "Salamina, Magdalena"]);
  });

  it("distingue el departamento de sus homónimos", () => {
    expect(placeAlternatives("Risaralda")).toEqual(["el departamento de Risaralda", "Risaralda, Caldas"]);
  });

  it.each(["", "Sonsón", "Bogotá", "Salamina, Caldas", "el departamento de Caldas"])(
    "no pregunta por «%s»",
    (place) => expect(placeAlternatives(place)).toEqual([]),
  );
});
