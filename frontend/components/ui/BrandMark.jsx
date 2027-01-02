/**
 * Logo de Cuestión de Datos: tres columnas de datos y el trazo del agente, el
 * mismo de la página de presentación. Es el archivo que usa también la
 * pestaña, así que hay un solo dibujo. Decorativo: el nombre va al lado.
 */
export function BrandMark() {
  // eslint-disable-next-line @next/next/no-img-element -- SVG local de 400 bytes
  return <img src="/images/favicon_io/icon.svg" alt="" width={40} height={40} className="shrink-0" />;
}
