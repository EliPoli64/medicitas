"""Datasets, gráficos y dashboard E2-9 sobre Hive ``analitica``. Idempotente.

Sin clics y sin OLTP: lo invoca ``bootstrap.sh``. Las fórmulas viven en
``METRICAS`` (re-agregan el grano profesional/servicio de ``VIRTUALES``).
"""
from __future__ import annotations

import json
import os
import sys

NOMBRE_DB = "analitica"
FISICOS = (
    "hecho_cita",
    "dim_clinica",
    "dim_servicio",
    "dim_profesional",
    "dim_fecha",
    "ultima_carga",
)
# dim_fecha es calendario compartido; ultima_carga física no tiene clínica.
# La tarjeta expuesta es el virtual ``ultima`` (ind_ultima_carga).
FISICOS_CON_CLINICA = (
    "hecho_cita",
    "dim_clinica",
    "dim_servicio",
    "dim_profesional",
)
FILTROS = ("clinica_id", "anio", "mes")
FILTROS_PERIODO_EXCLUYEN = ("CHART-ultima",)
GROUPBY = ("profesional_id", "servicio_id")
GRAFICOS = {
    "a": "a · Citas por estado",
    "b": "b · Ausentismo",
    "c": "c · Cancelación",
    "d": "d · Anticipación (horas)",
}
TITULO_ULTIMA = "Última carga"
SLUG = "indicadores"
TITULO = "MediCitas — indicadores"

_TABLA = {
    "a": "ind_conteo",
    "b": "ind_ausentismo",
    "c": "ind_cancelacion",
    "d": "ind_anticipacion",
    "ultima": "ind_ultima_carga",
}
_COMPONENTES = {
    "a": ("reservada", "atendida", "ausente", "cancelada", "reprogramada"),
    "b": ("atendidas", "ausentes"),
    "c": ("reservadas", "atendidas", "ausentes", "canceladas"),
    "d": ("sum_horas", "n_citas"),
}
_B = (
    "CASE WHEN SUM(atendidas) + SUM(ausentes) = 0 THEN NULL "
    "ELSE CAST(SUM(ausentes) AS DOUBLE) / (SUM(atendidas) + SUM(ausentes)) END"
)
_C = (
    "CASE WHEN SUM(reservadas) + SUM(atendidas) + SUM(ausentes) + SUM(canceladas) = 0 "
    "THEN NULL ELSE CAST(SUM(canceladas) AS DOUBLE) / (SUM(reservadas) + SUM(atendidas) "
    "+ SUM(ausentes) + SUM(canceladas)) END"
)
_D = "CASE WHEN SUM(n_citas) = 0 THEN NULL ELSE SUM(sum_horas) / SUM(n_citas) END"
METRICAS = {
    "b": {"label": "ausentismo", "sql": _B},
    "c": {"label": "cancelacion", "sql": _C},
    "d": {"label": "anticipacion_horas", "sql": _D},
}

_DESDE = """
FROM analitica.hecho_cita h
INNER JOIN analitica.dim_clinica dc ON h.clinica_sk = dc.clinica_sk
INNER JOIN analitica.dim_fecha df ON h.fecha_atencion_sk = df.fecha_sk
INNER JOIN analitica.dim_profesional dp ON h.profesional_sk = dp.profesional_sk
INNER JOIN analitica.dim_servicio ds ON h.servicio_sk = ds.servicio_sk
CROSS JOIN analitica.estado_publicacion ep
WHERE ep.estado = 'completo'
GROUP BY dc.identificador, df.anio, df.mes, dp.profesional_id, ds.servicio_id
""".strip()

