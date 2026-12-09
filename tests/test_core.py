"""Pruebas de contratos, despacho y ciclo de vida del Core."""

import threading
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
    def test_dispatch_suppresses_success_logs_when_requested_but_keeps_errors(
        self,
    ) -> None:
        core = Core()
        module = _module("music")
        core.register_module(module)

        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process") as dispatch_log:
            core.start()
            core.dispatch(
                "music",
                ModuleRequest("player_state"),
                log_request=False,
            )
            module.handle.side_effect = RuntimeError("unavailable")
            with self.assertRaisesRegex(RuntimeError, "unavailable"):
                core.dispatch(
                    "music",
                    ModuleRequest("player_state"),
                    log_request=False,
                )
            core.stop()

        self.assertEqual(
            [call.kwargs.get("status") for call in dispatch_log.call_args_list],
            ["ERROR"],
        )
        self.assertIn("RuntimeError: unavailable", dispatch_log.call_args.args[1])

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
            self.assertFalse(core.is_module_active("first"))
            core.dispatch("first", ModuleRequest("run"))
            core.dispatch("second", ModuleRequest("run"))
            with self.assertRaises(ExceptionGroup):
                core.stop()

            self.assertFalse(core.is_module_active("first"))
            self.assertTrue(core.is_module_active("second"))
            core.dispatch("first", ModuleRequest("run"))
            core.dispatch("second", ModuleRequest("run"))
            core.stop()
            self.assertEqual(first.stop.call_count, 2)
            self.assertEqual(second.stop.call_count, 2)

            core.start()
            core.dispatch("second", ModuleRequest("run"))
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

    def test_factory_is_called_only_for_the_first_dispatch(self) -> None:
        core = Core()
        module = _module("lazy")
        factory = Mock(return_value=module)
        core.register_module_factory("lazy", factory)

        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process"):
            core.start()
            factory.assert_not_called()
            module.start.assert_not_called()

            response = core.dispatch("lazy", ModuleRequest("run"))

            self.assertEqual(response.payload["module"], "lazy")
            factory.assert_called_once_with()
            module.start.assert_called_once_with()
            core.stop()

    def test_idle_module_is_stopped_and_busy_module_is_retained(self) -> None:
        core = Core(idle_timeout=0.02)
        module = _module("background")
        busy_checks = iter((True, False))
        module.is_busy.side_effect = lambda: next(busy_checks)
        stopped = threading.Event()
        module.stop.side_effect = stopped.set
        core.register_module(module)

        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process"):
            core.start()
            core.dispatch("background", ModuleRequest("run"))

            self.assertTrue(stopped.wait(timeout=2))
            self.assertEqual(module.is_busy.call_count, 2)
            self.assertFalse(core.is_module_active("background"))
            module.stop.assert_called_once_with()
            core.stop()

    def test_stop_waits_for_in_flight_dispatch_before_stopping_module(self) -> None:
        core = Core()
        module = _module("active")
        core.register_module(module)
        handle_started = threading.Event()
        release_handle = threading.Event()
        stop_called = threading.Event()
        shutdown_started = threading.Event()
        shutdown_finished = threading.Event()
        shutdown_errors: list[Exception] = []

        def handle(request, emit):
            handle_started.set()
            if not release_handle.wait(timeout=2):
                raise TimeoutError("dispatch was not released")
            return ModuleResponse({"ok": True})

        def stop_module():
            stop_called.set()

        def shutdown():
            shutdown_started.set()
            try:
                core.stop()
            except Exception as error:
                shutdown_errors.append(error)
            finally:
                shutdown_finished.set()

        module.handle.side_effect = handle
        module.stop.side_effect = stop_module

        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process"):
            core.start()
            dispatch_thread = threading.Thread(
                target=lambda: core.dispatch("active", ModuleRequest("run"))
            )
            dispatch_thread.start()
            self.assertTrue(handle_started.wait(timeout=2))

            shutdown_thread = threading.Thread(target=shutdown)
            shutdown_thread.start()
            self.assertTrue(shutdown_started.wait(timeout=2))
            self.assertFalse(shutdown_finished.wait(timeout=0.05))
            self.assertFalse(stop_called.is_set())
            with self.assertRaisesRegex(RuntimeError, "cerrando"):
                core.dispatch("active", ModuleRequest("new_request"))
            with self.assertRaises(RuntimeError):
                core.register_module(_module("late"))

            release_handle.set()
            self.assertTrue(shutdown_finished.wait(timeout=2))
            dispatch_thread.join(timeout=2)
            shutdown_thread.join(timeout=2)

        self.assertFalse(dispatch_thread.is_alive())
        self.assertFalse(shutdown_thread.is_alive())
        self.assertEqual(shutdown_errors, [])
        self.assertTrue(stop_called.is_set())
        self.assertFalse(core.is_module_active("active"))

    def test_stop_from_active_dispatch_is_rejected_without_deadlock(self) -> None:
        core = Core()
        module = _module("active")
        core.register_module(module)

        def stop_during_handle(request, emit):
            core.stop()
            return ModuleResponse()

        module.handle.side_effect = stop_during_handle

        with patch("core.lifecycle.log_process"), patch(
            "core.registry.log_process"
        ), patch("core.dispatcher.log_process"):
            core.start()
            with self.assertRaisesRegex(RuntimeError, "solicitud activa"):
                core.dispatch("active", ModuleRequest("run"))
            core.stop()

        module.stop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
