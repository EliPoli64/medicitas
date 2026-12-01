# Hadoop local (solo Windows + PySpark)

Spark SQL en Windows requiere `HADOOP_HOME` con `bin/winutils.exe`
(ver [WindowsProblems](https://wiki.apache.org/hadoop/WindowsProblems)).

Opciones:

1. Descargar winutils para Hadoop 3.3.x y colocarlo en `bin/winutils.exe` de esta carpeta.
2. Apuntar `HADOOP_HOME` a una instalación Hadoop ya configurada en el host.

Sin esto, `test_indicadores.py` hace **skip** explícito (el gate sigue en verde).
En Linux/WSL/Docker no hace falta.