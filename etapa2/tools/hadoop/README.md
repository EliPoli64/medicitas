# Hadoop local — no usar en MediCitas

Las pruebas y jobs PySpark de Etapa 2 corren **dentro de Docker** (Linux), no
en el host. No hace falta `HADOOP_HOME` ni `winutils.exe` en Windows.

Ver `docs/harness/LESSONS.md` (2026-12-01) y `scripts/etapa2-test.sh` cuando
exista el servicio Compose de MA-1.

Si un agente te pide instalar JDK/Hadoop/winutils en el host: recházalo y usa
el contenedor.
