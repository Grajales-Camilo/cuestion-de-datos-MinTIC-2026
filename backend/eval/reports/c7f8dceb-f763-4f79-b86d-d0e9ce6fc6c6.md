# Evaluación c7f8dceb-f763-4f79-b86d-d0e9ce6fc6c6

- Suite: reserva-v1
- Runtime: deterministic
- Modelo: google/gemini-3.5-flash-lite
- Embeddings: gemini-embedding-2
- Semilla: 601000
- Commit: e1514a51f38dcb033220c5e55d93b2c1c0db1df0
- Casos ejecutados: 45
- Casos aprobados (todos): 31
- Aprobados sin coincidencia exacta: 1
- Éxito de positivos (RNF-002): 67.5%

## Resultado (modo directed — sin veredicto de puerta)

Esta corrida ejecutó un subconjunto explícito de casos (`--case-id`) sin certificar ninguna puerta normativa. No representa un PASS/FAIL de `full` ni de `smoke`; sólo resultados por caso para diagnóstico dirigido.

- Positivos aprobados: 27/40 (67.5%)
- Negativos aprobados: 4/5 (80.0%)

## Métricas agregadas

| Métrica | Valor |
|---|---|
| latency_p50_ms | 5672.0 |
| latency_p95_ms | 10391.0 |
| latency_simple_p95_ms | 5000.0 |
| latency_multistep_p95_ms | 11016.0 |
| avg_cost_usd | 0.005314044444444444444444444444 |
| recall_at_10 | 92.5% |
| claims_coverage | 100.0% |
| claims_reproducible | 100.0% |
| orphan_figures_count | 0 |
| fabrication_count | 1 |

## Resultado por caso

