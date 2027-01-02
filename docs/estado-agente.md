# Estado del agente (T-617)

Registro breve para quien continúe este trabajo, persona o agente de IA. No es
normativo: requisitos y contratos están en `specs/`. Actualízalo cuando se
fusione, mida o despliegue algo, y separa lo comprobado de lo supuesto.

Última actualización: 1 de enero de 2027 (hora de Bogotá), tras abrir la aplicación
al público, medir la elección de fuentes (PR 58) y desplegarla en producción. Las correcciones
que esa medición motivó también se midieron: golden-v3 sigue bajo la meta.

## Dónde está cada cosa

| Qué | Estado |
|---|---|
| Rama de trabajo | `v2`, con los PR 38 a 69 fusionados |
| Modelo | `gemini-3.5-flash-lite`, elegido por Juan Camilo por costo |
| Staging | Render, rama `v2`, despliegue manual. Commit activo: `9418c6a` (PR 58) desde el 2027-01-02, 00:03 de Bogotá, con 1.469 fuentes consultables. Vuelta atrás: `63e17d9`, directa. Para volver a `94b651c` o antes hay que ejecutar primero `alembic downgrade 20260717_0006` con el código actual. Se usa desde preview.cuestiondedatos.com |
| Producción | Abierta al público el 2027-01-01 en app.cuestiondedatos.com, enlazada desde www.cuestiondedatos.com. Servidor en `9418c6a` (PR 58) desde el 2027-01-02, 00:07 de Bogotá, con 122 fuentes consultables. Juan Camilo aprobó desplegarlo aunque golden-v3 queda uno o dos aciertos bajo la meta. Se midió `db9caad` con 1.531 fuentes, no este commit con 122. Vuelta atrás: `678c584`, directa. Detalle: `docs/t701-evidencia-produccion.md` |
| T-617 | Cerrada el 1 de enero de 2027 con aprobación de Juan Camilo. Acta: `backend/eval/reports/t617-acta-cierre.md` |

## Mediciones

Cada suite responde a algo distinto; no se suman ni se comparan entre sí.

- `golden-v3`: los 50 casos de `golden-v2`. Aprueba cifras a 5 % o menos de la
  referencia y datos iguales de otra fuente, si el texto da el dato. La nota
  estricta usa `golden-v2` sobre las mismas respuestas.
- `reserva-v1`: 40 preguntas con respuesta y 5 sin ella. Ya sirvió para
  diagnosticar, así que una mejora en ella no es evidencia independiente.
- `reserva-v2`: otras 40 y 5, selladas antes de medir el PR 45.

### golden-v3 (una corrida por versión, salvo la de cierre)

| Versión | golden-v3 | Estricta | Sin respuesta | Corrida |
|---|---|---|---|---|
| Julio de 2026 | 19/40 | 24/40 | 10/10 | recalificada |
| `92435f2` (PR 43, parcial) | 26/40 | 26/40 | 10/10 | `6506f7e5` |
| `f652381` (PR 43, parcial) | 23/40 | 26/40 | 10/10 | `8f099480` |
| `feae9de` (PR 43, parcial) | 29/40 | 26/40 | 10/10 | `d96b3230` |
| `94b53af` (PR 44) | 32/40 | 28/40 | 10/10 | `8374825e` |
| `e1514a5` (PR 45) | 34/40 | 30/40 | 10/10 | `4eeba8eb` |
| Cierre: PR 46 `27891d8`, 47 `d556065` y 51 `d06f393` | 32, 34 y 33 de 40 (promedio 33) | 28, 30 y 29 (promedio 29) | 10/10 las tres | `2e4b120e`, `2c216e72`, `a1bd81e1` |

El umbral es 32. Entre dos corridas iguales cambian unos 4 casos. Los dos que
gana el PR 45 (017 y 029) se deben a que Socrata no agotó el tiempo, no al
cambio.

La versión de cierre se midió con 122 fuentes consultables en la base local; las
anteriores, con 43. Juan Camilo fijó antes de las dos últimas corridas que
contara el promedio de las tres. Fabricaciones y cifras huérfanas: 0. Peor p95:
7,0 s (simple) y 18,7 s (multipaso). Costo: 0,005 USD por respuesta.

- Fallan siempre 004, 005, 011, 018, 036 y 037, igual que en el PR 45. En 036 la
  referencia quedó vieja. 011, 018 y 037 salen incompletas y sin aviso.
