# Guion — video de defensa (10 min, una persona)

## Objetivo

Recorrer **una cita creada por la API → lote → Spark → warehouse → indicador en
Superset**, explicando las decisiones de arquitectura y las alternativas
descartadas. Una sola persona, pantalla compartida, sin edición.

Regla de tiempo: **40 % decisiones, 60 % demo**. Si algo tarda, usar los
“comodines” de §4; nunca quedarse en silencio mirando una barra.

---

## 0. Antes de grabar (no se graba)

La pila debe estar arriba y el warehouse poblado. Si se graba desde cero, la
carga inicial y el primer DAG consumen 4–6 minutos y el video se pasa.

```bash
cp .env.example .env
./scripts/etapa2-up.sh

# Carga inicial (una vez; si ya hay datos, saltar)
docker compose --profile etl run --rm spark \
  python -m jobs.extraccion.extraer --desde 2020-01-01T00:00:00Z --lote carga-inicial
docker compose --profile etl run --rm spark \
  python -m jobs.transformacion.procesar --lote carga-inicial
docker compose --profile etl run --rm spark \
  python -m jobs.publicacion.publicar --lote carga-inicial
docker compose --profile etl run --rm spark \
  python -m jobs.catalogo.registrar
```

Comprobar antes de grabar:

```bash
curl -fsS http://localhost:8080/health
curl -fsS http://localhost:8088/health
docker compose exec airflow airflow dags list | grep etl_medicitas
docker compose exec airflow airflow dags unpause etl_medicitas
```

Ventanas abiertas:

1. Terminal en la raíz del repo, fuente grande.
2. Navegador en `http://localhost:8088` (Superset, `admin` / `admin`).
3. Navegador en `http://localhost:8081` (Airflow) solo si se va a mostrar.
4. El diagrama de §5 en pantalla completa (Mermaid o ASCII).

Variables de la sesión:

```bash
export API=http://localhost:8080
export KC=http://localhost:6767
export SEED_USER_PASSWORD='...'   # el valor de SEED_USER_PASSWORD en tu .env
```

---

## 1. Guion minuto a minuto

| Tiempo | Pantalla | Qué se dice |
|---|---|---|
| 00:00–00:35 | Título + repo | Gancho y recorrido prometido |
| 00:35–01:25 | Diagrama de arquitectura | Cinco zonas y la frontera del lote |
| 01:25–02:05 | Diagrama, señalando OLTP | Extracción incremental, no CDC ni recarga completa |
| 02:05–02:45 | Diagrama, señalando `mc_raw` | Manifiesto atómico y punto de control |
| 02:45–03:35 | Diagrama, señalando Spark | Estrella, claves estables, dedup y SCD2 |
| 03:35–04:25 | Diagrama de publicación | Staging, rename, barrera y pausa de Thrift |
| 04:25–05:00 | Diagrama, zona de servicio | Hive/Thrift, RLS y caché apagada |
| 05:00–05:25 | Terminal | Transición a la demo |
| 05:25–06:20 | Terminal + curl | Login, `/me`, reservar, 409, cancelar |
| 06:20–07:35 | Airflow / terminal | Disparar DAG y explicar mientras corre |
| 07:35–08:20 | Beeline / Superset | Hecho con `version_aplicada` y `ultima_carga` |
| 08:20–09:05 | Superset | Dashboard, filtros y cuenta de clínica |
| 09:05–09:35 | Terminal | Diario de publicación y no-op |
| 09:35–10:00 | Cierre | Límites y siguiente paso |

---

## 2. Texto hablado

### 00:00–00:35 — Gancho

> “MediCitas es un SaaS multi-clínica. La Etapa 1 resuelve la operación:
> reservar, reprogramar, cancelar, con PostgreSQL, RLS y Keycloak. La Etapa 2
> responde preguntas que el OLTP no debe contestar en caliente: cuánta demanda
> hay, cuánto se falta, cuánto se cancela y con cuánta anticipación se reserva.
> En los próximos diez minutos van a ver una cita creada por la API terminar
> como una fila en un hecho y como un indicador en Superset. Todo corre local
> con un solo `docker compose`.”

