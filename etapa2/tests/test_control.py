"""Coherencia del conjunto de control con la spec de Etapa 2 (E2-5, E2-7, E2-8, E2-9, E2-10, SCD2).

Ejecutar: python -m unittest discover -s etapa2/tests -v
"""
import unittest

import oraculo as o

ESPERADO = o.esperado()
R = o.procesar()


class CoberturaDelControl(unittest.TestCase):
    """Sección 4 de la spec: qué debe contener el conjunto de control."""

    def test_E2_control_tiene_3_clinicas_varias_especialidades_y_periodos(self):
        hechos = R["hechos"].values()
        self.assertGreaterEqual(len({h["clinica_id"] for h in hechos}), 3)
        self.assertGreaterEqual(len({h["profesional_id"] for h in hechos}), 3)
        especialidades = {f["especialidad"] for f in o.leer("profesionales_lote2.csv")}
        self.assertGreaterEqual(len(especialidades), 3)
        self.assertGreaterEqual(len({o.mes(h["inicio"]) for h in hechos}), 2)

    def test_E2_control_incluye_los_cinco_estados(self):
        self.assertEqual({h["estado"] for h in R["hechos"].values()}, set(o.ESTADOS))

    def test_E2_control_incluye_duplicado_atrasada_e_invalidos(self):
        self.assertGreaterEqual(R["duplicados"], 1)
        self.assertGreaterEqual(R["obsoletas"], 1)
        self.assertEqual(set(R["rechazos"].values()),
                         {"estado_invalido", "clinica_vacia", "inicio_nulo", "profesional_inexistente"})

    def test_E2_10_el_control_no_trae_datos_de_pacientes_ni_notas(self):
        prohibidas = ("paciente", "nota", "contacto", "identificacion", "cedula", "telefono", "email")
        for archivo in ("citas_lote1.csv", "citas_lote2.csv", "profesionales_lote1.csv", "profesionales_lote2.csv"):
            columnas = " ".join(o.leer(archivo)[0].keys()).lower()
            for p in prohibidas:
                self.assertNotIn(p, columnas, f"{archivo} trae '{p}'")


class LotesYCalidad(unittest.TestCase):
    def test_E2_5_contadores_de_lote(self):
        e = ESPERADO["lotes"]
        self.assertEqual(R["leidas"], e["leidas"])
        self.assertEqual(len(R["rechazos"]), e["rechazadas"])
        self.assertEqual(R["leidas"] - len(R["rechazos"]), e["validas"])
        self.assertEqual(R["duplicados"], e["duplicados"])
        self.assertEqual(R["obsoletas"], e["obsoletas"])
        self.assertEqual(len(R["hechos"]), e["hechos"])

    def test_E2_5_rechazos_con_su_motivo(self):
        self.assertEqual(R["rechazos"], ESPERADO["rechazos"])

    def test_E2_8_un_hecho_por_cita_con_su_ultimo_estado(self):
        self.assertEqual(set(R["hechos"]), set(ESPERADO["hechos"]))
        for cita, e in ESPERADO["hechos"].items():
            h = R["hechos"][cita]
            self.assertEqual((h["clinica_id"], o.mes(h["inicio"]), h["estado"], int(h["version"])),
                             (e["clinica"], e["mes"], e["estado"], e["version"]), cita)

    def test_E2_5_version_atrasada_no_revierte_el_estado(self):
        self.assertEqual(R["hechos"]["c07"]["estado"], "atendida")
        self.assertEqual(R["hechos"]["c07"]["version"], "2")

    def test_E2_8_reprogramar_conserva_la_original_y_enlaza_la_nueva(self):
        for original, nueva in (("c04", "c05"), ("c12", "c13")):
            self.assertEqual(R["hechos"][original]["estado"], "reprogramada")
            self.assertEqual(R["hechos"][nueva]["cita_origen_id"], original)
            self.assertNotEqual(original, nueva)
        # la cita nueva usa su propio creado_en
        self.assertNotEqual(R["hechos"]["c05"]["creado_en"], R["hechos"]["c04"]["creado_en"])


class Indicadores(unittest.TestCase):
    """E2-9: las cuatro consultas contra el control, hechas a mano."""

    @classmethod
    def setUpClass(cls):
        cls.calc = o.indicadores(R["hechos"])

    def test_E2_9_cobertura_clinica_por_mes(self):
        esperado = {(i["clinica"], i["mes"]) for i in ESPERADO["indicadores"]}
        self.assertEqual(set(self.calc), esperado)

    def test_E2_9_a_conteo_por_estado_con_reprogramada_aparte(self):
        for i in ESPERADO["indicadores"]:
            self.assertEqual(self.calc[(i["clinica"], i["mes"])]["conteo"], i["conteo"], (i["clinica"], i["mes"]))

    def test_E2_9_b_ausentismo(self):
        self._comparar("ausentismo")

    def test_E2_9_c_cancelacion_excluye_reprogramada(self):
        self._comparar("cancelacion")

    def test_E2_9_d_anticipacion_media_en_horas(self):
        self._comparar("anticipacion_horas")

    def test_E2_9_denominador_cero_es_sin_dato_no_cero(self):
        este_oct = self.calc[("clinica-este", "2026-10")]
        self.assertIsNone(este_oct["ausentismo"])
        self.assertIsNone(este_oct["cancelacion"])
        self.assertIsNone(este_oct["anticipacion_horas"])
        self.assertEqual(self.calc[("clinica-norte", "2026-11")]["ausentismo"], 0.0)  # 0/1 sí es un 0 real

    def test_E2_9_periodo_vacio_no_inventa_citas(self):
        vacio = self.calc[("clinica-sur", "2026-11")]
        self.assertEqual(sum(vacio["conteo"].values()), 0)
        self.assertIsNone(vacio["ausentismo"])

    def _comparar(self, indicador):
        for i in ESPERADO["indicadores"]:
            obtenido = self.calc[(i["clinica"], i["mes"])][indicador]
            if i[indicador] is None:
                self.assertIsNone(obtenido, (i["clinica"], i["mes"]))
            else:
                self.assertAlmostEqual(obtenido, i[indicador], places=9, msg=(i["clinica"], i["mes"]))


class Scd2Profesional(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.versiones = o.versiones_profesional()

    def test_SCD2_el_cambio_repetido_no_crea_otra_version(self):
        self.assertEqual(self.versiones["p2"], ESPERADO["scd2"]["p2"])
        for p in ("p1", "p3", "p4"):
            self.assertEqual(len(self.versiones[p]), 1, p)

    def test_SCD2_vigencias_sin_solape_y_una_sola_actual(self):
        for p, lista in self.versiones.items():
            self.assertEqual(sum(v["actual"] for v in lista), 1, p)
            for a, b in zip(lista, lista[1:]):
                self.assertEqual(a["hasta"], b["desde"], p)

    def test_SCD2_cada_cita_conserva_la_especialidad_de_su_creacion(self):
        for cita, esperada in ESPERADO["scd2"]["citas"].items():
            h = R["hechos"][cita]
            self.assertEqual(o.especialidad_de(h["profesional_id"], h["creado_en"], self.versiones), esperada, cita)

    def test_SCD2_cambiar_el_estado_no_mueve_la_cita_a_la_version_actual(self):
        # c04 terminó 'reprogramada' después del cambio, pero se creó antes: sigue en la versión vieja.
        h = R["hechos"]["c04"]
        self.assertEqual(o.especialidad_de(h["profesional_id"], h["creado_en"], self.versiones), "medicina-general")


if __name__ == "__main__":
    unittest.main()
