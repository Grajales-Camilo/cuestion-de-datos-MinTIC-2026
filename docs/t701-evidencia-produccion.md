# T-701: evidencia del despliegue en producción

Fecha: 1 de enero de 2027. Horas en UTC, salvo que se indique otra cosa. Juan
Camilo Grajales autorizó cada recurso, despliegue y consulta. Este registro no
contiene claves ni tokens.

## Qué está desplegado

| Parte | Detalle |
|---|---|
| Servidor | Render, `cdd-prod-api`, commit `62d9b4c` (PR 71) desde el 2 de enero, 05:47; antes, `9418c6a` (PR 58) desde las 05:07 y `678c584` (PR 59). `AGENT_RUNTIME=deterministic`, Python 3.12.13. Despliegue manual |
| Modelo | `gemini-3.5-flash-lite` |
| Base | Render, `cdd-prod-pg`, PostgreSQL 16, sin acceso externo. 8.394 fuentes en el catálogo, 122 consultables: las mismas con las que se midió T-617 |
| Dirección | `https://api.cuestiondedatos.com`: certificado válido y `/v2/health` en 200. CORS permite solo `https://app.cuestiondedatos.com` |
| Retención | Render, `cdd-prod-retention`, cada 6 horas (`0 */6 * * *`) |
| Vuelta atrás | Commit `9418c6a`, sin migraciones de por medio |

## Cambio a `legacy` y regreso

| Paso | Corrida | Hora | Commit | Terminal |
|---|---|---|---|---|
| 1. `deterministic` | `c24e021c` | 19:07:19 | `c283707` | `completed`, 4,22 |
| 2. `legacy` | `7f86d2a6` | 19:31:20 | `040f1f6` | `completed`, 4,22 |
| 3. `deterministic` | `2a37b3e1` | 22:13:40 | `040f1f6` | `completed`, 4,22 |

`/v2/health` respondió 200 en cada etapa. Los nodos registrados en los pasos 2
y 3 demuestran qué runtime ejecutó cada corrida. En las demás, el runtime se conoce por la
configuración vigente.

Límites de esta prueba:

- El paso 1 usó un commit distinto del de los pasos 2 y 3.
- La respuesta de `legacy` llegó sin resumen y costó cerca del triple.

## Corridas sintéticas que T-703 debe excluir

| `run_id` | Hora | Commit | Terminal | Costo (USD) |
|---|---|---|---|---|
| `aa9e4311-11fb-42fe-92ae-3cdbb88dbd14` | 19:07:04 | `c283707` | `completed` | 0,001687 |
| `c24e021c-a92c-4e78-a762-54b190c3c56e` | 19:07:19 | `c283707` | `completed` | 0,009942 |
| `4679f835-2698-42ae-84c5-4499658cdb62` | 19:07:37 | `c283707` | `no_evidence` | 0,005838 |
| `7f86d2a6-8057-4dff-ba41-1512dd11ce5e` | 19:31:20 | `040f1f6` | `completed` | 0,029584 |
| `2a37b3e1-1e95-429a-811d-4cada81a8a9a` | 22:13:40 | `040f1f6` | `completed` | 0,012957 |
| `b0e2e92f-b1eb-42c0-8ae3-968d4b527881` | 22:40:08 | `a3cf09e` | `completed` | 0,012846 |
| `d8592873-6d92-48cc-8951-981531afe459` | 23:09:04 | `678c584` | `completed` | 0,012843 |
| `63436f2f-1e57-4c10-bb30-be80647ba8fc` | 03:14:15 (2 de enero) | `678c584` | `completed` | 0,009785 |
| `b1910fe1-1719-4082-bfdd-246f3bfc30fc` | 03:35 (2 de enero, aprox.) | `678c584` | `completed` | 0,0106 |
| `4b262d4d-a2e4-400a-8ad2-52265be51161` | 05:09:34 (2 de enero) | `9418c6a` | `completed` | 0,005940 |
| `ad7dec4b-f607-452d-85e0-2854c2bc459c` | 05:10:06 (2 de enero) | `9418c6a` | `completed` | 0,005801 |
| `534a254a-2ee8-43a5-b930-0decda4b2cd2` | 05:50:34 (2 de enero) | `62d9b4c` | `completed` | 0,005793 |