### 00:35–01:25 — Diagrama de arquitectura

Mostrar el diagrama de §5.1.

> “Hay cinco zonas. A la izquierda, el OLTP de la Etapa 1. Después, extracción:
> un proceso lee una ventana de citas y escribe un lote Parquet inmutable. En el
> centro, Spark valida, deduplica, reconstruye dimensiones y arma los hechos. A
> la derecha, el warehouse en Parquet, el Hive Metastore y Spark Thrift. Arriba,
> Airflow orquesta; abajo, Superset consume. La frontera importante es el lote:
> el OLAP no lee el OLTP en caliente. Eso nos deja reprocesar, medir y fallar sin
> tocar la operación. Y Superset nunca abre una conexión contra el OLTP.”

### 01:25–02:05 — Decisión: extracción incremental

Señalar el borde `PostgreSQL → extraer`.

> “La primera decisión fue cómo sacar los datos. Había tres caminos. Recarga
> completa cada noche: simple, pero crece con la historia y compite con la
> operación. CDC con Debezium y Kafka: casi tiempo real, pero mete
> infraestructura que el enunciado deja fuera y mucha superficie operativa.
> Marca de agua por `actualizadoEn` sola: barata, pero pierde filas. Elegimos
> extracción por lotes con ventana incremental. Tomamos un `LOCK SHARE` corto
> sobre `Cita`, fijamos el tope con `clock_timestamp()` y paginamos por la tupla
> `(actualizadoEn, id)`. ¿Por qué la tupla? Porque reprogramar crea la cita
> original y la hija con la misma marca; ordenar solo por fecha perdería una de
> las dos. La `version` sube dentro de `prepararCita`, en la misma transacción,
> y es la base del dedup.”

### 02:05–02:45 — Decisión: manifiesto y punto de control

Señalar `mc_raw`.

> “El lote no es un archivo suelto: es un directorio con cuatro Parquet y un
> `_MANIFEST.json` que se escribe al final con `os.replace`. El pipeline solo
> acepta lotes con `estado=completo`, conteos y `sha256` verificados. Si el
> proceso muere a mitad, el lote no existe para nadie. El punto de control es
> otro archivo y avanza solo después de validar el lote. Alternativa: avanzar el
> cursor al escribir. La descartamos porque un fallo al publicar perdería
> datos. Releer es seguro porque el dedup absorbe la repetición. Es la misma
> idea de idempotencia que usamos en la publicación.”

### 02:45–03:35 — Decisión: estrella, dedup y SCD2

Señalar Spark.

> “En Spark usamos una estrella: `hecho_cita` y cuatro dimensiones. Las claves
> sustitutas son deterministas, `sha2` de clínica e id, para que sobrevivan a
> una reconstrucción. La fecha se genera para 2024–2027 en zona de Costa Rica.
> Descartamos dbt o SQL puro porque el enunciado pide PySpark y porque el
> volumen se maneja mejor con DataFrames. Para el profesional elegimos SCD tipo
> 2. La alternativa era tipo 1: una sola fila con la especialidad actual. Eso
> habría reescrito la historia: una cita de antes del cambio aparecería con la
> especialidad nueva. Asociamos cada cita por `creado_en`, que es el instante de
> negocio. El dedup se queda con `max(version)` por cita y compara contra
> `version_aplicada`; una versión atrasada no revierte el estado. Lo inválido va
> a cuarentena con motivo, nunca se descarta en silencio.”

### 03:35–04:25 — Decisión: publicación y barrera

Mostrar el diagrama de §5.2.

