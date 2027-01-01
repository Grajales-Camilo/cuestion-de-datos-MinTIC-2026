# T-617 — Borrador del acta de cierre

**Estado: T-617 sigue abierta.** Este documento reúne la evidencia para que Juan
Camilo Grajales decida. No cierra la tarea ni autoriza T-701. Redactado el 31 de
diciembre de 2026 (hora de Bogotá).

## Resumen

La versión `e1514a5` (PR 45) pasa la puerta automática con `golden-v3`, en una
corrida. Aún no se puede firmar el cierre por tres razones:

1. El agente está cambiando en otro PR. La nota de `e1514a5` no certifica la
   versión que salga de él.
2. Para la versión candidata faltan el smoke de 10 casos y `golden-v1`, que
   T-617 pide antes de la suite principal.
3. `pruebas.md` §4.4 exige `golden-v2` ≥ 80 %. Con esa suite, la misma corrida
   queda en 30 de 40 (75 %). Con `golden-v3`, el criterio que Juan Camilo aprobó
   el 31 de diciembre, queda en 34 de 40 (85 %). §4.2 ya recoge `golden-v3`; §4.4
   todavía no.

## Condiciones de `pruebas.md` §4.4

| Condición | Evidencia | Estado |
|---|---|---|
| Unitarias y no integración verdes | 1.389 pruebas pasan en la rama de este documento (`94b651c` más el endpoint de métricas) | Cumple; repetir en la versión candidata |
| Aceptación determinista e integraciones compartidas | 126 de integración pasan y 2 se omiten. Una falla porque el contenedor no alcanza `api.us.socrata.com` | Falta ver esa prueba en verde con red; repetir en la candidata |
| Negativos 100 % | 10 de 10 (`4eeba8eb`) | Cumple en `e1514a5` |
| `golden-v2` ≥ 80 % con aprobación normativa | 30 de 40 con `golden-v2`; 34 de 40 con `golden-v3` | **Requiere decisión** |
| Cero fabricaciones y cero cifras huérfanas | 0 y 0 (`4eeba8eb`) | Cumple en `e1514a5` |
| Persistencia, cancelación, durabilidad y terminal único | Pruebas de integración, incluida la interrupción real del proceso | Cumple; repetir en la candidata |
| Latencia y costo (RNF-001, RNF-009) | p95 simple 6,4 s (n=12); multipaso 13,2 s (n=38); 0,0045 USD por caso; 50 de 50 medidos | Cumple en `e1514a5` |
| `legacy_agent_acceptance` verde y rollback probado | La aceptación legacy pasa. El cambio de runtime en el servidor se prueba en T-701 | Cumple lo que corresponde a T-617 |

La prueba de interrupción del proceso busca el Python de Windows. En el
contenedor Linux se ejecutó con un enlace temporal a su Python, sin cambiar la
prueba.

## Secuencia que pide T-617

| Paso | Versión candidata |
|---|---|
| Unitarias, no integración, aceptación, integraciones | Ejecutadas antes del próximo cambio del agente; repetir |
| Smoke de 10 | No hay corrida de diciembre |
| `golden-v1`, 50 casos | No hay corrida de diciembre |
| `golden-v2`/`golden-v3`, 50 casos | Una corrida, sobre `e1514a5` |
| Aceptación legacy | Ejecutada; repetir |
| Comparación con T-610 y archivo de reportes | Reportes de diciembre archivados con este documento; falta la comparación |

## Lo que la nota no muestra

- Es una sola corrida. Entre dos iguales cambian unos 4 casos, y el margen sobre
  el umbral es de 2.
- `pilot-017` y `pilot-029` pasan porque Socrata respondió a tiempo.
- `pilot-011`, `018`, `036` y `037` fallan sin avisar al usuario.
- Con preguntas nuevas (`reserva-v2`) acierta 63 de 120, y 19 de 135 respuestas
  son equivocadas y no llevan aviso. Esta medición no es condición de la puerta.
- Solo 43 de 8.399 fuentes están habilitadas en la base local; 40 son las de las
  suites golden.

## Reportes archivados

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

## Para cerrar

1. Fusionar el PR del agente y congelar el commit candidato.
2. Repetir las pruebas sin Gemini sobre ese commit.
3. Con permiso de Juan Camilo, correr smoke, `golden-v1` y tres veces
   `golden-v3`. A 0,18–0,25 USD por corrida de 50, serían cerca de 1 USD.
4. Juan Camilo decide si §4.4 adopta `golden-v3` como suite de la puerta.
5. Completar esta acta con la versión candidata y pedir su aprobación.

## Decisión

- [ ] §4.4 adopta `golden-v3`: pendiente de Juan Camilo.
- [ ] Cierre de T-617: pendiente de Juan Camilo.
