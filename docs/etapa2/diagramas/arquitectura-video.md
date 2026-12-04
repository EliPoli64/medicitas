# Diagramas para el video de defensa

Dos láminas. La primera explica la arquitectura; la segunda, la publicación.
Renderizar el bloque Mermaid en GitHub, VS Code o `mermaid.live` y proyectarlo
mientras se habla.

## 1. Arquitectura end-to-end

```mermaid
flowchart LR
    API[API Go] --> DB[(PostgreSQL OLTP)]
    DB -->|JDBC + LOCK SHARE| EXT[extraer]
    EXT --> RAW[(mc_raw<br/>lote + manifiesto)]
    RAW --> SPARK[Spark<br/>validar / dedup / SCD2]
    SPARK --> WH[(mc_warehouse<br/>Parquet particionado)]
    WH --> META[(Hive Metastore)]
    META --> THRIFT[Spark Thrift]
    THRIFT --> SUP[Superset + RLS]
    AIR[Airflow] -. orquesta .-> EXT
    AIR -. orquesta .-> SPARK
    AIR -. orquesta .-> WH
```

**Mensaje:** el OLAP no lee el OLTP en caliente; el único contrato es un lote
Parquet con manifiesto. Airflow orquesta, Superset solo consume.

## 2. Publicación por partición

Antes de este bloque, el DAG ejecuta `cerrar_lectura` (pausa Thrift).

```mermaid
flowchart TD
    P[Partición afectada] --> S[staging/id]
    S --> V[Validar filas, esquema, claves y referencias]
    V --> PEN[estado_publicacion = pendiente]
    PEN --> R[rename + respaldo recuperable]
    R --> OK[estado_publicacion = completo]
    OK --> REG[registrar catálogo]
    REG --> ABR[abrir Thrift]
```

**Mensaje:** mientras está `pendiente`, los datasets virtuales de Superset no
sirven la partición. Si el proceso muere, el reintento completa; nunca se lee
una mezcla.
