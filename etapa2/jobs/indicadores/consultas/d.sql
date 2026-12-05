-- E2-9 (d): anticipación media (horas) = promedio(inicio - creado_en) sin reprogramadas.
-- Filtros: ${clinica_identificador}, año=${anio}, mes=${mes}. NULL si no hay citas válidas.
SELECT
  dc.identificador AS clinica_id,
  df.anio,
  df.mes,
  dp.profesional_id,
  ds.servicio_id,
  SUM(CASE WHEN h.estado <> 'reprogramada' THEN h.horas_anticipacion ELSE 0 END) AS sum_horas,
  SUM(CASE WHEN h.estado <> 'reprogramada' THEN 1 ELSE 0 END) AS n_citas,
  CASE
    WHEN SUM(CASE WHEN h.estado <> 'reprogramada' THEN 1 ELSE 0 END) = 0 THEN NULL
    ELSE AVG(CASE WHEN h.estado <> 'reprogramada' THEN h.horas_anticipacion END)
  END AS anticipacion_horas
FROM hecho_cita h
INNER JOIN dim_clinica dc ON h.clinica_sk = dc.clinica_sk
INNER JOIN dim_fecha df ON h.fecha_atencion_sk = df.fecha_sk
INNER JOIN dim_profesional dp ON h.profesional_sk = dp.profesional_sk
INNER JOIN dim_servicio ds ON h.servicio_sk = ds.servicio_sk
WHERE dc.identificador = '${clinica_identificador}'
  AND df.anio = ${anio}
  AND df.mes = ${mes}
GROUP BY dc.identificador, df.anio, df.mes, dp.profesional_id, ds.servicio_id
ORDER BY dp.profesional_id, ds.servicio_id