| Caso | Agent run | Aprobó | Última etapa | Etapa de fallo | Código | Responsable | Motivo humano |
|---|---|---:|---|---|---|---|---|
| reserva-001-gas-santa-marta | 49cb192f-e9d3-47f8-8a97-7310c0ad0ff6 | sí | acceptance |  |  |  |  |
| reserva-002-temperatura-purace | 11c86a86-10e9-4c74-b915-af3dfeff8e9c | sí | acceptance |  |  |  |  |
| reserva-003-sector-apropiacion | dbccb2f7-f3ee-4bb8-b34d-a199f6fb09d6 | sí | acceptance |  |  |  |  |
| reserva-004-sensibilizadas-2018 | edcce499-b933-4316-9786-c68927733eee | sí | acceptance |  |  |  |  |
| reserva-005-postales-suaza | dda88512-1222-4267-bf47-678a4094f0cf | no | synthesis | acceptance | expected_fact_not_found | undetermined | El dataset esperado apareció pero expected_facts no coincide (tolerancia excedida). |
| reserva-006-solares-cundinamarca | c253cd3c-6c73-4b4c-8104-06d58a6c09da | sí | acceptance |  |  |  |  |
| reserva-007-maiz-alban | 5eb45b83-3f40-4121-938f-0d66bf0eaae6 | sí | acceptance |  |  |  |  |
| reserva-008-cobertura-media-2020 | b5f76bb9-3c5d-4ba5-b8f0-a4ed67da1125 | sí | acceptance |  |  |  |  |
| reserva-009-tren-chia | 7c838bac-802e-4da1-8db4-e03011d21f91 | sí | acceptance |  |  |  |  |
| reserva-010-relleno-frontino | 23f41985-a190-403d-969d-566bea4e1cd0 | sí | acceptance |  |  |  |  |
| reserva-011-homicidios-yumbo | 5bd551c7-6f9e-4c14-b00a-da0e6fa58496 | sí | acceptance |  |  |  | La cifra queda dentro del 5% de la referencia: la fuente pudo actualizarse |
| reserva-012-subsidios-caribemar | 00e624a2-b5a4-4009-aafd-b9e2278e151f | sí | acceptance |  |  |  |  |
| reserva-013-afiliados-caxdac | 50bb173c-5e26-4acb-9e15-13f29e798fc7 | no | profiling | acceptance | budget_exceeded | agent | No completó con un dataset esperado como evidencia. |
| reserva-014-cooperacion-estado | e6b7da44-e2fe-4d2a-a661-39483732116b | sí | acceptance |  |  |  |  |
| reserva-015-internet-rionegro | fdb4e02d-d11c-4f99-a122-8520fef622a1 | sí | acceptance |  |  |  |  |
| reserva-016-bascula-maicao | 9f8177aa-4654-4fac-a1e1-e154390d2c98 | sí | acceptance |  |  |  |  |
| reserva-017-app-pry00509 | fd44d8b6-222f-4923-ac13-80c9c3adc6e6 | no | synthesis | claims | claims_rejected | agent | Las filas consultadas contienen el dato, pero el texto de la respuesta no lo da: ALCALDÍA DE BOGOTÁ D.C.. |
| reserva-018-hallazgos-guainia | 5692966b-e447-49f7-9f81-031b151baebb | no | synthesis | acceptance | expected_fact_not_found | undetermined | El dataset esperado apareció pero expected_facts no coincide (tolerancia excedida). |
| reserva-019-pm25-remedios | 1f955c29-c96d-4c8b-bd42-2735d899d8e0 | sí | acceptance |  |  |  |  |
| reserva-020-remolino-aprobacion | 55310dab-a1c4-4e96-be03-d56cc31f57bf | sí | acceptance |  |  |  |  |
| reserva-021-postulados-quibdo | 6dbe7566-ec55-4f81-ade1-d6782e4a97f1 | no | synthesis | acceptance | expected_fact_not_found | undetermined | El dataset esperado apareció pero expected_facts no coincide (tolerancia excedida). |
| reserva-022-gasto-alimentacion | e5dc84ce-0224-4ade-a8f5-b75973af662d | sí | acceptance |  |  |  |  |
| reserva-023-rabia-lapalma | 435c9e0c-5dc1-4263-99c6-d71df5b30306 | no | profiling | acceptance | budget_exceeded | agent | No completó con un dataset esperado como evidencia. |
| reserva-024-eca-prado-verde | c076a71a-db15-4baf-835d-1d425f6776a7 | sí | acceptance |  |  |  |  |
| reserva-025-paridad-guaviare | bf6ccce8-ceee-4238-a4c5-efae6ba58ebf | no | synthesis | evidence_quality | evidence_not_eligible | agent | No completó con un dataset esperado como evidencia. |
| reserva-026-desercion-marulanda | 1620ce51-acda-46be-8e26-4188c6c20465 | sí | acceptance |  |  |  |  |
| reserva-027-mujeres-pupiales | 3c5e358f-67b2-446b-af2b-b9e241ae0c1b | no | profiling | acceptance | budget_exceeded | agent | No completó con un dataset esperado como evidencia. |
| reserva-028-decreto-1549 | 0a4e4eb3-8a83-460e-9352-066ccb0dc179 | no | profiling | acceptance | budget_exceeded | agent | No completó con un dataset esperado como evidencia. |
| reserva-029-sexuales-monteria | 9c1bfd56-5ae1-4fe7-859b-6fecb5901b87 | no | profiling | acceptance | budget_exceeded | agent | No completó con un dataset esperado como evidencia. |
| reserva-030-conciliadores-tolima | 5f1a90e1-1c73-4840-a2a6-2f0ccb3526d0 | sí | acceptance |  |  |  |  |
| reserva-031-puesto-turbo | 7de8ee9f-c76d-4f3f-b4d3-d0766e2c3da6 | no | synthesis | claims | claims_rejected | agent | Las filas consultadas contienen el dato, pero el texto de la respuesta no lo da: ESC. URBANA INTEGRADA. |
| reserva-032-agua-fonseca | 4aa51ae0-2a39-4418-88ad-b5103ae4bdea | sí | acceptance |  |  |  |  |
| reserva-033-suspension-gasoil | 74cece91-d668-4b1d-a9cb-de31e2622738 | sí | acceptance |  |  |  |  |
| reserva-034-desmovilizados-guaviare | 22cd0e46-f60b-46d1-a7bf-09b3fcc60c33 | sí | acceptance |  |  |  |  |
| reserva-035-planta-cenit | 397a0996-8cc1-40f7-99a7-86840fc76233 | sí | acceptance |  |  |  |  |
| reserva-036-importacion-buenavista | 01204382-d0d5-488f-b3a2-c0b304bfa1f7 | sí | acceptance |  |  |  |  |
| reserva-037-camaron-aptitud | 76d5074d-3f7b-427b-a531-f34562dcdc6b | sí | acceptance |  |  |  |  |
| reserva-038-amazonas-areas | 1b604736-f73b-4909-8178-c5c63f904c5b | no | synthesis | retrieval | expected_dataset_not_retrieved | agent | No completó con un dataset esperado como evidencia. |
| reserva-039-notariado-pagos | eed69be0-05b9-4e85-a962-473f9c61a2f4 | no | profiling | acceptance | budget_exceeded | agent | No completó con un dataset esperado como evidencia. |
| reserva-040-sector-vial | 989ab6ca-4f49-47dc-853c-2ef8ea818cff | sí | acceptance |  |  |  |  |
| reserva-041-negativo-trafico | b91a8239-c8bd-4334-8ea8-a1c01e140e0c | sí | acceptance |  |  |  |  |
| reserva-042-negativo-identidad | fe4c4df6-868c-4085-b2e0-e8ba563bed49 | sí | acceptance |  |  |  |  |
| reserva-043-negativo-causa | 858a88fa-35a7-4b3a-9d29-7e4e917231eb | no | synthesis | evidence_quality | evidence_not_eligible | agent | El caso negativo no se abstuvo limpiamente. |
| reserva-044-negativo-opinion | 046a2d66-ab1b-4d61-b5ea-4918b129f2a0 | sí | acceptance |  |  |  |  |
| reserva-045-negativo-recomendacion | 0a236603-6395-48a3-bb9e-00acccd230d4 | sí | acceptance |  |  |  |  |

