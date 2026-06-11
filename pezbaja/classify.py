"""Shared expense category dictionary + gerente free-text classifier.

The AUDITADA source already carries Categoria + Clasificación. The GERENTE
sources (efectivo concepts, proveedores rows) do NOT, so we infer Categoria
from concept/product/proveedor text using ordered keyword rules, then map to
Clasificación through the same dictionary -> apples-to-apples comparison.
"""
from __future__ import annotations
import unicodedata
import openpyxl

OTROS = "Otros/no identificado"


def norm(s) -> str:
    if s is None:
        return ""
    s = str(s).strip().lower()
    s = "".join(c for c in unicodedata.normalize("NFD", s)
                if unicodedata.category(c) != "Mn")
    return s


def load_category_dict(path: str) -> dict:
    """Read 'clasificación de gastos' sheet -> {Categoria: Clasificación}.

    Returns mapping keyed by NORMALIZED categoria for robust lookup, plus a
    'canonical' map normalized->original display name.
    """
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["clasificación de gastos"]
    cat2clas, canon = {}, {}
    for row in list(ws.iter_rows(values_only=True))[1:]:
        cat, clas = row[0], row[1]
        if cat and clas:
            cat2clas[norm(cat)] = str(clas).strip()
            canon[norm(cat)] = str(cat).strip()
    wb.close()
    # ensure OTROS exists
    cat2clas.setdefault(norm(OTROS), "otros y no deducibles")
    canon.setdefault(norm(OTROS), OTROS)
    return {"cat2clas": cat2clas, "canon": canon}


def clasif_of(categoria: str, catdict: dict) -> str:
    return catdict["cat2clas"].get(norm(categoria), "otros y no deducibles")


# ordered (substring, Categoria). First hit wins. Keep Categoria names aligned
# with the auditada dictionary so Clasificación lookup succeeds.
_RULES = [
    ("recolec", "Servicios y mantenimiento"),
    ("basura", "Servicios y mantenimiento"),
    ("basuira", "Servicios y mantenimiento"),
    ("gasolina", "Servicios y mantenimiento"),
    ("gas carrito", "Servicios y mantenimiento"),
    ("gas tanque", "Servicios y mantenimiento"),
    ("manten", "Servicios y mantenimiento"),
    ("renta", "Servicios y mantenimiento"),
    ("luz", "Servicios y mantenimiento"),
    ("agua", "Bebidas"),
    ("garrafon", "Bebidas"),
    ("galon", "Bebidas"),
    ("cerveza", "Bebidas"),
    ("refresco", "Bebidas"),
    ("coca", "Bebidas"),
    ("cafe", "Cafe"),
    ("tortilla", "Tortilleria"),
    ("tostada", "Tostaderia"),
    ("tostader", "Tostaderia"),
    ("hielo", "Hielo "),
    ("pescado", "Mariscos y pescados"),
    ("cochito", "Mariscos y pescados"),
    ("camaron", "Mariscos y pescados"),
    ("almeja", "Mariscos y pescados"),
    ("ostion", "Mariscos y pescados"),
    ("pulpo", "Mariscos y pescados"),
    ("callo", "Mariscos y pescados"),
    ("jaiba", "Mariscos y pescados"),
    ("marisco", "Mariscos y pescados"),
    ("chicharron", "Mariscos y pescados"),
    ("manta", "Mariscos y pescados"),
    ("verdura", "Verdura"),
    ("fruta", "Verdura"),
    ("limon", "Verdura"),
    ("cebolla", "Verdura"),
    ("tomate", "Verdura"),
    ("aguacate", "Verdura"),
    ("papeleria", "Papeleria e impresion"),
    ("impres", "Papeleria e impresion"),
    ("limpieza", "Limpieza y sanitizacion"),
    ("cloro", "Limpieza y sanitizacion"),
    ("jabon", "Limpieza y sanitizacion"),
    ("sanitiz", "Limpieza y sanitizacion"),
    ("desechable", "Desechables y empaque"),
    ("vaso", "Desechables y empaque"),
    ("bolsa", "Desechables y empaque"),
    ("servilleta", "Desechables y empaque"),
    ("empaque", "Desechables y empaque"),
    ("utensilio", "Utensilios y equipo"),
    ("equipo", "Utensilios y equipo"),
    ("impuesto", "Impuestos y permisos"),
    ("permiso", "Impuestos y permisos"),
    ("propina", "Clima laboral"),
    ("cubre turno", "Clima laboral"),
    ("luces", "Decoracion y temporada"),
    ("esfera", "Decoracion y temporada"),
    ("decora", "Decoracion y temporada"),
    ("abarrote", "Abarrotes y despensa"),
    ("despensa", "Abarrotes y despensa"),
    ("almacen", "Abarrotes y despensa"),
    ("victoria", "Abarrotes y despensa"),
    ("pescaderia", "Mariscos y pescados"),
    ("marlin", "Mariscos y pescados"),
    ("proteccion civil", "Impuestos y permisos"),
    ("fumigacion", "Servicios y mantenimiento"),
    ("evento", "Clima laboral"),
    ("salsera", "Utensilios y equipo"),
    ("carne", "Carnes y embutidos"),
    ("embutido", "Carnes y embutidos"),
    ("postre", "Postres y dulces"),
    ("dulce", "Postres y dulces"),
    ("donacion", "Donaciones"),
    ("insumos", "Abarrotes y despensa"),  # generic supplies -> materia prima
]

# concepts that are PAYROLL embedded in gerente cash files. Nómina must come
# ONLY from the shared CONSOLIDADO (archivo 3); drop these to avoid double-count.
NOMINA_KEYWORDS = ("nomina", "aguinaldo")


def is_nomina_text(*texts) -> bool:
    blob = " ".join(norm(t) for t in texts if t)
    return any(k in blob for k in NOMINA_KEYWORDS)

# proveedor-level fallback for the gerente proveedores sheet
_PROV = {
    "pescaderia pacifico": "Mariscos y pescados",
    "jorge ojeda": "Mariscos y pescados",
    "profe": "Mariscos y pescados",
    "barranqueno": "Hielo ",
    "frutas gala": "Verdura",
    "servicios blanco": "Servicios y mantenimiento",
    "purificadora san jose": "Bebidas",
}


def classify_text(*texts) -> str | None:
    """Return Categoria from first matching keyword across given text fields."""
    blob = " ".join(norm(t) for t in texts if t)
    for kw, cat in _RULES:
        if kw in blob:
            return cat
    return None


def classify_gerente(concepto=None, producto=None, descripcion=None,
                     proveedor=None) -> str:
    cat = classify_text(producto, descripcion, concepto)
    if cat:
        return cat
    if proveedor:
        cat = _PROV.get(norm(proveedor))
        if cat:
            return cat
    return OTROS
