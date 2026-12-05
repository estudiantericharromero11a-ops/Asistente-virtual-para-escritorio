"""Pruebas de validación y persistencia de ajustes visuales."""

import queue
import re
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from modules.interface.chat_ui import ChatUI
from modules.interface.youtube_settings_dialog import (
    YOUTUBE_API_KEY_GUIDE,
    YOUTUBE_API_LIBRARY_URL,
    YouTubeSettingsDialog,
)
from modules.interface.settings import (
    DEFAULT_COLORS,
    PALETTES,
    default_settings,
    load_settings,
    save_settings,
    validate_settings,
)
from modules.interface.theme import (
    Theme,
    contrast_feedback,
    contrast_ratio,
    correct_contrast_color,
)


class InterfaceSettingsTests(unittest.TestCase):
    def test_apply_theme_synchronizes_colors_with_music_window(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = default_settings()
        ui.on_theme_change = Mock()
        ui._aplicar_estilos_color = Mock()
        ui._aplicar_fuentes = Mock()
        ui._actualizar_estilo_ttk = Mock()
        ui._actualizar_menus_ajustes = Mock()

        ui.apply_theme()

        ui.on_theme_change.assert_called_once_with(ui.tema.colors)

    def test_chat_stays_disabled_until_startup_welcome_is_ready(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui.root = Mock()
        ui.entrada = Mock()
        ui._cerrando = False
        ui._iniciando = True
        ui._reiniciar_vista = Mock()

        ui.completar_inicio("Bienvenido")
        ui.revisar_cola()

        self.assertFalse(ui._iniciando)
        ui.entrada.configure.assert_called_once_with(state="normal")
        ui._reiniciar_vista.assert_called_once_with("Bienvenido")
        ui.root.after.assert_called_once_with(40, ui.revisar_cola)

    def test_chat_ignores_send_while_startup_is_pending(self) -> None:
        ui = object.__new__(ChatUI)
        ui._cerrando = False
        ui._iniciando = True
        ui.ocupado = False
        ui._placeholder_activo = False

        ui.enviar()

    def test_startup_failure_is_visible_and_keeps_chat_disabled(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui.root = Mock()
        ui._cerrando = False
        ui._iniciando = True
        ui._reiniciar_vista = Mock()

        ui.reportar_error_inicio("Ollama no respondió")
        ui.revisar_cola()

        self.assertTrue(ui._iniciando)
        ui._reiniciar_vista.assert_called_once_with(
            "No se pudo iniciar THANIA:\nOllama no respondió"
        )

    def test_cielo_is_the_default_theme(self) -> None:
        settings = default_settings()

        self.assertEqual(settings["palette"], "Cielo")
        self.assertEqual(settings["colors"], PALETTES["Cielo"])

    def test_builtin_palettes_define_every_color_role(self) -> None:
        for name, palette in PALETTES.items():
            with self.subTest(palette=name):
                settings = validate_settings(
                    {"palette": name, "colors": palette}
                )
                self.assertEqual(set(settings["colors"]), set(DEFAULT_COLORS))

    def test_custom_settings_round_trip(self) -> None:
        settings = default_settings()
        settings["palette"] = "Personalizada"
        settings["colors"]["primary"] = "#" + "12abEF"
        settings["font_family"] = "Arial"
        settings["font_scale"] = 1.25
        settings["font_style"] = "Cursiva"
        settings["numbers_same_as_primary"] = False
        settings["on_primary_auto"] = False
        settings["colors"]["numbers"] = "#" + "A1B2C3"
        settings["colors"]["on_primary"] = "#" + "D4E5F6"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "interface.json"
            save_settings(settings, path)
            loaded = load_settings(path)

        self.assertEqual(loaded["colors"]["primary"], "#" + "12ABEF")
        self.assertEqual(loaded["font_family"], "Arial")
        self.assertEqual(loaded["font_scale"], 1.25)
        self.assertEqual(loaded["font_style"], "Cursiva")
        self.assertEqual(loaded["palette"], "Personalizada")
        self.assertFalse(loaded["numbers_same_as_primary"])
        self.assertFalse(loaded["on_primary_auto"])
        self.assertEqual(loaded["colors"]["numbers"], "#" + "A1B2C3")
        self.assertEqual(loaded["colors"]["on_primary"], "#" + "D4E5F6")

    def test_invalid_color_and_font_scale_are_rejected(self) -> None:
        settings = default_settings()
        settings["colors"]["primary"] = "purple"
        with self.assertRaisesRegex(ValueError, "formato #RRGGBB"):
            validate_settings(settings)

        settings = default_settings()
        settings["font_scale"] = 1.7
        with self.assertRaisesRegex(ValueError, "entre 70% y 160%"):
            validate_settings(settings)

    def test_missing_preferences_use_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            loaded = load_settings(Path(directory) / "missing.json")
        self.assertEqual(loaded, default_settings())

    def test_text_tokens_and_ocean_palette_meet_wcag_contrast(self) -> None:
        for name, palette in PALETTES.items():
            theme = Theme({"colors": palette})
            for role in ("text", "muted", "numbers", "on_primary"):
                with self.subTest(palette=name, role=role):
                    ratio, minimum = contrast_feedback(role, theme.colors)
                    self.assertGreaterEqual(ratio, minimum)

    def test_contrast_correction_meets_wcag_minimum(self) -> None:
        foreground = "#" + "777777"
        background = "#" + "FFFFFF"
        corrected = correct_contrast_color(foreground, background)

        self.assertGreaterEqual(contrast_ratio(corrected, background), 4.5)

    def test_text_token_options_resolve_independently(self) -> None:
        settings = default_settings()
        settings["colors"]["text"] = "#" + "112233"
        settings["colors"]["numbers"] = "#" + "445566"
        settings["colors"]["on_primary"] = "#" + "778899"

        linked = Theme(settings)
        self.assertEqual(linked.colors["numbers"], linked.colors["text"])
        self.assertNotEqual(linked.colors["on_primary"], "#" + "778899")

        settings["numbers_same_as_primary"] = False
        settings["on_primary_auto"] = False
        independent = Theme(settings)
        self.assertEqual(independent.colors["numbers"], "#" + "445566")
        self.assertEqual(independent.colors["on_primary"], "#" + "778899")

    def test_ui_hex_colors_are_centralized_in_theme_module(self) -> None:
        root = Path(__file__).resolve().parents[1]
        theme_module = root / "modules" / "interface" / "theme.py"
        color_literal = re.compile(r"#[0-9A-Fa-f]{6}")
        source_files = (
            [root / "main.py"]
            + list((root / "core").rglob("*.py"))
            + list((root / "modules").rglob("*.py"))
            + list((root / "tests").rglob("*.py"))
        )
        for source in source_files:
            if source == theme_module:
                continue
            with self.subTest(path=source.relative_to(root)):
                self.assertIsNone(
                    color_literal.search(source.read_text(encoding="utf-8"))
                )

    def test_thania_avatar_asset_is_a_square_png(self) -> None:
        assets = (
            Path(__file__).resolve().parents[1]
            / "modules"
            / "interface"
            / "assets"
        )
        for filename, size in (
            ("thania_avatar.png", 192),
            ("thania_avatar_64.png", 64),
            ("thania_avatar_40.png", 40),
        ):
            with self.subTest(filename=filename):
                content = (assets / filename).read_bytes()
                self.assertEqual(content[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(
                    struct.unpack(">II", content[16:24]),
                    (size, size),
                )

    def test_theme_update_skips_destroyed_settings_menus(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = default_settings()
        destroyed_menu = Mock()
        destroyed_menu.winfo_exists.return_value = False
        ui._menu_paleta = destroyed_menu
        ui._menu_estilo = None

        ui._actualizar_menus_ajustes()

        destroyed_menu.configure.assert_not_called()
        self.assertIsNone(ui._menu_paleta)

    def test_chat_messages_resize_with_the_visible_chat_width(self) -> None:
        ui = object.__new__(ChatUI)
        ui.canvas = Mock()
        ui._ventana_mensajes = object()
        assistant_bubble = Mock()
        user_bubble = Mock()
        ui._mensajes_visuales = [
            ("assistant", assistant_bubble),
            ("user", user_bubble),
        ]

        ui._ajustar_ancho_mensajes(
            Mock(widget=ui.canvas, width=700)
        )

        self.assertEqual(
            assistant_bubble.configure.call_args.kwargs["wraplength"],
            530,
        )
        self.assertEqual(
            user_bubble.configure.call_args.kwargs["wraplength"],
            580,
        )
        user_bubble.pack_configure.assert_called_with(padx=(151, 0))

        ui._ajustar_ancho_mensajes(
            Mock(widget=ui.canvas, width=500)
        )

        self.assertEqual(
            assistant_bubble.configure.call_args.kwargs["wraplength"],
            330,
        )
        self.assertEqual(
            user_bubble.configure.call_args.kwargs["wraplength"],
            404,
        )
        user_bubble.pack_configure.assert_called_with(padx=(101, 0))

    def test_async_notifications_wait_until_current_response_finishes(
        self,
    ) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui._notificaciones_pendientes = []
        ui._generacion_cancelada = False
        ui.ocupado = True
        ui.root = Mock()
        ui.entrada = Mock()
        ui._actualizar_estado_botones = Mock()
        ui._agregar_mensaje = Mock()

        ui.mostrar_notificacion("Resultados de YouTube abiertos.")
        ui.revisar_cola()

        ui._agregar_mensaje.assert_not_called()
        self.assertEqual(
            ui._notificaciones_pendientes,
            ["Resultados de YouTube abiertos."],
        )

        ui.cola.put(("fin", None))
        ui.revisar_cola()

        ui._agregar_mensaje.assert_called_once_with(
            "assistant",
            "Resultados de YouTube abiertos.",
        )
        self.assertEqual(ui._notificaciones_pendientes, [])

    def test_youtube_settings_button_opens_the_key_dialog(self) -> None:
        ui = object.__new__(ChatUI)
        ui.root = Mock()
        ui._dialogo_youtube = None
        ui.save_youtube_api_key = Mock()
        ui.youtube_api_key_is_configured = Mock(return_value=False)
        ui.tema = Theme(default_settings())
        ui.preferencias = default_settings()
        with patch("modules.interface.chat_ui.YouTubeSettingsDialog") as dialog:
            ui.mostrar_ajustes_youtube()

        dialog.assert_called_once_with(
            ui.root,
            ui.save_youtube_api_key,
            ui.youtube_api_key_is_configured,
            ui._cerrar_ajustes_youtube,
            ui.tema.colors,
            ui.preferencias["font_family"],
            ui.preferencias["font_scale"],
            ui.preferencias["font_style"],
        )

    def test_reopening_settings_windows_brings_them_to_front(self) -> None:
        for attribute, method in (
            ("_dialogo_modelos", "mostrar_ajustes_modelos"),
            ("_dialogo_youtube", "mostrar_ajustes_youtube"),
            ("_ventana_ajustes", "mostrar_ajustes"),
        ):
            with self.subTest(window=attribute):
                ui = object.__new__(ChatUI)
                window = Mock()
                window.winfo_exists.return_value = True
                dialog = Mock()
                dialog.window = window
                value = window if attribute == "_ventana_ajustes" else dialog
                setattr(ui, attribute, value)

                getattr(ui, method)()

                window.lift.assert_called_once_with()
                window.focus_force.assert_called_once_with()

    def test_missing_youtube_key_opens_the_guide_and_reports_steps(self) -> None:
        ui = object.__new__(ChatUI)
        ui.youtube_api_key_is_configured = Mock(return_value=False)
        ui.mostrar_ajustes_youtube = Mock()
        ui.open_youtube_search = Mock()
        ui.mostrar_notificacion = Mock()

        ui._buscar_ultima_cancion_youtube()

        ui.mostrar_ajustes_youtube.assert_called_once_with()
        ui.open_youtube_search.assert_not_called()
        ui.mostrar_notificacion.assert_called_once_with(YOUTUBE_API_KEY_GUIDE)

    def test_youtube_guide_request_opens_dialog_from_ui_queue(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui.root = Mock()
        ui.ocupado = False
        ui._generacion_cancelada = False
        ui.mostrar_ajustes_youtube = Mock()

        ui.solicitar_guia_youtube()
        ui.revisar_cola()

        ui.mostrar_ajustes_youtube.assert_called_once_with()
        ui.root.after.assert_called_once_with(40, ui.revisar_cola)

    def test_search_youtube_button_uses_the_last_chat_song(self) -> None:
        ui = object.__new__(ChatUI)
        ui.youtube_api_key_is_configured = Mock(return_value=True)
        ui.open_youtube_search = Mock(
            return_value="Abriendo resultados de YouTube…"
        )
        ui.mostrar_notificacion = Mock()

        ui._buscar_ultima_cancion_youtube()

        ui.open_youtube_search.assert_called_once_with()
        ui.mostrar_notificacion.assert_called_once_with(
            "Abriendo resultados de YouTube…"
        )

    def test_open_youtube_dialog_tracks_current_theme_and_fonts(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_youtube = Mock()
        ui._dialogo_youtube.window.winfo_exists.return_value = True
        ui.tema = Theme(default_settings())
        ui.preferencias = default_settings()

        ui._actualizar_tema_dialogo_youtube()

        ui._dialogo_youtube.apply_theme.assert_called_once_with(
            ui.tema.colors,
            ui.preferencias["font_family"],
            ui.preferencias["font_scale"],
            ui.preferencias["font_style"],
        )

    def test_youtube_dialog_applies_thania_palette_and_typography(self) -> None:
        dialog = object.__new__(YouTubeSettingsDialog)
        dialog.window = Mock()
        dialog.container = Mock()
        dialog.footer = Mock()
        dialog.cloud_links = Mock()
        dialog.title_label = Mock()
        dialog.description_label = Mock()
        dialog.guide_label = Mock()
        dialog.key_label = Mock()
        dialog.status_label = Mock()
        dialog.api_library_button = Mock()
        dialog.credentials_button = Mock()
        dialog.clear_button = Mock()
        dialog.save_button = Mock()
        dialog.close_button = Mock()
        dialog._status_color = "muted"
        dialog._font_specs = (
            (dialog.title_label, 17, "bold"),
            (dialog.guide_label, 9, "normal"),
            (dialog.api_library_button, 9, "normal"),
        )
        settings = default_settings()
        settings["colors"] = PALETTES["Oscura"]
        colors = Theme(settings).colors
        style = Mock()

        with patch(
            "modules.interface.youtube_settings_dialog.ttk.Style",
            return_value=style,
        ):
            dialog.apply_theme(colors, "Arial", 1.2, "Negrita")

        dialog.window.configure.assert_called_once_with(bg=colors["background"])
        dialog.title_label.configure.assert_any_call(
            bg=colors["background"], fg=colors["text"]
        )
        dialog.title_label.configure.assert_any_call(
            font=("Arial", 20, "bold", "roman")
        )
        dialog.guide_label.configure.assert_any_call(
            font=("Arial", 11, "bold", "roman")
        )
        self.assertEqual(
            dialog.api_library_button.configure.call_args_list[0].kwargs["bg"],
            colors["surface_alt"],
        )
        style.configure.assert_called_once_with(
            "Thania.YouTube.TEntry",
            fieldbackground=colors["surface"],
            foreground=colors["text"],
        )

    def test_youtube_guide_opens_google_cloud_api_library(self) -> None:
        dialog = object.__new__(YouTubeSettingsDialog)
        dialog._set_status = Mock()
        with patch(
            "modules.interface.youtube_settings_dialog.webbrowser.open",
            return_value=True,
        ) as open_browser:
            dialog.open_api_library()

        open_browser.assert_called_once_with(YOUTUBE_API_LIBRARY_URL, new=2)
        dialog._set_status.assert_called_once_with(
            "Google Cloud se abrió en el navegador.",
            "success",
        )

    def test_youtube_guide_reports_when_browser_does_not_open(self) -> None:
        dialog = object.__new__(YouTubeSettingsDialog)
        dialog._set_status = Mock()
        with patch(
            "modules.interface.youtube_settings_dialog.webbrowser.open",
            return_value=False,
        ):
            dialog.open_credentials()

        dialog._set_status.assert_called_once_with(
            "No se pudo abrir el navegador. Copia la dirección desde "
            "la guía y ábrela manualmente.",
            "error",
        )

    def test_youtube_dialog_saves_key_and_clears_the_entry(self) -> None:
        dialog = object.__new__(YouTubeSettingsDialog)
        dialog.api_key = Mock()
        dialog.api_key.get.return_value = "secret-key"
        dialog.save_api_key = Mock()
        dialog.window = Mock()
        dialog.status = Mock()

        dialog.save_key()

        dialog.save_api_key.assert_called_once_with("secret-key")
        dialog.api_key.set.assert_called_once_with("")
        self.assertNotIn(
            "secret-key",
            dialog.status.set.call_args.args[0],
        )

    def test_youtube_dialog_reports_persistence_errors(self) -> None:
        dialog = object.__new__(YouTubeSettingsDialog)
        dialog.api_key = Mock()
        dialog.api_key.get.return_value = "secret-key"
        dialog.save_api_key = Mock(side_effect=OSError("read-only"))
        dialog.window = Mock()
        dialog.status = Mock()
        with patch(
            "modules.interface.youtube_settings_dialog.messagebox.showerror"
        ) as showerror:
            dialog.save_key()

        showerror.assert_called_once()
        dialog.api_key.set.assert_not_called()

    def test_youtube_dialog_clears_key_after_confirmation(self) -> None:
        dialog = object.__new__(YouTubeSettingsDialog)
        dialog.api_key = Mock()
        dialog.api_key_is_configured = Mock(return_value=True)
        dialog.save_api_key = Mock()
        dialog.window = Mock()
        dialog.status = Mock()
        with patch(
            "modules.interface.youtube_settings_dialog.messagebox.askyesno",
            return_value=True,
        ):
            dialog.clear_key()

        dialog.save_api_key.assert_called_once_with(None)
        dialog.api_key.set.assert_called_once_with("")
        self.assertIn("borrada", dialog.status.set.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