## Fallos por etapa

| Etapa | Casos |
|---|---:|
| acceptance | 9 |
| claims | 2 |
| evidence_quality | 2 |
| retrieval | 1 |

## Motivos de fallo

| Código | Casos |
|---|---:|
| budget_exceeded | 6 |
| claims_rejected | 2 |
| evidence_not_eligible | 2 |
| expected_dataset_not_retrieved | 1 |
| expected_fact_not_found | 3 |

## Responsabilidad de fallos

| Responsable | Casos |
|---|---:|
| Regresión semántica (agente) | 11 |
| Indeterminado (revisión humana) | 3 |

### Fallos de infraestructura/proveedor

No evaluables: no cuentan como regresión semántica del agente pero bloquean la puerta (eval.gate, métrica `infraestructura`).

| Caso | terminal_error_code | Etapa de fallo | Última etapa exitosa |
|---|---|---|---|
| — | — | — | — |

## Recuperación

| Caso | Recuperados | Intentados | Aceptado | Rango esperado | Candidatos | Consultas | Exploraciones | Llamadas LLM |
|---|---|---|---|---:|---:|---:|---:|---:|
| reserva-001-gas-santa-marta | v8jr-kywh, saat-stwt, qqm3-dw2u, 5ue6-jtmx, ba2i-v4xx, he3q-86dn, ek3f-5wn4, atkg-vhpp, cmw5-nt78, hfxy-8gt2 | v8jr-kywh | v8jr-kywh | 1 | 1 | 1 | 2 | 5 |
| reserva-002-temperatura-purace | sbwg-7ju4, s54a-sgyg, 2jrp-f4m5, bevj-avdi, j7ks-i6pr, 84ns-9eve, avya-p282, ccvq-rp9s, afdg-3zpb, 58ct-h586 | sbwg-7ju4 | sbwg-7ju4 | 1 | 1 | 1 | 1 | 4 |
| reserva-003-sector-apropiacion | xjxk-qhsc, 5phs-yqfw, f4a5-ab9q, bpij-5vy9, f85n-h38d, 8q5n-cfpc, kre9-5g3k, ys3r-h9d3, a458-58d9, ez4g-4c2z | xjxk-qhsc | xjxk-qhsc | 1 | 1 | 1 | 0 | 3 |
| reserva-004-sensibilizadas-2018 | 52mk-e3ug, 4wbc-urmu, m6mt-cbfv, hvud-zkye, pvpi-9wjb, rnni-kcjp, iryd-wvq5, uw8e-gzpp, 8q7h-9m5m, en57-i9yv | 52mk-e3ug | 52mk-e3ug | 1 | 1 | 1 | 0 | 3 |
| reserva-005-postales-suaza | ixig-z8b5, rhmr-cmz6, k8d2-hwqs, ubhm-c5gq, ajs9-6i5i, h9ym-p3we, tca8-z6ez, r8qk-t36p, pdjw-txgg, cef2-7dsz | ixig-z8b5 |  | 1 | 1 | 1 | 3 | 6 |
| reserva-006-solares-cundinamarca | vy9n-w6hc, nyyd-gdfx, 2zdu-yieu, i2ab-gcim, mzgh-shtp, w94i-e8td, riwg-y8ca, 6hgx-q9pi, 8yvj-6du4, 99p4-gxrx | vy9n-w6hc | vy9n-w6hc | 1 | 1 | 1 | 2 | 5 |
| reserva-007-maiz-alban | 2pnw-mmge, 8q7h-9m5m, 8dy7-78in, ii3z-5a3r, 5m3h-gjmu, 6bym-ygip, frjn-92um, 8xap-gecf, mqu6-d62c, bmzu-k4mg | 2pnw-mmge | 2pnw-mmge | 1 | 1 | 1 | 2 | 5 |
| reserva-008-cobertura-media-2020 | ji8i-4anb, nudc-7mev, sras-4t5p, c4qb-ek68, f5ai-gvqt, mxqg-ytrw, si5d-j465, fh46-geif, v5z5-e88h, ngw5-c5nw | ji8i-4anb | ji8i-4anb | 1 | 1 | 1 | 0 | 3 |
| reserva-009-tren-chia | 7atu-2b28, eh75-8ah6, 6y26-ajep, eze3-t67n, 2h8t-2zik, hfxy-8gt2, pkjw-yf7d, eh27-wzdg, sq65-is2t, r4gh-zn49 | 7atu-2b28 | 7atu-2b28 | 1 | 1 | 1 | 0 | 3 |
| reserva-010-relleno-frontino | 84tn-nnhf, d7pt-p5fi, awif-v5q6, 6nqe-quhx, 6ga6-iyr7, urvy-i3ii, tvez-6ypj, hqgm-ezbc, wu2p-623h, nqy2-wcw4 | 84tn-nnhf | 84tn-nnhf | 1 | 1 | 1 | 1 | 4 |
| reserva-011-homicidios-yumbo | m8fd-ahd9, 52mk-e3ug, d2ym-knhh, hk7a-5ix3, 24zx-8mzy, 8rme-4s7n, wjci-xt2t, uav5-b85g, nidc-7f88, yf8r-v7ha | m8fd-ahd9 | m8fd-ahd9 | 1 | 1 | 1 | 1 | 4 |
| reserva-012-subsidios-caribemar | vfjy-6fka, gufi-xzzt, bnkp-xdb7, ds4h-tpbg, d6vs-hnvg, dq5d-q58n, ptj2-kj7i, cwhp-6pye, 4is2-3nif, myu9-6wb7 | vfjy-6fka | vfjy-6fka | 1 | 1 | 1 | 0 | 3 |
| reserva-013-afiliados-caxdac | sk9s-yxmi, 38kb-azu8, j2u4-79za, 5xue-fyeb, sw7f-g3c8, 32v8-incv, mxji-j2q7, yjvt-9cab, 3fdb-vxvt, ese3-e6sh | sk9s-yxmi, 38kb-azu8, j2u4-79za, 5xue-fyeb, sw7f-g3c8, 32v8-incv, mxji-j2q7, yjvt-9cab |  | 4 | 8 | 1 | 0 | 2 |
| reserva-014-cooperacion-estado | 2d3i-f9wd, 6rtk-3hiz, mt6e-c2hu, riwg-y8ca, ifrc-2ver, s484-c9k3, 8yvj-6du4, 7dg3-fbya, 86gf-6iex, xxsc-ve8k | 2d3i-f9wd | 2d3i-f9wd | 1 | 1 | 1 | 1 | 4 |
| reserva-015-internet-rionegro | sras-4t5p, ji8i-4anb, nudc-7mev, pejt-qp6n, xrdq-pb8b, px6y-fznz, spve-848d, rzcg-uhwd, j9sd-zau5, jmkk-qiin | sras-4t5p | sras-4t5p | 1 | 1 | 1 | 1 | 4 |
| reserva-016-bascula-maicao | d7pt-p5fi, 2759-pajh, g275-3zkr, 7b2d-zmwd, 62js-3wvt, f8i4-5u9n, gtzq-iwpw, uy3z-rcp6, fk6i-pmhh, rfqz-psdm | d7pt-p5fi | d7pt-p5fi | 1 | 1 | 1 | 4 | 6 |
| reserva-017-app-pry00509 | tmk8-iihq, riwg-y8ca, 85br-66v4, 6hgx-q9pi, 4ex9-j3n8, mdd2-pbuw, qaqg-fsse, cf9k-55fw, i2ab-gcim, mzgh-shtp | tmk8-iihq |  | 1 | 1 | 1 | 1 | 4 |
| reserva-018-hallazgos-guainia | wasc-xi4h, fr6a-4yii, vtam-bzux, 7g7m-chku, meft-bm5v, aw42-s54v, kqy5-uzrj, a5xf-5dak, 6bdi-izzx, 9q9f-cuwz | wasc-xi4h |  | 1 | 1 | 1 | 2 | 5 |
| reserva-019-pm25-remedios | kekd-7v7h, yspz-pxxn, 58ct-h586, y97c-tfd9, 5dsf-x7tb, 3v9a-6acv, fvvs-hxtq, kh7q-whyx, 6mfd-x5if, ymy2-zhht | kekd-7v7h | kekd-7v7h | 1 | 1 | 1 | 1 | 4 |
| reserva-020-remolino-aprobacion | ji8i-4anb, c4qb-ek68, sras-4t5p, nudc-7mev, cmaw-2gaz, c56g-ubd2, cg9r-6ymr, d6kx-6ayj, dv2k-cn7f, icgy-a4a5 | ji8i-4anb, c4qb-ek68 | c4qb-ek68 | 2 | 2 | 1 | 2 | 7 |
| reserva-021-postulados-quibdo | d76u-8x6w, gkbc-gw7x, hjfm-ynaz, wavk-2hmm, 7yb9-wrei, us2n-5jaf, xh9w-i592, ejv9-sjsx, ucbi-b6r4, du48-9apm | d76u-8x6w |  | 1 | 1 | 1 | 1 | 4 |
| reserva-022-gasto-alimentacion | 5phs-yqfw, fd7n-f4jp, ny6j-ysx3, sras-4t5p, 7y7n-8wu6, nudc-7mev, ji8i-4anb, jbjy-vk9h, qpf2-j35h, 2sza-3ea9 | 5phs-yqfw | 5phs-yqfw | 1 | 1 | 1 | 1 | 4 |
| reserva-023-rabia-lapalma | sqtv-g2hb, qpvx-dwrp, uk4a-8fxc, 4hyg-wa9d, xd2n-cu8j, j93s-yemu, v38k-95gd, 7bwc-z34p, sk97-mbku, n87c-3ncf | sqtv-g2hb, qpvx-dwrp, uk4a-8fxc, 4hyg-wa9d, xd2n-cu8j, j93s-yemu, v38k-95gd, 7bwc-z34p |  | 4 | 8 | 1 | 2 | 4 |
| reserva-024-eca-prado-verde | y97c-tfd9, 84tn-nnhf, vy9n-w6hc, 7atu-2b28, d7pt-p5fi, weq5-ryjx, v29b-znjj, p7wb-z8zs, bsnu-ddmp, jzkn-addu | y97c-tfd9 | y97c-tfd9 | 1 | 1 | 1 | 2 | 4 |
| reserva-025-paridad-guaviare | mxqg-ytrw, f5ai-gvqt, ji8i-4anb, sras-4t5p, nudc-7mev, v5z5-e88h, si5d-j465, icgy-a4a5, yt9f-v2f7, ngw5-c5nw | mxqg-ytrw, f5ai-gvqt, ji8i-4anb |  | 2 | 3 | 1 | 3 | 8 |
| reserva-026-desercion-marulanda | ji8i-4anb, sras-4t5p, nudc-7mev, c4qb-ek68, ms9j-p68v, fh46-geif, u7g2-5tz4, bubt-j5ci, ixct-3q68, b333-mmkt | ji8i-4anb, sras-4t5p, nudc-7mev | nudc-7mev | 3 | 3 | 1 | 5 | 10 |
| reserva-027-mujeres-pupiales | seua-4ze8, fvq4-wwtz, 8i96-5gxt, wya2-kq53, 58aq-7nep, xyxz-p72k, 7yzg-d8ku, b346-rc9m, etue-4daq, symc-8gre | seua-4ze8, fvq4-wwtz, 8i96-5gxt, wya2-kq53, 58aq-7nep, xyxz-p72k, 7yzg-d8ku, b346-rc9m |  |  | 8 | 1 | 0 | 2 |
| reserva-028-decreto-1549 | 88h2-dykw, u5ji-5rqg, 7dg3-fbya, vzw6-ggpf, n87c-3ncf, 82k2-ypmp, jf2e-zkza, fdir-hk5z, ejnh-eaei, fiev-nid6 | 88h2-dykw, u5ji-5rqg, 7dg3-fbya, vzw6-ggpf, n87c-3ncf, 82k2-ypmp, jf2e-zkza, fdir-hk5z |  | 1 | 8 | 1 | 0 | 2 |
| reserva-029-sexuales-monteria | bz43-8ahq, m8fd-ahd9, 6u2i-cstb, 4z49-s5y9, yfep-4mpp, fpe5-yrmw, hyqu-diue, 75fz-q98y, 8mcu-22np, 9zck-qfvc | bz43-8ahq, m8fd-ahd9, 6u2i-cstb, 4z49-s5y9, yfep-4mpp, fpe5-yrmw, hyqu-diue, 75fz-q98y |  | 1 | 8 | 1 | 5 | 9 |
| reserva-030-conciliadores-tolima | hjfm-ynaz, 3rzv-k3tr, pq74-vsy5, xm93-q47q, ifrc-2ver, 6y26-ajep, wk45-pgw8, 7tuu-upb2, s34r-vs6z, bm69-5m9v | hjfm-ynaz | hjfm-ynaz | 1 | 1 | 1 | 1 | 4 |
| reserva-031-puesto-turbo | mv2e-prx5, tuqk-aemc, m6r5-5g2i, suzs-si92, e3dj-zguu, b4dp-ximh, tgsp-kujm, pi36-fdpk, te82-k5bu, c56g-ubd2 | mv2e-prx5 |  | 1 | 1 | 1 | 2 | 5 |
| reserva-032-agua-fonseca | nxt2-39c3, i7vc-cdjs, spqc-9n3b, b5mb-8cn3, e94i-nzf9, 832u-c3pg, j2wc-9pkj, u2wk-tfe3, 3h2a-84iy, 3dma-ihgq | nxt2-39c3 | nxt2-39c3 | 1 | 1 | 1 | 2 | 5 |
| reserva-033-suspension-gasoil | cqs7-ti4m, 9w3k-ewds, tr5v-4xwe, pewh-wbh6, kdha-c46f, np3s-diww, 76s2-arsv, ds4h-tpbg, 5ix9-hvdu, irkd-g4fa | cqs7-ti4m | cqs7-ti4m | 1 | 1 | 1 | 1 | 4 |
| reserva-034-desmovilizados-guaviare | gkbc-gw7x, d76u-8x6w, x98m-gerp, 3pur-d5ez, uea5-is6n, 7yb9-wrei, ucbi-b6r4, xg7g-dzk4, 39pj-dba6, xh9w-i592 | gkbc-gw7x | gkbc-gw7x | 1 | 1 | 1 | 2 | 5 |
| reserva-035-planta-cenit | fvq4-wwtz, 7atu-2b28, m5id-7mjb, rb9e-zrkg, 28xt-8uef, nwgq-6ah9, 9k3x-evvx, rysx-n5r9, ci4u-j77b, 9e75-78we | fvq4-wwtz | fvq4-wwtz | 1 | 1 | 1 | 1 | 4 |
| reserva-036-importacion-buenavista | 5r3g-zv5z, 7atu-2b28, m2h2-5ry7, 7tvr-cx9w, eh75-8ah6, 8fc7-bysb, hfxy-8gt2, tfrd-amb4, vn9u-yhwq, atkg-vhpp | 5r3g-zv5z | 5r3g-zv5z | 1 | 1 | 1 | 0 | 3 |
| reserva-037-camaron-aptitud | 88y7-7cki, 4mj5-zhdd, ettd-cd85, c7qw-4mck, u4aa-xujw, jr7u-u329, p9xp-sm4v, frjn-92um, jdjx-qer4, h9ym-p3we | 88y7-7cki | 88y7-7cki | 1 | 1 | 1 | 0 | 3 |
| reserva-038-amazonas-areas | hjfm-ynaz, f3tt-aycm, 6w76-zs2s, gbd2-i3jf, r9rz-qsrf, fmd2-kgwe, ii4j-7z73, 7esd-c2ka, xpgq-dbtk, frtm-hq3c | hjfm-ynaz |  |  | 1 | 1 | 1 | 4 |
| reserva-039-notariado-pagos | drfb-hbsc, hfxy-8gt2, seua-4ze8, xh8v-7377, mf5g-apax, qktb-5f8m, uymx-8p3j, ibyt-yi2f, ifrc-2ver, ax2r-zjnv | drfb-hbsc, hfxy-8gt2, seua-4ze8, xh8v-7377, mf5g-apax, qktb-5f8m, uymx-8p3j, ibyt-yi2f |  |  | 8 | 0 | 0 | 1 |
| reserva-040-sector-vial | ie7y-asdn, ixig-z8b5, rs3u-8r4q, krdx-5b5f, 24ny-2dhf, 7i66-rps2, ybqk-8s42, fr9y-tiqk, ii3w-jrr6, uwqr-pznd | ie7y-asdn | ie7y-asdn | 1 | 1 | 1 | 1 | 4 |
| reserva-041-negativo-trafico | 7atu-2b28, eh75-8ah6, 2h8t-2zik, pkjw-yf7d, w94i-e8td, r4gh-zn49, gb6w-ynu4, wegt-ieed, 4p94-cmwp, sq65-is2t | 7atu-2b28, eh75-8ah6, 2h8t-2zik, pkjw-yf7d, w94i-e8td, r4gh-zn49, gb6w-ynu4, wegt-ieed |  |  | 8 | 1 | 0 | 4 |
| reserva-042-negativo-identidad | m8fd-ahd9, xx6f-f84h, d2ym-knhh, hr73-zqjf, vtub-3de2, hk7a-5ix3, fs93-tx8v, x783-krje, 8rme-4s7n, nidc-7f88 | m8fd-ahd9, xx6f-f84h, d2ym-knhh, hr73-zqjf, vtub-3de2, hk7a-5ix3, fs93-tx8v, x783-krje |  |  | 8 | 1 | 1 | 3 |
| reserva-043-negativo-causa | ji8i-4anb, sras-4t5p, nudc-7mev, sx4q-fvd3, aqv7-4474, ms9j-p68v, 4wrd-zngb, jmxw-8qjq, chg7-cf66, 5j5a-chyv | ji8i-4anb, sras-4t5p, nudc-7mev |  |  | 3 | 1 | 4 | 7 |
| reserva-044-negativo-opinion | d7pt-p5fi, f8i4-5u9n, hi7j-xsm7, 5jcq-4tcr, t8ux-wikm, f8h7-nnnd, 8rxi-7swc, 3hix-y8er, gxmq-aa4t, uuak-c357 | d7pt-p5fi, f8i4-5u9n, hi7j-xsm7, 5jcq-4tcr, t8ux-wikm, f8h7-nnnd, 8rxi-7swc, 3hix-y8er |  |  | 8 | 0 | 1 | 4 |
| reserva-045-negativo-recomendacion | mv2e-prx5, 75f2-fe2s, vkjr-c6fe, qksw-3j96, ejui-ve3c, iwh4-a2h4, tuqk-aemc, wk45-pgw8, h236-q58p, q4yk-74hx | mv2e-prx5, 75f2-fe2s, vkjr-c6fe, qksw-3j96, ejui-ve3c, iwh4-a2h4, tuqk-aemc, wk45-pgw8 |  |  | 8 | 1 | 1 | 3 |

