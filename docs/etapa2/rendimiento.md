# Rendimiento medido (E2-12, EL-7)

Informe del experimento reproducible de `scripts/etapa2-bench.sh`. Mide la misma
consulta de indicadores (`jobs/indicadores/consultas/a.sql`) con dos variantes:
**base**, tal como está el SQL, y **poda**, con el filtro `hecho_cita.anio/mes`
delante de los `JOIN`. Las dos devuelven el mismo resultado; el experimento
comprueba ese extremo antes de reportar tiempos.

Mediciones crudas: [`rendimiento-mediciones.md`](rendimiento-mediciones.md).
Planes `EXPLAIN FORMATTED`: [`rendimiento-planes.txt`](rendimiento-planes.txt).

## 1. Hipótesis

`hecho_cita` está particionada por `anio/mes` de `inicio` en
`America/Costa_Rica` (E0-3). En la variante base el filtro de periodo se aplica
sobre `dim_fecha`, después de los `JOIN`; Spark no puede descartar archivos
Parquet del hecho. En la variante poda el predicado `h.anio = 2026 AND h.mes = 7`
se evalúa sobre la tabla de hechos y debería aparecer como `PartitionFilters`,
leyendo una sola partición de las doce.

## 2. Condiciones

| Factor | Valor |
|--------|-------|
| Dataset | 5 000 000 de hechos sintéticos deterministas, 3 clínicas, 12 meses, 2 profesionales y 2 servicios por clínica; sin datos de pacientes |
| Consulta | `a.sql` (`clinica-norte`, `2026-07`) |
| Runtime | Spark 3.5.10, `local[2]`, `spark.sql.shuffle.partitions=8`, UI apagada |
| Contenedor | `medicitas-spark` (Linux, JDK 17, PySpark 3.5.10) |
| Host | Fedora 44, Intel i7-13620H (16 hilos), 31 GiB de RAM, Docker 29.9.3 |
| Caché | Misma sesión y mismo dataset; calentamiento previo de cada variante y corridas alternadas para no sesgar el orden |
| Corridas | 1 calentamiento + 5 medidas por variante (se reportan solo las 5 medidas) |
| Fecha | 2026-12-03 |

Comando:

```bash
./scripts/etapa2-bench.sh --filas 5000000 --repeticiones 5 --regenerar
```

El script genera el dataset en `/tmp/medicitas-bench` dentro del contenedor,
registra los planes, mide y falla si las dos variantes no coinciden. La
generación y los planes quedan fuera de la medición.

## 3. Resultado

| Variante | Mediana (ms) | Mín (ms) | Máx (ms) | Dispersión (máx−mín)/mediana |
|----------|-------------:|---------:|---------:|-----------------------------:|
| base | 448.3 | 427.5 | 488.1 | 13.5 % |
| poda | 169.0 | 159.4 | 205.9 | 27.5 % |

La mediana baja de **448 ms a 169 ms** (≈2.65× menos tiempo). El resultado
agregado es idéntico: el script lo verifica antes de escribir la tabla.

En el plan físico, el escaneo del hecho de la variante base no tiene
`PartitionFilters`; el de la variante poda sí:

```text
# poda (rendimiento-planes.txt)
(1) Scan parquet
PartitionFilters: [isnotnull(anio#...), isnotnull(mes#...),
                   (anio#... = 2026), (mes#... = 7)]
```

La variante base sigue podando `dim_fecha` (es una tabla pequeña), pero no el
hecho. El cambio es de una línea de SQL y no toca la fórmula ni el resultado.

## 4. Dispersión y límites

- La dispersión de la variante poda (27.5 %) es alta porque el tiempo absoluto
  es pequeño y el arranque de tareas/JIT de Spark pesa; por eso se reportan las
  cinco corridas y no solo la mejor.
- El benchmark corre en un solo nodo con `local[2]`, sistema de archivos local y
  caché de página caliente tras el calentamiento. No mide un clúster, ni
  concurrencia, ni el Metastore compartido.
- El dataset es sintético. La conclusión («la poda de particiones reduce el
  trabajo del escaneo») es la que se puede defender con este experimento; el
  factor exacto no se traslada a otro hardware.
- **No verificado:** rendimiento con el Compose del docente, con datos reales y
  con el dashboard de Superset en paralelo. Se repetirá con
  `etapa2-bench.sh` cuando esa pila esté disponible.
