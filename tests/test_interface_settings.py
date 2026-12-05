"""Pruebas de validación y persistencia de ajustes visuales."""

import re
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from modules.interface.chat_ui import ChatUI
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


if __name__ == "__main__":
    unittest.main()