VIRTUALES = {
    "a": f"""
SELECT
  dc.identificador AS clinica_id,
  df.anio,
  df.mes,
  dp.profesional_id,
  ds.servicio_id,
  SUM(CASE WHEN h.estado = 'reservada' THEN 1 ELSE 0 END) AS reservada,
  SUM(CASE WHEN h.estado = 'atendida' THEN 1 ELSE 0 END) AS atendida,
  SUM(CASE WHEN h.estado = 'ausente' THEN 1 ELSE 0 END) AS ausente,
  SUM(CASE WHEN h.estado = 'cancelada' THEN 1 ELSE 0 END) AS cancelada,
  SUM(CASE WHEN h.estado = 'reprogramada' THEN 1 ELSE 0 END) AS reprogramada
{_DESDE}
""".strip(),
    "b": f"""
SELECT
  dc.identificador AS clinica_id,
  df.anio,
  df.mes,
  dp.profesional_id,
  ds.servicio_id,
  SUM(CASE WHEN h.estado = 'atendida' THEN 1 ELSE 0 END) AS atendidas,
  SUM(CASE WHEN h.estado = 'ausente' THEN 1 ELSE 0 END) AS ausentes,
  CASE
    WHEN SUM(CASE WHEN h.estado IN ('atendida', 'ausente') THEN 1 ELSE 0 END) = 0 THEN NULL
    ELSE CAST(SUM(CASE WHEN h.estado = 'ausente' THEN 1 ELSE 0 END) AS DOUBLE)
      / SUM(CASE WHEN h.estado IN ('atendida', 'ausente') THEN 1 ELSE 0 END)
  END AS ausentismo
{_DESDE}
""".strip(),
    "c": f"""
SELECT
  dc.identificador AS clinica_id,
  df.anio,
  df.mes,
  dp.profesional_id,
  ds.servicio_id,
  SUM(CASE WHEN h.estado = 'reservada' THEN 1 ELSE 0 END) AS reservadas,
  SUM(CASE WHEN h.estado = 'atendida' THEN 1 ELSE 0 END) AS atendidas,
  SUM(CASE WHEN h.estado = 'ausente' THEN 1 ELSE 0 END) AS ausentes,
  SUM(CASE WHEN h.estado = 'cancelada' THEN 1 ELSE 0 END) AS canceladas,
  CASE
    WHEN SUM(CASE WHEN h.estado IN ('reservada', 'atendida', 'ausente', 'cancelada') THEN 1 ELSE 0 END) = 0
      THEN NULL
    ELSE CAST(SUM(CASE WHEN h.estado = 'cancelada' THEN 1 ELSE 0 END) AS DOUBLE)
      / SUM(CASE WHEN h.estado IN ('reservada', 'atendida', 'ausente', 'cancelada') THEN 1 ELSE 0 END)
  END AS cancelacion
{_DESDE}
""".strip(),
    "d": f"""
SELECT
  dc.identificador AS clinica_id,
  df.anio,
  df.mes,
  dp.profesional_id,
  ds.servicio_id,
  SUM(CASE WHEN h.estado <> 'reprogramada' THEN h.horas_anticipacion ELSE 0 END) AS sum_horas,
  SUM(CASE WHEN h.estado <> 'reprogramada' THEN 1 ELSE 0 END) AS n_citas,
  CASE
    WHEN SUM(CASE WHEN h.estado <> 'reprogramada' THEN 1 ELSE 0 END) = 0 THEN NULL
    ELSE AVG(CASE WHEN h.estado <> 'reprogramada' THEN h.horas_anticipacion END)
  END AS anticipacion_horas
{_DESDE}
""".strip(),
    "ultima": """
SELECT
  dc.identificador AS clinica_id,
  u.lote_id,
  u.completado_en,
  u.leidas,
  u.validas,
  u.rechazadas,
  u.aplicadas
FROM analitica.ultima_carga u
CROSS JOIN analitica.dim_clinica dc
CROSS JOIN analitica.estado_publicacion ep
WHERE ep.estado = 'completo'
""".strip(),
}

