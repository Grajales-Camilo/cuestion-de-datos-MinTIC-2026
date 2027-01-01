import { svgDataUrl } from "./evidenceChart.js";

const PIXEL_RATIO = 3;

/** Convierte el SVG en PNG dentro del navegador: Word no muestra SVG en todas
 * sus versiones. Nada sale del equipo. */
export async function rasterizeSvg({ markup, width, height }) {
  const image = new Image();
  image.src = svgDataUrl(markup);
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = width * PIXEL_RATIO;
  canvas.height = height * PIXEL_RATIO;
  const context = canvas.getContext("2d");
  context.scale(PIXEL_RATIO, PIXEL_RATIO);
  context.drawImage(image, 0, 0, width, height);
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("PNG_UNAVAILABLE");
  return new Uint8Array(await blob.arrayBuffer());
}
