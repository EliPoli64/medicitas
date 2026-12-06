# Runtime de jobs y pruebas Etapa 2 (MA-1 lite).
# JDK 17 + Python 3.11 + PySpark 3.5 + driver JDBC de Postgres.
# El código se monta en /opt/etapa2; no se hornea en la imagen.

FROM python:3.11-slim-bookworm AS spark

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        openjdk-17-jre-headless \
        wget \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
ENV PATH="${JAVA_HOME}/bin:${PATH}"
ENV PYSPARK_PYTHON=python3
ENV PYTHONUNBUFFERED=1

ARG PG_JDBC_VERSION=42.7.4
RUN mkdir -p /opt/spark-jars \
    && wget -q -O /opt/spark-jars/postgresql.jar \
        "https://jdbc.postgresql.org/download/postgresql-${PG_JDBC_VERSION}.jar"
ENV SPARK_JARS=/opt/spark-jars/postgresql.jar

WORKDIR /opt/etapa2
COPY requirements.txt /opt/etapa2/requirements.txt
RUN pip install --no-cache-dir -r /opt/etapa2/requirements.txt

ENV PYTHONPATH=/opt/etapa2
ENV ETL_RAW_DIR=/data/raw
ENV ETL_WAREHOUSE_DIR=/data/warehouse
ENV SPARK_HOME=/usr/local/lib/python3.11/site-packages/pyspark

# El wheel de PySpark trae HiveThriftServer2 y no sbin/start-thriftserver.sh.
RUN cat > "${SPARK_HOME}/sbin/start-thriftserver.sh" <<'EOF'
#!/usr/bin/env bash
if [ -z "${SPARK_HOME}" ]; then
  export SPARK_HOME="$(cd "$(dirname "$0")"/.. && pwd)"
fi
. "${SPARK_HOME}/sbin/spark-config.sh"
. "${SPARK_HOME}/bin/load-spark-env.sh"
# spark-daemon.sh se va a segundo plano; sin esto el contenedor termina.
export SPARK_NO_DAEMONIZE=true
exec "${SPARK_HOME}/sbin/spark-daemon.sh" submit org.apache.spark.sql.hive.thriftserver.HiveThriftServer2 1 "$@"
EOF
RUN sed -i 's/\r$//' "${SPARK_HOME}/sbin/start-thriftserver.sh" \
 && chmod +x "${SPARK_HOME}/sbin/start-thriftserver.sh"

CMD ["python", "-m", "unittest", "discover", "-s", "tests", "-v"]

# Airflow real mínimo (MA-6): misma base que spark + Apache Airflow 2.10.4.
# Constraints oficiales de Python 3.11. El entrypoint migra SQLite porque
# `compose run` sustituye el command y el CLI necesita el esquema.
FROM spark AS airflow
ARG AIRFLOW_VERSION=2.10.4
# El CLI avisa «Could not import graphviz. Rendering graph to the graphical
# format will not be possible»: hacen falta el módulo Python y el binario `dot`.
RUN apt-get update \
    && apt-get install -y --no-install-recommends graphviz \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" graphviz \
        --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-3.11.txt" \
    && printf '%s\n' \
        '#!/bin/sh' \
        'set -eu' \
        'mkdir -p /data/airflow' \
        'airflow db migrate' \
        'exec "$@"' \
        > /usr/local/bin/airflow-entry.sh \
    && chmod +x /usr/local/bin/airflow-entry.sh
ENTRYPOINT ["/usr/local/bin/airflow-entry.sh"]
CMD ["airflow", "version"]