- Fallan una de tres veces 029, 040 y 041. En 040 sumó usuarios afectados en vez
  de contar suspensiones, sin aviso. Con las mismas propuestas del modelo, el
  código del PR 45 y el de cierre dan el mismo resultado en 029 y 040.
- Smoke de 10 (`8ac29c64`): FAIL con `golden-v1`, porque 002 y 005 esperan cifras
  que la fuente ya actualizó. Juan Camilo decidió juzgarlo con `golden-v3`: las
  respuestas a las preguntas de `golden-v1`, con las referencias de `golden-v3`,
  cumplen (7/8 y 2/2). Con las preguntas de `golden-v3`, 005, uno de los casos
  sólidos, falla en las tres corridas completas.
- `golden-v1` (`beb62caf`): FAIL, 19/40 y 10/10. El caso 017 quedó falseado porque
  el equipo se suspendió. De los otros 20, 2 son referencias viejas, 9 respuestas
  respaldadas por la fuente pero distintas de la esperada y 9 fallos del agente.

### Con 1.531 fuentes consultables (mismo código que el cierre)

| Fuentes en la base local | golden-v3 | Sin respuesta | Costo por pregunta |
|---|---|---|---|
| 122 (las tres de cierre) | 32, 34 y 33 de 40 | 10/10 las tres | 0,0050 USD |
| 1.531 (`86ab2c73`, `b1d09cea`) | 32 y 29 de 40 | 10/10 y 9/10 | 0,0066 USD |

- La fuente esperada queda primera en 29 de 40 preguntas; antes, en 36. Cuatro
  respuestas usaron fuentes nuevas y una fue correcta. La segunda corrida tuvo
  una fabricación (047).
- Cerca del 40 % de las llamadas eran repeticiones por formato. La mayoría se
  debía a dos detalles: `schema_version` mal escrito y `value_type` «string».
- `golden-v3` solo pregunta por fuentes antiguas: no muestra si las nuevas
  ayudan. Para eso está `reserva-v4`: 30 preguntas sobre fuentes nuevas, 15 sobre
  antiguas con otras parecidas y 15 sin respuesta.

### Elección de fuentes (PR 58, con 1.531 fuentes)

Antes es `ed16bb2`; las tres versiones del PR son `d15c785`, `763c0f5` (con los PR
55 y 61) y `db9caad` (también con el 67). El efecto de cada PR no se puede separar.

| Suite | Antes | `d15c785` | `763c0f5` | `db9caad` |
|---|---|---|---|---|
| reserva-v4, con respuesta (tres corridas) | 72/135 (24, 23, 25) | 81/135 (28, 25, 28) | 92/135 (30, 30, 32) | 101/135 (34, 33, 34) |
| reserva-v4, sin respuesta | 32/45 | 42/45 | 42/45 | 40/45 |
| reserva-v4, equivocadas | 37 | 19 | 24 | 19 |
| reserva-v4, costo por pregunta | 0,0068 USD | 0,0024 USD | 0,0024 USD | 0,0025 USD |
| golden-v3, de 40 | 32 y 31 (`dd2bc2bc`, `b99161ac`) | 28, 28 y 26 (`383f4d4b`, `a9c3052c`, `1e96aea8`) | 29, 29 y 28 (`b480c34e`, `e2c43c17`, `66a3bbc8`) | 30, 30 y 31 (`ee19a8c4`, `85a00607`, `e9fd6b26`) |
| golden-v3, estricta | 28 y 27 | 23, 24 y 24 | 25, 25 y 24 | 25, 26 y 27 |
| golden-v3, sin respuesta | 10/10 las dos | 10/10 las tres | 10/10 las tres | 10/10 las tres |

Última medición (`db9caad`; reserva `2f08c0da`, `51fd4ce5`, `0de85efb`; 0,85 USD):

- golden-v3 sigue bajo la meta de 32. Frente a «antes», 4 preguntas suben y 5
  bajan (p = 1). En reserva-v4 suben 14 y bajan 2 (p = 0,004), pero las
  correcciones salieron de sus fallos: no es prueba independiente.
- El modelo no eligió fuente seis veces en preguntas con respuesta; el código
  añadió la correcta y las seis acertaron. En las negativas no añadió ninguna.
- Rechazar una sigla que la fuente no distingue fue correcto en 035. Sigue sin
  responderse: otra fuente escribe el nombre completo y «FARC» no lo encuentra.
- El aviso `CONDITION_NOT_APPLIED` salió nueve veces, todas en respuestas
  correctas, y faltó en las dos que dieron un total más amplio (016 y 031).
  **Se retiró después de medir.**
