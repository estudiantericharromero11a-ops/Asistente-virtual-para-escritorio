"""Pruebas de contratos, despacho y ciclo de vida del Core."""

import unittest
from unittest.mock import Mock, patch

from core.contracts import ModuleEvent, ModuleRequest, ModuleResponse
from core.core import Core


def _module(module_id: str) -> Mock:
    module = Mock()
    module.module_id = module_id
    module.handle.return_value = ModuleResponse({"module": module_id})
    return module


class CoreTests(unittest.TestCase):
    def test_payloads_are_copied_and_read_only(self) -> None:
        original = {"value": "before"}
        request = ModuleRequest("run", original)
        original["value"] = "after"

        self.assertEqual(request.payload["value"], "before")
        with self.assertRaises(TypeError):
            request.payload["value"] = "changed"
        with self.assertRaises(ValueError):
            ModuleRequest(" ", {})
        with self.assertRaises(TypeError):
            ModuleResponse(None)
        with self.assertRaises(ValueError):
            ModuleEvent("module", "")

    def test_registration_rejects_invalid_module_contracts(self) -> None:
        core = Core()
        incomplete = Mock()
        incomplete.module_id = "incomplete"
        incomplete.handle = None

        with self.assertRaisesRegex(TypeError, "handle"):
            core.register_module(incomplete)
        with self.assertRaisesRegex(ValueError, "espacios externos"):
            core.register_module(_module(" module "))

    def test_stop_retries_only_modules_whose_stop_failed(self) -> None:
        core = Core()
        first = _module("first")
        second = _module("second")
        second.stop.side_effect = [RuntimeError("busy"), None, None]
        core.register_module(first)
        core.register_module(second)

        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process"):
            core.start()
            with self.assertRaises(ExceptionGroup):
                core.stop()

            with self.assertRaisesRegex(RuntimeError, "no está iniciado"):
                core.dispatch("first", ModuleRequest("run"))
            core.dispatch("second", ModuleRequest("run"))
            core.stop()
            first.stop.assert_called_once()
            self.assertEqual(second.stop.call_count, 2)

            core.start()
            core.stop()

        self.assertEqual(first.stop.call_count, 2)
        self.assertEqual(second.stop.call_count, 3)
        self.assertEqual(first.start.call_count, 2)
        self.assertEqual(second.start.call_count, 2)

    def test_dispatch_validates_event_origin_and_response_type(self) -> None:
        core = Core()
        module = _module("test")
        core.register_module(module)
        received_events: list[ModuleEvent] = []

        def emit_wrong_source(request, emit):
            emit(ModuleEvent("other", "ready"))
            return ModuleResponse({"action": request.action})

        module.handle.side_effect = emit_wrong_source
        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process") as log_process:
            core.start()
            with self.assertRaisesRegex(ValueError, "origen"):
                core.dispatch(
                    "test",
                    ModuleRequest("run"),
                    received_events.append,
                )
            self.assertEqual(received_events, [])

            module.handle.side_effect = None
            module.handle.return_value = object()
            with self.assertRaisesRegex(TypeError, "ModuleResponse"):
                core.dispatch("test", ModuleRequest("run"))
            self.assertTrue(
                any(
                    call.kwargs.get("status") == "ERROR"
                    for call in log_process.call_args_list
                )
            )

            def emit_valid_event(request, emit):
                emit(ModuleEvent("test", "ready"))
                return ModuleResponse({"ok": request.action == "run"})

            module.handle.side_effect = emit_valid_event
            response = core.dispatch(
                "test",
                ModuleRequest("run"),
                received_events.append,
            )
            core.stop()

        self.assertEqual(response.payload["ok"], True)
        self.assertEqual(
            received_events,
            [ModuleEvent("test", "ready")],
        )


if __name__ == "__main__":
    unittest.main()
