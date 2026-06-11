"""PEZ BAJA — Dashboard financiero (Dash/Plotly).

Tres vistas: Auditada (Urci, por defecto) · Gerente (respaldo) · Comparativa.
Auditada y Gerente comparten 4 módulos calculados de forma independiente;
la nómina se suma en ambas. Control global de rango de período.

Correr:  python app.py   ->  http://127.0.0.1:8050
"""
from __future__ import annotations
import io
import os
import datetime as dt
import pandas as pd
import dash
from dash import dcc, html, dash_table, Input, Output, State, ctx, no_update
from flask import request, Response
import plotly.graph_objects as go
import plotly.express as px

from pezbaja.metrics import Model, MARKET_BANDS

m = Model()
PERIODS = m.periods()                      # eje significativo = períodos con ventas
# nombre visible de cada vista (las llaves internas no cambian)
VIEW_LABEL = {"Auditada": "Auditada", "Gerente": "Christian"}
PCOLOR = {"Auditada": "#1f6feb", "Gerente": "#d29922"}

_N = len(PERIODS)
PRESET_OPTIONS = [
    {"label": "Todo el período", "value": "all"},
    {"label": "Últimos 6 meses", "value": "6"},
    {"label": "Últimos 3 meses", "value": "3"},
    {"label": "Último mes", "value": "1"},
]
# año actual como preset si aplica
for _yr in sorted({p[:4] for p in PERIODS}):
    PRESET_OPTIONS.append({"label": f"Año {_yr}", "value": f"y{_yr}"})


def preset_range(value):
    """preset -> [i, j] índices sobre PERIODS."""
    last = _N - 1
    if value == "all":
        return [0, last]
    if value and value.startswith("y"):
        idx = [i for i, p in enumerate(PERIODS) if p[:4] == value[1:]]
        return [idx[0], idx[-1]] if idx else [0, last]
    try:
        k = int(value)
        return [max(0, last - k + 1), last]
    except (TypeError, ValueError):
        return [0, last]
CLASIF_COLORS = {
    "MATERIA PRIMA": "#2f81f7", "LABOR": "#a371f7", "OPEX": "#3fb950",
    "Gastos de administración": "#db6d28", "otros y no deducibles": "#8b949e",
    "Gastos de administración y venta": "#db6d28",
}

app = dash.Dash(__name__, title="PEZ BAJA · Finanzas")
server = app.server

# --- auth básica opcional (vía env DASH_USER / DASH_PASS). Off si no hay env --
_AUTH_USER = os.environ.get("DASH_USER")
_AUTH_PASS = os.environ.get("DASH_PASS")


@server.before_request
def _require_auth():
    if not _AUTH_USER:                       # sin credenciales -> auth deshabilitada
        return None
    a = request.authorization
    if a and a.username == _AUTH_USER and a.password == _AUTH_PASS:
        return None
    return Response("Acceso restringido", 401,
                    {"WWW-Authenticate": 'Basic realm="PEZ BAJA"'})


# ----------------------------------------------------------------- helpers
def money(x):
    if x != x:  # nan
        return "—"
    return f"${x:,.0f}"


def pct(x, d=1):
    if x != x:
        return "—"
    return f"{x*100:.{d}f}%"


def kpi_card(label, value, sub=None, tone="neutral"):
    color = {"good": "#1a7f37", "bad": "#cf222e", "neutral": "#1f2328"}[tone]
    return html.Div(className="kpi", children=[
        html.Div(label, className="kpi-label"),
        html.Div(value, className="kpi-value", style={"color": color}),
        html.Div(sub or "", className="kpi-sub"),
    ])


def section(title, *children):
    return html.Div(className="section", children=[
        html.H3(title), *children])


# ----------------------------------------------------------------- figures
def fig_trend(t, vista):
    f = go.Figure()
    f.add_bar(x=t.periodo, y=t.no_nomina, name="Gasto no-nómina",
              marker_color="#6e7681")
    f.add_bar(x=t.periodo, y=t.nomina, name="Nómina", marker_color="#a371f7")
    f.add_trace(go.Scatter(x=t.periodo, y=t.ventas, name="Ventas",
                mode="lines+markers", line=dict(color="#3fb950", width=3)))
    f.update_layout(barmode="stack", title="Tendencia mensual: ventas vs gastos",
                    **_LAYOUT)
    return f


def fig_dona(dist):
    f = go.Figure(go.Pie(labels=dist.clasificacion, values=dist.monto, hole=.55,
                  marker_colors=[CLASIF_COLORS.get(c, "#8b949e")
                                 for c in dist.clasificacion]))
    f.update_layout(title="Distribución del gasto", **_LAYOUT)
    return f


