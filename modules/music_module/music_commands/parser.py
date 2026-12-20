"""Parser de comandos rápidos para el reproductor musical."""

from .models import MusicCommand

_ENTITY_TYPE_ALIASES = {
    "artist": "artist",
    "artista": "artist",
    "song": "song",
    "cancion": "song",
    "canción": "song",
    "genre": "genre",
    "genero": "genre",
    "género": "genre",
}


def parse_music_command(text: str) -> MusicCommand | None:
    """Interpreta comandos musicales conocidos sin consumir otros slash commands."""
    if not isinstance(text, str):
        return None
    command, _, remainder = text.strip().partition(" ")
    normalized_command = command.casefold()
    argument = remainder.strip()

    if normalized_command == "/play":
        if argument.casefold().strip(" .!?") in (
            "musica",
            "música",
            "music",
            "cancion",
            "canción",
            "canciones",
            "una cancion",
            "una canción",
            "algo que me guste",
            "lo que sea",
        ):
            return MusicCommand("play_personalized")
        return MusicCommand("play", argument)
    if normalized_command == "/artist":
        return MusicCommand("play_artist", argument)
    if normalized_command == "/queue":
        if not argument:
            return MusicCommand("queue_list")
        operation, _, queue_argument = argument.partition(" ")
        operation = operation.casefold()
        queue_argument = queue_argument.strip()
        if operation in ("next", "siguiente", "add-next") and queue_argument:
            return MusicCommand("play_next", queue_argument)
        if operation in ("clear", "limpiar"):
            return MusicCommand(
                "queue_clear",
                mode="confirmed" if queue_argument.casefold() == "confirmed" else "",
            )
        if operation in ("remove", "quitar") and queue_argument.isdecimal():
            return MusicCommand("queue_remove", queue_argument)
        if operation in ("move", "mover"):
            positions = queue_argument.split()
            if len(positions) == 2 and all(item.isdecimal() for item in positions):
                return MusicCommand("queue_move", " ".join(positions))
        return MusicCommand("queue", argument)
    if normalized_command == "/skip" and not argument:
        return MusicCommand("skip")
    if normalized_command in ("/previous", "/prev") and not argument:
        return MusicCommand("previous")
    if normalized_command == "/replay" and not argument:
        return MusicCommand("replay")
    if normalized_command == "/repeat" and argument.casefold() in (
        "on",
        "off",
        "track",
        "playlist",
        "queue",
    ):
        return MusicCommand("repeat", argument.casefold())
    if normalized_command == "/shuffle" and argument.casefold() in ("on", "off"):
        return MusicCommand("shuffle", argument.casefold())
    if normalized_command in ("/pause", "/resume", "/stop") and not argument:
        return MusicCommand(normalized_command[1:])
    if normalized_command == "/player":
        visibility = argument.casefold()
        if visibility in ("show", "mostrar", "open", "abrir"):
            return MusicCommand("player_show")
        if visibility in ("hide", "ocultar", "close", "cerrar"):
            return MusicCommand("player_hide")
    if normalized_command in ("/volume", "/volumen"):
        level = argument.casefold()
        if level in ("up", "subir"):
            return MusicCommand("volume_up")
        if level in ("down", "bajar"):
            return MusicCommand("volume_down")
        if level.isdecimal() and 0 <= int(level) <= 100:
            return MusicCommand("volume", level)

    if normalized_command == "/playlist":
        operation, _, remainder = argument.partition(" ")
        operation = operation.casefold()
        remainder = remainder.strip()
        if operation in ("list", "listar") and not remainder:
            return MusicCommand("playlist_list")
        if operation in ("show", "mostrar", "songs", "canciones"):
            return MusicCommand("playlist_show", name=remainder)
        if operation in ("create", "crear") and remainder:
            return MusicCommand("playlist_create", name=remainder)
        if operation in ("delete", "eliminar", "borrar") and remainder:
            return MusicCommand("playlist_delete", name=remainder)
        if operation in ("rename", "renombrar", "cambiar"):
            old_name, separator, new_name = remainder.partition(" -- ")
            if separator and old_name.strip() and new_name.strip():
                return MusicCommand(
                    "playlist_rename",
                    argument=new_name.strip(),
                    name=old_name.strip(),
                )
        if operation in ("play", "reproduce") and remainder:
            return MusicCommand("playlist_play", name=remainder)
        if operation in ("import", "importar") and remainder:
            return MusicCommand("playlist_import", remainder)
        if operation in ("add", "agregar", "añadir", "anadir"):
            playlist, separator, source = remainder.partition(" -- ")
            if separator and playlist.strip() and source.strip():
                return MusicCommand(
                    "playlist_add",
                    argument=source.strip(),
                    name=playlist.strip(),
                )
        if operation in ("remove", "quitar", "eliminar"):
            playlist, separator, source = remainder.partition(" -- ")
            if separator and playlist.strip() and source.strip():
                return MusicCommand(
                    "playlist_remove",
                    argument=source.strip(),
                    name=playlist.strip(),
                )

    if normalized_command == "/music":
        operation, _, remainder = argument.partition(" ")
        normalized_operation = operation.casefold()
        remainder = remainder.strip()
        if normalized_operation in ("block", "bloquear", "ban"):
            entity_type, separator, value = remainder.partition(" -- ")
            normalized_type = _ENTITY_TYPE_ALIASES.get(entity_type.casefold())
            if separator and normalized_type and value.strip():
                return MusicCommand(
                    "music_block",
                    argument=value.strip(),
                    mode=normalized_type,
                )
        if normalized_operation in ("unblock", "desbloquear", "unban"):
            entity_type, separator, value = remainder.partition(" -- ")
            normalized_type = _ENTITY_TYPE_ALIASES.get(entity_type.casefold())
            if separator and normalized_type and value.strip():
                return MusicCommand(
                    "music_unblock",
                    argument=value.strip(),
                    mode=normalized_type,
                )
        if normalized_operation in ("session", "sesion"):
            session_operation, _, source = remainder.partition(" ")
            session_operation = session_operation.casefold()
            source = source.strip()
            if session_operation in ("start", "iniciar", "inicia"):
                return MusicCommand("session_start", source)
            if session_operation in ("continue", "continuar", "continua", "resume"):
                return MusicCommand("session_continue")
            if session_operation in ("stop", "detener", "detén", "cancel", "cancelar"):
                return MusicCommand("session_stop")
            if session_operation in ("status", "estado") or not session_operation:
                return MusicCommand("session_status")
        if normalized_operation in ("prefer", "preferencia"):
            category, _, value = remainder.partition(" ")
            categories = {
                "artist": "artist",
                "artista": "artist",
                "genre": "genre",
                "género": "genre",
                "genero": "genre",
                "style": "style",
                "estilo": "style",
            }
            if category.casefold() in categories:
                return MusicCommand(
                    "remember_preference",
                    value.strip(),
                    mode=categories[category.casefold()],
                )
            return MusicCommand("remember_preference", remainder)
        if normalized_operation in ("feedback", "gusto"):
            response, separator, track_data = remainder.partition(" -- ")
            if separator and response.casefold() in ("like", "dislike"):
                return MusicCommand(
                    "track_feedback",
                    track_data.strip(),
                    mode=response.casefold(),
                )
        if normalized_operation in ("forget", "quitar-preferencia"):
            category, _, value = remainder.partition(" ")
            categories = {
                "artist": "artist",
                "artista": "artist",
                "genre": "genre",
                "género": "genre",
                "genero": "genre",
                "style": "style",
                "estilo": "style",
            }
            if category.casefold() in categories:
                return MusicCommand(
                    "remove_preference",
                    value.strip(),
                    mode=categories[category.casefold()],
                )
        if normalized_operation in ("preferences", "preferencias"):
            return MusicCommand("list_preferences")
        if normalized_operation in ("profile", "perfil"):
            profile_operation, _, profile_name = remainder.partition(" ")
            profile_operation = profile_operation.casefold()
            profile_name = profile_name.strip()
            if profile_operation in ("list", "listar"):
                if profile_name.startswith("--"):
                    profile_name = profile_name[2:].strip()
                if profile_name:
                    return MusicCommand("profile_favorites", name=profile_name)
                return MusicCommand("profile_list")
            if profile_operation in ("favorites", "favoritos") and profile_name:
                return MusicCommand("profile_favorites", name=profile_name)
            if profile_operation in ("current", "actual"):
                return MusicCommand("profile_current")
            if profile_operation in ("create", "crear") and profile_name:
                return MusicCommand("profile_create", name=profile_name)
            if (
                profile_operation in ("use", "usar", "select", "seleccionar")
                and profile_name
            ):
                return MusicCommand("profile_use", name=profile_name)
            if (
                profile_operation
                in ("delete", "remove", "eliminar", "borrar", "quitar")
                and profile_name
            ):
                return MusicCommand("profile_delete", name=profile_name)
            if not remainder:
                return MusicCommand("profile_list")
        if normalized_operation in ("history", "historial"):
            history_operation = remainder.casefold().split()
            if history_operation and history_operation[0] in (
                "clear",
                "limpiar",
                "borrar",
                "delete",
            ):
                confirmed = len(history_operation) == 2 and history_operation[1] in (
                    "confirm",
                    "confirmed",
                    "confirmar",
                    "confirmado",
                )
                return MusicCommand(
                    "history_clear",
                    mode="confirmed" if confirmed else "",
                )
            limit = remainder if remainder else "20"
            if limit.isdecimal():
                return MusicCommand("history_list", limit)
        if normalized_operation in ("metrics", "metricas", "métricas"):
            return MusicCommand("listening_metrics")
        if normalized_operation in ("blocks", "blocked", "bloqueos", "bloqueados"):
            entity_types = {
                "artist": "artist",
                "artists": "artist",
                "artista": "artist",
                "artistas": "artist",
                "song": "song",
                "songs": "song",
                "cancion": "song",
                "canciones": "song",
                "genre": "genre",
                "genres": "genre",
                "genero": "genre",
                "generos": "genre",
                "género": "genre",
                "géneros": "genre",
                "canción": "song",
            }
            if not remainder or remainder.casefold() in ("all", "todos", "todas"):
                return MusicCommand("blocked_list")
            entity_type = entity_types.get(remainder.casefold())
            if entity_type is not None:
                return MusicCommand("blocked_list", mode=entity_type)

    if normalized_command in ("/favorite", "/favorito"):
        if not argument:
            return MusicCommand("favorite_toggle")
        operation, _, query = argument.partition(" ")
        if operation.casefold() in ("remove", "quitar", "eliminar") and query.strip():
            return MusicCommand("favorite_remove", query.strip())
    if normalized_command in ("/favorites", "/favoritos") and not argument:
        return MusicCommand("favorite_list")
    if normalized_command in ("/recommend", "/recomendaciones"):
        if not argument:
            return MusicCommand("recommendations_list")
        recommendation_state = argument.casefold()
        if recommendation_state in ("on", "activar", "activa"):
            return MusicCommand("recommendations_toggle", mode="on")
        if recommendation_state in ("off", "desactivar", "desactiva"):
            return MusicCommand("recommendations_toggle", mode="off")
    if normalized_command == "/music":
        operation, _, remainder = argument.partition(" ")
        if operation.casefold() in (
            "recommend",
            "recommendations",
            "recomendar",
            "recomendaciones",
        ):
            recommendation_state = remainder.casefold().strip()
            if recommendation_state in ("on", "activar", "activa"):
                return MusicCommand("recommendations_toggle", mode="on")
            if recommendation_state in ("off", "desactivar", "desactiva"):
                return MusicCommand("recommendations_toggle", mode="off")
            if not recommendation_state:
                return MusicCommand("recommendations_list")
    return None
