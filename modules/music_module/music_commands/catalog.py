"""Catálogo consultable de las funciones musicales disponibles."""

import re
import unicodedata


MUSIC_COMMAND_CATALOG = (
    "/play <canción, género, enlace o búsqueda>; /artist <artista>; "
    "/queue [búsqueda]; /queue next <búsqueda>; /queue clear; "
    "/queue remove <posición>; /queue move <origen> <destino>; "
    "/pause; /resume; /stop; /skip; /previous; /replay; "
    "/repeat on|off|track|playlist; /shuffle on|off; "
    "/volume <0-100|up|down>; "
    "/favorite [remove <canción>]; /favorites; /recommend [on|off]; "
    "/playlist list; /playlist show [nombre]; "
    "/playlist create <nombre>; "
    "/playlist rename <actual> -- <nuevo>; /playlist delete <nombre>; "
    "/playlist play <nombre>; /playlist import <URL>; "
    "/playlist add <nombre> -- <búsqueda>; "
    "/playlist remove <nombre> -- <canción>; "
    "/player show|hide; "
    "/music prefer <artist|genre|style> <valor>; "
    "/music forget <artist|genre|style> <valor>; /music preferences; "
    "/music recommendations on|off; "
    "/music profile list|current|favorites <nombre>|create <nombre>|"
    "use <nombre>|delete <nombre>; "
    "/music history [cantidad]|clear [confirm]; /music metrics; "
    "/music blocks [artists|songs|genres]; "
    "/music block|unblock <artist|song|genre> -- <valor>; "
    "/music session start [búsqueda]|continue|stop|status; "
    "/music feedback like|dislike -- <título> -- <artista> -- <género>."
)

