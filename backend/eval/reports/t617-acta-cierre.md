# T-617 — Acta de cierre

**Estado: T-617 cerrada.** Juan Camilo Grajales aprobó el cierre el 1 de enero de
2027, con los límites que recoge esta acta. `deterministic` queda certificado como
runtime predeterminado y se autoriza el canary de T-701. El despliegue a producción
requiere su propia autorización.

## Resumen

La versión candidata supera `golden-v3`, la suite de la puerta: 33 de 40 en
promedio de tres corridas, con un mínimo exigido de 32. Con la calificación
estricta de `golden-v2`, el promedio es 29. Rechazó los 10 casos negativos en las
tres corridas, sin fabricaciones ni cifras huérfanas.

La versión medida ya está en `v2` (PR 46, 47 y 51), junto con los reportes (PR 54).
Las cifras de «Corridas de cierre» se cotejaron con los reportes y coinciden, y sus
SHA-256 también. Las pruebas de integración y el estado de la base son los que
informó quien midió.

## Versión medida

- Commit local `b7934fc`: PR 46 (`27891d8`), PR 47 (`d556065`) y PR 51
  (`d06f393`), sobre una `v2` que ya incluía el PR 49.
- Árbol de `backend/`: `990da91d43bf3af6b07bface6d47cb78aaa12337`. Se reprodujo
  el mismo árbol al unir esos tres commits por separado.
- `gemini-3.5-flash-lite`, semilla 601000, hechos textuales activos y 122 fuentes
  habilitadas en la base local.
- El PR 50 entró en `v2` mientras se medía. Por él, `backend/` cambia respecto de
  lo medido en `pii_patterns.yaml` y su prueba: bloquea `65ge-hi8s` y
  `ktzy-x8mu`. En la base medida no estaban bloqueadas, sino en
  `diagnostic_only`, así que tampoco eran consultables en ninguna corrida.
- Durante las corridas, `catalog_datasets` no cambió. `catalog_columns` sí, algo
  compatible con los valores de ejemplo que guarda el propio agente; no se comparó
  columna por columna.

## Corridas de cierre

| Suite | Corrida | Positivos | Estricta | Negativos | Veredicto |
|---|---|---|---|---|---|
| `golden-v3` | `2e4b120e` | 32/40 | 28/40 | 10/10 | PASS |
| `golden-v3` | `2c216e72` | 34/40 | 30/40 | 10/10 | PASS |
| `golden-v3` | `a1bd81e1` | 33/40 | 29/40 | 10/10 | PASS |
| **Promedio `golden-v3`** | | **33,0** | **29,0** | | **PASS** |
| `golden-v1` | `beb62caf` | 19/40 | — | 10/10 | **FAIL** |
| Smoke de 10, con `golden-v1` | `8ac29c64` | 4/8 | — | 2/2 | **FAIL** |
| Smoke de 10, con `golden-v3` | `8ac29c64`, recalificada | 7/8 | 5/8 | 2/2 | PASS |

- **Promedio de tres.** La primera corrida dio 32, el mínimo exacto. Juan Camilo
  aprobó dos más y fijó, antes de correrlas, que contarían las tres y que el
  promedio debía ser 32 o más.
- **Smoke.** Con `golden-v1` falla por `pilot-002` y `pilot-005`. Esa suite espera
  66.723 y 764/719; `datos.gov.co` publica hoy 67.926 y 746/716, que es lo que
  respondió el agente. Juan Camilo decidió el 1 de enero de 2027 juzgar el smoke
  con `golden-v3`. El FAIL original se conserva.
- **`pilot-005` en el smoke.** El smoke hizo las preguntas de `golden-v1` y se
  recalificó con las referencias de `golden-v3`. Así, los cuatro casos sólidos
  pasan. Pero `pilot-005`, uno de ellos, falla en las tres corridas completas, que
  hacen la pregunta de `golden-v3`: ahí termina sin evidencia y no da cifras.
  Con esas preguntas, los mismos 10 casos darían 7/8 y 2/2, pero con un caso sólido
  fallido, y el smoke no pasaría.
- **`golden-v1`.** No pasa. §4.4 no le fija un mínimo en la puerta: es una
  regresión histórica. En `pilot-017` la latencia quedó falseada porque el equipo
  se suspendió. Esas respuestas, recalificadas con `golden-v3`, dan 18 de 40; no es
  comparable con las tres corridas de arriba, porque `golden-v1` hace otras
  preguntas.

## Condiciones de `pruebas.md` §4.4