_DIMS = (
    ("clinica_id", "VARCHAR"),
    ("anio", "INTEGER"),
    ("mes", "INTEGER"),
    ("profesional_id", "VARCHAR"),
    ("servicio_id", "VARCHAR"),
)
_MEDIDAS = {
    "a": tuple((n, "INTEGER") for n in _COMPONENTES["a"]),
    "b": tuple((n, "INTEGER") for n in _COMPONENTES["b"]) + (("ausentismo", "DOUBLE"),),
    "c": tuple((n, "INTEGER") for n in _COMPONENTES["c"]) + (("cancelacion", "DOUBLE"),),
    "d": (("sum_horas", "DOUBLE"), ("n_citas", "INTEGER"), ("anticipacion_horas", "DOUBLE")),
}
_FISICO_COLS = {
    "hecho_cita": (
        ("clinica_id", "VARCHAR"),
        ("anio", "INTEGER"),
        ("mes", "INTEGER"),
        ("estado", "VARCHAR"),
        ("horas_anticipacion", "DOUBLE"),
    ),
    "dim_clinica": (
        ("clinica_id", "VARCHAR"),
        ("identificador", "VARCHAR"),
        ("clinica_sk", "VARCHAR"),
        ("nombre", "VARCHAR"),
    ),
    "dim_servicio": (
        ("clinica_id", "VARCHAR"),
        ("servicio_id", "VARCHAR"),
        ("servicio_sk", "VARCHAR"),
        ("nombre", "VARCHAR"),
    ),
    "dim_profesional": (
        ("clinica_id", "VARCHAR"),
        ("profesional_id", "VARCHAR"),
        ("profesional_sk", "VARCHAR"),
    ),
    "dim_fecha": (("fecha_sk", "INTEGER"), ("anio", "INTEGER"), ("mes", "INTEGER")),
    "ultima_carga": (
        ("lote_id", "VARCHAR"),
        ("completado_en", "TIMESTAMP"),
        ("leidas", "INTEGER"),
        ("validas", "INTEGER"),
        ("rechazadas", "INTEGER"),
        ("aplicadas", "INTEGER"),
    ),
}
_ULTIMA_COLS = (
    ("clinica_id", "VARCHAR"),
    ("lote_id", "VARCHAR"),
    ("completado_en", "TIMESTAMP"),
    ("leidas", "INTEGER"),
    ("validas", "INTEGER"),
    ("rechazadas", "INTEGER"),
    ("aplicadas", "INTEGER"),
)


def _columnas(letra: str):
    if letra == "ultima":
        return _ULTIMA_COLS
    return _DIMS + _MEDIDAS[letra]


def _metrica(sql: str, etiqueta: str) -> dict:
    return {
        "expressionType": "SQL",
        "sqlExpression": sql,
        "label": etiqueta,
        "hasCustomLabel": True,
    }


def _metricas_grafico(letra: str) -> list[dict]:
    if letra == "ultima":
        return [
            _metrica("MAX(completado_en)", "completado_en"),
            _metrica("MAX(lote_id)", "lote_id"),
            _metrica("MAX(aplicadas)", "aplicadas"),
        ]
    suma = [_metrica(f"SUM({nombre})", nombre) for nombre in _COMPONENTES[letra]]
    if letra in METRICAS:
        return [_metrica(METRICAS[letra]["sql"], METRICAS[letra]["label"]), *suma]
    return suma


def _params(dataset_id: int, letra: str) -> dict:
    groupby = [] if letra == "ultima" else list(GROUPBY)
    return {
        "datasource": f"{dataset_id}__table",
        "viz_type": "table",
        "query_mode": "aggregate",
        "groupby": groupby,
        "metrics": _metricas_grafico(letra),
        "percent_metrics": [],
        "adhoc_filters": [],
        "order_by_cols": [],
        "row_limit": 1000,
        "order_desc": True,
        "server_pagination": False,
        "show_totals": letra != "ultima",
        "include_search": False,
        "show_cell_bars": False,
        "color_pn": False,
        "time_range": "No filter",
        "granularity_sqla": None,
        "include_time": False,
    }


def _filtro(fid: str, nombre: str, columna: str, dataset_id: int, charts: list[int], excluded: list[int]) -> dict:
    return {
        "id": fid,
        "name": nombre,
        "filterType": "filter_select",
        "targets": [{"datasetId": dataset_id, "column": {"name": columna}}],
        "defaultDataMask": {"extraFormData": {}, "filterState": {}, "ownState": {}},
        "controlValues": {
            "enableEmptyFilter": False,
            "defaultToFirstItem": False,
            "multiSelect": False,
            "searchAllOptions": False,
            "inverseSelection": False,
        },
        "cascadeParentIds": [],
        "scope": {"rootPath": ["ROOT_ID"], "excluded": excluded},
        "type": "NATIVE_FILTER",
        "description": "",
        "chartsInScope": charts,
        "tabsInScope": [],
    }