> “Publicar Parquet en sitio deja particiones a medias. Por eso cada partición
> afectada se arma completa en staging, se valida y se sustituye con rename y
> respaldo recuperable. Las particiones ajenas no se tocan. Antes de mutar,
> escribimos `estado_publicacion='pendiente'`; al terminar, `completo`. Los
> datasets virtuales de Superset solo devuelven filas si está completo. Las
> alternativas eran: reescribir en sitio, que es justo lo que queremos evitar;
> publicación por generación con conmutación de catálogo, más limpia pero es un
> rediseño del warehouse; o revocar `SELECT` en Hive durante la ventana, que no
> es trivial y no cierra SQL Lab. Elegimos además pausar `spark-thrift` entre
> `publicar` y `registrar` con las tareas `cerrar_lectura` y `abrir_lectura`.
> Precio: Superset puede verse caído unos segundos por corrida. Beneficio: nadie
> lee una mezcla de dimensiones nuevas con hechos viejos.”

### 04:25–05:00 — Decisión: servicio y aislamiento

Señalar `Thrift → Superset`.

> “Para servir elegimos Hive Metastore más Spark Thrift, y Superset habla
> `analitica.*` por nombre, nunca por ruta de archivo. Eso desacopla el tablero
> del layout del volumen. Para el aislamiento usamos RLS por clínica en todos
> los datasets expuestos. La alternativa era una base o un esquema por clínica:
> más fuerte, pero duplica datasets y operación. Un filtro de dashboard no es
> autorización, así que no cuenta. La caché de Superset quedó apagada: la caché
> de resultados no distingue la regla RLS y una clínica podría recibir el
> gráfico de otra. La seguridad manda sobre el rendimiento y a esta escala no se
> nota. Las cuentas de clínica no tienen SQL Lab ni edición; el admin queda para
> el evaluador.”

### 05:00–05:25 — Transición

> “Con eso claro, vamos al recorrido real. Primero la API; después el DAG; al
> final el warehouse y el tablero.”

---

## 3. Demo con `curl`

> No mostrar el token completo en pantalla. Guardarlo en variable.

### 05:25–06:20 — Crear, conflicto y cancelar

```bash
TOKEN=$(curl -sS -X POST "$KC/realms/medicitas/protocol/openid-connect/token" \
  -H 'Content-Type: application/x-www-form-urlencoded' \
  -d client_id=api -d username=adm-norte \
  -d "password=$SEED_USER_PASSWORD" -d grant_type=password \
  | jq -r .access_token)

curl -sS "$API/me" -H "Authorization: Bearer $TOKEN" | jq
```

> “Uso el administrador de la clínica para listar catálogo y reservar con el
> mismo token. El token trae roles, pero la clínica efectiva sale de la base, de
> `Usuario.idpSub`. Por eso `?clinicaId=` se ignora: es el invariante I5.”

Elegir paciente, profesional y servicio de la misma especialidad:

```bash
PROFS=$(curl -sS "$API/profesionales" -H "Authorization: Bearer $TOKEN")
PROF=$(jq -r '.profesionales[] | select(.activo) | .id' <<<"$PROFS" | head -1)
ESP=$(jq -r --arg id "$PROF" '.profesionales[] | select(.id==$id) | .especialidadId' <<<"$PROFS")

SVCS=$(curl -sS "$API/servicios" -H "Authorization: Bearer $TOKEN")
SERV=$(jq -r --arg e "$ESP" '.servicios[] | select(.especialidadId==$e and .activo) | .id' <<<"$SVCS" | head -1)

PAC=$(curl -sS "$API/pacientes" -H "Authorization: Bearer $TOKEN" \
  | jq -r '.pacientes[0].id')
```

Elegir un espacio libre. En Linux:

```bash
FECHA=$(date -d 'next monday' +%F)
```

En macOS: `FECHA=$(date -v+mon +%F)`.

```bash
DISP=$(curl -sS "$API/profesionales/$PROF/disponibilidad?fecha=$FECHA&servicioId=$SERV" \
  -H "Authorization: Bearer $TOKEN")
INICIO=$(jq -r '.espacios[0].inicio' <<<"$DISP")
jq '.espacios[0]' <<<"$DISP"
```

