/**
 * Nombres de lugar que DIVIPOLA repite: municipios homónimos y municipios que
 * se llaman como un departamento. Derivado de la copia de DIVIPOLA del
 * repositorio (`notebooks/fixtures/divipola_master.json`, 1.155 entradas,
 * exportada el 2026-07-09). `null` es el departamento del mismo nombre.
 */
const REPEATED_PLACES = [
  ["Albán", ["Cundinamarca", "Nariño"]],
  ["Albania", ["Caquetá", "La Guajira", "Santander"]],
  ["Arauca", [null, "Arauca"]],
  ["Argelia", ["Antioquia", "Cauca", "Valle del Cauca"]],
  ["Armenia", ["Antioquia", "Quindío"]],
  ["Balboa", ["Cauca", "Risaralda"]],
  ["Barbosa", ["Antioquia", "Santander"]],
  ["Belén", ["Boyacá", "Nariño"]],
  ["Betulia", ["Antioquia", "Santander"]],
  ["Bolívar", [null, "Cauca", "Santander", "Valle del Cauca"]],
  ["Boyacá", [null, "Boyacá"]],
  ["Briceño", ["Antioquia", "Boyacá"]],
  ["Buenavista", ["Boyacá", "Córdoba", "Quindío", "Sucre"]],
  ["Cabrera", ["Cundinamarca", "Santander"]],
  ["Calamar", ["Bolívar", "Guaviare"]],
  ["Caldas", [null, "Antioquia", "Boyacá"]],
  ["Candelaria", ["Atlántico", "Valle del Cauca"]],
  ["Chima", ["Córdoba", "Santander"]],
  ["Colón", ["Nariño", "Putumayo"]],
  ["Concepción", ["Antioquia", "Santander"]],
  ["Concordia", ["Antioquia", "Magdalena"]],
  ["Córdoba", [null, "Bolívar", "Nariño", "Quindío"]],
  ["El Peñón", ["Bolívar", "Cundinamarca", "Santander"]],
  ["El Tambo", ["Cauca", "Nariño"]],
  ["Florencia", ["Caquetá", "Cauca"]],
  ["Granada", ["Antioquia", "Cundinamarca", "Meta"]],
  ["Guadalupe", ["Antioquia", "Huila", "Santander"]],
  ["Guamal", ["Magdalena", "Meta"]],
  ["Jericó", ["Antioquia", "Boyacá"]],
  ["La Paz", ["Cesar", "Santander"]],
  ["La Unión", ["Antioquia", "Nariño", "Sucre", "Valle del Cauca"]],
  ["La Vega", ["Cauca", "Cundinamarca"]],
  ["La Victoria", ["Boyacá", "Valle del Cauca", "Amazonas"]],
  ["Miraflores", ["Boyacá", "Guaviare"]],
  ["Morales", ["Bolívar", "Cauca"]],
  ["Mosquera", ["Cundinamarca", "Nariño"]],
  ["Nariño", [null, "Antioquia", "Cundinamarca", "Nariño"]],
  ["Páez", ["Boyacá", "Cauca"]],
  ["Palestina", ["Caldas", "Huila"]],
  ["Providencia", ["Nariño", "San Andrés y Providencia"]],
  ["Puerto Colombia", ["Atlántico", "Guainía"]],
  ["Puerto Rico", ["Caquetá", "Meta"]],
  ["Puerto Santander", ["Norte de Santander", "Amazonas"]],
  ["Restrepo", ["Meta", "Valle del Cauca"]],
  ["Ricaurte", ["Cundinamarca", "Nariño"]],
  ["Rionegro", ["Antioquia", "Santander"]],
  ["Riosucio", ["Caldas", "Chocó"]],
  ["Risaralda", [null, "Caldas"]],
  ["Sabanalarga", ["Antioquia", "Atlántico", "Casanare"]],
  ["Salamina", ["Caldas", "Magdalena"]],
  ["San Andrés", ["Santander", "San Andrés y Providencia"]],
  ["San Bernardo", ["Cundinamarca", "Nariño"]],
  ["San Carlos", ["Antioquia", "Córdoba"]],
  ["San Cayetano", ["Cundinamarca", "Norte de Santander"]],
  ["San Francisco", ["Antioquia", "Cundinamarca", "Putumayo"]],
  ["San Luis", ["Antioquia", "Tolima"]],
  ["San Martín", ["Cesar", "Meta"]],
  ["San Miguel", ["Santander", "Putumayo"]],
  ["San Pablo", ["Bolívar", "Nariño"]],
  ["San Pedro", ["Sucre", "Valle del Cauca"]],
  ["Santa Bárbara", ["Antioquia", "Nariño", "Santander"]],
  ["Santa María", ["Boyacá", "Huila"]],
  ["Santa Rosa", ["Bolívar", "Cauca"]],
  ["Santiago", ["Norte de Santander", "Putumayo"]],
  ["Suárez", ["Cauca", "Tolima"]],
  ["Sucre", [null, "Cauca", "Santander", "Sucre"]],
  ["Toledo", ["Antioquia", "Norte de Santander"]],
  ["Valparaíso", ["Antioquia", "Caquetá"]],
  ["Venecia", ["Antioquia", "Cundinamarca"]],
  ["Villanueva", ["Bolívar", "La Guajira", "Santander", "Casanare"]],
];

export const DEPARTMENTS = Object.freeze([
  "Antioquia",
  "Atlántico",
  "Bolívar",
  "Boyacá",
  "Caldas",
  "Caquetá",
  "Cauca",
  "Cesar",
  "Córdoba",
  "Cundinamarca",
  "Chocó",
  "Huila",
  "La Guajira",
  "Magdalena",
  "Meta",
  "Nariño",
  "Norte de Santander",
  "Quindío",
  "Risaralda",
  "Santander",
  "Sucre",
  "Tolima",
  "Valle del Cauca",
  "Arauca",
  "Casanare",
  "Putumayo",
  "San Andrés y Providencia",
  "Amazonas",
  "Guainía",
  "Guaviare",
  "Vaupés",
  "Vichada",
]);

export function normalizePlace(text) {
  return String(text ?? "")
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/\s+/g, " ")
    .trim()
    .replace(/^(?:el )?municipio de /, "");
}

const BY_NAME = new Map(REPEATED_PLACES.map(([name, owners]) => [normalizePlace(name), { name, owners }]));

/**
 * Formas inequívocas de escribir un lugar repetido ("Salamina, Caldas").
 * Vacío si el nombre es único, desconocido o ya dice su departamento.
 */
export function placeAlternatives(place) {
  const found = BY_NAME.get(normalizePlace(place));
  if (!found) return [];
  return found.owners.map((owner) => (owner ? `${found.name}, ${owner}` : `el departamento de ${found.name}`));
}