def fig_clasif_trend(ct):
    f = px.bar(ct, x="periodo", y="monto", color="clasificacion",
               color_discrete_map=CLASIF_COLORS, title="Evolución por clasificación")
    f.update_layout(barmode="stack", **_LAYOUT)
    return f


def fig_top_prov(tp):
    tp = tp.sort_values("monto")
    f = go.Figure(go.Bar(x=tp.monto, y=tp.proveedor, orientation="h",
                  marker_color="#2f81f7"))
    f.update_layout(title="Top proveedores", **_LAYOUT)
    return f


def fig_pe(pt, vista):
    f = go.Figure()
    f.add_bar(x=pt.periodo, y=pt.ventas, name="Ventas", marker_color="#3fb950")
    f.add_trace(go.Scatter(x=pt.periodo, y=pt.pe, name="Punto de equilibrio",
                mode="lines+markers", line=dict(color="#f85149", width=3, dash="dash")))
    f.update_layout(title="Ventas vs Punto de equilibrio", **_LAYOUT)
    return f


def fig_vertical(vt):
    f = go.Figure()
    f.add_trace(go.Bar(x=vt.partida, y=vt.pct_real, name="% real",
                marker_color=[{"🟢": "#3fb950", "🟡": "#d29922", "🔴": "#f85149"}[s]
                              for s in vt.semaforo]))
    f.add_trace(go.Scatter(x=vt.partida, y=vt.banda_max, name="Banda máx mercado",
                mode="markers", marker=dict(symbol="line-ew", size=40,
                line=dict(color="#8b949e", width=2))))
    f.add_trace(go.Scatter(x=vt.partida, y=vt.banda_min, name="Banda mín mercado",
                mode="markers", marker=dict(symbol="line-ew", size=40,
                line=dict(color="#444c56", width=2))))
    f.update_layout(title="Análisis vertical vs banda de mercado (% de ventas)",
                    yaxis_tickformat=".0%", **_LAYOUT)
    return f


_LAYOUT = dict(
    template="plotly_white", paper_bgcolor="#ffffff", plot_bgcolor="#ffffff",
    font=dict(color="#1f2328"), margin=dict(l=40, r=20, t=50, b=40),
    legend=dict(orientation="h", y=-0.2), height=380,
)


def _table(df, money_cols=(), pct_cols=(), **kw):
    d = df.copy()
    for c in money_cols:
        if c in d:
            d[c] = d[c].map(money)
    for c in pct_cols:
        if c in d:
            d[c] = d[c].map(lambda x: pct(x))
    return dash_table.DataTable(
        data=d.to_dict("records"),
        columns=[{"name": c, "id": c} for c in d.columns],
        style_as_list_view=True,
        style_header={"backgroundColor": "#f6f8fa", "color": "#1f2328",
                      "fontWeight": "bold", "borderBottom": "1px solid #d0d7de"},
        style_cell={"backgroundColor": "#ffffff", "color": "#1f2328",
                    "borderBottom": "1px solid #eaeef2", "padding": "6px 10px",
                    "fontFamily": "system-ui", "fontSize": "13px"},
        style_data_conditional=[{"if": {"row_index": "odd"},
                                 "backgroundColor": "#f6f8fa"}],
        **kw)


