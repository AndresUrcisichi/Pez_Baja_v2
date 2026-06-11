# PEZ BAJA · Dashboard financiero

Dashboard Dash/Plotly con **tres vistas paralelas y persistentes** del gasto:

- **Auditada (Urci)** — vista principal/por defecto. Gastos no-nómina = hoja
  `compras` de `A_Data_Gastos_Pez_Baja.xlsx`.
- **Gerente (respaldo)** — gastos no-nómina = `c_Compras_Procesado.xlsx`
  (efectivo) + hoja `Procesado` de `C_Proveedores_Procesado.xlsx`.
- **Comparativa** — Auditada vs Gerente lado a lado, con diferencia $ y %.

La **nómina** (`CONSOLIDADO` de `A_HISTORICO NOMINAS…`) es fuente compartida y se
suma en **ambas** vistas. Las vistas nunca se suman entre sí; cada métrica
(clasificación, PE, vertical) se calcula de forma independiente por vista.

## Correr

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pezbaja.etl     # 1) limpia xlsx -> data/*.parquet + build_log
.venv/bin/python app.py             # 2) sirve en http://127.0.0.1:8050
```

Re-corre el ETL cuando cambien los .xlsx; la app lee los `.parquet` de `data/`.

## Estructura

| archivo | rol |
|---|---|
| `pezbaja/clean.py` | parseo robusto de fechas/importes/períodos |
| `pezbaja/classify.py` | diccionario de categorías + clasificador de texto gerente |
| `pezbaja/etl.py` | xlsx sucio → `ventas/gastos/nomina.parquet` + `build_log.txt` |
| `pezbaja/metrics.py` | KPIs, PE, vertical, comparativa (por vista) |
| `app.py` | UI Dash: 3 vistas × 4 módulos + rango de período global |

## Reglas de datos aplicadas

- **Granularidad mensual** (`periodo` = `YYYY-MM`) en ventas, gastos y nómina.
- **Nómina embebida en archivos del gerente se excluye** del gasto no-nómina
  (la nómina sale solo de la fuente compartida) — evita doble conteo. Ver
  `build_log.txt` (`nomina embebida excluida`).
- Gerente carece de columna Categoría → se infiere por palabras clave /
  proveedor hacia el **mismo diccionario** que Auditada (apples-to-apples).
  Lo no clasificado cae en `Otros/no identificado` (ver % en el log).
- Limpieza: encabezados, totales/subtotales embebidos, importes como texto,
  signos, NaN. Filas basura se descartan y se cuentan en el log.

## Deploy en Render

El repo ya trae `render.yaml`, `Procfile`, `runtime.txt` y los `.parquet` en
`data/` (la app arranca sin necesitar los `.xlsx`).

1. Sube el repo a GitHub (privado — contiene nómina y montos).
2. En Render: **New → Blueprint**, conecta el repo → detecta `render.yaml`.
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn app:server --bind 0.0.0.0:$PORT --workers 2`
   - Python 3.12.7 (fijado en `runtime.txt` / `PYTHON_VERSION`).
3. Plan free: el servicio se duerme tras inactividad (~50 s de arranque frío).

Para actualizar datos: re-corre el ETL local, commitea los `.parquet`, push →
Render redeploya solo.

### Contraseña (auth básica)

La app trae auth básica HTTP activada por variables de entorno. En Render define:

- `DASH_USER` = usuario
- `DASH_PASS` = contraseña

Con esas variables, el dashboard pide login. Si no están definidas (p. ej. en
local), la auth queda **deshabilitada**. Cámbialas cuando quieras desde el panel
de Render → Environment.

## Supuestos del modelo (editables)

- **Costo variable** = clasificación `MATERIA PRIMA`; **fijo** = el resto
  (OPEX, nómina/LABOR, administración, otros).
- `MC% = (ventas − variable) / ventas`; `PE($) = CF / MC%`;
  `margen_seguridad = (ventas − PE) / ventas`.
- **Bandas de mercado** (% de ventas) en `pezbaja/metrics.py → MARKET_BANDS`.
