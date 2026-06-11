"""ETL: dirty xlsx -> canonical monthly tables (parquet) + build log.

Outputs in data/:
  ventas.parquet   periodo, fecha, venta_efectivo, venta_tarjeta,
                   venta_transfer, propinas, venta_total
  gastos.parquet   vista, periodo, fecha, categoria, clasificacion,
                   concepto, proveedor, monto, metodo, origen      (NON-nomina)
  nomina.parquet   periodo, fecha, concepto, monto, clasificacion  (shared)
  build_log.txt    discarded rows + classifier coverage

Run:  python -m pezbaja.etl
"""
from __future__ import annotations
import os
import openpyxl
import pandas as pd

from .clean import parse_amount, parse_date, period_of
from .classify import (load_category_dict, clasif_of, classify_gerente,
                       is_nomina_text, OTROS)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

F_VENTAS = "999_Database ventas.xlsx"
F_AUD = "A_Data_Gastos_Pez_Baja.xlsx"
F_NOM = "A_HISTORICO NOMINAS PEZ BAJA.xlsx"
F_GER_EFE = "c_Compras_Procesado.xlsx"
F_GER_PROV = "C_Proveedores_Procesado.xlsx"

_log: list[str] = []


def log(msg):
    _log.append(msg)
    print(msg)


def _rows(path, sheet, header_row=0, max_blank=40):
    """Yield data rows after header; stop after max_blank consecutive blanks."""
    wb = openpyxl.load_workbook(os.path.join(ROOT, path),
                                read_only=True, data_only=True)
    ws = wb[sheet]
    blanks = 0
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i <= header_row:
            continue
        if row is None or all(c is None or str(c).strip() == "" for c in row):
            blanks += 1
            if blanks >= max_blank:
                break
            continue
        blanks = 0
        yield row
    wb.close()


def _is_total_row(text) -> bool:
    t = str(text or "").strip().lower()
    return t.startswith("total") or t.startswith("subtotal") or t.startswith("suma")


# ---------------------------------------------------------------- ventas
def build_ventas():
    keep, disc = [], 0
    for r in _rows(F_VENTAS, "Cortes de caja"):
        d = parse_date(r[0])
        if d is None or _is_total_row(r[1]):
            disc += 1
            continue
        efe = parse_amount(r[3]) or 0.0
        tar = parse_amount(r[5]) or 0.0
        tra = parse_amount(r[8]) or 0.0
        prop = parse_amount(r[6]) or 0.0
        keep.append({
            "periodo": period_of(d), "fecha": d,
            "venta_efectivo": efe, "venta_tarjeta": tar,
            "venta_transfer": tra, "propinas": prop,
            "venta_total": efe + tar + tra,
        })
    log(f"VENTAS: {len(keep)} filas, {disc} descartadas (sin fecha/total)")
    return pd.DataFrame(keep)


# ------------------------------------------------------------ nomina (shared)
def build_nomina():
    keep, disc = [], 0
    for r in _rows(F_NOM, "CONSOLIDADO"):
        d = parse_date(r[4])
        monto = parse_amount(r[3])
        if d is None or monto is None or _is_total_row(r[2]):
            disc += 1
            continue
        keep.append({"periodo": period_of(d), "fecha": d,
                     "concepto": str(r[2]).strip() if r[2] else "",
                     "monto": monto, "clasificacion": "LABOR"})
    log(f"NOMINA: {len(keep)} filas, {disc} descartadas | "
        f"total ${sum(x['monto'] for x in keep):,.0f}")
    return pd.DataFrame(keep)


# ----------------------------------------------- auditada gastos (compras)
def build_auditada(catdict):
    keep, disc = [], 0
    for r in _rows(F_AUD, "compras"):
        d = parse_date(r[1])
        monto = parse_amount(r[9])
        if d is None or monto is None or _is_total_row(r[7]):
            disc += 1
            continue
        cat = str(r[6]).strip() if r[6] else OTROS
        clas = clasif_of(cat, catdict)
        keep.append({
            "vista": "Auditada", "periodo": period_of(d), "fecha": d,
            "categoria": cat, "clasificacion": clas,
            "concepto": str(r[7]).strip() if r[7] else "",
            "proveedor": str(r[3]).strip() if r[3] else "",
            "monto": monto, "metodo": "", "origen": "compras",
        })
    log(f"AUDITADA gastos: {len(keep)} filas, {disc} descartadas | "
        f"total ${sum(x['monto'] for x in keep):,.0f}")
    return keep


