Dataset: 5000000 hechos; `clinica-norte` `2026-07`; Spark 3.5.10 (local[2]); 5 corridas medidas tras un calentamiento.

| Variante | Calentamiento (ms) | Corrida 1 (ms) | Corrida 2 (ms) | Corrida 3 (ms) | Corrida 4 (ms) | Corrida 5 (ms) | Mediana (ms) | Mín (ms) | Máx (ms) | Dispersión |
|---|---|---|---|---|---|---|---|---|---|---|
| base | 902.6 | 488.1 | 454.6 | 448.3 | 427.5 | 444.0 | 448.3 | 427.5 | 488.1 | 13.5% |
| poda | 207.4 | 167.2 | 205.9 | 173.0 | 169.0 | 159.4 | 169.0 | 159.4 | 205.9 | 27.5% |