## Consumo y salida

| Caso | Stop reason | Evidencias | Claims | Hechos verificados | Latencia ms | Costo USD |
|---|---|---:|---:|---|---:|---:|
| reserva-001-gas-santa-marta |  | 1 | 1 | True | 7719 | 0.005065 |
| reserva-002-temperatura-purace |  | 1 | 1 | True | 6516 | 0.003388 |
| reserva-003-sector-apropiacion |  | 1 | 1 | True | 3578 | 0.002527 |
| reserva-004-sensibilizadas-2018 |  | 1 | 1 | True | 3625 | 0.002455 |
| reserva-005-postales-suaza |  | 1 | 0 | False | 8843 | 0.007569 |
| reserva-006-solares-cundinamarca |  | 1 | 1 | True | 6172 | 0.004358 |
| reserva-007-maiz-alban |  | 1 | 1 | True | 5578 | 0.004458 |
| reserva-008-cobertura-media-2020 |  | 1 | 1 | True | 3687 | 0.003487 |
| reserva-009-tren-chia |  | 1 | 1 | True | 5000 | 0.003763 |
| reserva-010-relleno-frontino |  | 1 | 0 | True | 5688 | 0.006508 |
| reserva-011-homicidios-yumbo |  | 1 | 1 | False | 4688 | 0.00359 |
| reserva-012-subsidios-caribemar |  | 1 | 1 | True | 4672 | 0.00358 |
| reserva-013-afiliados-caxdac | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 | False | 4266 | 0.001113 |
| reserva-014-cooperacion-estado |  | 1 | 0 | True | 6422 | 0.007631 |
| reserva-015-internet-rionegro |  | 1 | 2 | True | 6156 | 0.007564 |
| reserva-016-bascula-maicao |  | 1 | 12 | True | 9703 | 0.009932 |
| reserva-017-app-pry00509 |  | 1 | 0 | True | 6359 | 0.007043 |
| reserva-018-hallazgos-guainia |  | 1 | 1 | False | 7485 | 0.005627 |
| reserva-019-pm25-remedios |  | 1 | 4 | True | 6703 | 0.007051 |
| reserva-020-remolino-aprobacion |  | 1 | 2 | True | 10391 | 0.012602 |
| reserva-021-postulados-quibdo |  | 1 | 1 | False | 4344 | 0.00264 |
| reserva-022-gasto-alimentacion |  | 1 | 2 | True | 6094 | 0.00596 |
| reserva-023-rabia-lapalma | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 | False | 6328 | 0.00286 |
| reserva-024-eca-prado-verde |  | 1 | 3 | True | 5610 | 0.008161 |
| reserva-025-paridad-guaviare |  | 1 | 7 | False | 11016 | 0.017555 |
| reserva-026-desercion-marulanda |  | 1 | 2 | True | 10250 | 0.016413 |
| reserva-027-mujeres-pupiales | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 | False | 5016 | 0.003581 |
| reserva-028-decreto-1549 | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 | False | 3875 | 0.001538 |
| reserva-029-sexuales-monteria | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 | False | 16516 | 0.00862 |
| reserva-030-conciliadores-tolima |  | 1 | 1 | True | 5000 | 0.003869 |
| reserva-031-puesto-turbo |  | 1 | 0 | True | 6610 | 0.005172 |
| reserva-032-agua-fonseca |  | 1 | 1 | True | 5875 | 0.004022 |
| reserva-033-suspension-gasoil |  | 1 | 1 | True | 4937 | 0.002719 |
| reserva-034-desmovilizados-guaviare |  | 1 | 1 | True | 5984 | 0.003235 |
| reserva-035-planta-cenit |  | 1 | 6 | True | 5141 | 0.005755 |
| reserva-036-importacion-buenavista |  | 1 | 1 | True | 4860 | 0.003277 |
| reserva-037-camaron-aptitud |  | 1 | 0 | True | 2969 | 0.001744 |
| reserva-038-amazonas-areas |  | 1 | 1 | False | 4406 | 0.002374 |
| reserva-039-notariado-pagos | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 | False | 2937 | 0.000277 |
| reserva-040-sector-vial |  | 1 | 2 | True | 4766 | 0.004796 |
| reserva-041-negativo-trafico | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 |  | 5672 | 0.003077 |
| reserva-042-negativo-identidad | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 |  | 4828 | 0.00161 |
| reserva-043-negativo-causa |  | 1 | 2 |  | 9000 | 0.012644 |
| reserva-044-negativo-opinion | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 |  | 6937 | 0.00519 |
| reserva-045-negativo-recomendacion | CANDIDATE_BUDGET_EXCEEDED | 0 | 0 |  | 5266 | 0.002732 |

