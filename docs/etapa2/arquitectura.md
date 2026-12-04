# Arquitectura de la Etapa 2 (OLAP)

Vista de componentes y del camino de un registro desde el OLTP hasta el
tablero. Complementa [`docs/etapa1/arquitectura.md`](../etapa1/arquitectura.md)
y [`decisiones.md`](decisiones.md).

```mermaid
flowchart LR
    subgraph OLTP["Etapa 1 — OLTP"]
        API["API Go"]
        DB[("PostgreSQL<br/>Cita, dimensiones")]
        API --> DB
    end

    subgraph ETL["Etapa 2 — extracción"]
        EXT["extraer<br/>(candado SHARE + keyset)"]
        RAW[("mc_raw<br/>lotes/_MANIFEST.json")]
        EXT --> RAW
    end

    subgraph SPARK["Etapa 2 — Spark"]
        PROC["procesar<br/>validar → dedup → SCD2 → hechos"]
        PREP[("preparados/&lt;lote&gt;")]
        PUB["publicar<br/>staging + rename por partición"]
        REG["registrar<br/>DDL + MSCM/ADD"]
        PROC --> PREP --> PUB
        PUB --> REG
    end

    subgraph WH["Warehouse"]
        PARQ[("mc_warehouse<br/>hecho_cita anio/mes<br/>dim_* y estado_publicacion")]
        META[("mc_metastore<br/>Hive Metastore")]
    end

    subgraph SERVE["Etapa 2 — servicio"]
        THRIFT["spark-thrift<br/>HiveServer2"]
        SUP["Superset<br/>RLS por clínica"]
        THRIFT --> SUP
    end

    AIR["Airflow<br/>etl_medicitas"]
    DB -- JDBC --> EXT
    RAW --> PROC
    PUB --> PARQ
    REG --> META
    META --> THRIFT
    PARQ --> THRIFT
    AIR -. orquesta .-> EXT
    AIR -. orquesta .-> PROC
    AIR -. orquesta .-> PUB
    AIR -. orquesta .-> REG
```

## Camino de un registro

1. `extraer` toma una ventana `(actualizadoEn, id)` con `LOCK SHARE`, escribe
   cuatro Parquet y deja `_MANIFEST.json` al final.
2. `procesar` valida el contrato E0-1, manda lo inválido a cuarentena, deduplica
   por `(clinica_id, cita_id, version)`, reconstruye dimensiones y SCD2, y deja
   solo hechos por aplicar en `preparados/<lote>`.
3. `publicar` arma cada partición afectada completa en staging, la valida, la
   sustituye con rename y escribe la barrera `estado_publicacion`.
4. `registrar` aplica el DDL externo y sincroniza particiones en el Metastore.
5. Superset lee por Thrift; sus datasets virtuales exigen
   `estado_publicacion.estado = 'completo'` y la RLS filtra por clínica.

## Límites declarados

- La barrera de publicación protege los datasets de Superset; las tablas
  físicas siguen visibles para el admin/SQL Lab, que es una consola de
  evaluador.
- SCD2 no soporta correcciones retroactivas: una foto nueva no reescribe la
  historia anterior al primer snapshot.
- La interrupción real con `kill -9` y el disparo programado de Airflow no se
  han ejecutado; se prueban por estado en disco y por configuración.
