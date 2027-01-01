# Estado del agente (T-617)

Registro breve para quien continúe este trabajo, persona o agente de IA. No es
normativo: requisitos y contratos están en `specs/`. Actualízalo cuando se
fusione, mida o despliegue algo, y separa lo comprobado de lo supuesto.

Última actualización: 31 de diciembre de 2026 (hora de Bogotá), al fusionar el PR 45.

## Dónde está cada cosa

| Qué | Estado |
|---|---|
| Rama de trabajo | `v2`, con los PR 38 a 45 fusionados |
| Modelo | `gemini-3.5-flash-lite`, elegido por Juan Camilo por costo |
| Staging | Render, rama `v2`, despliegue manual tras cada fusión. El del PR 45 está autorizado; antes corría `943a128` (PR 44). Confirmar el commit activo en Render |
| Producción | Sin cambios. T-702 depende de T-701 y T-617 |
| T-617 | Abierta |

## Mediciones

Cada suite responde a algo distinto; no se suman ni se comparan entre sí.

- `golden-v3`: los 50 casos de `golden-v2`. Aprueba cifras a 5 % o menos de la
  referencia y datos iguales de otra fuente, si el texto da el dato. La nota
  estricta usa `golden-v2` sobre las mismas respuestas.
- `reserva-v1`: 40 preguntas con respuesta y 5 sin ella. Ya sirvió para
  diagnosticar, así que una mejora en ella no es evidencia independiente.
- `reserva-v2`: otras 40 y 5, selladas antes de medir el PR 45.

### golden-v3 (una corrida por versión)

| Versión | golden-v3 | Estricta | Sin respuesta | Corrida |
|---|---|---|---|---|
| Julio de 2026 | 19/40 | 24/40 | 10/10 | recalificada |
| `92435f2` (PR 43, parcial) | 26/40 | 26/40 | 10/10 | `6506f7e5` |
| `f652381` (PR 43, parcial) | 23/40 | 26/40 | 10/10 | `8f099480` |
| `feae9de` (PR 43, parcial) | 29/40 | 26/40 | 10/10 | `d96b3230` |
| `94b53af` (PR 44) | 32/40 | 28/40 | 10/10 | `8374825e` |
| `e1514a5` (PR 45) | 34/40 | 30/40 | 10/10 | `4eeba8eb` |

El umbral es 32. Entre dos corridas iguales cambian unos 4 casos. Los dos que
gana el PR 45 (017 y 029) se deben a que Socrata no agotó el tiempo, no al
cambio.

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
  021, 022, 024, 025, 032, 033, 035, 037, 039 y 040. Sus causas no se han
  investigado; son el siguiente paso propuesto, sin autorizar.
- Corridas: `e404786f`, `e59ef368`, `c72dae6f` (antes); `4341f5f3`, `30840e8d`,
  `f32722b4` (después). Los reportes están en los worktrees `cdd-eval-v2-antes`
  y `cdd-eval-v2-despues` del equipo de Juan Camilo, sin commit.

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

## Problemas conocidos

- Cuenta filas cuando la pregunta pide sumar, y a veces omite en el texto un
  dato que sí leyó.
- La regla del PR 45 hizo abandonar la fuente correcta en una de tres corridas
  de `reserva-036`.
- Los casos 011, 018 y 036 de golden tienen referencias discutibles. Cambiarlas
  es decisión de Juan Camilo.
- En la base local solo 43 de 8.399 fuentes son consultables, y 40 son las de
  golden. El resto está bloqueado, casi siempre porque falta clasificar datos
  personales. Estas notas no estiman el acierto en preguntas libres.
- Socrata tarda más de 70 s con `LIKE` en las fuentes más grandes.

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