def _posicion(ids: dict[str, int]) -> dict:
    def chart(cid: str, parent: str, letra: str, ancho: int, alto: int) -> dict:
        nombre = TITULO_ULTIMA if letra == "ultima" else GRAFICOS[letra]
        return {
            "type": "CHART",
            "id": cid,
            "children": [],
            "parents": ["ROOT_ID", "GRID_ID", parent],
            "meta": {"chartId": ids[letra], "height": alto, "width": ancho, "sliceName": nombre},
        }

    ultima = FILTROS_PERIODO_EXCLUYEN[0]
    return {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"type": "ROOT", "id": "ROOT_ID", "children": ["GRID_ID"]},
        "GRID_ID": {
            "type": "GRID",
            "id": "GRID_ID",
            "children": ["ROW-ultima", "ROW-ab", "ROW-cd"],
            "parents": ["ROOT_ID"],
        },
        "ROW-ultima": {
            "type": "ROW",
            "id": "ROW-ultima",
            "children": [ultima],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        },
        ultima: chart(ultima, "ROW-ultima", "ultima", 12, 28),
        "ROW-ab": {
            "type": "ROW",
            "id": "ROW-ab",
            "children": ["CHART-a", "CHART-b"],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        },
        "CHART-a": chart("CHART-a", "ROW-ab", "a", 6, 50),
        "CHART-b": chart("CHART-b", "ROW-ab", "b", 6, 50),
        "ROW-cd": {
            "type": "ROW",
            "id": "ROW-cd",
            "children": ["CHART-c", "CHART-d"],
            "parents": ["ROOT_ID", "GRID_ID"],
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
        },
        "CHART-c": chart("CHART-c", "ROW-cd", "c", 6, 50),
        "CHART-d": chart("CHART-d", "ROW-cd", "d", 6, 50),
    }