- En 010 un radicado (2019000903) pasaba por cantidad. **Corregido después de
  medir, sin volver a medir.**
- Empeoran 007 y 026 de golden-v3: el modelo prefiere una fuente parecida.
- Reportes: `cdd-reportes-v6-2027-01-01`, en el equipo de Juan Camilo.

Segunda medición (`763c0f5`; corridas de reserva `b8ca8620`, `5a4f93ef`, `c3affbdb`; 0,81 USD):

- Frente a «antes», reserva-v4 sube (11 preguntas a favor, 3 en contra, p = 0,057),
  pero ya había servido para diagnosticar: no es prueba independiente. golden-v3
  baja (3 a favor, 6 en contra, p = 0,51).
- golden 017 falla porque la consulta agrupada tarda unos 29 s en el portal y el
  límite es 10 s. 028 falla porque se elige primero otra fuente; 012, porque a
  veces no se elige ninguna.
- No apareció ningún total más amplio por aceptar siglas o descripciones. Sí dos
  por otra vía, sin aviso: 035 omite el grupo armado y 016 el proyecto, porque la
  regla solo exige lugares, periodos y nombres en mayúscula.
- 009 da el valor esperado, pero el calificador no reconoce «8.426,00».
- Otros fallos generales: contar filas aunque exista una columna de casos (014,
  015) y no buscar la grafía con tilde si la otra también existe (027).
- Reportes: `cdd-reportes-v5-2027-01-01`, en el equipo de Juan Camilo.

Primera medición (`d15c785`):

- Ninguna diferencia de aciertos es concluyente (p = 0,39 en reserva-v4 y 0,23
  en golden-v3). La baja de costo sí es clara. Las respuestas equivocadas de
  reserva-v4 pasan de 37 a 19. Gasto total: 2,67 USD.
- golden-v3 queda por debajo de la meta de 32. Tres preguntas que acertaban
  siempre ahora fallan siempre porque se elige otra fuente o ninguna.
- En las 11 preguntas con lista vacía, de 255, falló la respuesta. Ordenar las
  elegidas como la búsqueda daría lo mismo: la esperada queda primera 214 veces
  con ambos órdenes. Por eso no se cambió el orden.
- Los reportes están en el equipo de Juan Camilo (`cdd-reportes-v4-2027-01-01`).
  `reserva-v4` ya sirvió para diagnosticar.

### reserva-v1 (tres corridas por versión)

| Versión | Aciertos | Sin respuesta | Equivocadas sin aviso |
|---|---|---|---|
| Antes del PR 44 | 61/120 | 10/15 | 26/135 |
| PR 44 | 72/120 | 10/15 | 23/135 |
| PR 45 | 82/120 | 12/15 | 13/135 |

### reserva-v2 (tres corridas por versión)

Es la prueba independiente del PR 45. Cada pareja de corridas se hizo a la vez.

| Versión | Aciertos | Sin respuesta | Equivocadas sin aviso |
|---|---|---|---|
| `943a128` (PR 44) | 56/120 (17, 20, 19) | 10/15 | 25/135 |
| `2f7a77c` (PR 45) | 63/120 (22, 20, 21) | 12/15 | 19/135 |

- Por la regla nueva mejoran 001, 026 y el negativo 041: antes daban el dato del
  departamento por el del municipio, o ignoraban la fecha.
- Otras cuatro preguntas cambian a favor y tres en contra sin que la regla sea
  la causa. La mejora es modesta y se concentra en preguntas con lugar o periodo.
- 16 preguntas fallan siempre en ambas versiones: 006, 012, 014, 015, 018, 020,
  021, 022, 024, 025, 032, 033, 035, 037, 039 y 040. Sus causas están abajo.
- Corridas: `e404786f`, `e59ef368`, `c72dae6f` (antes); `4341f5f3`, `30840e8d`,
  `f32722b4` (después). Los reportes están en los worktrees `cdd-eval-v2-antes`
  y `cdd-eval-v2-despues` del equipo de Juan Camilo, sin commit.

### reserva-v3 (tres corridas por versión)

Es la prueba independiente del PR 46. Ya sirvió para diagnosticar.

| Versión | Aciertos | Sin respuesta | Equivocadas sin aviso | Costo |
|---|---|---|---|---|
| v2 `33d7399` y PR 47 | 89/120 (29, 30, 30) | 9/15 | 7/120 | 0,58 USD |
| Lo mismo y PR 46 `bcb2c52` | 94/120 (31, 33, 30) | 7/15 | 1/120 | 0,69 USD |

