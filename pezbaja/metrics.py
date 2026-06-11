"""Metrics layer. Each view (Auditada / Gerente) is computed INDEPENDENTLY for
its own non-payroll expenses; nómina (shared) is added to BOTH. Views are never
summed together.

Cost model for break-even (PE) & contribution margin (MC):
  - Variable cost  = clasificacion == 'MATERIA PRIMA'  (food cost, scales w/ sales)
  - Fixed cost     = everything else (OPEX, LABOR/nómina, admin, otros)
  MC% = (ventas - variable) / ventas
  PE($) = CF / MC%
  margen_seguridad = (ventas - PE) / ventas
These assumptions are documented and centralized here so they are easy to tune.
"""
from __future__ import annotations
import os
import pandas as pd

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "data")

VARIABLE_CLASIF = {"MATERIA PRIMA"}

# default market bands as % of sales (mariscos / restaurante MX). Editable.
MARKET_BANDS = {
    "MATERIA PRIMA": (0.30, 0.40),
    "LABOR": (0.22, 0.32),
    "OPEX": (0.08, 0.18),
    "Gastos de administración": (0.02, 0.06),
    "otros y no deducibles": (0.00, 0.03),
}


class Model:
    def __init__(self):
        self.ventas = pd.read_parquet(os.path.join(DATA, "ventas.parquet"))
        self.nomina = pd.read_parquet(os.path.join(DATA, "nomina.parquet"))
        self.gastos = pd.read_parquet(os.path.join(DATA, "gastos.parquet"))

    # -- period helpers ----------------------------------------------------
    def periods(self):
        """Sorted periods that have sales (the meaningful axis)."""
        return sorted(self.ventas.periodo.dropna().unique())

    def all_periods(self):
        s = set(self.ventas.periodo) | set(self.gastos.periodo) | set(self.nomina.periodo)
        return sorted(p for p in s if p)

    def _mask(self, df, p0, p1):
        return df[(df.periodo >= p0) & (df.periodo <= p1)]

    # -- core slices -------------------------------------------------------
    def view_gastos(self, vista, p0, p1):
        """Non-payroll expenses for a view (period filtered)."""
        g = self.gastos[self.gastos.vista == vista]
        return self._mask(g, p0, p1)

    def view_nomina(self, p0, p1):
        return self._mask(self.nomina, p0, p1)

    def view_ventas(self, p0, p1):
        return self._mask(self.ventas, p0, p1)

    # -- KPIs --------------------------------------------------------------
    def kpis(self, vista, p0, p1):
        ventas = float(self.view_ventas(p0, p1).venta_total.sum())
        g = self.view_gastos(vista, p0, p1)
        nom = float(self.view_nomina(p0, p1).monto.sum())
        no_nom = float(g.monto.sum())
        variable = float(g[g.clasificacion.isin(VARIABLE_CLASIF)].monto.sum())
        gasto_total = no_nom + nom
        fijo = gasto_total - variable
        utilidad = ventas - gasto_total
        mc = (ventas - variable) / ventas if ventas else 0.0
        pe = fijo / mc if mc > 0 else float("nan")
        ms = (ventas - pe) / ventas if ventas and pe == pe else float("nan")
        return {
            "ventas": ventas, "gasto_total": gasto_total,
            "gasto_no_nomina": no_nom, "nomina": nom,
            "costo_variable": variable, "costo_fijo": fijo,
            "utilidad": utilidad, "margen_util_pct": utilidad / ventas if ventas else 0,
            "mc_pct": mc, "pe": pe, "margen_seguridad": ms,
        }

    # -- monthly trend (ventas vs gasto total) -----------------------------
    def trend(self, vista, p0, p1):
        v = (self.view_ventas(p0, p1).groupby("periodo").venta_total.sum()
             .rename("ventas"))
        g = (self.view_gastos(vista, p0, p1).groupby("periodo").monto.sum())
        n = (self.view_nomina(p0, p1).groupby("periodo").monto.sum())
        df = pd.concat([v, g.rename("no_nomina"), n.rename("nomina")], axis=1).fillna(0)
        df["gasto_total"] = df.no_nomina + df.nomina
        df["utilidad"] = df.ventas - df.gasto_total
        return df.sort_index().reset_index()

    # -- distribution by clasificacion (incl. nómina as LABOR) -------------
    def by_clasif(self, vista, p0, p1):
        g = self.view_gastos(vista, p0, p1)[["clasificacion", "monto"]]
        n = self.view_nomina(p0, p1)[["clasificacion", "monto"]]
        df = pd.concat([g, n], ignore_index=True)
        out = (df.groupby("clasificacion").monto.sum()
               .sort_values(ascending=False).reset_index())
        return out

    def by_categoria(self, vista, p0, p1):
        g = self.view_gastos(vista, p0, p1)
        return (g.groupby(["clasificacion", "categoria"]).monto.sum()
                .sort_values(ascending=False).reset_index())

    def clasif_trend(self, vista, p0, p1):
        g = self.view_gastos(vista, p0, p1)
        return (g.groupby(["periodo", "clasificacion"]).monto.sum()
                .reset_index())

    def top_proveedores(self, vista, p0, p1, n=15):
        g = self.view_gastos(vista, p0, p1)
        g = g[g.proveedor.astype(str).str.strip() != ""]
        return (g.groupby("proveedor").monto.sum()
                .sort_values(ascending=False).head(n).reset_index())

    def drill(self, vista, p0, p1, categoria=None):
        g = self.view_gastos(vista, p0, p1)
        if categoria:
            g = g[g.categoria == categoria]
        return g.sort_values("fecha")

    # -- break-even table & sensitivity ------------------------------------
    def pe_table(self, vista, p0, p1):
        t = self.trend(vista, p0, p1)
        g = self.view_gastos(vista, p0, p1)
        var = (g[g.clasificacion.isin(VARIABLE_CLASIF)]
               .groupby("periodo").monto.sum().rename("variable"))
        t = t.merge(var, on="periodo", how="left").fillna({"variable": 0})
        t["fijo"] = t.gasto_total - t.variable
        t["mc_pct"] = (t.ventas - t.variable) / t.ventas.replace(0, pd.NA)
        t["pe"] = t.fijo / t.mc_pct
        t["margen_seguridad"] = (t.ventas - t.pe) / t.ventas
        return t

    def sensitivity(self, vista, p0, p1, deltas=(-0.2, -0.1, 0, 0.1, 0.2)):
        k = self.kpis(vista, p0, p1)
        rows = []
        for d in deltas:
            cf = k["costo_fijo"] * (1 + d)
            mc = k["mc_pct"]
            pe = cf / mc if mc > 0 else float("nan")
            rows.append({"delta_CF": d, "costo_fijo": cf, "pe": pe,
                         "margen_seguridad": (k["ventas"] - pe) / k["ventas"]
                         if k["ventas"] else float("nan")})
        return pd.DataFrame(rows)

    # -- vertical analysis vs market --------------------------------------
    def vertical(self, vista, p0, p1):
        k = self.kpis(vista, p0, p1)
        ventas = k["ventas"] or 1.0
        dist = self.by_clasif(vista, p0, p1).set_index("clasificacion").monto.to_dict()
        rows = []
        for clas, (lo, hi) in MARKET_BANDS.items():
            real = dist.get(clas, 0.0)
            pct = real / ventas
            if pct > hi:
                sem = "🔴"; estado = "Sobre banda"
            elif pct < lo:
                sem = "🟡"; estado = "Bajo banda"
            else:
                sem = "🟢"; estado = "En banda"
            desv = pct - (hi if pct > hi else lo if pct < lo else pct)
            rows.append({"partida": clas, "monto": real, "pct_real": pct,
                         "banda_min": lo, "banda_max": hi,
                         "desviacion": desv, "semaforo": sem, "estado": estado})
        return pd.DataFrame(rows)

    # -- comparativa Auditada vs Gerente -----------------------------------
    def comparativa_kpis(self, p0, p1):
        a, g = self.kpis("Auditada", p0, p1), self.kpis("Gerente", p0, p1)
        keys = ["gasto_total", "gasto_no_nomina", "nomina", "costo_variable",
                "costo_fijo", "utilidad", "mc_pct", "pe"]
        rows = []
        for kk in keys:
            av, gv = a[kk], g[kk]
            diff = av - gv
            pct = diff / gv if gv else float("nan")
            rows.append({"indicador": kk, "auditada": av, "gerente": gv,
                         "dif_abs": diff, "dif_pct": pct})
        return pd.DataFrame(rows)

    def comparativa_clasif(self, p0, p1):
        a = self.by_clasif("Auditada", p0, p1).set_index("clasificacion").monto
        g = self.by_clasif("Gerente", p0, p1).set_index("clasificacion").monto
        df = pd.concat([a.rename("auditada"), g.rename("gerente")], axis=1).fillna(0)
        df["dif_abs"] = df.auditada - df.gerente
        df["dif_pct"] = df.dif_abs / df.gerente.replace(0, pd.NA)
        return df.sort_values("dif_abs", key=abs, ascending=False).reset_index()