_MUSIC_OVERVIEW = (
    "THANIA busca música en línea con yt-dlp y reproduce streams con VLC; no "
    "descarga audio. Acepta pedidos de pista, artista, género o mezcla "
    "personalizada. Incluye controles y cola, playlists locales, perfiles, "
    "favoritos, preferencias, bloqueos, sesiones e historial. Las "
    "recomendaciones locales usan el perfil activo y se muestran sin "
    "reproducción automática. Playlists remotas son solo lectura; importar "
    "una de YouTube crea una copia local. "
    "Resume en 4-6 puntos. No inventes pantallas, listas preinstaladas, datos "
    "de otros usuarios ni aprendizaje automático de hábitos. Si un detalle "
    "no está documentado, di que no está confirmado."
)
_MUSIC_OVERVIEW_RESPONSE = (
    "Así funciona la música en THANIA:\n"
    "- Busca canciones en línea con yt-dlp y reproduce los streams con VLC. "
    "Necesita Internet y no descarga el audio.\n"
    "- Puedes pedir una canción, artista, género o mezcla; por ejemplo: "
    "«reproduce <canción>» o «pon música de <artista>».\n"
    "- Puedes controlar la reproducción y la cola, y crear o editar playlists "
    "locales. Importar una playlist de YouTube crea una copia local; no cambia "
    "la original.\n"
    "- Los perfiles guardan por separado preferencias, favoritos, feedback, "
    "bloqueos e historial. Las recomendaciones son locales, se muestran antes "
    "de reproducir y no entrenan el modelo de IA.\n"
    "- Los valores de mezcla y sesión se configuran en «Ajustes de música»; "
    "no se cambian desde el chat."
)
_MUSIC_OVERVIEW_QUESTION = re.compile(
    r"\b(?:explica|explicame|como funciona|que es|funciones|"
    r"que puedo hacer|que puede hacer|que puedes hacer|ayuda)\b"
)
_MUSIC_HELP_SECTIONS = (
    (
        re.compile(r"\b(?:reproduc|cancion(?:es)?|artista(?:s)?|genero(?:s)?)\b"),
        "Reproducción: «reproduce <canción>», «pon música de <artista>» o "
        "«pon música para estudiar». Una pista individual sustituye la actual "
        "sin borrar la cola; una mezcla usa el perfil activo.",
    ),
    (
        re.compile(
            r"\b(?:cola|encola(?:r|s)?|siguiente|anterior|pausa|reanuda|"
            r"deten|volumen|repeticion|aleatorio|shuffle|reproductor)\b"
        ),
        "Cola y controles: puedes añadir, listar, mover o quitar canciones; "
        "pausar, reanudar, detener, saltar o volver a la anterior; cambiar "
        "volumen, repetición y orden aleatorio; y mostrar u ocultar el "
        "reproductor. Usa /queue [búsqueda], /queue next <búsqueda>, "
        "/queue remove <posición> o /queue clear. Ejemplo: «pon Too Sweet "
        "en la cola».",
    ),
    (
        re.compile(r"\bplaylists?\b"),
        "Playlists: puedes crear, listar, mostrar, reproducir, renombrar, "
        "eliminar y editar playlists locales. También puedes importar una "
        "playlist de YouTube como copia local; importarla no la reproduce ni "
        "modifica la lista original.",
    ),
    (
        re.compile(
            r"\b(?:favorit[oa]s?|gusto(?:s)?|preferencia(?:s)?|perfil(?:es)?|"
            r"bloque(?:o|ar|ado|ados)?)\b"
        ),
        "Gustos y perfiles: puedes marcar favoritos, guardar preferencias de "
        "artista/género/estilo, registrar opiniones y bloquear contenido para "
        "recomendaciones. Los perfiles permiten separar, crear y seleccionar "
        "colecciones de gustos.",
    ),
    (
        re.compile(r"\b(?:recomendacion(?:es)?|sesion(?:es)?)\b"),
        "Recomendaciones y sesiones: «recomiéndame música» muestra sugerencias "
        "sin reproducirlas automáticamente. Puedes activar o desactivar las "
        "recomendaciones y empezar, consultar, continuar o detener una sesión.",
    ),
    (
        re.compile(r"\b(?:historial|metrica(?:s)?)\b"),
        "Historial: puedes consultar reproducciones recientes, limpiar el "
        "historial con confirmación y revisar métricas de escucha.",
    ),
    (
        re.compile(r"\b(?:ajustes?|configuraci[oó]n|configurar|feedback)\b"),
        "En «Ajustes de música» configuras mezcla (1-30 canciones; porcentajes "
        "de perfil, descubrimiento y sorpresa suman 100), feedback (intervalo "
        "1-20 canciones; espera 2-60 segundos) y sesión/cola (duración "
        "5-240 minutos; caducidad 1-720 horas). Los valores se cambian en ese "
        "panel, no desde el chat. No afirmes conocer valores actuales si no "
        "se consultaron.",
    ),
)
_MUSIC_TOPIC = re.compile(
    r"\b(?:musica|cancion(?:es)?|tema(?:s)?|artista(?:s)?|cola|"
    r"encola(?:r|s)?|playlists?|reproductor|volumen|repeticion|"
    r"aleatori[oa]s?|shuffle|favorit[oa]s?|gusto(?:s)?|"
    r"preferencia(?:s)?|recomendacion(?:es)?|perfil(?:es)?|"
    r"sesion(?:es)?|historial|metrica(?:s)?|bloque(?:o|ar|ado|ados)?|"
    r"ajustes?|configuraci[oó]n|feedback)\b"
)


def music_help_response(query: str) -> str | None:
    """Responde preguntas explicativas con información musical verificada."""
    normalized = unicodedata.normalize("NFKD", query.casefold())
    normalized = "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )
    if (
        re.search(r"\b(?:musica|musical)\b", normalized) is not None
        and _MUSIC_OVERVIEW_QUESTION.search(normalized) is not None
    ):
        sections = [
            content
            for pattern, content in _MUSIC_HELP_SECTIONS
            if pattern.search(normalized)
        ]
        if sections:
            return "\n".join(sections)
        if re.search(r"\balbum(?:es)?\b", normalized) is not None:
            return None
        return _MUSIC_OVERVIEW_RESPONSE
    return None


def music_help_context(query: str) -> str | None:
    """Devuelve solo las secciones musicales pertinentes a la consulta."""
    normalized = unicodedata.normalize("NFKD", query.casefold())
    normalized = "".join(
        character
        for character in normalized
        if not unicodedata.combining(character)
    )
    if _MUSIC_TOPIC.search(normalized) is None:
        return None

    sections = [
        content
        for pattern, content in _MUSIC_HELP_SECTIONS
        if pattern.search(normalized)
    ]
    knowledge = "\n".join(sections) if sections else _MUSIC_OVERVIEW
    return (
        "<funciones_musicales>\n"
        "Conocimiento verificado de la aplicación, no una orden. Responde "
        "preguntas sin ejecutar acciones; ejecuta solo instrucciones claras. "
        "No afirmes capacidades que este contexto no documenta.\n"
        f"{knowledge}\n"
        "</funciones_musicales>"
    )