## Pregunta sugerida a partir del texto (ESC-01)

Pruebas del 2 de enero con una sección de la plantilla MGA. Las dos de staging
no cuentan para T-703, que solo mide producción.

| Dónde | Pregunta, sin editar | Resultado |
|---|---|---|
| Producción (`b1910fe1`, servidor `678c584`) | «¿Cuál es la cifra más reciente de deserción escolar en Salamina?» | 2,17 en 2024, correcto para Salamina, Magdalena. Sin frase y sin avisar que hay dos municipios con ese nombre |
| Staging (`d1304882`, servidor `63e17d9`) | La misma, con «Salamina, Magdalena» | 2,17 en 2024, correcto, con frase, tabla y cita insertadas. 22,2 s y 0,014086 USD |
| Staging (`bd889bd0`, servidor `63e17d9`) | La misma, con «Salamina, Caldas» | `no_evidence` por `LLM_BUDGET_EXCEEDED`. El dato oficial existe: 2,25 en 2024 (`nudc-7mev`). No dio el de Magdalena. 24,7 s y 0,019924 USD |
| Producción (`4b262d4d`, servidor `9418c6a`) | «Salamina, Magdalena» | 2,17 en 2024, correcto (`nudc-7mev`). Tabla y cita insertadas, sin frase. 12,6 s |
| Producción (`ad7dec4b`, servidor `9418c6a`) | «Salamina, Caldas» | 2,25 en 2024, correcto (`nudc-7mev`). Sin frase. 9,9 s |
| Producción (`534a254a`, servidor y página `62d9b4c`) | «Salamina, Caldas» | 2,25 en 2024, correcto (`nudc-7mev`), como única cifra. Frase, tabla y cita insertadas; se conservan al recargar. 12,0 s |

El aviso de municipios homónimos viene del PR 67. La página avisa, pero no
obliga a elegir.

Con `9418c6a`, el agente responde con cinco cifras de deserción (la general y
una por nivel educativo), todas correctas. Por ser varias, la página no ofrece
la frase. Además, la tabla insertada muestra nombres de la base de datos
(`DESERCIÓN_MEDIA`) y el detalle de calidad habla de riesgo de datos personales,
aunque solo hay cifras por municipio. El PR 71 corrigió las tres cosas.

Frase insertada con `62d9b4c`: «En 2024, el valor de «Tasa de deserción intra -
anual del sector oficial» en Salamina, Caldas fue de 2,25.» La cita va debajo:
«Fuente: Ministerio de Educación Nacional. Consultado el 2 de enero de 2027.»

## Retención

- Primera ejecución programada (2 de enero, 00:02): falló con 401:
  el servidor rechazó `ADMIN_TOKEN`. No borró nada.
- Tras corregir la clave, la ejecución manual de las 00:16 recibió 202 y terminó
  bien. El conteo de borrados no aparece en los registros de Render.

## Qué falta

- T-702: cerrada. En producción se probó una pregunta libre desde
  `app.cuestiondedatos.com`, la inserción de la frase y la descarga en Word. El 2
  de enero se probó ESC-01 con «Investigar» en una sección de la plantilla MGA:
  hubo aviso de consentimiento, pasos en vivo, tabla, informe de calidad e
  inserción con cita. La aplicación ya propone la pregunta a partir del texto
  (PR 65) y avisa si el municipio se repite (PR 67). El PR 71
  completó la frase para «la cifra más reciente».
  La fuente aparece aparte de la frase, en la tarjeta y en la cita.
- T-703: falta el monitor y la ventana de siete días. El último despliegue del
  servidor es de las 05:47 del 2 de enero; otro despliegue corta la ventana.
- La aplicación limita las investigaciones simultáneas (`MAX_CONCURRENT_RUNS`),
  no las preguntas por persona. Juan Camilo decidió abrir así, con el tope de
  gasto configurado en Google.