- La diferencia de aciertos no es concluyente: cuatro preguntas suben y dos
  bajan. Lo más claro es la baja de equivocadas sin aviso.
- De las dos negativas perdidas, una fue un `INTERNAL`, ya corregido, y otra un
  tiempo agotado de Socrata.
- En las 25 preguntas sobre fuentes recién habilitadas, ambas aciertan 59/75.
- Empeora 023: usa una fuente sin año aunque otra lo tenía; avisa.
- 042 y 044 deberían rechazarse y casi nunca se rechazan, en ninguna versión.
- La corrida `6f1d631d` guardó 44 de 45 casos, porque el evaluador se cayó al
  guardar el costo de una corrida fallida (corregido). El 045 cuenta como fallo.
- Corridas: `4ccdc2b3`, `91ae2900`, `8d6d5d62` (sin el PR 46); `6f1d631d`,
  `5d01c417`, `d5e90a48` (con él).

## Qué se cambió

- **PR 43:** las reglas completan lo que el modelo omite, sin borrar ni cambiar
  lo que propone; aviso cuando responde otra fuente.
- **PR 44:** el planificador recibe descripciones y ejemplos de las columnas;
  se aceptan sumas ordenadas y promedios ya publicados; corrige un fallo de
  `count(*)`. Se probó dar más razonamiento al modelo: no mejoró, costó el
  doble y se retiró.
- **PR 45:** si la consulta omite el lugar, periodo o entidad de la pregunta,
  se repara o se abstiene; los filtros se conservan al replanear
  (`backend/app/agent/question_constraints.py`).

- **PR 46, causas generales:** ver la sección siguiente. Además, las corridas
  fallidas y canceladas conservan latencia y costo, y una consulta con filas pero
  sin cifras utilizables prueba otra fuente o se abstiene en vez de dar `INTERNAL`.
- **PR 51:** los promedios calculados se muestran con dos decimales como máximo.

- **Elección de fuentes (PR 58):** una llamada corta compara hasta 20 fuentes
  consultables y elige tres como máximo, o ninguna (`source_selection.py`). Las
  series con las mismas columnas ceden espacio y los inventarios administrativos
  van al final, salvo que se pregunte por ellos. El código completa el tipo de
  los filtros y arma el plan de redacción, para no repetir llamadas por formato.
  Una corrida que ya gastó 0,030 USD no intenta otro plan.
- **Reglas demasiado estrictas (PR 58):** no exige filtrar un lugar o
  entidad que el publicador ya nombra con su sigla o con las palabras unidas; la
  descripción cuenta solo para entidades y si ninguna columna las distingue.
  Busca los valores también con las tildes que falten. «Ejecutado año» es una
  cifra, no un año. `codigocups` es un código CUPS. Un año escrito como texto
  sobre una fecha se vuelve un rango.
- **Condiciones, conteos y fuentes (PR 58):** una sigla de la pregunta
  que la fuente no conoce impide dar el total. `numerocasos` y
  `no_sfv_asignados` se leen como cifras publicadas; si no hay nada que sumar, se
  cuentan filas. La ficha de cada fuente muestra primero las columnas que nombra
  la pregunta: antes mostraba las diez primeras en orden alfabético. Una fuente con
  una columna que se llama como lo pedido pasa adelante y, si el modelo no elige
  ninguna y se pide una cantidad, se revisa.
- **Una cifra general y sus partes (sin medir):** si la pregunta nombra por completo
  la columna general (`deserción`), no se agregan sus desgloses (`deserción_media`),
  salvo que los pida. En la frase para el documento, una columna con descripción
  larga se nombra con la primera frase de esa descripción.

## Por qué fallaban siempre 16 preguntas de reserva-v2

Las referencias son correctas: se comprobaron en Socrata. Las causas son
generales y el arreglo no menciona ninguna pregunta ni fuente.

| Causa | Preguntas | Arreglo |
|---|---|---|
| La búsqueda cortaba a 25 resultados antes de mirar si se podían consultar; los 10 candidatos salían bloqueados | 014, 020, 021, 032, 035 | Las tres fuentes consultables más afines a cada consulta entran siempre. Si una solo entró por ese cupo, se comprueba que trate del tema |
| Contaba filas en vez de leer una cantidad, o al revés | 015, 018, 039 | Reconoce cifras guardadas como texto, descarta códigos y toma solo lo que nombra la pregunta |
| El filtro parcial abarcaba otra entidad o ninguna | 012, 022, 025 | Confirma el valor en la fuente; prefiere la palabra completa y tolera una errata en nombres largos. 022 no queda resuelta: la fuente usa siglas |
| Leía un dato pedido y no lo escribía | 006, 040 | Lo agrega si es del mismo registro |
| Control de datos personales | 024, 033, 037 | Ninguno: lo decide Juan Camilo |

