"""Habilita en UNA base las fuentes del lote aprobado (PR 57). Sin --apply solo lee.

Uso, desde backend/ de un checkout o imagen con DATABASE_URL:
    python habilitar_lote.py [--backup RUTA.json] [--apply]
Solo toca fuentes de la lista que pasan a `eligible`; las demás quedan igual.
Sin --backup, el respaldo comprimido sale por la salida estándar.
"""
import argparse, asyncio, base64, collections, gzip, hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
import httpx
from sqlalchemy import text
from app.config import get_settings
from app.db.engine import create_app_async_engine
from app.quality.eligibility import compute_column_eligibility, compute_dataset_eligibility
from app.quality.pii_classifier import (ReviewedDatasetColumns, classify_column, classify_dataset,
    load_pii_patterns)

URL = ("https://raw.githubusercontent.com/Grajales-Camilo/cuestion-de-datos-MinTIC-2026/"
       "80db765a75245a779c906e8d0fe2cf6867c58cfa/backend/app/quality/screened_dataset_columns.json")
SHA = "b725bcf45362032ed8fa2f81bf59baaba9982195fa4f8ce6abf08522dcf96989"
NUNCA = {"6vbg-yxvj", "t8ux-wikm", "65ge-hi8s", "ktzy-x8mu"}
RES = text("SELECT eligibility_status, count(*) FROM catalog_datasets GROUP BY 1 ORDER BY 1")
ELE = text("SELECT id FROM catalog_datasets WHERE eligibility_status='eligible'")


async def main(a):
    crudo = httpx.get(URL, timeout=60).raise_for_status().content
    if hashlib.sha256(crudo).hexdigest() != SHA:
        sys.exit("ALTO: la lista no coincide con la aprobada")
    lote = json.loads(crudo)["datasets"]
    fx = load_pii_patterns()
    for i, cols in lote.items():
        fx.reviewed_dataset_columns.setdefault(i, ReviewedDatasetColumns(
            risk_level="low", columns=cols, source="https://www.datos.gov.co", reason="lote"))
    ids = sorted(lote)
    engine = create_app_async_engine(get_settings().sqlalchemy_database_url, pool_pre_ping=True)
    try:
        async with engine.connect() as c:
            print("antes:", dict((await c.execute(RES)).all()))
            previas = set((await c.execute(ELE)).scalars())
            ds = (await c.execute(text("SELECT id, name, description, category, api_active, "
                "publisher_verification_status, pii_risk_level, eligibility_status, eligibility_reasons "
                "FROM catalog_datasets WHERE id = ANY(:i) ORDER BY id"), {"i": ids})).mappings().all()
            por = collections.defaultdict(list)
            for x in (await c.execute(text("SELECT id, dataset_id, field_name, display_name, description, "
                "pii_risk_level, eligibility_status, eligibility_reasons FROM catalog_columns "
                "WHERE dataset_id = ANY(:i) ORDER BY id"), {"i": ids})).mappings():
                por[x["dataset_id"]].append(x)
        plan, no = [], collections.Counter()
        for d in ds:
            if d["id"] in previas:
                no["ya habilitada"] += 1; continue
            cl = [classify_column(x["field_name"], x["display_name"], x["description"], fx,
                                  dataset_id=d["id"]) for x in por[d["id"]]]
            r = classify_dataset(cl, d["name"], d["description"], d["category"], fx).risk_level
            e = compute_dataset_eligibility(d["publisher_verification_status"], r, d["api_active"])
            if e.eligibility_status != "eligible":
                no[", ".join(e.eligibility_reasons)] += 1; continue
            plan.append((d, r, e, list(zip(por[d["id"]], cl))))
        nuevas = {d["id"] for d, *_ in plan}
        print("en la base:", len(ds), "de", len(lote), "| se habilitan:", len(plan),
              dict(collections.Counter(r for _, r, *_ in plan)), "| no cambian:", dict(no))
        print("retenidas habilitadas:", sorted(NUNCA & (previas | nuevas)))
        if NUNCA & (previas | nuevas):
            sys.exit("ALTO: una fuente retenida está o quedaría habilitada")
        if not a.apply or not plan:
            print("SOLO LECTURA: no se escribió nada"); return
        estado = lambda x: [x["pii_risk_level"], x["eligibility_status"], x["eligibility_reasons"]]
        tipos, grupos = [], {}
        for d, _, _, cols in plan:
            marcas = []
            for x, _ in cols:
                s = estado(x)
                if s not in tipos:
                    tipos.append(s)
                marcas.append([x["field_name"], tipos.index(s)])
            grupos[d["id"]] = [estado(d), marcas]
        bk = json.dumps({"tipos": tipos, "fuentes": grupos}, ensure_ascii=False)
        if a.backup:
            with open(a.backup, "x", encoding="utf-8") as f:
                f.write(bk)
        else:
            z = base64.b64encode(gzip.compress(bk.encode(), 9)).decode()
            partes = [z[n:n + 3000] for n in range(0, len(z), 3000)]
            print("RESPALDO sha256", hashlib.sha256(bk.encode()).hexdigest(), "partes", len(partes))
            for n, p in enumerate(partes):
                print("RESPALDO", n, p, flush=True)
        q = "SET pii_risk_level=:k, eligibility_status=:s, eligibility_reasons=CAST(:r AS jsonb) WHERE id=:i"
        fd = [{"k": r, "s": e.eligibility_status, "r": json.dumps(e.eligibility_reasons), "i": d["id"]}
              for d, r, e, _ in plan]
        fc = []
        for *_, cols in plan:
            for x, k in cols:
                e = compute_column_eligibility([], k.risk_level)
                fc.append({"k": k.risk_level, "s": e.eligibility_status,
                           "r": json.dumps(e.eligibility_reasons), "i": x["id"]})
        async with engine.begin() as c:
            await c.execute(text("UPDATE catalog_datasets " + q), fd)
            await c.execute(text("UPDATE catalog_columns " + q), fc)
            if set((await c.execute(ELE)).scalars()) != previas | nuevas:
                raise RuntimeError("Conjunto habilitado inesperado: se revierte la transacción")
            print("después:", dict((await c.execute(RES)).all()), "| columnas:", len(fc))
        print("HECHO")
    finally:
        await engine.dispose()

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("--backup"); p.add_argument("--apply", action="store_true")
a = p.parse_args()
if sys.platform == "win32":
    asyncio.run(main(a), loop_factory=asyncio.SelectorEventLoop)
else:
    asyncio.run(main(a))