Reservar y mostrar la respuesta:

```bash
CITA_JSON=$(curl -sS -X POST "$API/citas" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"pacienteId\":\"$PAC\",\"profesionalId\":\"$PROF\",\"servicioId\":\"$SERV\",\"inicio\":\"$INICIO\"}")
CITA_ID=$(jq -r '.cita.id' <<<"$CITA_JSON")
jq '.cita | {id, estado, inicio, fin, duracionMinutos}' <<<"$CITA_JSON"
```

> “El cuerpo de la petición no lleva duración: la fija el servicio. Eso es I4.
> El `fin` se calcula con la duración del catálogo.”

Repetir la misma reserva para mostrar el solape:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$API/citas" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d "{\"pacienteId\":\"$PAC\",\"profesionalId\":\"$PROF\",\"servicioId\":\"$SERV\",\"inicio\":\"$INICIO\"}"
```

> “409. El solape lo impone un `EXCLUDE USING gist` en PostgreSQL, no una
> validación en Go. La API traduce `23P01` a conflicto. Si dos recepcionistas
> compiten, gana una sola.”

Cancelar para generar una segunda versión:

```bash
curl -sS -X POST "$API/citas/$CITA_ID/cancelar" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"motivo":"demo de video"}' \
  | jq '.cita | {id, estado}'
```

> “La cita pasó de `reservada` a `cancelada`. En la base, `version` subió a 2.
> Esa versión es la que el extractor va a llevar al warehouse.”

### 06:20–07:35 — Disparar el DAG

```bash
docker compose exec airflow airflow dags trigger etl_medicitas
docker compose exec airflow airflow dags list-runs -d etl_medicitas | head
```

> “El DAG no es un script gigante. Son tareas `BashOperator` sobre el mismo CLI
> que acabamos de usar. `extraer → transformar → validar → cerrar_lectura →
> publicar → registrar → abrir_lectura → verificar`, y `verificar` solo
> concilia si se pide. `validar` es `publicar --dry-run`: no duplica reglas.
> `max_active_runs=1` evita dos corridas encimadas y `retries=2` con diez
> segundos demuestra el reintento.
> `abrir_lectura` usa `all_done`: aunque falle la publicación, Thrift se
> reabre.”

Mientras corre, usar los comodines de §4. Cuando termine:

```bash
docker compose exec airflow airflow dags list-runs -d etl_medicitas | head
```

> “La corrida quedó en `success`. Cada tarea dejó su última línea JSON en XCom:
> leídas, válidas, rechazadas, aplicadas. Airflow no adivina: lee el contrato
> E0-4.”

### 07:35–08:20 — Ver el hecho en el warehouse

```bash
docker compose exec spark-thrift sh -c \
  '$SPARK_HOME/bin/beeline -u jdbc:hive2://localhost:10000 --silent=true \
   --outputformat=tsv2 -e "SELECT cita_id, estado, version_aplicada, duracion_minutos \
   FROM analitica.hecho_cita ORDER BY creado_en DESC LIMIT 3"'
```

> “Ahí está la cita que creamos. `version_aplicada=2`, estado `cancelada`. Una
> fila por cita, no una por versión. Si el mismo lote se repite, el dedup la
> descarta; si llega una versión atrasada, no retrocede.”

```bash
docker compose exec spark-thrift sh -c \
  '$SPARK_HOME/bin/beeline -u jdbc:hive2://localhost:10000 --silent=true \
   --outputformat=tsv2 -e "SELECT lote_id, leidas, validas, rechazadas, aplicadas \
   FROM analitica.ultima_carga"'
```

> “`ultima_carga` es la tarjeta de frescura del tablero. Y el catálogo se
> sincronizó después de publicar: si no, Thrift no vería la partición nueva.”

### 08:20–09:05 — Dashboard y RLS

Abrir `http://localhost:8088`, dashboard `indicadores`.