# ----------------------------------------------------------------- modules
def view_layout(vista, p0, p1):
    k = m.kpis(vista, p0, p1)
    tone_u = "good" if k["utilidad"] >= 0 else "bad"
    tone_ms = "good" if (k["margen_seguridad"] == k["margen_seguridad"]
                         and k["margen_seguridad"] >= 0) else "bad"

    # 1 · resumen ejecutivo
    resumen = section(
        "1 · Resumen ejecutivo",
        html.Div(className="kpi-row", children=[
            kpi_card("Ventas", money(k["ventas"])),
            kpi_card("Gasto total", money(k["gasto_total"]),
                     f"No-nómina {money(k['gasto_no_nomina'])} · Nómina {money(k['nomina'])}"),
            kpi_card("Utilidad", money(k["utilidad"]), pct(k["margen_util_pct"]), tone_u),
            kpi_card("MC %", pct(k["mc_pct"]), "Margen de contribución"),
            kpi_card("Punto equilibrio", money(k["pe"]), "ventas necesarias"),
            kpi_card("Margen seguridad", pct(k["margen_seguridad"]), None, tone_ms),
        ]),
        html.Div(className="grid-2", children=[
            dcc.Graph(figure=fig_trend(m.trend(vista, p0, p1), vista)),
            dcc.Graph(figure=fig_dona(m.by_clasif(vista, p0, p1))),
        ]),
    )

    # 2 · gastos por clasificación
    cat = m.by_categoria(vista, p0, p1)
    gastos = section(
        "2 · Gastos por clasificación",
        html.Div(className="grid-2", children=[
            dcc.Graph(figure=fig_clasif_trend(m.clasif_trend(vista, p0, p1))),
            dcc.Graph(figure=fig_top_prov(m.top_proveedores(vista, p0, p1))),
        ]),
        html.H4("Desglose por categoría"),
        _table(cat, money_cols=["monto"], page_size=12, sort_action="native",
               filter_action="native"),
    )

    # 3 · punto de equilibrio
    pt = m.pe_table(vista, p0, p1)[
        ["periodo", "ventas", "variable", "fijo", "mc_pct", "pe", "margen_seguridad"]]
    sens = m.sensitivity(vista, p0, p1)
    pe = section(
        "3 · Punto de equilibrio",
        dcc.Graph(figure=fig_pe(m.pe_table(vista, p0, p1), vista)),
        html.Div(className="grid-2", children=[
            html.Div([html.H4("Mensual: ventas vs PE"),
                      _table(pt, money_cols=["ventas", "variable", "fijo", "pe"],
                             pct_cols=["mc_pct", "margen_seguridad"], page_size=14)]),
            html.Div([html.H4("Sensibilidad (Costo Fijo ±%)"),
                      _table(sens, money_cols=["costo_fijo", "pe"],
                             pct_cols=["delta_CF", "margen_seguridad"])]),
        ]),
    )

    # 4 · análisis vertical vs mercado
    vt = m.vertical(vista, p0, p1)
    vtab = vt[["semaforo", "partida", "pct_real", "banda_min", "banda_max",
               "desviacion", "estado", "monto"]]
    vertical = section(
        "4 · Análisis vertical vs mercado",
        dcc.Graph(figure=fig_vertical(vt)),
        _table(vtab, money_cols=["monto"],
               pct_cols=["pct_real", "banda_min", "banda_max", "desviacion"]),
    )

    return html.Div([resumen, gastos, pe, vertical])


def comparativa_layout(p0, p1):
    ka, kg = m.kpis("Auditada", p0, p1), m.kpis("Gerente", p0, p1)
    diff_u = ka["utilidad"] - kg["utilidad"]
    cards = html.Div(className="kpi-row", children=[
        kpi_card("Gasto total · dif", money(ka["gasto_total"] - kg["gasto_total"]),
                 f"Aud {money(ka['gasto_total'])} vs Christian {money(kg['gasto_total'])}",
                 "bad" if ka["gasto_total"] > kg["gasto_total"] else "good"),
        kpi_card("Utilidad · dif", money(diff_u),
                 f"Aud {money(ka['utilidad'])} vs Christian {money(kg['utilidad'])}",
                 "bad" if diff_u < 0 else "good"),
        kpi_card("MC % · Aud vs Christian", f"{pct(ka['mc_pct'])} / {pct(kg['mc_pct'])}"),
        kpi_card("PE · Aud vs Christian", f"{money(ka['pe'])} / {money(kg['pe'])}"),
    ])

    ck = m.comparativa_kpis(p0, p1)
    cc = m.comparativa_clasif(p0, p1)

    # side-by-side gasto por clasificación
    f = go.Figure()
    f.add_bar(x=cc.clasificacion, y=cc.auditada, name="Auditada",
              marker_color=PCOLOR["Auditada"])
    f.add_bar(x=cc.clasificacion, y=cc.gerente, name="Christian",
              marker_color=PCOLOR["Gerente"])
    f.update_layout(barmode="group",
                    title="Gasto por clasificación: Auditada vs Christian",
                    **_LAYOUT)

    cc = cc.rename(columns={"gerente": "christian"})
    ck = ck.rename(columns={"gerente": "christian"})
    return html.Div([
        section("Indicadores clave — Auditada vs Christian", cards),
        section("Gasto por clasificación", dcc.Graph(figure=f),
                _table(cc, money_cols=["auditada", "christian", "dif_abs"],
                       pct_cols=["dif_pct"])),
        section("Tabla comparativa de indicadores",
                _table(ck, money_cols=["auditada", "christian", "dif_abs"],
                       pct_cols=["dif_pct"])),
        html.P("Las partidas con mayor diferencia están al inicio de la tabla "
               "de clasificación. La nómina es idéntica en ambas vistas (fuente "
               "compartida); las diferencias provienen del gasto no-nómina.",
               className="note"),
    ])