def _registrar() -> None:
    from superset.app import create_app

    app = create_app()
    with app.app_context():
        from superset import db, security_manager
        from superset.connectors.sqla.models import SqlaTable, TableColumn
        from superset.models.core import Database
        from superset.models.dashboard import Dashboard
        from superset.models.slice import Slice

        database = db.session.query(Database).filter_by(database_name=NOMBRE_DB).one_or_none()
        if database is None:
            raise SystemExit(f"dashboard: no existe la conexión {NOMBRE_DB}")
        usuario = os.environ.get("SUPERSET_ADMIN_USERNAME", "admin")
        dueno = security_manager.find_user(username=usuario)
        if dueno is None:
            raise SystemExit(f"dashboard: no existe el usuario {usuario}")

        def columnas(ds: SqlaTable, spec: tuple[tuple[str, str], ...]) -> None:
            for col in list(ds.columns):
                db.session.delete(col)
            db.session.flush()
            for nombre, tipo in spec:
                ds.columns.append(
                    TableColumn(
                        column_name=nombre,
                        type=tipo,
                        is_dttm=False,
                        filterable=True,
                        groupby=True,
                        is_active=True,
                    )
                )

        def dataset(nombre: str, sql: str | None, spec: tuple[tuple[str, str], ...]) -> SqlaTable:
            ds = (
                db.session.query(SqlaTable)
                .filter_by(database_id=database.id, table_name=nombre)
                .one_or_none()
            )
            if ds is None:
                ds = SqlaTable(table_name=nombre, database=database)
                db.session.add(ds)
            ds.database = database
            ds.schema = None
            ds.sql = sql
            ds.is_sqllab_view = False
            ds.cache_timeout = -1
            ds.filter_select_enabled = True
            ds.owners = [dueno]
            db.session.flush()
            ds.perm = ds.get_perm()
            ds.schema_perm = ds.get_schema_perm()
            ds.catalog_perm = ds.get_catalog_perm()
            columnas(ds, spec)
            return ds

        fisicos = {nombre: dataset(nombre, None, _FISICO_COLS[nombre]) for nombre in FISICOS}
        virtuales = {
            letra: dataset(_TABLA[letra], VIRTUALES[letra], _columnas(letra)) for letra in VIRTUALES
        }
        del fisicos

        def grafico(letra: str, ds: SqlaTable, descripcion: str) -> Slice:
            nombre = TITULO_ULTIMA if letra == "ultima" else GRAFICOS[letra]
            sl = db.session.query(Slice).filter_by(slice_name=nombre).one_or_none()
            if sl is None:
                sl = Slice(slice_name=nombre, datasource_type="table")
                db.session.add(sl)
            sl.datasource_id = ds.id
            sl.datasource_type = "table"
            sl.datasource_name = ds.table_name
            sl.viz_type = "table"
            sl.params = json.dumps(_params(ds.id, letra), ensure_ascii=False)
            sl.description = descripcion
            sl.cache_timeout = -1
            sl.perm = ds.perm
            sl.schema_perm = ds.schema_perm
            sl.catalog_perm = ds.catalog_perm
            sl.owners = [dueno]
            db.session.flush()
            return sl

        slices = {
            "a": grafico("a", virtuales["a"], "Cantidad de citas por último estado."),
            "b": grafico(
                "b",
                virtuales["b"],
                "Ausentes / (atendidas + ausentes). NULL si el denominador es 0.",
            ),
            "c": grafico(
                "c",
                virtuales["c"],
                "Canceladas / (reservadas + atendidas + ausentes + canceladas), sin reprogramadas. NULL si el denominador es 0.",
            ),
            "d": grafico(
                "d",
                virtuales["d"],
                "Promedio de horas entre creación y atención programada, sin reprogramadas. NULL si no hay citas.",
            ),
            "ultima": grafico(
                "ultima",
                virtuales["ultima"],
                "Momento en que terminó la última carga de la capa analítica. No es tiempo real.",
            ),
        }
        ids = {letra: sl.id for letra, sl in slices.items()}
        indicadores = [ids[letra] for letra in ("a", "b", "c", "d")]
        dash = db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        if dash is None:
            dash = Dashboard(dashboard_title=TITULO, slug=SLUG)
            db.session.add(dash)
        dash.dashboard_title = TITULO
        dash.published = True
        dash.description = (
            "Indicadores E2-9 del warehouse analitico. Filtros de clínica, año y mes. "
            "Cada gráfico desglosa por profesional y servicio; el total de clínica/mes "
            "es la misma agregación que jobs.indicadores.verificar. "
            "La tarjeta de última carga y los indicadores no se sirven durante una "
            "publicación pendiente."
        )
        dash.slices = list(slices.values())
        dash.owners = [dueno]
        dash.position_json = json.dumps(_posicion(ids), ensure_ascii=False)
        filtros = [
            _filtro("NATIVE_FILTER-clinica", "Clínica", "clinica_id", virtuales["a"].id, list(ids.values()), []),
            _filtro("NATIVE_FILTER-anio", "Año", "anio", virtuales["a"].id, indicadores, [ids["ultima"]]),
            _filtro("NATIVE_FILTER-mes", "Mes", "mes", virtuales["a"].id, indicadores, [ids["ultima"]]),
        ]
        dash.json_metadata = json.dumps(
            {
                "native_filter_configuration": filtros,
                "timed_refresh_immune_slices": [],
                "expanded_slices": {},
                "refresh_frequency": 0,
                "color_scheme": "",
                "label_colors": {},
                "shared_label_colors": {},
                "cross_filters_enabled": False,
                "chart_configuration": {},
                "global_chart_configuration": {
                    "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
                    "chartsInScope": list(ids.values()),
                },
            },
            ensure_ascii=False,
        )
        db.session.commit()


def main() -> None:
    _registrar()
    print(f"bootstrap: dashboard {SLUG} listo ({NOMBRE_DB})")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        print(f"bootstrap: dashboard falló: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
