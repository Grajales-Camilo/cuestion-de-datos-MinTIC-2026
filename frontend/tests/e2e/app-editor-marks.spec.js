import { expect, test } from "@playwright/test";
import { createFreeDocumentViaPicker } from "./helpers/templatePickerFlow.js";

/**
 * Activar una marca en la barra y escribir después con teclado real debe
 * aplicarla. Cubre en un navegador de verdad lo que jsdom no puede simular
 * (el clic de `user.type` no tiene geometría): ver las pruebas "la barra
 * aplica la marca ..." de `tests/unit/document/DocumentEditor.test.jsx`.
 */
for (const [label, tag] of [
  ["Negrita", "strong"],
  ["Cursiva", "em"],
]) {
  test(`la barra aplica ${label} al texto escrito después`, async ({ page }) => {
    await page.goto("/app");
    await createFreeDocumentViaPicker(page);

    const editor = page.getByRole("textbox", { name: /^Documento de trabajo/ }).first();
    await editor.click();
    await page.getByRole("button", { name: label, exact: true }).first().click();
    // Tiptap devuelve el foco en un `requestAnimationFrame` posterior al clic.
    await expect(editor).toBeFocused();
    await page.keyboard.type("Texto marcado");

    await expect(editor.locator(tag)).toHaveText("Texto marcado");
  });
}
