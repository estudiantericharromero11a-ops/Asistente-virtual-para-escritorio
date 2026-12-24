"""Pruebas de validación y persistencia de ajustes visuales."""

import ctypes
import queue
import re
import struct
import tempfile
import tkinter as tk
import unittest
from ctypes import wintypes
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from PIL import Image, ImageDraw

from modules.interface.chat_ui import ChatUI
from modules.interface.music_player_dialog import (
    MusicPlayerDialog,
    _cover_palette,
    _create_circular_thumbnail,
    _dominant_cover_color,
    _thumbnail_for_surface,
    _set_dwm_corner_style,
    _top_level_hwnd,
)
from modules.interface.music_settings_dialog import MusicSettingsDialog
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
    blend_colors,
    contrast_feedback,
    contrast_ratio,
    correct_contrast_color,
    darken_color,
)
from modules.interface.window_geometry import WindowGeometryManager


class _GeometryWindow:
    def __init__(self) -> None:
        self.geometry_value = ""
        self.handlers: dict[str, object] = {}
        self.minimum_size: tuple[int, int] | None = None

    def minsize(self, width: int, height: int) -> None:
        self.minimum_size = (width, height)

    def geometry(self, value: str | None = None) -> str:
        if value is not None:
            self.geometry_value = value
        return self.geometry_value

    def bind(self, event_name: str, callback: object, add: str) -> None:
        self.handlers[event_name] = callback

    def winfo_exists(self) -> bool:
        return True

    def winfo_screenwidth(self) -> int:
        return 1365

    def winfo_screenheight(self) -> int:
        return 768


