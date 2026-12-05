# Contrato — Bitácora (RF18, RF19)

Módulo: `api/internal/auditoria` · Spec: `api/openapi/openapi.yaml` ·
Colección: [`docs/etapa1/http/bitacora.http`](../http/bitacora.http)

---

## Qué se registra

Toda **lectura** y toda **escritura** de notas clínicas y de datos de
contacto de pacientes queda en la bitácora append-only (`"Auditoria"`), con
quién, qué, sobre cuál paciente y cuándo.

- **Escrituras atómicas:** el evento se inserta en la **misma transacción**
  que el hecho. O quedan el hecho y su rastro, o no queda ninguno.
- **Lecturas sin rastro no se sirven:** PostgreSQL no tiene triggers sobre
  `SELECT`, así que la captura es de la aplicación; si el `INSERT` del evento
  falla, el handler responde error y **no** entrega el dato.
- **Append-only a nivel de motor:** los triggers `AuditoriaSinUpdate`,
  `AuditoriaSinDelete` y `AuditoriaSinTruncate` impiden mutar la tabla aunque
  la aplicación se equivoque (invariante I6).
- **Metadata sin valores sensibles:** solo tipos, estados e ids. El dato
  sensible se consulta por su endpoint, nunca se duplica en la bitácora.

## `GET /bitacora` (RF19)

**Permiso (matriz RF17):** solo `adm-clinica` — operación `Bitacora`.

**Query:** `usuarioId`, `pacienteId` (uuid), `desde`, `hasta` (`YYYY-MM-DD`,
zona de la clínica) y `limit` (1–500, por defecto 100).

```json
{
  "clinicaIdentificador": "clinica-norte",
  "limite": 100,
  "entradas": [
    { "id": 42, "accion": "escritura", "entidad": "nota_clinica",
      "entidadId": "…", "usuarioId": "…", "idpSub": "…", "pacienteId": "…",
      "ocurridoEn": "2026-11-20T15:04:05Z", "requestId": "…",
      "metadata": { "accion": "escritura" } }
  ]
}
```

| Código | Cuándo |
|--------|--------|
| `200` | Entradas de la bitácora |
| `400` | Filtros inválidos (uuid o fecha mal formadas, `desde > hasta`, `limit` fuera de rango) |
| `401` | Sin token o token inválido |
| `403` | El rol no permite consultar la bitácora |

> El tenant es **siempre** el del token (I5): manipular `?pacienteId=` no
> cruza de clínica.
