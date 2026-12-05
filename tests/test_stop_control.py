"""Pruebas del reconocimiento explícito de comandos para detener a THANIA."""

import unittest

from modules.IA_module.stop_control import es_comando_silencio


class StopControlTests(unittest.TestCase):
    def test_questions_about_thania_are_not_stop_commands(self) -> None:
        self.assertFalse(es_comando_silencio("para que sirves thania"))
        self.assertFalse(es_comando_silencio("para qué sirves, Thania?"))

    def test_standalone_stop_commands_remain_supported(self) -> None:
        self.assertTrue(es_comando_silencio("para"))
        self.assertTrue(es_comando_silencio("por favor para"))
        self.assertTrue(es_comando_silencio("para ya"))
        self.assertTrue(es_comando_silencio("detente"))


if __name__ == "__main__":
    unittest.main()