class InterfaceSettingsTests(unittest.TestCase):
    def test_active_conversation_stays_visible_and_selected_in_history(self) -> None:
        ui = object.__new__(ChatUI)
        ui.lista_conversaciones = lambda: [
            {"id": "active", "title": "Chat actual"},
            {"id": "older", "title": "Chat anterior"},
        ]
        ui._conversation_id = "active"
        ui._conversation_ids = []
        ui._conversation_titles = []
        ui.lista_chats = Mock()

        ui._refrescar_lista_conversaciones()

        self.assertEqual(ui._conversation_ids, ["active", "older"])
        ui.lista_chats.insert.assert_has_calls(
            [
                call(tk.END, "  Chat actual"),
                call(tk.END, "  Chat anterior"),
            ]
        )
        ui.lista_chats.selection_set.assert_called_once_with(0)
        ui.lista_chats.see.assert_called_once_with(0)

    def test_delete_uses_selected_chat_without_opening_it(self) -> None:
        ui = object.__new__(ChatUI)
        ui._cerrando = False
        ui._iniciando = False
        ui.ocupado = False
        ui.borrar_conversacion = Mock()
        ui._conversation_id = "active"
        ui._conversation_ids = ["older", "active"]
        ui._conversation_titles = ["Chat anterior", "Chat activo"]
        ui.lista_chats = Mock()
        ui.lista_chats.curselection.return_value = (0,)
        ui.root = Mock()
        ui._actualizar_estado_botones = Mock()
        ui.cola = Mock()
        ui.borrar_conversacion.return_value = {"id": None, "title": "Nueva conversación", "messages": []}

        with (
            patch(
                "modules.interface.chat_ui.messagebox.askyesno",
                return_value=True,
            )
        ):
            ui.eliminar_conversacion()

        ui.borrar_conversacion.assert_called_once_with("older")
        ui.cola.put.assert_called_once()

    def test_delete_without_selection_targets_active_conversation(self) -> None:
        ui = object.__new__(ChatUI)
        ui._cerrando = False
        ui._iniciando = False
        ui.ocupado = False
        ui.borrar_conversacion = Mock()
        ui._conversation_id = "active"
        ui._conversation_ids = ["active"]
        ui._conversation_titles = ["Chat activo"]
        ui.lista_chats = Mock()
        ui.lista_chats.curselection.return_value = ()
        ui.root = Mock()
        ui._actualizar_estado_botones = Mock()
        ui.cola = Mock()
        ui.borrar_conversacion.return_value = {"id": None, "title": "Nueva conversación", "messages": []}

        with (
            patch(
                "modules.interface.chat_ui.messagebox.askyesno",
                return_value=True,
            )
        ):
            ui.eliminar_conversacion()

        ui.borrar_conversacion.assert_called_once_with("active")
        ui.cola.put.assert_called_once()

    def test_restoring_chat_displays_turns_and_refreshes_other_chats(self) -> None:
        ui = object.__new__(ChatUI)
        ui.contenedor_mensajes = Mock()
        ui.contenedor_mensajes.winfo_children.return_value = []
        ui._mensajes = []
        ui._mensajes_visuales = []
        ui._notificaciones_pendientes = []
        ui._etiqueta_respuesta = None
        ui._texto_respuesta = ""
        ui._agregar_mensaje = Mock()
        ui._refrescar_lista_conversaciones = Mock()
        ui._actualizar_estado_botones = Mock()
        ui._desplazar_al_final = Mock()
        ui.ocupado = True

        ui._mostrar_conversacion(
            {
                "id": "chat-1",
                "title": "Preparar entrevista",
                "messages": [
                    {"role": "user", "content": "Ayúdame a prepararme."},
                    {"role": "assistant", "content": "¿Para qué puesto?"},
                ],
            }
        )

        self.assertEqual(ui._conversation_id, "chat-1")
        self.assertFalse(ui.ocupado)
        self.assertEqual(
            ui._agregar_mensaje.call_args_list,
            [
                call("user", "Ayúdame a prepararme.", auto_scroll=False),
                call("assistant", "¿Para qué puesto?", auto_scroll=False),
            ],
        )
        ui._refrescar_lista_conversaciones.assert_called_once_with(
            seleccionar_id="chat-1"
        )

    def test_music_tables_center_headings_and_cell_text(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        track_tree = Mock()
        selection_tree = Mock()
        dialog._frame = Mock(return_value=Mock())

        with (
            patch(
                "modules.interface.music_settings_dialog.ttk.Treeview",
                side_effect=(track_tree, selection_tree),
            ),
            patch("modules.interface.music_settings_dialog.ttk.Scrollbar"),
        ):
            dialog._build_track_tree(Mock(), height=6)
            dialog._build_selection_tree(
                Mock(),
                (("title", "Canción", 300), ("artist", "Artista", 230)),
            )

        for tree in (track_tree, selection_tree):
            with self.subTest(tree=tree):
                self.assertTrue(
                    all(
                        call.kwargs["anchor"] == tk.CENTER
                        for call in tree.heading.call_args_list
                    )
                )
                self.assertTrue(
                    all(
                        call.kwargs["anchor"] == tk.CENTER
                        for call in tree.column.call_args_list
                    )
                )

    def test_music_playback_shortcuts_dispatch_expected_commands(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._last_playback_state = {"active": True, "paused": True}
        dialog._send_command = Mock()

        self.assertEqual(dialog._previous_from_keyboard(None), "break")
        self.assertEqual(
            dialog._toggle_playback_from_keyboard(None),
            "break",
        )
        self.assertEqual(dialog._skip_from_keyboard(None), "break")
        self.assertEqual(
            [call.args[0] for call in dialog._send_command.call_args_list],
            ["/previous", "/resume", "/skip"],
        )

    def test_music_playback_shortcut_does_not_toggle_when_idle(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._last_playback_state = {"active": False, "paused": False}
        dialog._send_command = Mock()

        self.assertEqual(
            dialog._toggle_playback_from_keyboard(None),
            "break",
        )
        dialog._send_command.assert_not_called()

    def test_music_settings_queue_includes_current_track_and_upcoming_tracks(self) -> None:
        tree = Mock()
        tree.selection.return_value = []
        tree.get_children.return_value = []

        MusicSettingsDialog._populate_track_tree(
            tree,
            [{"title": "Siguiente", "artist": "Otro"}],
            "queue",
            current_track={
                "title": "Actual",
                "artist": "Artista",
                "genre": "Pop",
            },
        )

        self.assertEqual(
            [entry.kwargs["iid"] for entry in tree.insert.call_args_list],
            ["now-playing", "queue-0"],
        )
        self.assertEqual(
            tree.insert.call_args_list[0].kwargs["values"],
            ("▶ Actual", "Artista", "Pop", "Desconocido"),
        )
        self.assertEqual(
            tree.insert.call_args_list[1].kwargs["values"],
            ("Siguiente", "Otro", "No disponible", "Desconocido"),
        )

    def test_missing_current_genre_is_displayed_as_unavailable(self) -> None:
        tree = Mock()
        tree.selection.return_value = []
        tree.get_children.return_value = []

        MusicSettingsDialog._populate_track_tree(
            tree,
            [],
            "queue",
            current_track={"title": "Actual", "artist": "Artista"},
        )

        self.assertEqual(
            tree.insert.call_args_list[0].kwargs["values"],
            ("▶ Actual", "Artista", "No disponible", "Desconocido"),
        )

    def test_music_settings_state_adds_now_playing_to_activity_once(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._state_text = Mock()
        dialog._queue_current = Mock()
        dialog._queue_tree = Mock()
        dialog._history_tree = Mock()
        dialog._queue_tree.selection.return_value = []
        dialog._queue_tree.get_children.return_value = []
        dialog._history_tree.selection.return_value = []
        dialog._history_tree.get_children.return_value = []
        dialog._volume_value = Mock()
        dialog._volume_label = Mock()
        dialog._repeat_mode = Mock()
        dialog._shuffle = Mock()
        dialog.add_activity = Mock()
        state = {
            "title": "Canción",
            "artist": "Artista",
            "current_track": {"title": "Canción", "artist": "Artista"},
            "queued_tracks": [],
            "history_tracks": [],
            "active": True,
            "paused": False,
            "volume": 70,
            "repeat_mode": "off",
            "shuffle": False,
        }

        dialog._render_state(state)
        dialog._render_state(state)

        dialog.add_activity.assert_called_once_with(
            "Reproduciendo: Canción — Artista"
        )

    def test_music_settings_player_button_reflects_visibility(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._player_button = Mock()
        dialog._is_player_visible = Mock(return_value=True)

        dialog._update_player_button()

        dialog._player_button.configure.assert_called_once_with(
            text="Cerrar reproductor de música"
        )

        dialog._is_player_visible.return_value = False
        dialog._update_player_button()

        self.assertEqual(
            dialog._player_button.configure.call_args.kwargs["text"],
            "Abrir reproductor de música",
        )

    def test_music_settings_selected_tab_uses_readable_text_color(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._frames = []
        dialog._scrollable_canvases = []
        dialog._labels = []
        dialog._buttons = []
        entry = Mock()
        dialog._entries = [entry]
        dialog._checkbuttons = []
        dialog._spinboxes = []
        dialog._colors = {}
        dialog._font_family = "Arial"
        dialog._font_scale = 1.0
        dialog._font_style = "Normal"
        dialog.window = Mock()
        dialog.window.winfo_exists.return_value = True
        dialog.output = Mock()
        dialog._result_output = None
        dialog._volume_scale = Mock()
        style = Mock()

        with patch(
            "modules.interface.music_settings_dialog.ttk.Style",
            return_value=style,
        ):
            for colors in PALETTES.values():
                dialog.apply_theme(colors)
                style.map.assert_any_call(
                    "Music.TNotebook.Tab",
                    background=[("selected", colors["surface_alt"])],
                    foreground=[("selected", colors["text"])],
                )
                style.theme_use.assert_called_with("clam")

            dialog.apply_theme(DEFAULT_COLORS)

        entry_options = entry.configure.call_args.kwargs
        self.assertEqual(entry_options["bg"], DEFAULT_COLORS["surface_alt"])
        self.assertEqual(
            entry_options["highlightbackground"],
            DEFAULT_COLORS["border"],
        )
        self.assertEqual(
            entry_options["highlightcolor"],
            DEFAULT_COLORS["primary"],
        )

    def test_music_settings_scrollable_tab_connects_its_scrollbar(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._frames = []
        dialog._colors = {"background": DEFAULT_COLORS["background"]}
        dialog._scrollable_canvases = []
        dialog.notebook = Mock()
        frame = Mock()
        content = Mock()
        canvas = Mock()
        scrollbar = Mock()

        with (
            patch(
                "modules.interface.music_settings_dialog.tk.Frame",
                side_effect=(frame, content),
            ),
            patch(
                "modules.interface.music_settings_dialog.tk.Canvas",
                return_value=canvas,
            ),
            patch(
                "modules.interface.music_settings_dialog.ttk.Scrollbar",
                return_value=scrollbar,
            ),
        ):
            tab_content = dialog._tab("Biblioteca", scrollable=True)

        self.assertIs(tab_content, content)
        canvas.configure.assert_called_once_with(yscrollcommand=scrollbar.set)
        self.assertEqual(dialog._scrollable_canvases, [canvas])
        scrollbar.pack.assert_called_once_with(side=tk.RIGHT, fill=tk.Y)

    def test_music_policy_tabs_are_scrollable(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._tab = Mock(return_value=Mock())
        dialog._section = Mock(return_value=Mock())
        dialog._frame = Mock(return_value=Mock())
        dialog._label = Mock(return_value=Mock())
        dialog._entry = Mock(return_value=Mock())
        dialog._policy_integer = Mock()
        dialog._policy_boolean = Mock()

        dialog._build_policy_tabs()

        self.assertEqual(
            dialog._tab.call_args_list,
            [
                call("Mezcla", scrollable=True),
                call("Feedback", scrollable=True),
                call("Sesión y cola", scrollable=True),
            ],
        )

    def test_music_queue_and_session_tabs_are_scrollable(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        notebook_page = Mock()
        scroll_canvas = Mock(master=notebook_page)
        queue_content = Mock(master=scroll_canvas)
        dialog._tab = Mock(return_value=queue_content)
        dialog.notebook = Mock()
        dialog._section = Mock(return_value=Mock())
        dialog._frame = Mock(return_value=Mock())
        dialog._label = Mock(return_value=Mock())
        dialog._entry = Mock(return_value=Mock())
        dialog._button = Mock(return_value=Mock())
        dialog._build_track_tree = Mock()

        with patch(
            "modules.interface.music_settings_dialog.tk.StringVar",
            return_value=Mock(),
        ):
            dialog._build_queue_tab()
        self.assertEqual(
            dialog._tab.call_args,
            call("Cola e historial", scrollable=True),
        )
        self.assertIs(dialog._queue_tab, notebook_page)
        dialog.refresh_state = Mock()
        dialog.show_queue()
        dialog.notebook.select.assert_called_once_with(notebook_page)
        dialog.refresh_state.assert_called_once_with()

        dialog._tab.reset_mock()
        dialog._build_session_tab()
        self.assertEqual(
            dialog._tab.call_args,
            call("Sesión", scrollable=True),
        )

    def test_music_settings_list_result_opens_a_dedicated_window(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._closed = False
        dialog._results = queue.Queue()
        dialog._results.put(
            ("result", ("Gustos y preferencias", "Artista: Ana\nGénero: Pop"))
        )
        dialog._append_output = Mock()
        dialog._show_result_window = Mock()
        dialog._update_player_button = Mock()
        dialog.window = Mock()

        dialog._drain_results()

        dialog._append_output.assert_called_once_with(
            "Artista: Ana\nGénero: Pop"
        )
        dialog._show_result_window.assert_called_once_with(
            "Gustos y preferencias",
            "Artista: Ana\nGénero: Pop",
        )

    def test_music_settings_remove_favorite_uses_selected_track(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._favorites_tree = Mock()
        dialog._favorites_tree.selection.return_value = ["favorite-0"]
        dialog._favorites_tree.item.return_value = (
            "Song Title",
            "Artist Name",
            "Pop",
        )
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        dialog._remove_favorite()

        dialog._send_command.assert_called_once_with(
            "/favorite remove Song Title — Artist Name",
            result_title="Quitar favorito",
        )

        dialog._favorites_tree.selection.return_value = []
        dialog._remove_favorite()
        dialog._append_output.assert_called_once_with(
            "Selecciona la canción que quieres quitar de favoritos."
        )
        dialog._favorites_tree.focus_set.assert_called_once_with()
        dialog._send_command.assert_called_once()

    def test_music_settings_block_buttons_use_selected_entity_type(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._block_entry = Mock()
        dialog._block_entry.get.return_value = "Daft Punk"
        dialog._block_type = Mock()
        dialog._block_type.get.return_value = "Artista"
        dialog._blocks_tree = Mock()
        dialog._blocks_tree.selection.return_value = ["block-0"]
        dialog._blocks_tree.item.return_value = (
            "Canción",
            "One More Time",
            "Permanente",
        )
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        dialog._ban_music()
        dialog._unblock_music()

        self.assertEqual(
            dialog._send_command.call_args_list,
            [
                call(
                    "/music block artist -- Daft Punk",
                    result_title="Bloqueo musical",
                ),
                call(
                    "/music unblock song -- One More Time",
                    result_title="Desbloquear música",
                ),
            ],
        )

    def test_music_settings_playlist_actions_use_selected_song(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlist_entry = Mock()
        dialog._playlist_entry.get.return_value = ""
        dialog._selected_playlist = "Favoritas"
        dialog._playlist_query = Mock()
        dialog._playlist_query.get.return_value = ""
        dialog._playlist_query.focus_set = Mock()
        dialog._playlist_tracks_tree = Mock()
        dialog._playlist_tracks_tree.selection.return_value = ["playlist-track-0"]
        dialog._playlist_tracks_tree.item.return_value = (
            "Canción",
            "https://music.test/song",
        )
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        dialog._playlist_action("remove")

        dialog._send_command.assert_called_once_with(
            "/playlist remove Favoritas -- Canción"
        )

    def test_music_settings_delete_requires_confirmation_for_selected_playlist(
        self,
    ) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlists_tree = Mock()
        dialog._playlists_tree.selection.return_value = ["playlist-0"]
        dialog._playlists_tree.item.return_value = ("Música", "29")
        dialog.window = Mock()
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        with patch(
            "modules.interface.music_settings_dialog.messagebox.askyesno",
            return_value=True,
        ) as confirm:
            dialog._delete_selected_playlist()

        confirm.assert_called_once()
        self.assertIn("Música", confirm.call_args.args[1])
        self.assertIn("29 canciones", confirm.call_args.args[1])
        dialog._send_command.assert_called_once_with(
            "/playlist delete Música",
            result_title="Eliminar playlist local",
        )

    def test_music_settings_delete_cancel_keeps_selected_playlist(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlists_tree = Mock()
        dialog._playlists_tree.selection.return_value = ["playlist-0"]
        dialog._playlists_tree.item.return_value = ("Música", "29")
        dialog.window = Mock()
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        with patch(
            "modules.interface.music_settings_dialog.messagebox.askyesno",
            return_value=False,
        ):
            dialog._delete_selected_playlist()

        dialog._send_command.assert_not_called()

    def test_music_settings_rename_uses_selected_playlist_and_new_name(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlists_tree = Mock()
        dialog._playlists_tree.selection.return_value = []
        dialog._selected_playlist = "Música"
        dialog._playlist_entry = Mock()
        dialog._playlist_entry.get.return_value = "Música Favorita"
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        dialog._rename_selected_playlist()

        dialog._send_command.assert_called_once_with(
            "/playlist rename Música -- Música Favorita",
            result_title="Cambiar nombre de playlist",
        )

    def test_music_settings_preserve_playlist_selection_when_refreshing(self) -> None:
        tree = Mock()
        tree.selection.return_value = ["playlist-0"]
        tree.get_children.return_value = ["playlist-0"]
        tree.item.return_value = ("Música", "29")
        tree.insert.return_value = "playlist-0"

        MusicSettingsDialog._populate_selection_tree(
            tree,
            [{"name": "Música", "count": 29}],
            "playlist",
            ("name", "count"),
        )

        tree.selection_set.assert_called_once_with("playlist-0")
        tree.focus.assert_called_once_with("playlist-0")

    def test_music_settings_selecting_playlist_loads_its_song_list(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlists_tree = Mock()
        dialog._playlists_tree.selection.return_value = ["playlist-0"]
        dialog._playlists_tree.item.return_value = ("Favoritas", "2")
        dialog._playlist_entry = Mock()
        dialog._playlist_query = Mock()
        dialog._selected_playlist = None
        dialog._refresh_library_state = Mock()
        event = SimpleNamespace(widget=dialog._playlists_tree)

        dialog._select_playlist(event)

        self.assertEqual(dialog._selected_playlist, "Favoritas")
        dialog._playlist_entry.delete.assert_called_once_with(0, tk.END)
        dialog._playlist_entry.insert.assert_called_once_with(
            0,
            "Favoritas",
        )
        dialog._playlist_query.delete.assert_called_once_with(0, tk.END)
        dialog._refresh_library_state.assert_called_once_with("Favoritas")

    def test_music_settings_can_fill_profile_name_from_selection(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._profile_tree = Mock()
        dialog._profile_tree.selection.return_value = ["profile-0"]
        dialog._profile_tree.item.return_value = ("Rock", "Activo")
        dialog._profile_entry = Mock()
        event = SimpleNamespace(widget=dialog._profile_tree)

        dialog._select_profile(event)

        dialog._profile_entry.delete.assert_called_once_with(0, tk.END)
        dialog._profile_entry.insert.assert_called_once_with(0, "Rock")

    def test_music_settings_deletes_only_confirmed_selected_profile(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._profile_tree = Mock()
        dialog._profile_tree.selection.return_value = []
        dialog._append_output = Mock()
        dialog._send_command = Mock()
        dialog.window = Mock()

        dialog._delete_selected_profile()

        dialog._append_output.assert_called_once_with(
            "Selecciona el perfil que quieres eliminar."
        )
        dialog._profile_tree.focus_set.assert_called_once_with()
        dialog._send_command.assert_not_called()

        dialog._profile_tree.selection.return_value = ["profile-0"]
        dialog._profile_tree.item.return_value = ("Ana Doe", "Activo")
        with patch(
            "modules.interface.music_settings_dialog.messagebox.askyesno",
            return_value=False,
        ) as confirm:
            dialog._delete_selected_profile()

        confirm.assert_called_once()
        dialog._send_command.assert_not_called()

        with patch(
            "modules.interface.music_settings_dialog.messagebox.askyesno",
            return_value=True,
        ):
            dialog._delete_selected_profile()

        dialog._send_command.assert_called_once_with(
            "/music profile delete Ana Doe",
            result_title="Eliminar perfil musical",
        )

    def test_music_settings_imports_youtube_url_from_visible_field(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlist_url = Mock()
        dialog._playlist_url.get.return_value = (
            "https://www.youtube.com/playlist?list=PL123"
        )
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        dialog._import_playlist()

        dialog._send_command.assert_called_once_with(
            "/playlist import https://www.youtube.com/playlist?list=PL123"
        )

    def test_music_player_visibility_checks_if_window_is_viewable(self) -> None:
        ui = object.__new__(ChatUI)
        player_window = Mock()
        player_window.winfo_exists.return_value = True
        player_window.winfo_viewable.return_value = True
        ui._dialogo_musica = SimpleNamespace(window=player_window)

        self.assertTrue(ui._reproductor_musica_visible())

        player_window.winfo_viewable.return_value = False
        self.assertFalse(ui._reproductor_musica_visible())

    def test_artist_block_icon_reuses_image_when_appearance_is_unchanged(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._artist_block_icon = Mock()
        dialog._artist_block_image = None
        dialog._artist_block_image_item = None
        dialog._artist_block_colors = None
        dialog._track_artist = "Artista"
        dialog._active = True
        dialog._colors = {
            "text": DEFAULT_COLORS["text"],
            "muted": DEFAULT_COLORS["muted"],
            "surface_alt": DEFAULT_COLORS["surface_alt"],
        }
        dialog.window = Mock()

        with patch(
            "modules.interface.music_player_dialog.ImageTk.PhotoImage",
            return_value=object(),
        ):
            dialog._draw_artist_block_icon()
            dialog._draw_artist_block_icon()

        dialog._artist_block_icon.create_image.assert_called_once()
        dialog._artist_block_icon.itemconfigure.assert_not_called()
        dialog._artist_block_icon.delete.assert_not_called()

    def test_player_pause_toggle_updates_state_before_sending(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._active = True
        dialog._paused = True
        dialog.pause_button = Mock()
        dialog._send_command = Mock()

        dialog._toggle_pause()

        dialog._send_command.assert_called_once_with("/resume")
        dialog.pause_button.configure.assert_called_once_with(
            text="||",
            state=tk.NORMAL,
        )

    def test_player_replay_switches_to_playing_button_immediately(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._active = False
        dialog._paused = True
        dialog.pause_button = Mock()
        dialog._send_command = Mock()

        dialog._replay_last()

        dialog._send_command.assert_called_once_with("/replay")
        dialog.pause_button.configure.assert_called_once_with(
            text="||",
            command=dialog._toggle_pause,
            state=tk.NORMAL,
        )

    def test_music_player_visibility_button_toggles_the_existing_dialog(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = Mock()
        ui._dialogo_musica.window.winfo_exists.return_value = True

        ui.mostrar_reproductor_musica()

        ui._dialogo_musica.toggle_visibility.assert_called_once_with()
        ui._dialogo_musica.window.lift.assert_not_called()

    def test_music_dialog_can_hide_and_restore_without_closing(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._closed = False
        dialog._visible = True
        dialog._always_on_top = True
        dialog.window = Mock()

        dialog.toggle_visibility()
        dialog.window.withdraw.assert_called_once_with()

        dialog.toggle_visibility()
        dialog.window.deiconify.assert_called_once_with()
        dialog.window.lift.assert_called_once_with()
        dialog.window.attributes.assert_called_once_with("-topmost", True)
        dialog.window.after_idle.assert_called_once_with(dialog._apply_topmost)
        self.assertFalse(dialog._closed)
        self.assertTrue(dialog._visible)

    def test_music_volume_controls_clamp_and_schedule_the_requested_level(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._last_volume = 98
        dialog._pending_volume = None
        dialog._volume_after = None
        dialog._volume_sync_after = None
        dialog.window = Mock()
        dialog.window.after.return_value = "apply-volume"
        dialog._draw_volume = Mock()

        dialog._adjust_volume(5)

        self.assertEqual(dialog._last_volume, 100)
        self.assertEqual(dialog._pending_volume, 100)
        dialog.window.after.assert_called_once_with(160, dialog._apply_volume)

    def test_music_volume_state_does_not_overwrite_a_pending_selection(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._pending_volume = 25
        dialog._last_volume = 25
        dialog._volume_sync_after = "sync-volume"
        dialog.window = Mock()
        dialog._set_thumbnail = Mock()
        dialog._colors = DEFAULT_COLORS
        dialog.title_label = Mock()
        dialog.subtitle_label = Mock()
        dialog.pause_button = Mock()
        dialog.previous_button = Mock()
        dialog.repeat_button = Mock()
        dialog.shuffle_button = Mock()
        dialog.stop_button = Mock()
        dialog.skip_button = Mock()
        dialog.elapsed_label = Mock()
        dialog.duration_label = Mock()
        dialog._duration = 120.0
        dialog._track_title = "Canción"
        dialog._track_artist = "Artista"
        dialog._active = True
        dialog._draw_artist_block_icon = Mock()
        dialog._pending_seek = None
        dialog._seek_track_title = None
        dialog._seek_after = None
        dialog._seek_sync_after = None
        dialog._draw_progress = Mock()
        dialog._draw_volume = Mock()
        state = {
            "title": "Canción",
            "artist": "Artista",
            "duration": 120,
            "elapsed": 30,
            "active": True,
            "thumbnail_url": None,
            "paused": False,
            "queued": [],
            "volume": 70,
            "repeat_current": False,
            "repeat_mode": "off",
            "shuffle": False,
            "can_previous": False,
            "can_replay": False,
        }

        dialog._render_state(state)

        self.assertEqual(dialog._last_volume, 25)
        self.assertEqual(dialog._pending_volume, 25)

        state["volume"] = 25
        dialog._render_state(state)

        self.assertEqual(dialog._last_volume, 25)
        self.assertIsNone(dialog._pending_volume)
        dialog.window.after_cancel.assert_called_once_with("sync-volume")

        state.update(
            title="Última canción",
            active=False,
            can_replay=True,
        )
        dialog._render_state(state)

        self.assertEqual(
            dialog.pause_button.configure.call_args.kwargs["text"],
            "↻",
        )
        self.assertEqual(
            dialog.pause_button.configure.call_args.kwargs["command"],
            dialog._replay_last,
        )
        dialog._draw_artist_block_icon.assert_called_once_with()

    def test_music_repeat_button_cycles_track_playlist_and_off_modes(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._repeat_mode = "off"
        dialog._repeat_current = False
        dialog._colors = DEFAULT_COLORS
        dialog.repeat_button = Mock()
        dialog._send_command = Mock()

        dialog._toggle_repeat()
        dialog._toggle_repeat()
        dialog._toggle_repeat()

        self.assertEqual(
            dialog._send_command.call_args_list,
            [
                call("/repeat track"),
                call("/repeat playlist"),
                call("/repeat off"),
            ],
        )

    def test_music_shuffle_button_toggles_the_mode(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._shuffle = False
        dialog._colors = DEFAULT_COLORS
        dialog.shuffle_button = Mock()
        dialog._send_command = Mock()

        dialog._toggle_shuffle()
        dialog._toggle_shuffle()

        self.assertEqual(
            dialog._send_command.call_args_list,
            [call("/shuffle on"), call("/shuffle off")],
        )

    def test_music_timeline_seeks_to_the_clicked_position(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._duration = 120.0
        dialog._track_title = "Canción"
        dialog._active = True
        dialog._pending_seek = None
        dialog._seek_track_title = None
        dialog._seek_after = None
        dialog._seek_sync_after = None
        dialog.progress = Mock()
        dialog.progress.winfo_width.return_value = 204
        dialog.elapsed_label = Mock()
        dialog.window = Mock()
        dialog.window.after.return_value = "apply-seek"
        dialog._draw_progress = Mock()

        dialog._seek_from_pointer(SimpleNamespace(x=102))

        self.assertEqual(dialog._pending_seek, 60.0)
        dialog.elapsed_label.configure.assert_called_once_with(text="01:00")
        dialog.window.after.assert_called_once_with(160, dialog._apply_seek)

        dialog._seek_to = Mock()
        dialog.subtitle_label = Mock()
        dialog._seek_sync_after = None
        dialog._apply_seek()

        dialog._seek_to.assert_called_once_with(60.0)
        dialog.window.after.assert_called_with(
            1500,
            dialog._clear_pending_seek,
        )

    def test_music_dialog_can_change_always_on_top_live(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_exists.return_value = True

        dialog.set_always_on_top(False)

        self.assertFalse(dialog._always_on_top)
        dialog.window.attributes.assert_called_once_with("-topmost", False)

    def test_music_dialog_reasserts_topmost_after_focus_loss(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_exists.return_value = True
        dialog._always_on_top = True
        dialog._visible = True
        dialog._closed = False
        event = SimpleNamespace(widget=Mock())
        event.widget.winfo_toplevel.return_value = dialog.window

        dialog._schedule_topmost_restore(event)
        dialog._apply_topmost()

        dialog.window.after_idle.assert_called_once_with(dialog._apply_topmost)
        dialog.window.attributes.assert_called_once_with("-topmost", True)

        dialog._visible = False
        dialog.window.attributes.reset_mock()
        dialog._apply_topmost()
        dialog.window.attributes.assert_not_called()

    def test_music_dialog_saves_position_after_drag(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_width.return_value = 420
        dialog.window.winfo_height.return_value = 155
        dialog.window.winfo_reqwidth.return_value = 420
        dialog.window.winfo_reqheight.return_value = 155
        dialog._position = (300, 400)
        dialog._drag_origin = (100, 100, 300, 400)
        dialog._drag_bounds = (0, 0, 1920, 1080)
        dialog._drag_moved = False
        dialog._on_position_change = Mock()

        with patch(
            "modules.interface.music_player_dialog._work_area_bounds",
            return_value=(0, 0, 1920, 1080),
        ):
            dialog._drag(SimpleNamespace(x_root=130, y_root=150))
            dialog._finish_drag(SimpleNamespace(x_root=130, y_root=150))

        dialog.window.geometry.assert_called_once_with("+330+450")
        dialog._on_position_change.assert_called_once_with((330, 450))
        self.assertIsNone(dialog._drag_origin)

    def test_music_dialog_corner_style_updates_live_window(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_exists.return_value = True
        dialog.window.wm_frame.return_value = "0x4D2"
        dialog._corner_scale = 2
        dialog._last_corner_scale_applied = None

        with (
            patch("modules.interface.music_player_dialog.sys.platform", "win32"),
            patch(
                "modules.interface.music_player_dialog._set_dwm_corner_style"
            ) as set_corner_style,
        ):
            dialog._apply_corner_style()
            dialog.set_corner_scale(0)
            dialog.set_corner_scale(2)

        self.assertEqual(
            [call.args[1] for call in set_corner_style.call_args_list],
            [2, 0, 2],
        )
        self.assertEqual(
            set_corner_style.call_args_list[0].args[0].value,
            1234,
        )
        self.assertEqual(dialog._corner_scale, 2)
        self.assertEqual(dialog._last_corner_scale_applied, 2)

    def test_music_dialog_does_not_cache_failed_corner_style(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_exists.return_value = True
        dialog.window.wm_frame.return_value = "0x4D2"
        dialog._corner_scale = 0
        dialog._last_corner_scale_applied = None

        with (
            patch("modules.interface.music_player_dialog.sys.platform", "win32"),
            patch(
                "modules.interface.music_player_dialog._set_dwm_corner_style",
                side_effect=OSError("DWM unavailable"),
            ),
            patch("modules.interface.music_player_dialog.log_process") as log,
        ):
            dialog._apply_corner_style()

        self.assertIsNone(dialog._last_corner_scale_applied)
        log.assert_called_once()

    def test_music_dialog_uses_tk_top_level_hwnd_for_dwm(self) -> None:
        window = Mock()
        window.wm_frame.return_value = "0x1234"

        hwnd = _top_level_hwnd(window)

        self.assertEqual(hwnd.value, 0x1234)

    def test_music_player_sets_native_rounded_or_square_corner_style(self) -> None:
        for scale, expected_preference in ((0, 1), (1, 3), (2, 2)):
            with self.subTest(scale=scale):
                dwmapi = Mock()
                dwmapi.DwmSetWindowAttribute.return_value = 0

                with patch(
                    "modules.interface.music_player_dialog.ctypes.windll",
                    SimpleNamespace(dwmapi=dwmapi),
                    create=True,
                ):
                    _set_dwm_corner_style(wintypes.HWND(1234), scale)

                calls = dwmapi.DwmSetWindowAttribute.call_args_list
                self.assertEqual([call.args[1] for call in calls], [33, 34])
                corner_preference = ctypes.cast(
                    calls[0].args[2],
                    ctypes.POINTER(ctypes.c_uint32),
                ).contents.value
                border_color = ctypes.cast(
                    calls[1].args[2],
                    ctypes.POINTER(ctypes.c_uint32),
                ).contents.value
                self.assertEqual(corner_preference, expected_preference)
                self.assertEqual(border_color, 0xFFFFFFFE)

    def test_music_dialog_positions_inside_the_windows_work_area(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_width.return_value = 420
        dialog.window.winfo_height.return_value = 155
        dialog.window.winfo_reqwidth.return_value = 420
        dialog.window.winfo_reqheight.return_value = 155

        with patch(
            "modules.interface.music_player_dialog._work_area_bounds",
            return_value=(0, 0, 1920, 1080),
        ):
            dialog._position_bottom_right()

        dialog.window.geometry.assert_called_once_with("+1488+913")

    def test_music_dialog_fits_content_and_keeps_window_inside_work_area(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.window = Mock()
        dialog.window.winfo_exists.return_value = True
        dialog.window.winfo_width.return_value = 420
        dialog.window.winfo_reqwidth.return_value = 510
        dialog.window.winfo_reqheight.return_value = 290
        dialog.window.winfo_rootx.return_value = 1500
        dialog.window.winfo_rooty.return_value = 900
        dialog.panel = Mock()
        dialog.panel.winfo_reqwidth.return_value = 500
        dialog.panel.winfo_reqheight.return_value = 280
        dialog.title_label = Mock()
        dialog.subtitle_label = Mock()
        dialog._closed = False

        with patch(
            "modules.interface.music_player_dialog._work_area_bounds",
            return_value=(0, 0, 1600, 900),
        ):
            dialog._fit_to_content()

        dialog.title_label.configure.assert_called_with(wraplength=390)
        dialog.subtitle_label.configure.assert_called_with(wraplength=390)
        dialog.window.minsize.assert_called_once_with(510, 290)
        dialog.window.geometry.assert_called_once_with("510x290+1090+610")

    def test_music_dialog_schedules_state_drain_for_every_poll(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog._closed = False
        dialog._request_pending = False
        dialog.window = Mock()

        with patch("modules.interface.music_player_dialog.threading.Thread") as thread:
            dialog._request_state()

        thread.assert_called_once()
        thread.return_value.start.assert_called_once_with()
        dialog.window.after.assert_called_once_with(100, dialog._drain_results)

    def test_music_thumbnail_is_cropped_to_a_transparent_circle(self) -> None:
        source = Image.new("RGB", (80, 40), "red")
        buffer = BytesIO()
        source.save(buffer, format="PNG")

        thumbnail = _create_circular_thumbnail(buffer.getvalue(), 32)

        self.assertEqual(thumbnail.size, (32, 32))
        self.assertEqual(thumbnail.mode, "RGBA")
        self.assertEqual(thumbnail.getpixel((0, 0))[3], 0)
        self.assertEqual(thumbnail.getpixel((16, 16))[3], 255)
        alpha_values = thumbnail.getchannel("A").getcolors(maxcolors=32 * 32)
        self.assertIsNotNone(alpha_values)
        self.assertTrue(
            any(0 < alpha < 255 for _, alpha in alpha_values)
        )

    def test_music_cover_does_not_draw_a_separate_outline(self) -> None:
        dialog = object.__new__(MusicPlayerDialog)
        dialog.cover = Mock()
        dialog.cover.winfo_width.return_value = 96
        dialog.cover.winfo_height.return_value = 96
        dialog._cover_image = None

        dialog._draw_cover()

        dialog.cover.create_oval.assert_not_called()

    def test_music_thumbnail_antialiases_against_transparent_surface_color(self) -> None:
        source = Image.new("RGB", (80, 40), "red")
        buffer = BytesIO()
        source.save(buffer, format="PNG")
        thumbnail = _create_circular_thumbnail(buffer.getvalue(), 32)
        surface = DEFAULT_COLORS["surface"]
        surface_rgb = tuple(
            int(surface[index:index + 2], 16)
            for index in (1, 3, 5)
        )

        composited = _thumbnail_for_surface(thumbnail, surface)

        self.assertEqual(composited.mode, "RGB")
        self.assertEqual(composited.getpixel((0, 0)), surface_rgb)
        self.assertEqual(composited.getpixel((16, 16)), (255, 0, 0))
        colors = composited.getcolors(maxcolors=32 * 32)
        self.assertIsNotNone(colors)
        self.assertTrue(
            any(
                color != (255, 0, 0) and color != surface_rgb
                for _, color in colors
            )
        )

    def test_music_thumbnail_preserves_transparent_source_edges(self) -> None:
        source = Image.new("RGBA", (80, 40), (0, 0, 0, 0))
        source.paste((210, 50, 45, 255), (29, 10, 51, 30))
        buffer = BytesIO()
        source.save(buffer, format="PNG")

        thumbnail = _create_circular_thumbnail(buffer.getvalue(), 32)
        surface = DEFAULT_COLORS["surface"]
        surface_rgb = tuple(
            int(surface[index:index + 2], 16)
            for index in (1, 3, 5)
        )
        composited = _thumbnail_for_surface(thumbnail, surface)

        edge_pixel = composited.getpixel((16, 1))
        self.assertLessEqual(
            max(
                abs(actual - expected)
                for actual, expected in zip(edge_pixel, surface_rgb)
            ),
            5,
        )
        self.assertEqual(composited.getpixel((16, 16)), (210, 50, 45))

    def test_music_thumbnail_fills_circle_after_cropping_dark_source_rim(self) -> None:
        source = Image.new("RGB", (64, 64), (210, 96, 52))
        ImageDraw.Draw(source).ellipse(
            (0, 0, 63, 63),
            outline=(0, 0, 0),
            width=4,
        )
        buffer = BytesIO()
        source.save(buffer, format="PNG")

        thumbnail = _create_circular_thumbnail(buffer.getvalue(), 32)
        edge_alpha = thumbnail.getpixel((1, 16))[3]
        composited = _thumbnail_for_surface(
            thumbnail,
            DEFAULT_COLORS["surface"],
        )

        self.assertEqual(edge_alpha, 255)
        self.assertGreater(composited.getpixel((1, 16))[0], 100)
        self.assertEqual(composited.getpixel((16, 16)), (210, 96, 52))

    def test_music_thumbnail_draws_antialiased_adaptive_ring(self) -> None:
        source = Image.new("RGB", (96, 96), (210, 96, 52))
        buffer = BytesIO()
        source.save(buffer, format="PNG")
        thumbnail = _create_circular_thumbnail(buffer.getvalue(), 96)
        surface = DEFAULT_COLORS["surface"]
        surface_rgb = tuple(
            int(surface[index:index + 2], 16)
            for index in (1, 3, 5)
        )
        ring_color = DEFAULT_COLORS["primary"]
        ring_rgb = tuple(
            int(ring_color[index:index + 2], 16)
            for index in (1, 3, 5)
        )
        composited = _thumbnail_for_surface(thumbnail, surface, ring_color)
        colors = composited.getcolors(maxcolors=96 * 96)
        self.assertIsNotNone(colors)
        color_values = {color for _, color in colors}

        self.assertIn(ring_rgb, color_values)
        self.assertTrue(
            any(
                color not in (surface_rgb, (210, 96, 52), ring_rgb)
                for color in color_values
            )
        )
        self.assertEqual(composited.getpixel((48, 48)), (210, 96, 52))
        for point in ((1, 48), (94, 48), (48, 1), (48, 94)):
            self.assertNotEqual(composited.getpixel(point), surface_rgb)

    def test_music_player_palette_adapts_to_cover_and_keeps_contrast(self) -> None:
        accent_color = "#" + "C7682D"
        cover = Image.new("RGB", (32, 32), accent_color)
        base_colors = default_settings()["colors"]
        accent = _dominant_cover_color(cover)

        self.assertEqual(accent, accent_color)
        palette = _cover_palette(accent, base_colors)

        self.assertNotEqual(palette["surface"], base_colors["surface"])
        self.assertNotEqual(palette["background"], base_colors["background"])
        self.assertGreaterEqual(
            contrast_ratio(palette["text"], palette["surface_alt"]),
            4.5,
        )
        self.assertGreaterEqual(
            contrast_ratio(palette["muted"], palette["surface_alt"]),
            3.0,
        )
        self.assertGreaterEqual(
            contrast_ratio(palette["numbers"], palette["surface_alt"]),
            4.5,
        )
        self.assertGreaterEqual(
            contrast_ratio(palette["primary"], palette["surface_alt"]),
            4.5,
        )
        self.assertGreaterEqual(
            contrast_ratio(palette["border"], palette["surface_alt"]),
            3.0,
        )
        self.assertGreaterEqual(
            contrast_ratio(palette["on_primary"], palette["primary"]),
            4.5,
        )

        blue_cover = Image.new("RGB", (32, 32), "#" + "2879C8")
        blue_palette = _cover_palette(
            _dominant_cover_color(blue_cover),
            base_colors,
        )
        self.assertNotEqual(palette["background"], blue_palette["background"])
        self.assertEqual(_cover_palette(None, base_colors), base_colors)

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

    def test_theme_color_helpers_blend_and_validate_proportions(self) -> None:
        first = DEFAULT_COLORS["background"]
        second = DEFAULT_COLORS["text"]
        self.assertEqual(blend_colors(first, second, 0), first)
        self.assertEqual(blend_colors(first, second, 1), second)
        self.assertEqual(darken_color(first, 0), first)
        with self.assertRaisesRegex(ValueError, "proporción"):
            blend_colors(first, second, 1.1)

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
        settings["window_geometries"] = {
            "main": "920x580+120+60",
            "music_settings": "900x700+180+40",
        }
        settings["music_player_corner_scale"] = 1
        settings["music_player_always_on_top"] = False
        settings["music_player_position"] = {"x": 275, "y": 410}
        settings["numbers_same_as_primary"] = False
        settings["on_primary_auto"] = False
        settings["scroll_on_user_message"] = False
        settings["scroll_during_thania_response"] = False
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
        self.assertEqual(
            loaded["window_geometries"],
            {
                "main": "920x580+120+60",
                "music_settings": "900x700+180+40",
            },
        )
        self.assertEqual(loaded["music_player_corner_scale"], 1)
        self.assertFalse(loaded["music_player_always_on_top"])
        self.assertEqual(
            loaded["music_player_position"],
            {"x": 275, "y": 410},
        )
        self.assertEqual(loaded["palette"], "Personalizada")
        self.assertFalse(loaded["numbers_same_as_primary"])
        self.assertFalse(loaded["on_primary_auto"])
        self.assertFalse(loaded["scroll_on_user_message"])
        self.assertFalse(loaded["scroll_during_thania_response"])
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

    def test_music_player_corner_scale_is_validated(self) -> None:
        for invalid_scale in (-1, 3, 1.5, True):
            settings = default_settings()
            settings["music_player_corner_scale"] = invalid_scale
            with self.subTest(scale=invalid_scale):
                with self.assertRaisesRegex(ValueError, "entero entre 0 y 2"):
                    validate_settings(settings)

    def test_music_player_always_on_top_must_be_boolean(self) -> None:
        settings = default_settings()
        settings["music_player_always_on_top"] = "true"

        with self.assertRaisesRegex(ValueError, "debe ser booleano"):
            validate_settings(settings)

    def test_music_player_position_requires_nonnegative_integer_coordinates(
        self,
    ) -> None:
        for position in (
            {"x": True, "y": 10},
            {"x": 10, "y": -1},
            {"x": 10.5, "y": 20},
            {"x": 10},
        ):
            settings = default_settings()
            settings["music_player_position"] = position
            with self.subTest(position=position):
                with self.assertRaisesRegex(ValueError, "music_player_position"):
                    validate_settings(settings)

    def test_window_geometries_reject_unknown_or_unusable_values(self) -> None:
        for key, geometry in (
            ("unknown", "900x600+0+0"),
            ("main", "20x10+0+0"),
            ("main", "not-a-geometry"),
        ):
            settings = default_settings()
            settings["window_geometries"] = {key: geometry}
            with self.subTest(key=key, geometry=geometry):
                with self.assertRaises(ValueError):
                    validate_settings(settings)

    def test_window_geometries_clamp_older_saved_sizes_to_new_minimums(
        self,
    ) -> None:
        settings = default_settings()
        settings["window_geometries"] = {
            "interface_settings": "900x650+20+30",
            "music_settings": "720x580+10+15",
        }

        normalized = validate_settings(settings)

        self.assertEqual(
            normalized["window_geometries"],
            {
                "interface_settings": "900x650+20+30",
                "music_settings": "720x600+10+15",
            },
        )

    def test_window_geometry_manager_restores_saves_and_resets_geometries(
        self,
    ) -> None:
        settings = default_settings()
        settings["window_geometries"] = {
            "main": "1100x700+400+100",
        }
        on_change = Mock()
        manager = WindowGeometryManager(settings, on_change)
        window = _GeometryWindow()

        manager.attach(window, "main")

        self.assertEqual(window.minimum_size, (780, 560))
        self.assertEqual(window.geometry(), "1100x700+265+68")
        configure = window.handlers["<Configure>"]
        self.assertTrue(callable(configure))
        configure(SimpleNamespace(widget=window))
        self.assertEqual(
            settings["window_geometries"]["main"],
            "1100x700+265+68",
        )

        window.geometry("1000x600+200+70")
        configure(SimpleNamespace(widget=window))
        self.assertEqual(
            settings["window_geometries"]["main"],
            "1000x600+200+70",
        )
        self.assertEqual(on_change.call_count, 2)

        manager.reset_all()

        self.assertEqual(settings["window_geometries"], {})
        self.assertEqual(window.geometry(), "900x560+232+104")
        self.assertEqual(on_change.call_count, 3)

    def test_interface_settings_panels_switch_between_stacked_and_columns(
        self,
    ) -> None:
        ui = object.__new__(ChatUI)
        ui._canvas_ajustes = Mock()
        ui._paneles_ajustes = Mock()
        ui._ventana_paneles_ajustes = 1
        ui._panel_ajustes_izquierdo = Mock()
        ui._panel_ajustes_derecho = Mock()
        ui._modo_apilado_ajustes = None

        ui._adaptar_paneles_ajustes(
            SimpleNamespace(widget=ui._canvas_ajustes, width=800)
        )

        ui._canvas_ajustes.itemconfigure.assert_called_with(1, width=800)
        ui._panel_ajustes_izquierdo.pack.assert_called_with(
            fill=tk.X,
            pady=(0, 14),
        )
        self.assertTrue(ui._modo_apilado_ajustes)

        ui._adaptar_paneles_ajustes(
            SimpleNamespace(widget=ui._canvas_ajustes, width=1100)
        )

        ui._canvas_ajustes.itemconfigure.assert_called_with(1, width=1100)
        ui._panel_ajustes_izquierdo.pack.assert_called_with(
            side=tk.LEFT,
            fill=tk.Y,
            padx=(0, 14),
        )
        ui._panel_ajustes_izquierdo.configure.assert_called_with(width=418)
        self.assertFalse(ui._modo_apilado_ajustes)

    def test_existing_settings_receive_music_corner_scale_default(self) -> None:
        settings = default_settings()
        settings.pop("music_player_corner_scale")

        normalized = validate_settings(settings)

        self.assertEqual(normalized["music_player_corner_scale"], 2)

    def test_legacy_music_corner_radius_maps_to_native_corner_scale(self) -> None:
        for radius, expected_scale in ((0, 0), (8, 1), (28, 2)):
            settings = default_settings()
            settings.pop("music_player_corner_scale")
            settings["music_player_corner_radius"] = radius

            with self.subTest(radius=radius):
                normalized = validate_settings(settings)

            self.assertEqual(
                normalized["music_player_corner_scale"],
                expected_scale,
            )

    def test_missing_preferences_use_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            loaded = load_settings(Path(directory) / "missing.json")
        self.assertEqual(loaded, default_settings())

    def test_legacy_music_transparency_preference_is_ignored(self) -> None:
        settings = default_settings()
        settings["music_player_transparency"] = 75

        normalized = validate_settings(settings)

        self.assertNotIn("music_player_transparency", normalized)

    def test_existing_preferences_receive_scroll_defaults(self) -> None:
        settings = default_settings()
        settings.pop("scroll_on_user_message")
        settings.pop("scroll_during_thania_response")

        normalized = validate_settings(settings)

        self.assertTrue(normalized["scroll_on_user_message"])
        self.assertTrue(normalized["scroll_during_thania_response"])

    def test_existing_settings_receive_window_geometry_defaults(self) -> None:
        settings = default_settings()
        settings.pop("window_geometries")

        normalized = validate_settings(settings)

        self.assertEqual(normalized["window_geometries"], {})

    def test_scroll_preferences_must_be_boolean(self) -> None:
        for preference in (
            "scroll_on_user_message",
            "scroll_during_thania_response",
        ):
            settings = default_settings()
            settings[preference] = "true"
            with self.subTest(preference=preference):
                with self.assertRaisesRegex(ValueError, "debe ser booleano"):
                    validate_settings(settings)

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

    def test_adding_chat_message_does_not_reapply_theme_to_the_whole_ui(self) -> None:
        ui = object.__new__(ChatUI)
        ui.contenedor_mensajes = Mock()
        ui.canvas = Mock()
        ui.canvas.winfo_width.return_value = 500
        ui.tema = Theme(default_settings())
        ui._avatar_mensaje = object()
        ui._mensajes_visuales = []
        ui._mensajes = []
        ui._registrar_arbol_tema = Mock()
        ui.apply_theme = Mock()
        ui._desplazar_al_final = Mock()

        with (
            patch("modules.interface.chat_ui.tk.Frame") as frame,
            patch("modules.interface.chat_ui.tk.Label") as label,
        ):
            bubble = ui._agregar_mensaje(
                "user",
                "Hola",
                auto_scroll=False,
            )

        ui.apply_theme.assert_not_called()
        ui._registrar_arbol_tema.assert_called_once_with(frame.return_value)
        self.assertIs(bubble, label.return_value)
        self.assertEqual(
            label.call_args.kwargs["bg"],
            ui.tema.colors["surface_alt"],
        )

    def test_chat_scroll_waits_for_layout_and_coalesces_pending_updates(self) -> None:
        ui = object.__new__(ChatUI)
        ui.root = Mock()
        ui.canvas = Mock()
        ui._desplazamiento_pendiente = None
        ui.canvas.bbox.return_value = (0, 0, 500, 1200)
        scheduled = []
        ui.root.after.side_effect = (
            lambda delay, callback: scheduled.append((delay, callback))
            or "after-id"
        )

        ui._desplazar_al_final()
        ui._desplazar_al_final()

        ui.root.after.assert_called_once()
        self.assertEqual(scheduled[0][0], 10)
        scheduled[0][1]()
        self.assertIsNone(ui._desplazamiento_pendiente)
        ui.canvas.configure.assert_called_once_with(
            scrollregion=(0, 0, 500, 1200)
        )
        ui.canvas.yview_moveto.assert_called_once_with(1.0)

    def test_theme_recolors_messages_created_with_the_active_palette(self) -> None:
        ui = object.__new__(ChatUI)
        ui._registrar_fuente = Mock()
        for palette_name, colors in PALETTES.items():
            with self.subTest(palette=palette_name):
                preferences = default_settings()
                preferences["palette"] = palette_name
                preferences["colors"] = dict(colors)
                ui.tema = Theme(preferences)
                ui._estilos_color = {}
                message = Mock()
                message.cget.side_effect = lambda option, color=colors[
                    "background"
                ]: color if option == "bg" else ""
                message.winfo_children.return_value = []

                ui._registrar_arbol_tema(message)
                self.assertEqual(
                    ui._estilos_color[message],
                    {"bg": "background"},
                )
                target_palette = (
                    "Oscura" if palette_name == "Cielo" else "Cielo"
                )
                target_preferences = default_settings()
                target_preferences["palette"] = target_palette
                target_preferences["colors"] = dict(PALETTES[target_palette])
                ui.tema = Theme(target_preferences)
                ui._aplicar_estilos_color()

                message.configure.assert_called_once_with(
                    bg=ui.tema.colors["background"]
                )

    def test_sending_message_obeys_scroll_preferences(self) -> None:
        ui = object.__new__(ChatUI)
        ui._cerrando = False
        ui._iniciando = False
        ui.ocupado = False
        ui._placeholder_activo = False
        ui.entrada = Mock()
        ui.entrada.get.return_value = "Hola"
        ui.tema = Theme(default_settings())
        ui.preferencias = default_settings()
        ui.preferencias["scroll_on_user_message"] = False
        ui.iniciar_generacion = None
        ui._generacion_cancelada = False
        ui._actualizar_estado_botones = Mock()
        ui._agregar_mensaje = Mock()

        with (
            patch("modules.interface.chat_ui.threading.Thread") as thread,
            patch("modules.interface.chat_ui.log_process"),
        ):
            ui.enviar()

        self.assertEqual(
            ui._agregar_mensaje.call_args_list,
            [
                unittest.mock.call("user", "Hola", auto_scroll=False),
                unittest.mock.call("assistant", "", auto_scroll=False),
            ],
        )
        thread.return_value.start.assert_called_once_with()

    def test_thania_scrolls_on_completion_when_stream_follow_is_disabled(
        self,
    ) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui.cola.put(("fragmento", "Respuesta"))
        ui._generacion_cancelada = False
        ui._texto_respuesta = ""
        ui._etiqueta_respuesta = Mock()
        ui._mensajes = [{"role": "assistant", "content": ""}]
        ui.preferencias = {"scroll_during_thania_response": False}
        ui._desplazar_al_final = Mock()
        ui.root = Mock()

        ui.revisar_cola()

        ui._desplazar_al_final.assert_not_called()
        self.assertEqual(ui._mensajes[0]["content"], "Respuesta")

        ui.ocupado = True
        ui._actualizar_estado_botones = Mock()
        ui.entrada = Mock()
        ui._mostrar_notificaciones_pendientes = Mock()
        ui.cola.put(("fin", None))

        ui.revisar_cola()

        ui._desplazar_al_final.assert_called_once_with()

    def test_chat_mousewheel_accumulates_small_deltas(self) -> None:
        ui = object.__new__(ChatUI)
        ui.canvas = Mock()
        ui.canvas.winfo_exists.return_value = True
        ui.barra_desplazamiento = Mock()
        ui._rueda_pendiente = 0
        event = Mock(widget=ui.canvas, delta=60)

        ui._rueda_del_ratón(event)
        ui.canvas.yview_scroll.assert_not_called()

        ui._rueda_del_ratón(event)

        ui.canvas.yview_scroll.assert_called_once_with(-3, "units")

    def test_chat_mousewheel_handles_linux_direction_and_ignores_other_areas(
        self,
    ) -> None:
        ui = object.__new__(ChatUI)
        ui.canvas = Mock()
        ui.canvas.winfo_exists.return_value = True
        ui.barra_desplazamiento = Mock()
        ui._rueda_pendiente = 0

        ui._rueda_del_ratón(
            Mock(widget=SimpleNamespace(master=None), num=4, delta=0)
        )
        ui.canvas.yview_scroll.assert_not_called()

        ui._rueda_del_ratón(
            Mock(widget=ui.barra_desplazamiento, num=5, delta=0)
        )

        ui.canvas.yview_scroll.assert_called_once_with(3, "units")

    def test_mousewheel_scrolls_main_chat_and_custom_color_panel(self) -> None:
        ui = object.__new__(ChatUI)
        ui.canvas = Mock()
        ui.canvas.winfo_exists.return_value = True
        ui.barra_desplazamiento = Mock()
        ui.principal = object()
        ui._canvas_colores = Mock()
        ui._canvas_colores.winfo_exists.return_value = True
        ui._barra_colores = Mock()
        ui._canvas_ajustes = Mock()
        ui._canvas_ajustes.winfo_exists.return_value = True
        ui._barra_ajustes = Mock()
        ui._rueda_pendiente = 0
        ui._rueda_colores_pendiente = 0
        ui._rueda_ajustes_pendiente = 0

        ui._rueda_del_ratón(
            Mock(
                widget=SimpleNamespace(master=ui.principal),
                delta=-120,
            )
        )
        ui._rueda_del_ratón(
            Mock(widget=SimpleNamespace(master=ui._canvas_colores), delta=120)
        )
        ui._rueda_del_ratón(
            Mock(widget=SimpleNamespace(master=ui._canvas_ajustes), delta=-120)
        )

        ui.canvas.yview_scroll.assert_called_once_with(3, "units")
        ui._canvas_colores.yview_scroll.assert_called_once_with(
            -3, "units"
        )
        ui._canvas_ajustes.yview_scroll.assert_called_once_with(3, "units")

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

        ui.mostrar_notificacion("Reproductor abierto.")
        ui.revisar_cola()

        ui._agregar_mensaje.assert_not_called()
        self.assertEqual(
            ui._notificaciones_pendientes,
            ["Reproductor abierto."],
        )

        ui.cola.put(("fin", None))
        ui.revisar_cola()

        ui._agregar_mensaje.assert_called_once_with(
            "assistant",
            "Reproductor abierto.",
        )
        self.assertEqual(ui._notificaciones_pendientes, [])

    def test_music_status_is_sent_to_the_music_activity_panel(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui.root = Mock()
        ui.ocupado = False
        ui._dialogo_ajustes_musica = Mock()
        ui._dialogo_ajustes_musica.window.winfo_exists.return_value = True
        ui._agregar_mensaje = Mock()

        ui.mostrar_estado_musica("Reproduciendo: Canción")
        ui.revisar_cola()

        ui._dialogo_ajustes_musica.add_activity.assert_called_once_with(
            "Reproduciendo: Canción"
        )
        ui._dialogo_ajustes_musica.refresh_state.assert_called_once_with()
        ui._agregar_mensaje.assert_not_called()
        self.assertEqual(
            ui._music_activity_messages,
            ["Reproduciendo: Canción"],
        )

    def test_music_resolution_errors_are_visible_in_chat(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = queue.Queue()
        ui.root = Mock()
        ui.ocupado = False
        ui._agregar_mensaje = Mock()
        message = (
            "No pude encontrar «Ofelia de Taylor Sweet»: "
            "los resultados no coinciden."
        )

        ui.mostrar_estado_musica(message)
        ui.revisar_cola()

        ui._agregar_mensaje.assert_called_once_with("assistant", message)

    def test_reopening_settings_windows_brings_them_to_front(self) -> None:
        for attribute, method in (
            ("_dialogo_modelos", "mostrar_ajustes_modelos"),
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

    def test_interface_settings_hide_music_controls(self) -> None:
        chat_ui_source = (
            Path(__file__).parents[1] / "modules" / "interface" / "chat_ui.py"
        ).read_text(encoding="utf-8")

        for hidden_marker in (
            "bloque_musica",
            'text="Música"',
            "Abrir configuración de música",
            "Esquinas del reproductor",
            "Mantener el reproductor sobre otras ventanas",
        ):
            with self.subTest(marker=hidden_marker):
                self.assertNotIn(hidden_marker, chat_ui_source)

    def test_music_control_button_uses_the_chat_router(self) -> None:
        ui = object.__new__(ChatUI)
        ui.al_enviar = Mock()
        ui.mostrar_notificacion = Mock()

        ui._enviar_comando_musica("/pause")

        ui.al_enviar.assert_called_once_with(
            "/pause",
            ui.mostrar_notificacion,
        )

    def test_music_settings_dialog_opens_with_router_and_current_theme(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_ajustes_musica = None
        ui.root = Mock()
        ui.tema = Theme(default_settings())
        ui.preferencias = default_settings()
        ui.music_state_provider = Mock()
        ui.music_volume_setter = Mock()
        ui.music_settings_provider = Mock()
        ui.music_settings_setter = Mock()
        ui.music_library_provider = Mock()
        ui.mostrar_reproductor_musica = Mock()
        ui._reproductor_musica_visible = Mock(return_value=False)

        with patch(
            "modules.interface.music_settings_dialog.MusicSettingsDialog"
        ) as dialog_class:
            ui.mostrar_ajustes_musica()

        dialog_class.assert_called_once_with(
            ui.root,
            get_state=ui.music_state_provider,
            execute_command=ui._enviar_comando_musica_ajustes,
            set_volume=ui.music_volume_setter,
            get_settings=ui.music_settings_provider,
            get_library_state=ui.music_library_provider,
            save_settings=ui.music_settings_setter,
            open_player=ui.mostrar_reproductor_musica,
            is_player_visible=ui._reproductor_musica_visible,
            colors=ui.tema.colors,
            font_family=ui.preferencias["font_family"],
            font_scale=ui.preferencias["font_scale"],
            font_style=ui.preferencias["font_style"],
            on_close=ui._cerrar_ajustes_musica,
            window_geometry_manager=None,
        )

    def test_reopening_music_settings_focuses_the_existing_dialog(self) -> None:
        ui = object.__new__(ChatUI)
        window = Mock()
        window.winfo_exists.return_value = True
        dialog = Mock(window=window)
        ui._dialogo_ajustes_musica = dialog

        ui.mostrar_ajustes_musica()

        window.lift.assert_called_once_with()
        window.focus_force.assert_called_once_with()

    def test_music_settings_command_errors_are_reported(self) -> None:
        ui = object.__new__(ChatUI)
        ui.al_enviar = Mock(side_effect=RuntimeError("not initialized"))
        ui.mostrar_notificacion = Mock()
        report = Mock()

        self.assertIsNone(
            ui._enviar_comando_musica_ajustes("/pause", report)
        )

        message = "No pude controlar la música: not initialized"
        report.assert_called_once_with(message)
        ui.mostrar_notificacion.assert_called_once_with(message)

    def test_music_settings_command_status_stays_in_music_panel(self) -> None:
        ui = object.__new__(ChatUI)
        ui.al_enviar = Mock(
            side_effect=lambda _command, callback: callback("Pausando música.")
        )
        ui.mostrar_notificacion = Mock()
        report = Mock()

        ui._enviar_comando_musica_ajustes("/pause", report)

        report.assert_called_once_with("Pausando música.")
        ui.mostrar_notificacion.assert_not_called()

    def test_closing_chat_closes_both_music_windows(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = Mock()
        ui._dialogo_ajustes_musica = Mock()

        ui._cerrar_ventana_reproductor()

        ui._dialogo_musica.close.assert_called_once_with()
        ui._dialogo_ajustes_musica.close.assert_called_once_with()

    def test_music_settings_theme_updates_when_chat_theme_changes(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = default_settings()
        ui._dialogo_musica = None
        ui._dialogo_ajustes_musica = Mock()
        ui._aplicar_estilos_color = Mock()
        ui._aplicar_fuentes = Mock()
        ui._actualizar_estilo_ttk = Mock()
        ui._actualizar_menus_ajustes = Mock()
        ui._tema_aplicado = False

        ui.apply_theme()

        ui._dialogo_ajustes_musica.apply_theme.assert_called_once_with(
            ui.tema.colors,
            font_family=ui.preferencias["font_family"],
            font_scale=ui.preferencias["font_scale"],
            font_style=ui.preferencias["font_style"],
        )

    def test_music_settings_builds_supported_playlist_commands(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._playlist_entry = Mock()
        dialog._playlist_entry.get.return_value = "Favoritas"
        dialog._playlist_query = Mock()
        dialog._playlist_query.get.return_value = "Salsa clásica"
        dialog._send_command = Mock()

        dialog._playlist_action("add")
        dialog._playlist_action("play")

        self.assertEqual(
            [call.args[0] for call in dialog._send_command.call_args_list],
            [
                "/playlist add Favoritas -- Salsa clásica",
                "/playlist play Favoritas",
            ],
        )

    def test_music_settings_supports_track_and_artist_searches(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._search_entry = Mock()
        dialog._search_entry.get.return_value = "Shakira"
        dialog._search_type = Mock()
        dialog._send_command = Mock()

        dialog._search_type.get.return_value = "Artista"
        dialog._play_search()
        dialog._search_type.get.return_value = "Canción o búsqueda"
        dialog._search_entry.get.return_value = "Hips Don't Lie"
        dialog._play_search()

        self.assertEqual(
            [call.args[0] for call in dialog._send_command.call_args_list],
            ["/artist Shakira", "/play Hips Don't Lie"],
        )

    def test_music_settings_can_ban_artist_song_or_genre(self) -> None:
        dialog = object.__new__(MusicSettingsDialog)
        dialog._block_entry = Mock()
        dialog._block_type = Mock()
        dialog._send_command = Mock()
        dialog._append_output = Mock()

        dialog._block_entry.get.return_value = "Carlos Vives"
        dialog._block_type.get.return_value = "Artista"
        dialog._ban_music()
        dialog._block_entry.get.return_value = "Despacito"
        dialog._block_type.get.return_value = "Canción"
        dialog._ban_music()
        dialog._block_entry.get.return_value = "rock"
        dialog._block_type.get.return_value = "Género"
        dialog._ban_music()

        self.assertEqual(
            [call.args[0] for call in dialog._send_command.call_args_list],
            [
                "/music block artist -- Carlos Vives",
                "/music block song -- Despacito",
                "/music block genre -- rock",
            ],
        )

    def test_music_player_opens_with_router_state_and_volume_callbacks(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = None
        ui.root = Mock()
        ui.tema = Theme(default_settings())
        ui.preferencias = default_settings()
        ui.music_state_provider = Mock()
        ui.music_volume_setter = Mock()
        ui.music_seek_setter = Mock()

        with patch(
            "modules.interface.music_player_dialog.MusicPlayerDialog"
        ) as dialog_class:
            ui.mostrar_reproductor_musica()

        dialog_class.assert_called_once_with(
            ui.root,
            get_state=ui.music_state_provider,
            send_command=ui._enviar_comando_musica,
            set_volume=ui._ajustar_volumen_musica,
            seek_to=ui._buscar_posicion_musica,
            colors=ui.tema.colors,
            on_close=ui._cerrar_reproductor_musica,
            font_family=ui.preferencias["font_family"],
            font_scale=ui.preferencias["font_scale"],
            font_style=ui.preferencias["font_style"],
            corner_scale=ui.preferencias["music_player_corner_scale"],
            always_on_top=ui.preferencias["music_player_always_on_top"],
            locked=False,
            position=None,
            on_position_change=ui._guardar_posicion_reproductor_musica,
            on_locked_change=ui._guardar_bloqueo_reproductor_musica,
            window_geometry_manager=None,
        )

    def test_music_player_corner_setting_applies_and_schedules_save(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = {"music_player_corner_scale": 2}
        ui._dialogo_musica = Mock()
        ui._texto_radio_musica = Mock()
        ui._programar_guardado = Mock()

        ui._cambiar_radio_reproductor_musica("1")

        self.assertEqual(ui.preferencias["music_player_corner_scale"], 1)
        ui._dialogo_musica.set_corner_scale.assert_called_once_with(1)
        ui._texto_radio_musica.configure.assert_called_once_with(
            text="Redondeo pequeño"
        )
        ui._programar_guardado.assert_called_once_with()

    def test_music_player_always_on_top_setting_applies_and_saves(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = {"music_player_always_on_top": True}
        ui._variable_reproductor_siempre_encima = Mock()
        ui._variable_reproductor_siempre_encima.get.return_value = False
        ui._dialogo_musica = Mock()
        ui._programar_guardado = Mock()

        ui._cambiar_reproductor_siempre_encima()

        self.assertFalse(ui.preferencias["music_player_always_on_top"])
        ui._dialogo_musica.set_always_on_top.assert_called_once_with(False)
        ui._programar_guardado.assert_called_once_with()

    def test_player_hide_command_hides_without_closing(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = Mock()
        ui.mostrar_notificacion = Mock()

        self.assertTrue(ui._manejar_comando_reproductor(" /PLAYER   HIDE "))

        ui._dialogo_musica.hide.assert_called_once_with()
        ui._dialogo_musica.close.assert_not_called()
        ui.mostrar_notificacion.assert_called_once()
        self.assertFalse(ui._manejar_comando_reproductor("/player unknown"))

    def test_player_open_command_shows_existing_dialog_without_toggling(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = Mock()
        ui._dialogo_musica.window.winfo_exists.return_value = True

        self.assertTrue(
            ui._manejar_comando_reproductor("abree el reproducto de muisca")
        )

        ui._dialogo_musica.show.assert_called_once_with()
        ui._dialogo_musica.window.lift.assert_called_once_with()
        ui._dialogo_musica.toggle_visibility.assert_not_called()

    def test_player_open_request_is_queued_for_tk_thread(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = Mock()

        ui.solicitar_mostrar_reproductor_musica()

        ui.cola.put.assert_called_once_with(("open_music_player", None))

    def test_player_hide_request_is_queued_for_tk_thread(self) -> None:
        ui = object.__new__(ChatUI)
        ui.cola = Mock()

        ui.solicitar_ocultar_reproductor_musica()

        ui.cola.put.assert_called_once_with(("hide_music_player", None))

    def test_player_close_command_hides_without_stopping_playback(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = Mock()
        ui._dialogo_musica.window.winfo_exists.return_value = True
        ui.mostrar_notificacion = Mock()

        self.assertTrue(
            ui._manejar_comando_reproductor("ciera el reproducto de muisca")
        )

        ui._dialogo_musica.hide.assert_called_once_with()
        ui._dialogo_musica.close.assert_not_called()
        ui.mostrar_notificacion.assert_called_once()

    def test_player_show_command_creates_dialog_when_not_open(self) -> None:
        ui = object.__new__(ChatUI)
        ui._dialogo_musica = None
        ui.mostrar_reproductor_musica = Mock()

        self.assertTrue(ui._manejar_comando_reproductor("/player show"))

        ui.mostrar_reproductor_musica.assert_called_once_with()

    def test_player_hide_command_does_not_start_ai_generation(self) -> None:
        ui = object.__new__(ChatUI)
        ui._cerrando = False
        ui._iniciando = False
        ui.ocupado = False
        ui._placeholder_activo = False
        ui.entrada = Mock()
        ui.entrada.get.return_value = "/player hide"
        ui.tema = SimpleNamespace(colors={"text": "#" + "000000"})
        ui._manejar_comando_reproductor = Mock(return_value=True)

        ui.enviar()

        ui._manejar_comando_reproductor.assert_called_once_with(
            "/player hide"
        )
        ui.entrada.delete.assert_called_once_with("1.0", "end")
        self.assertFalse(hasattr(ui, "_worker"))

    def test_music_player_position_callback_persists_coordinates(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = {"music_player_position": None}
        ui._programar_guardado = Mock()

        ui._guardar_posicion_reproductor_musica((310, 420))

        self.assertEqual(
            ui.preferencias["music_player_position"],
            {"x": 310, "y": 420},
        )
        ui._programar_guardado.assert_called_once_with()

    def test_music_player_lock_callback_persists_locked_state(self) -> None:
        ui = object.__new__(ChatUI)
        ui.preferencias = {"music_player_locked": False}
        ui._programar_guardado = Mock()

        ui._guardar_bloqueo_reproductor_musica(True)

        self.assertTrue(ui.preferencias["music_player_locked"])
        ui._programar_guardado.assert_called_once_with()

    def test_music_control_reports_router_errors(self) -> None:
        ui = object.__new__(ChatUI)
        ui.al_enviar = Mock(side_effect=RuntimeError("not initialized"))
        ui.mostrar_notificacion = Mock()

        ui._enviar_comando_musica("/stop")

        ui.mostrar_notificacion.assert_called_once_with(
            "No pude controlar la música: not initialized"
        )


if __name__ == "__main__":
    unittest.main()
