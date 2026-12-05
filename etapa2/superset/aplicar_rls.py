"""Roles de clínica, usuarios locales y RLS. Idempotente.

Lo invoca ``bootstrap.sh`` dentro del proceso (``create_app``), no por la API.
Las cuentas salen del entorno y solo existen en Superset.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

_DIR = Path(__file__).resolve().parent
_CLINICA = re.compile(r"clinica-[a-z0-9]+")
# Gamma trae SQL Lab (costo/formato) y lectura de RLS. Una clínica no edita
# datasets, conexiones ni reglas, ni abre SQL Lab.
_VISTAS_FUERA = {"SQLLab", "SQL Editor", "SavedQuery", "Query", "RowLevelSecurity", "Row Level Security"}
_EDICION = {"can_write", "can_delete", "can_edit"}
_RECURSOS_EDICION = {
    "Dataset",
    "Database",
    "RowLevelSecurity",
    "Row Level Security",
    "Chart",
    "Dashboard",
}
_ACCESO_GLOBAL = {
    "all_datasource_access",
    "all_database_access",
    "datasource_access",
    "schema_access",
    "catalog_access",
}


def _credencial(rol: str) -> tuple[str, str]:
    sufijo = rol.split("_", 1)[1].upper()
    usuario = os.environ.get(f"SUPERSET_CLINICA_{sufijo}_USERNAME") or rol
    clave = os.environ.get(f"SUPERSET_CLINICA_{sufijo}_PASSWORD") or usuario
    return usuario, clave


def _definiciones() -> list[dict]:
    archivos = sorted(_DIR.joinpath("rls").glob("*.json"))
    if not archivos:
        raise SystemExit("rls: no hay definiciones en rls/*.json")
    return [json.loads(ruta.read_text(encoding="utf-8")) for ruta in archivos]


def _base_gamma(gamma) -> list:
    salida = []
    for pv in gamma.permissions:
        nombre = pv.permission.name
        vista = pv.view_menu.name
        if vista in _VISTAS_FUERA or nombre in _ACCESO_GLOBAL:
            continue
        if nombre in _EDICION and vista in _RECURSOS_EDICION:
            continue
        salida.append(pv)
    return salida


def _permiso_dataset(security_manager, perm: str):
    pv = security_manager.find_permission_view_menu("datasource_access", perm)
    if pv is None:
        security_manager.add_permission_view_menu("datasource_access", perm)
        pv = security_manager.find_permission_view_menu("datasource_access", perm)
    if pv is None:
        raise SystemExit(f"rls: no se pudo crear datasource_access para {perm}")
    return pv


def _registrar() -> None:
    from werkzeug.security import generate_password_hash

    from superset.app import create_app

    definiciones = _definiciones()
    app = create_app()
    with app.app_context():
        from superset import db, security_manager
        from superset.connectors.sqla.models import RowLevelSecurityFilter, SqlaTable
        from superset.models.dashboard import Dashboard
        from superset.utils.core import RowLevelSecurityFilterType

        gamma = security_manager.find_role("Gamma")
        if gamma is None:
            raise SystemExit("rls: no existe el rol Gamma (superset init)")
        base = _base_gamma(gamma)
        dash = db.session.query(Dashboard).filter_by(slug="indicadores").one_or_none()
        if dash is None:
            raise SystemExit("rls: no existe el dashboard indicadores")
        tablas = {t.table_name: t for t in db.session.query(SqlaTable).all()}
        por_id = {t.id: t for t in tablas.values()}

        def tiene_clinica(ds: SqlaTable) -> bool:
            return any(col.column_name == "clinica_id" for col in ds.columns)

        con_clinica = {nombre for nombre, ds in tablas.items() if tiene_clinica(ds)}
        usados: set[str] = set()
        for sl in dash.slices:
            ds = por_id.get(sl.datasource_id) or tablas.get(sl.datasource_name)
            if ds is None or not tiene_clinica(ds):
                cual = ds.table_name if ds is not None else sl.datasource_id
                raise SystemExit(f"rls: {sl.slice_name} depende de {cual} sin clinica_id")
            usados.add(ds.table_name)

        nombres: set[str] = set()
        for definicion in definiciones:
            rol_nombre = definicion["rol"]
            clinica_id = definicion["clinica_id"]
            if not _CLINICA.fullmatch(clinica_id):
                raise SystemExit(f"rls: clinica_id inválido en {rol_nombre}")
            clausula = f"clinica_id='{clinica_id}'"
            reglas = definicion["reglas"]
            vistos = {regla["dataset"] for regla in reglas}
            if vistos != con_clinica:
                faltan = sorted(con_clinica - vistos)
                sobran = sorted(vistos - con_clinica)
                raise SystemExit(f"rls: {rol_nombre} no cubre los datasets con clinica_id (faltan {faltan}, sobran {sobran})")
            rol = security_manager.find_role(rol_nombre) or security_manager.add_role(rol_nombre)
            if rol is None:
                raise SystemExit(f"rls: no se pudo crear el rol {rol_nombre}")
            acceso = []
            for regla in reglas:
                if regla["clause"] != clausula:
                    raise SystemExit(f"rls: {rol_nombre}.{regla['dataset']} debe usar {clausula}")
                ds = tablas[regla["dataset"]]
                if bool(regla["acceso"]) != (ds.table_name in usados):
                    raise SystemExit(f"rls: acceso de {ds.table_name} no coincide con el dashboard")
                nombre = f"{rol_nombre}:{ds.table_name}"
                nombres.add(nombre)
                filtro = db.session.query(RowLevelSecurityFilter).filter_by(name=nombre).one_or_none()
                if filtro is None:
                    filtro = RowLevelSecurityFilter(
                        name=nombre,
                        filter_type=RowLevelSecurityFilterType.REGULAR,
                        clause=clausula,
                    )
                    db.session.add(filtro)
                filtro.clause = clausula
                filtro.filter_type = RowLevelSecurityFilterType.REGULAR
                filtro.roles = [rol]
                filtro.tables = [ds]
                if regla["acceso"]:
                    acceso.append(_permiso_dataset(security_manager, ds.perm or ds.get_perm()))
            vistos_pv = []
            ids_pv: set[int] = set()
            for pv in base + acceso:
                if pv.id in ids_pv:
                    continue
                ids_pv.add(pv.id)
                vistos_pv.append(pv)
            rol.permissions = vistos_pv
            usuario, clave = _credencial(rol_nombre)
            user = security_manager.find_user(username=usuario)
            if user is None:
                creado = security_manager.add_user(
                    usuario, "Clinica", rol_nombre, f"{usuario}@localhost", rol, clave
                )
                if not creado:
                    raise SystemExit(f"rls: no se pudo crear el usuario {usuario}")
            else:
                user.roles = [rol]
                user.active = True
                user.password = generate_password_hash(clave)
            db.session.commit()
            print(f"bootstrap: rls {rol_nombre} listo ({usuario}, {len(reglas)} reglas, acceso {len(acceso)})")

        for filtro in db.session.query(RowLevelSecurityFilter).all():
            if filtro.name.startswith("clinica_") and filtro.name not in nombres:
                db.session.delete(filtro)
        db.session.commit()


def main() -> None:
    _registrar()


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        print(f"bootstrap: rls falló: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
