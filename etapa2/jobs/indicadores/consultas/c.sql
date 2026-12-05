-- E2-9 (c): cancelación = canceladas / (reservadas + atendidas + ausentes + canceladas).
-- Sin reprogramadas. Filtros: ${clinica_identificador}, año=${anio}, mes=${mes}.
SELECT
  dc.identificador AS clinica_id,
  df.anio,
  df.mes,
  dp.profesional_id,
  ds.servicio_id,
  SUM(CASE WHEN h.estado = 'reservada' THEN 1 ELSE 0 END) AS reservadas,
  SUM(CASE WHEN h.estado = 'atendida' THEN 1 ELSE 0 END) AS atendidas,
  SUM(CASE WHEN h.estado = 'ausente' THEN 1 ELSE 0 END) AS ausentes,
  SUM(CASE WHEN h.estado = 'cancelada' THEN 1 ELSE 0 END) AS canceladas,
  CASE
    WHEN SUM(CASE WHEN h.estado IN ('reservada', 'atendida', 'ausente', 'cancelada') THEN 1 ELSE 0 END) = 0
      THEN NULL
    ELSE CAST(SUM(CASE WHEN h.estado = 'cancelada' THEN 1 ELSE 0 END) AS DOUBLE)
      / SUM(CASE WHEN h.estado IN ('reservada', 'atendida', 'ausente', 'cancelada') THEN 1 ELSE 0 END)
  END AS cancelacion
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