# ------------------------------------ gerente gastos (efectivo + proveedores)
def build_gerente(catdict):
    keep, disc = [], 0
    unclass = 0
    nom_excl, nom_excl_amt = 0, 0.0
    # efectivo
    for r in _rows(F_GER_EFE, "Gastos_efe_consolidado"):
        d = parse_date(r[0])
        monto = parse_amount(r[5])
        if monto is None:  # fallback subtotal+iva
            monto = (parse_amount(r[3]) or 0) + (parse_amount(r[4]) or 0)
            monto = monto or None
        concepto = str(r[2]).strip() if r[2] else ""
        if d is None or monto is None or _is_total_row(concepto):
            disc += 1
            continue
        if is_nomina_text(concepto):  # payroll comes only from archivo 3
            nom_excl += 1
            nom_excl_amt += monto
            continue
        cat = classify_gerente(concepto=concepto)
        if cat == OTROS:
            unclass += 1
        keep.append({
            "vista": "Gerente", "periodo": period_of(d), "fecha": d,
            "categoria": cat, "clasificacion": clasif_of(cat, catdict),
            "concepto": concepto, "proveedor": "",
            "monto": monto, "metodo": "Efectivo", "origen": "efectivo",
        })
    # proveedores (Procesado)
    for r in _rows(F_GER_PROV, "Procesado"):
        d = parse_date(r[0])
        monto = parse_amount(r[6])
        prod = str(r[1]).strip() if r[1] else ""
        if d is None or monto is None or _is_total_row(prod):
            disc += 1
            continue
        if is_nomina_text(prod, r[4]):
            nom_excl += 1
            nom_excl_amt += monto
            continue
        cat = classify_gerente(producto=prod,
                               descripcion=r[4], proveedor=r[7])
        if cat == OTROS:
            unclass += 1
        keep.append({
            "vista": "Gerente", "periodo": period_of(d), "fecha": d,
            "categoria": cat, "clasificacion": clasif_of(cat, catdict),
            "concepto": prod, "proveedor": str(r[7]).strip() if r[7] else "",
            "monto": monto, "metodo": str(r[8]).strip() if r[8] else "",
            "origen": "proveedores",
        })
    total = sum(x["monto"] for x in keep)
    log(f"GERENTE gastos: {len(keep)} filas, {disc} descartadas | "
        f"total ${total:,.0f} | sin clasificar (Otros): {unclass} "
        f"({100*unclass/max(len(keep),1):.0f}%) | "
        f"nomina embebida excluida: {nom_excl} filas ${nom_excl_amt:,.0f}")
    return keep


def main():
    os.makedirs(DATA, exist_ok=True)
    catdict = load_category_dict(os.path.join(ROOT, F_AUD))
    log(f"Diccionario categorias: {len(catdict['cat2clas'])} entradas")

    ventas = build_ventas()
    nomina = build_nomina()
    gastos = pd.DataFrame(build_auditada(catdict) + build_gerente(catdict))

    ventas.to_parquet(os.path.join(DATA, "ventas.parquet"), index=False)
    nomina.to_parquet(os.path.join(DATA, "nomina.parquet"), index=False)
    gastos.to_parquet(os.path.join(DATA, "gastos.parquet"), index=False)

    # coverage summary by view
    for v in ("Auditada", "Gerente"):
        sub = gastos[gastos.vista == v]
        log(f"  {v}: ${sub.monto.sum():,.0f} en {sub.periodo.nunique()} periodos")
    log(f"VENTAS total: ${ventas.venta_total.sum():,.0f}")

    with open(os.path.join(DATA, "build_log.txt"), "w") as f:
        f.write("\n".join(_log) + "\n")
    print("\nETL OK ->", DATA)


if __name__ == "__main__":
    main()