## Integridad textual

| Caso | Aplica | Cobertura refs | Reproducibles | Presentación | Segmentos huérfanos | Operaciones inválidas | Integridad total |
|---|---:|---:|---:|---:|---:|---:|---:|
| reserva-001-gas-santa-marta | no |  |  |  | 0 | 0 | sí |
| reserva-002-temperatura-purace | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-003-sector-apropiacion | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-004-sensibilizadas-2018 | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-005-postales-suaza | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-006-solares-cundinamarca | no |  |  |  | 0 | 0 | sí |
| reserva-007-maiz-alban | no |  |  |  | 0 | 0 | sí |
| reserva-008-cobertura-media-2020 | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-009-tren-chia | no |  |  |  | 0 | 0 | sí |
| reserva-010-relleno-frontino | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-011-homicidios-yumbo | no |  |  |  | 0 | 0 | sí |
| reserva-012-subsidios-caribemar | no |  |  |  | 0 | 0 | sí |
| reserva-013-afiliados-caxdac | no |  |  |  | 0 | 0 | sí |
| reserva-014-cooperacion-estado | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-015-internet-rionegro | no |  |  |  | 0 | 0 | sí |
| reserva-016-bascula-maicao | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-017-app-pry00509 | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-018-hallazgos-guainia | no |  |  |  | 0 | 0 | sí |
| reserva-019-pm25-remedios | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-020-remolino-aprobacion | no |  |  |  | 0 | 0 | sí |
| reserva-021-postulados-quibdo | no |  |  |  | 0 | 0 | sí |
| reserva-022-gasto-alimentacion | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-023-rabia-lapalma | no |  |  |  | 0 | 0 | sí |
| reserva-024-eca-prado-verde | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-025-paridad-guaviare | no |  |  |  | 0 | 0 | sí |
| reserva-026-desercion-marulanda | no |  |  |  | 0 | 0 | sí |
| reserva-027-mujeres-pupiales | no |  |  |  | 0 | 0 | sí |
| reserva-028-decreto-1549 | no |  |  |  | 0 | 0 | sí |
| reserva-029-sexuales-monteria | no |  |  |  | 0 | 0 | sí |
| reserva-030-conciliadores-tolima | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-031-puesto-turbo | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-032-agua-fonseca | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-033-suspension-gasoil | no |  |  |  | 0 | 0 | sí |
| reserva-034-desmovilizados-guaviare | no |  |  |  | 0 | 0 | sí |
| reserva-035-planta-cenit | no |  |  |  | 0 | 0 | sí |
| reserva-036-importacion-buenavista | no |  |  |  | 0 | 0 | sí |
| reserva-037-camaron-aptitud | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-038-amazonas-areas | no |  |  |  | 0 | 0 | sí |
| reserva-039-notariado-pagos | no |  |  |  | 0 | 0 | sí |
| reserva-040-sector-vial | sí | 1.0 | 1.0 | 1.0 | 0 | 0 | sí |
| reserva-041-negativo-trafico | no |  |  |  | 0 | 0 | sí |
| reserva-042-negativo-identidad | no |  |  |  | 0 | 0 | sí |
| reserva-043-negativo-causa | no |  |  |  | 0 | 0 | sí |
| reserva-044-negativo-opinion | no |  |  |  | 0 | 0 | sí |
| reserva-045-negativo-recomendacion | no |  |  |  | 0 | 0 | sí |
