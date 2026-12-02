# Assets de Superset (export versionado)

Aquí van los **archivos `.zip`** de exportación de Superset (MA-5): datasets,
charts y el dashboard de los cuatro indicadores (E2-9), con filtros de clínica
y mes.

El bootstrap [`../bootstrap.sh`](../bootstrap.sh) importa cada `*.zip` con
`superset import-dashboards -p <zip>` (o `superset import-directory` tras
descomprimir, si el export no admite import directo).

**Hoy esta carpeta está vacía a propósito:** el servicio `superset` del Compose
(E0-5) aún no está implementado y el dashboard se versionará cuando MA-5 cierre.

No commitear secretos ni credenciales reales en los exports.