# ----------------------------------------------------------------- layout
app.layout = html.Div(className="app", children=[
    html.Div(className="topbar", children=[
        html.Div("🐟 PEZ BAJA · Dashboard financiero", className="brand"),
        dcc.Tabs(id="vista", value="Auditada", className="tabs", children=[
            dcc.Tab(label="Auditada", value="Auditada"),
            dcc.Tab(label="Christian", value="Gerente"),
            dcc.Tab(label="Comparativa", value="Comparativa"),
        ]),
    ]),
    html.Div(className="period-bar", children=[
        html.Div(className="period-controls", children=[
            html.Span("Rango rápido:", className="period-label"),
            dcc.Dropdown(id="preset", clearable=False, className="dd dd-preset",
                         value="all", options=PRESET_OPTIONS),
            html.Span("De:", className="period-label"),
            dcc.Dropdown(id="p_from", clearable=False, className="dd",
                         value=PERIODS[0],
                         options=[{"label": p, "value": p} for p in PERIODS]),
            html.Span("a:", className="period-label"),
            dcc.Dropdown(id="p_to", clearable=False, className="dd",
                         value=PERIODS[-1],
                         options=[{"label": p, "value": p} for p in PERIODS]),
            html.Button("⬇ Exportar a Excel", id="btn-export",
                        className="btn-export", n_clicks=0),
            dcc.Download(id="download"),
        ]),
        dcc.RangeSlider(
            id="period", min=0, max=len(PERIODS) - 1, step=1,
            value=[0, len(PERIODS) - 1],
            marks={i: p for i, p in enumerate(PERIODS)},
            allowCross=False),
    ]),
    dcc.Loading(html.Div(id="content", className="content")),
    html.Div("Vista por defecto: Auditada. Variable = MATERIA PRIMA; "
             "fijo = resto (incl. nómina). Bandas de mercado editables en "
             "metrics.MARKET_BANDS.", className="footer"),
])


# -- sincroniza preset / dropdowns De-a / slider (fuente única = slider) -----
@app.callback(
    Output("period", "value"),
    Output("p_from", "value"), Output("p_to", "value"),
    Input("preset", "value"),
    Input("p_from", "value"), Input("p_to", "value"),
    Input("period", "value"),
    prevent_initial_call=True,
)
def sync_period(preset, pfrom, pto, slider):
    src = ctx.triggered_id
    if src == "preset":
        i, j = preset_range(preset)
    elif src in ("p_from", "p_to"):
        i, j = PERIODS.index(pfrom), PERIODS.index(pto)
        if i > j:                       # corrige cruce
            i, j = (j, i) if src == "p_from" else (i, i)
    else:                               # slider
        i, j = slider
    return [i, j], PERIODS[i], PERIODS[j]


@app.callback(Output("content", "children"),
              Input("vista", "value"), Input("period", "value"))
def render(vista, prange):
    p0, p1 = PERIODS[prange[0]], PERIODS[prange[1]]
    if vista == "Comparativa":
        return comparativa_layout(p0, p1)
    return view_layout(vista, p0, p1)


# -- exportar a Excel la vista + rango actuales ------------------------------
@app.callback(
    Output("download", "data"),
    Input("btn-export", "n_clicks"),
    State("vista", "value"), State("period", "value"),
    prevent_initial_call=True,
)
def export_excel(n, vista, prange):
    if not n:
        return no_update
    p0, p1 = PERIODS[prange[0]], PERIODS[prange[1]]
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M")

    def _write(buf):
        with pd.ExcelWriter(buf, engine="openpyxl") as xl:
            if vista == "Comparativa":
                m.comparativa_kpis(p0, p1).to_excel(xl, sheet_name="KPIs_comparativa", index=False)
                m.comparativa_clasif(p0, p1).to_excel(xl, sheet_name="Clasificacion_dif", index=False)
            else:
                pd.DataFrame([m.kpis(vista, p0, p1)]).T.reset_index() \
                    .rename(columns={"index": "indicador", 0: "valor"}) \
                    .to_excel(xl, sheet_name="KPIs", index=False)
                m.trend(vista, p0, p1).to_excel(xl, sheet_name="Tendencia_mensual", index=False)
                m.by_categoria(vista, p0, p1).to_excel(xl, sheet_name="Gasto_categoria", index=False)
                m.by_clasif(vista, p0, p1).to_excel(xl, sheet_name="Gasto_clasificacion", index=False)
                m.pe_table(vista, p0, p1).to_excel(xl, sheet_name="Punto_equilibrio", index=False)
                m.vertical(vista, p0, p1).to_excel(xl, sheet_name="Analisis_vertical", index=False)
                m.top_proveedores(vista, p0, p1).to_excel(xl, sheet_name="Top_proveedores", index=False)
                m.drill(vista, p0, p1).to_excel(xl, sheet_name="Detalle_gastos", index=False)

    label = VIEW_LABEL.get(vista, vista)
    fname = f"PEZBAJA_{label}_{p0}_a_{p1}_{stamp}.xlsx"
    return dcc.send_bytes(_write, fname)


if __name__ == "__main__":
    app.run(debug=False, host="127.0.0.1", port=8050)