> “Cuatro indicadores: conteo por estado, ausentismo, cancelación y anticipación
> media. Todos filtran por clínica y por mes de la atención, no por la fecha de
> creación. Los denominadores cero devuelven nulo, no cero: un cero engañoso es
> peor que un sin dato.”

Abrir una ventana incógnito con `clinica_norte` / `clinica_norte`.

> “Esta cuenta no tiene SQL Lab, no edita datasets y la RLS la limita a
> `clinica-norte`. Si intenta cambiar el filtro a otra clínica, la regla sigue
> mandando. La caché está apagada a propósito: no queremos que un resultado de
> otra clínica se sirva desde caché.”

### 09:05–09:35 — Idempotencia y recuperación

Si sobra tiempo, repetir el mismo lote en vivo (20–30 s). Si no, saltar al
diario: es el plan B.

```bash
LOTE=$(docker compose exec -T spark-thrift sh -c \
  '$SPARK_HOME/bin/beeline -u jdbc:hive2://localhost:10000 --silent=true \
   --showHeader=false --outputformat=tsv2 \
   -e "SELECT lote_id FROM analitica.ultima_carga"' | tail -1 | sed 's/.*> //' | tr -d '\r')

docker compose --profile etl run --rm spark \
  python -m jobs.publicacion.publicar --lote "$LOTE"
```

> “Mismo lote, `aplicadas: 0`. No reconstruye staging ni reescribe la partición:
> lo detecta por `lotes_aplicados.jsonl`. Eso es idempotencia, no suerte.”

Plan B, siempre disponible:

```bash
docker compose exec airflow sh -c 'tail -n 3 /data/warehouse/_estado/publicacion.jsonl'
docker compose exec airflow sh -c 'tail -n 3 /data/warehouse/_estado/lotes_aplicados.jsonl'
```

> “El diario muestra `pendiente`, cada partición `completa` y `finalizada`. Si
> el publicador muere, al reintentar retoma desde el registro y no sirve
> parciales. Lo prueba `test_E2_8_*`, incluido el `kill -9` real del publicador.”

### 09:35–10:00 — Límites y cierre

> “Tres límites que declaramos. SCD2 no soporta correcciones retroactivas: una
> foto nueva no reescribe la historia anterior al primer snapshot. La pausa de
> Thrift cuesta unos segundos de disponibilidad por corrida; es el precio de no
> servir mezclas. Y las tablas físicas siguen visibles para el admin y SQL Lab,
> que son consola de evaluador; las cuentas de clínica no. El cambio de
> especialidad ya se hace por `PATCH /profesionales/:id`; lo siguiente sería
> que la prueba SCD2 del pipeline use ese endpoint en vez de mutar la base.
> Con esto cierro: la operación queda en el OLTP, el análisis en el warehouse, y
> el único contrato entre ambos es un lote verificable.”

---

## 4. Comodines si hay que esperar

Usar uno por vez; cada uno dura 20–30 s. No leerlos de corrido.

**Comodín A — por qué el DAG son tareas separadas.**
> “Podríamos haber hecho un solo job de Spark que extraiga, transforme y
> publique. Lo descartamos: si falla la publicación, no querríamos volver a
> extraer. Separar las tareas deja el punto de control y el lote intactos, y
> Airflow puede reintentar solo la parte que falló.”

**Comodín B — qué pasa si se cae a mitad.**
> “El extractor avanza el punto de control solo cuando el lote está completo y
> verificado. Si se cae antes, la siguiente corrida relee la misma ventana. No
> se pierde nada y el dedup absorbe la repetición. Si se cae el publicador,
> queda el aviso `pendiente`; el reintento lo retoma.”

**Comodín C — particiones y rendimiento.**
> “La partición es el mes de `inicio` en zona de Costa Rica. Publicar una cita
> de octubre solo toca esa partición. En el benchmark, con cinco millones de
> hechos, la poda de particiones bajó la mediana de 448 a 169 milisegundos, con
> el mismo resultado. Ese es el experimento E2-12.”

