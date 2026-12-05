"""B-02: cierre de la lectura Thrift durante la publicación."""
from __future__ import annotations

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

TESTS = Path(__file__).resolve().parent
ETAPA2 = TESTS.parent
if str(ETAPA2) not in sys.path:
    sys.path.insert(0, str(ETAPA2))


class LecturaExternaCli(unittest.TestCase):
    def test_E2_8_sin_socket_se_omite_sin_fallar(self):
        from jobs.publicacion import lectura_externa

        with mock.patch.dict(os.environ, {"ETL_PAUSAR_THRIFT": "1"}):
            with mock.patch.object(lectura_externa, "_SOCK", Path("/no/existe.sock")):
                with contextlib.redirect_stdout(io.StringIO()) as capturada:
                    with self.assertRaises(SystemExit) as salida:
                        lectura_externa.main(["cerrar"])
        self.assertEqual(salida.exception.code, 0)
        self.assertIn("omitido", capturada.getvalue())

    def test_E2_8_bandera_desactiva_la_pausa(self):
        from jobs.publicacion import lectura_externa

        with mock.patch.dict(os.environ, {"ETL_PAUSAR_THRIFT": "0"}):
            with contextlib.redirect_stdout(io.StringIO()) as capturada:
                with self.assertRaises(SystemExit) as salida:
                    lectura_externa.main(["abrir"])
        self.assertEqual(salida.exception.code, 0)
        self.assertIn("omitido", capturada.getvalue())


if __name__ == "__main__":
    unittest.main()
