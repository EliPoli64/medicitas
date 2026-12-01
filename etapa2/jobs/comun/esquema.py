"""Esquema explícito de la extracción (E0-1, E2-1, E2-10).

Una sola lista de columnas manda: el SELECT del extractor, el esquema del
Parquet y la validación del lote. Nunca ``SELECT *``: lo que no está aquí no
sale del OLTP, y las columnas prohibidas (paciente, notas, contactos) no pueden
colarse por descuido.

Los nombres del lote van en ``snake_case`` y coinciden con
``etapa2/control/*.csv``: el lote real y el de control son intercambiables.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

#: Columnas que la Etapa 2 no puede copiar (E2-10). Se comparan en minúsculas.
PROHIBIDAS = frozenset(
    {
        "paciente",
        "pacienteid",
        "paciente_id",
        "contactopaciente",
        "contacto_paciente",
        "notaclinica",
        "nota_clinica",
        "usuario",
        "usuarioid",
        "usuario_id",
        "identificacion",
        "telefono",
        "correo",
        "email",
        "motivocancelacion",
        "motivo_cancelacion",
        "canceladaporusuarioid",
        "cancelada_por_usuario_id",
    }
)

#: Tipos admitidos en el lote; ``extraer`` los traduce a tipos de Spark.
TIPOS = frozenset({"string", "timestamp", "bigint", "boolean"})


class EsquemaInvalido(Exception):
    """La fuente no cumple el contrato E0-1."""


@dataclass(frozen=True)
class Columna:
    destino: str
    expresion: str
    tipo: str


@dataclass(frozen=True)
class Fuente:
    """Una tabla de origen y su proyección analítica."""

    nombre: str
    desde: str
    columnas: tuple[Columna, ...]
    ventana: bool = False  # se extrae por corte incremental (solo Cita)

    @property
    def destinos(self) -> tuple[str, ...]:
        return tuple(c.destino for c in self.columnas)

    def select(self) -> str:
        lista = ", ".join(f'{c.expresion} AS "{c.destino}"' for c in self.columnas)
        return f"SELECT {lista} FROM {self.desde}"

    def select_ventana(self, predicado: str) -> str:
        return f'{self.select()} WHERE {predicado} ORDER BY "actualizadoEn", "id"'


CITAS = Fuente(
    nombre="citas",
    desde='public."Cita"',
    ventana=True,
    columnas=(
        Columna("cita_id", '"id"', "string"),
        Columna("clinica_id", '"clinicaId"', "string"),
        Columna("profesional_id", '"profesionalId"', "string"),
        Columna("servicio_id", '"servicioId"', "string"),
        Columna("creado_en", '"creadoEn"', "timestamp"),
        Columna("inicio", '"inicio"', "timestamp"),
        Columna("fin", '"fin"', "timestamp"),
        Columna("estado", '"estado"', "string"),
        Columna("cita_origen_id", '"citaOrigenId"', "string"),
        Columna("version", '"version"', "bigint"),
        Columna("actualizado_en", '"actualizadoEn"', "timestamp"),
    ),
)

PROFESIONALES = Fuente(
    nombre="profesionales",
    desde='public."Profesional" p JOIN public."Especialidad" e ON e."id" = p."especialidadId"',
    columnas=(
        Columna("profesional_id", 'p."id"', "string"),
        Columna("clinica_id", 'p."clinicaId"', "string"),
        Columna("especialidad", 'e."nombre"', "string"),
        Columna("activo", 'p."activo"', "boolean"),
        Columna("actualizado_en", 'p."actualizadoEn"', "timestamp"),
    ),
)

CLINICAS = Fuente(
    nombre="clinicas",
    desde='public."Clinica"',
    columnas=(
        Columna("clinica_id", '"id"', "string"),
        Columna("identificador", '"identificador"', "string"),
        Columna("nombre", '"nombre"', "string"),
        Columna("zona_horaria", '"zonaHoraria"', "string"),
    ),
)

SERVICIOS = Fuente(
    nombre="servicios",
    desde='public."Servicio" s JOIN public."Especialidad" e ON e."id" = s."especialidadId"',
    columnas=(
        Columna("servicio_id", 's."id"', "string"),
        Columna("clinica_id", 's."clinicaId"', "string"),
        Columna("nombre", 's."nombre"', "string"),
        Columna("duracion_minutos", 's."duracionMinutos"', "bigint"),
        Columna("especialidad", 'e."nombre"', "string"),
    ),
)

FUENTES: tuple[Fuente, ...] = (CITAS, PROFESIONALES, CLINICAS, SERVICIOS)
POR_NOMBRE = {f.nombre: f for f in FUENTES}


def fuente(nombre: str) -> Fuente:
    try:
        return POR_NOMBRE[nombre]
    except KeyError as exc:
        raise EsquemaInvalido(f"fuente desconocida: {nombre}") from exc


def validar(fuente_: Fuente) -> None:
    """Comprueba el contrato de una fuente; falla en voz alta si se rompe."""
    destinos = [c.destino for c in fuente_.columnas]
    if len(set(destinos)) != len(destinos):
        raise EsquemaInvalido(f"{fuente_.nombre}: columna repetida")
    for columna in fuente_.columnas:
        if columna.tipo not in TIPOS:
            raise EsquemaInvalido(f"{fuente_.nombre}.{columna.destino}: tipo {columna.tipo}")
        if columna.destino.lower() in PROHIBIDAS:
            raise EsquemaInvalido(f"{fuente_.nombre}.{columna.destino}: columna prohibida (E2-10)")
        expresion = columna.expresion.lower()
        for prohibida in PROHIBIDAS:
            if prohibida in expresion:
                raise EsquemaInvalido(
                    f"{fuente_.nombre}.{columna.destino}: lee «{prohibida}», prohibida (E2-10)"
                )


def validar_todas() -> None:
    for f in FUENTES:
        validar(f)


def columnas_exigidas(nombre: str) -> tuple[str, ...]:
    return tuple(c.destino for c in fuente(nombre).columnas)


def validar_columnas(nombre: str, nombres: Iterable[str]) -> None:
    """El lote trae exactamente las columnas del contrato, ni una más."""
    presentes = set(nombres)
    exigidas = set(columnas_exigidas(nombre))
    if faltan := exigidas - presentes:
        raise EsquemaInvalido(f"{nombre}: faltan columnas {sorted(faltan)}")
    if sobran := presentes - exigidas:
        raise EsquemaInvalido(f"{nombre}: columnas fuera de contrato {sorted(sobran)}")


def schema_spark(nombre: str):
    """``StructType`` de Spark para la fuente (import diferido: el gate no usa Spark)."""
    from pyspark.sql.types import (  # noqa: PLC0415 - dependencia opcional del job
        BooleanType,
        LongType,
        StringType,
        StructField,
        StructType,
        TimestampType,
    )

    tipos = {
        "string": StringType(),
        "timestamp": TimestampType(),
        "bigint": LongType(),
        "boolean": BooleanType(),
    }
    return StructType([StructField(c.destino, tipos[c.tipo], True) for c in fuente(nombre).columnas])