**Comodín D — por qué no leemos el OLTP desde Superset.**
> “Sería la forma rápida de tener un tablero, pero compite con las reservas,
> obliga a interpretar datos que cambian y mezcla seguridad transaccional con
> analítica. El warehouse nos deja versionar, reprocesar y aislar por clínica
> sin tocar la operación.”

**Comodín E — por qué las claves son `sha2`.**
> “Las claves sustitutas no son autonuméricas. Son `sha2` de clínica e id,
> truncado. Así una reconstrucción completa produce las mismas claves y los
> hechos históricos no se rompen. Es una decisión de estabilidad, no de
> rendimiento.”

---

## 5. Diagramas para mostrar

Láminas listas para proyectar: [`diagramas/arquitectura-video.md`](diagramas/arquitectura-video.md).

### 5.1 Arquitectura end-to-end

```text
┌──────────────── OLTP (Etapa 1) ────────────────┐
│  API Go  ──  PostgreSQL                         │
│              Cita · Profesional · Clínica       │
└───────────────────────┬─────────────────────────┘
                        │ JDBC + LOCK SHARE
                        ▼
              ┌───────────────────┐
              │ extraer           │
              │ ventana keyset    │
              └─────────┬─────────┘
                        │ lote Parquet + _MANIFEST.json
                        ▼
              ┌───────────────────┐
              │ Spark             │
              │ validar → dedup   │
              │ SCD2 → hechos     │
              └─────────┬─────────┘
                        ▼
        ┌─────────────────────────────────┐
        │ mc_warehouse (Parquet)          │
        │ hecho_cita  anio/mes            │
        │ dim_* + estado_publicacion      │
        └───────────────┬─────────────────┘
                        │ Hive Metastore
                        ▼
                spark-thrift ── Superset (RLS)
                        ▲
                   Airflow orquesta
```

Versión Mermaid para pegar en `mermaid.live` o en el editor:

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

### 5.2 Publicación por partición

```text
partición afectada
      │
      ▼
staging/<id>  ── validar filas, esquema, claves y referencias
      │
      ▼
estado_publicacion = 'pendiente'   ← Superset ve vacío
      │
      ▼
rename + respaldo recuperable
      │
      ▼
estado_publicacion = 'completo'    ← Superset ve la partición
      │
      ▼
registrar catálogo (MSCK / ADD) → abrir Thrift
```

Mensaje para decir señalando el diagrama:

> “La barrera no es un comentario: es una fila que los datasets virtuales
> exigen. Si el proceso muere entre `pendiente` y `completo`, el tablero no
> muestra una mezcla. El reintento completa; el lote repetido es no-op.”

---

## 6. Contingencias

| Síntoma | Qué hacer |
|---|---|
| `401` en la API | El token expiró: repetir el bloque de login y seguir. |
| No hay espacios | Cambiar `FECHA` al siguiente día hábil o elegir otro profesional. |
| El DAG sigue `running` | Usar un comodín de §4 y volver a `list-runs` en 20 s. |
| Superset no muestra el hecho | Esperar a `registrar`; refrescar. Si persiste, revisar la corrida del DAG. |
| Beeline: tabla no encontrada | `registrar` no corrió; revisar la última tarea del DAG. |
| El puerto 8088 no responde | `docker compose ps` y `docker compose logs -f superset`. |

---

## 7. Checklist final

- [ ] La pila está arriba y el warehouse tiene datos antes de grabar.
- [ ] El diagrama se ve legible a 1080p (fuente grande, sin zoom).
- [ ] No se muestra el token completo ni claves reales.
- [ ] Se nombraron al menos cinco decisiones con su alternativa.
- [ ] Se mostró un `curl` de API y un `curl`/Beeline de verificación.
- [ ] Se mostró el dashboard y una cuenta de clínica.
- [ ] Se declararon los límites: SCD2 retroactivo, pausa de Thrift, tablas físicas del admin.
- [ ] El video no pasa de 10:00.