También avisa cuando la pregunta nombra un año que la fuente no permite
confirmar, y repone las tildes que Socrata cambia por `_`.

Se midió con preguntas nuevas: `reserva-v3`.

## Problemas conocidos

- `build_query_variants` y `_explicit_intent_boost` conservan atajos heredados
  para «sexo», «planta», «volumen» y «limpieza». Convendría retirarlos después
  de medir, porque el cupo de la búsqueda los hace menos necesarios.
- La regla del PR 45 hizo abandonar la fuente correcta en una de tres corridas
  de `reserva-036`.
- Los casos 011, 018 y 036 de golden tienen referencias discutibles. Cambiarlas
  es decisión de Juan Camilo.
- Son consultables 122 fuentes en producción, 1.469 en staging y 1.531 en la
  base local. Estas notas no estiman el acierto en preguntas libres.
- La elección de fuentes depende del modelo: puede descartar la correcta y
  abstenerse. En tres de cada cuatro preguntas elige una sola y no queda respaldo.
- El catálogo guardado envejece: una fuente renombró una columna (`a_o` por
  `a_o_1`) y sus consultas fallan hasta actualizar el esquema.
- No se pueden sumar cifras que la fuente publica como texto.
- La regla de entidad toma a veces un tema («presupuesto nacional») por una
  entidad y descarta la fuente correcta (029).
- La clasificación se guarda en cada base: cambiar `pii_patterns.yaml` no surte
  efecto hasta ejecutar `scripts/recompute_pii_eligibility.py` en esa base.
- `screened_dataset_columns.json` registra 1.528 fuentes revisadas por lotes
  (2027-01-01). Están habilitadas en la base local y en staging, no en
  producción. Cambian el catálogo consultable: las mediciones con 122 fuentes no
  son comparables. `ingest_catalog.py` o un recálculo general las habilitaría.
- «¿Cuál es la cifra más reciente de deserción escolar en Salamina, Caldas?»
  terminó sin evidencia en staging con `63e17d9` (`bd889bd0`). En producción, con
  `9418c6a`, responde bien (`ad7dec4b`). No se repitió en staging.
- Si la fuente separa un indicador por niveles, la respuesta trae la cifra
  general y las de cada nivel, aunque nadie las pida, y la página no ofrece frase.
- Socrata tarda más de 70 s con `LIKE` en las fuentes más grandes.

## Dónde se cambia el agente

- Qué pide la pregunta: `question_reading.py`. Ninguna regla vuelve a buscar
  palabras en el texto original.
- Qué fuentes se revisan: `source_selection.py`.
- Qué es cada columna (año, lugar, código, medida): `column_roles.py`. Los
  nombres de la columna de año están en `quality/claim_labels.py`.
- Qué se completa o corrige de la propuesta del modelo, y en qué orden:
  `complete_plan`, en `plan_completion.py`.
- `tests/test_plan_snapshot.py` avisa si un cambio altera algún plan. Usa
  propuestas generadas, sin Gemini: muestra qué cambió, no si acierta. El propio
  mensaje de error explica cómo comparar y aceptar el cambio.

## Reglas para continuar

- No crear reglas por caso ni editar preguntas, respuestas esperadas, umbrales
  o presupuestos para subir la nota. El sello de las suites de reserva lo impide.
- Una suite usada para diagnosticar deja de ser prueba independiente: la
  siguiente ronda necesita preguntas nuevas, selladas antes de medir.
- Medir tres corridas por versión. Una sola no distingue una mejora del azar.
- Cada corrida con Gemini, fusión o despliegue requiere autorización de Juan
  Camilo. El control de datos personales no se salta.
- Reportar también las respuestas equivocadas sin aviso, no solo la nota.

## Cómo medir

Desde `backend/`, con PostgreSQL local y la clave del modelo configurados:

```bash
python -m eval.run --help                 # suite, modelo y perfil
python -m eval.rescore <id-de-corrida>    # recalifica sin gastar cuota
```

Las corridas usan `--textual-facts-enabled`. Una corrida de 50 preguntas cuesta
entre 0,18 y 0,25 USD. El detalle de cada incremento está en `tasks.md`, T-617.