| Condición | Evidencia | Estado |
|---|---|---|
| Unitarias y no integración verdes | 1.450 pruebas pasan en el candidato | Cumple |
| Aceptación determinista e integraciones compartidas | Determinista 21/21; Socrata en vivo 2/2; otras 70 en Windows, y en Linux las que escriben en el catálogo | Cumple, con las notas de abajo |
| Negativos 100 % | 10/10 en las tres corridas | Cumple |
| `golden-v3` ≥ 80 % con aprobación normativa | Promedio 33,0 de 40; estricta, 29,0 | Cumple; aprobado el 1 de enero de 2027 |
| Cero fabricaciones y cero cifras huérfanas | 0 y 0 en las tres | Cumple |
| Persistencia, cancelación, durabilidad y terminal único | Pruebas de integración, incluida la interrupción real del proceso en Linux | Cumple, con las notas de abajo |
| Latencia y costo (RNF-001, RNF-009) | Peor p95: simple 7,0 s, multipaso 18,7 s; 0,005 USD por respuesta | Cumple |
| `legacy_agent_acceptance` verde y rollback probado | 7/7. El cambio de runtime en el servidor se prueba en T-701 | Cumple lo que corresponde a T-617 |

Notas sobre las pruebas:

- `test_t300_durability` falla en Windows tal como está escrita, porque uvicorn usa
  `ProactorEventLoop`; ya fallaba en `e1514a5`. Pasa en Windows con
  `SelectorEventLoop` y pasa en Linux con un lanzador temporal en la ruta
  `.venv/Scripts/python.exe`, que la prueba trae fija.
- `test_ingest_catalog_live_discovery` pasó en una base desechable.
- `test_catalog_search_rnf010` no se ejecutó en el candidato: usa Gemini.

## Comparación con versiones anteriores

| Versión | `golden-v3` | Estricta | Corridas |
|---|---|---|---|
| PR 45 (`e1514a5`) | 34/40 | 30/40 | 1 |
| Candidata | 33,0/40 | 29,0/40 | 3 |

No son directamente comparables: la base tenía 43 fuentes habilitadas entonces y
122 ahora.

Frente a la línea base de T-610 (`deterministic-development-baseline.md`), que
usó `golden-v1` y `gemini-2.5-flash`, los casos correctos pasan de 25 a 29 de 50
(19 positivos y 10 negativos). El modelo y los datos publicados también cambiaron,
así que la mejora no se atribuye solo al código.

Con preguntas nuevas (`reserva-v3`, tres corridas por versión), el PR 46 pasa de
89 a 94 aciertos de 120, una diferencia no concluyente. Las respuestas equivocadas
sin aviso bajan de 7 a 1. En cambio, los rechazos correctos bajan de 9 a 7 de 15:
una de las dos pérdidas fue un error `INTERNAL`, ya corregido, y la otra un tiempo
agotado de Socrata. Dos preguntas que debían rechazarse casi nunca se rechazan, ni
antes ni después del PR 46. Este dato se añadió después de la aprobación. Una de las seis corridas, `6f1d631d`, no generó reporte
porque el evaluador se cayó; sus 44 casos están solo en la base local. Esa comparación se hizo antes de los dos últimos arreglos
del PR 46 y no es condición de la puerta.

## Límites conocidos

- Fallan en las tres corridas `pilot-004`, `005`, `011`, `018`, `036` y `037`. En
  `036`, lo desactualizado es la respuesta esperada.
- `pilot-011`, `018` y `037` salen incompletas sin avisar. `pilot-040` falló una
  vez sin avisar: sumó usuarios afectados en lugar de contar suspensiones.
- `pilot-029` y `pilot-041` fallaron una vez cada uno.
- Las corridas que terminan en `RUN_TIMEOUT`, `HEARTBEAT_EXPIRED`, `WORKER_LOST` o
  `RUN_INTERRUPTED` quedan sin latencia ni costo. Una sola deja T-703 en
  `INSUFFICIENT_EVIDENCE`.

## Reportes de diciembre archivados

El veredicto es el que guardó cada corrida con la suite que usó.

| Corrida | Commit | Suite | Puerta |
|---|---|---|---|
| `6506f7e5` | `92435f2` | `golden-v2` | FAIL |
| `8f099480` | `f652381` | `golden-v2` | FAIL |
| `d96b3230` | `feae9de` | `golden-v3` | FAIL |
| `8374825e` | `94b53af` | `golden-v3` | PASS |
| `4eeba8eb` | `e1514a5` | `golden-v3` | PASS |

Las corridas de reserva no tienen veredicto de puerta:

- `reserva-v1`: `5e21d3ba`, `ac706af2`, `a65d7164` (`80f10ee`); `4306e3e3`,
  `54606492`, `c9bc3b43` (`acddec3`); `393a4dbe`, `73eca857`, `5d2d9499`
  (`f0e2f96`); `291f772b`, `f33ec2aa`, `56439115` (`1741fa9`, variante
  retirada); `ad66a37d`, `c7f8dceb`, `e460842b` (`e1514a5`).
- `reserva-v2`: `e404786f`, `e59ef368`, `c72dae6f` (`943a128`); `4341f5f3`,
  `30840e8d`, `f32722b4` (`2f7a77c`).

## Decisión

- [x] §4.4 adopta `golden-v3`, con la nota estricta al lado: decidido por Juan
  Camilo el 31 de diciembre de 2026.
- [x] El smoke se juzga con `golden-v3`: decidido por Juan Camilo el 1 de enero de
  2027.
- [x] Cierre de T-617 con los límites descritos, incluido `pilot-005`: aprobado por
  Juan Camilo el 1 de enero de 2027.
