# Superset 4.1.4 (imagen lean de la 4.x) + PyHive.
# SASL puro: thrift-sasl importa el módulo C `sasl`; sasl_puro.py lo reemplaza
# para no compilar libsasl2. La versión queda anotada en docs/etapa2/guia.md.
FROM apache/superset:4.1.4

USER root

RUN pip install --no-cache-dir \
        "pyhive==0.7.0" \
        "thrift==0.16.0" \
        "pure-sasl==0.6.2" \
        "six==1.17.0" \
    && pip install --no-cache-dir --no-deps "thrift-sasl==0.4.3"

COPY sasl_puro.py /tmp/sasl_puro.py
RUN python -c "import pathlib, shutil, site; shutil.copy('/tmp/sasl_puro.py', pathlib.Path(site.getsitepackages()[0]) / 'sasl.py')" \
    && python -c "import sasl; c=sasl.Client(); c.setAttr('host','h'); c.setAttr('username','hive'); c.setAttr('password','x'); c.init(); ok, mech, inicial = c.start('PLAIN'); assert ok and inicial"

COPY superset_config.py /app/pythonpath/superset_config.py
COPY bootstrap.sh crear_conexion.py crear_dashboard.py aplicar_rls.py /opt/medicitas-superset/
COPY rls /opt/medicitas-superset/rls
RUN sed -i 's/\r$//' /opt/medicitas-superset/bootstrap.sh \
    && chmod +x /opt/medicitas-superset/bootstrap.sh \
    && mkdir -p /data/superset /opt/medicitas-superset/assets \
    && if [ -x /usr/bin/run-server.sh ]; then ln -sfn /usr/bin/run-server.sh /usr/local/bin/medicitas-superset-serve; \
       elif [ -x /app/docker/run-server.sh ]; then ln -sfn /app/docker/run-server.sh /usr/local/bin/medicitas-superset-serve; \
       else echo 'no está run-server.sh' >&2; find / -name 'run-server.sh' >&2; exit 1; fi

ENV SUPERSET_CONFIG_PATH=/app/pythonpath/superset_config.py \
    SUPERSET_HOME=/data/superset \
    SERVER_WORKER_AMOUNT=1 \
    SERVER_WORKER_CLASS=sync \
    GUNICORN_TIMEOUT=180

# Bootstrap de MediCitas y luego el gunicorn de la imagen. Idempotente.
ENTRYPOINT ["/bin/bash", "-lc"]
CMD ["mkdir -p /data/superset && /opt/medicitas-superset/bootstrap.sh && exec medicitas-superset-serve"]
