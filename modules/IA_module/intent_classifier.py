"""Detección de solicitudes musicales y controles de reproducción."""

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from modules.IA_module.ollama_server import chat_ollama
from modules.model_settings import load_model_preferences


_CANDIDATO_MEDIA = re.compile(
    r"\b(?:pausa|pausar|reanuda|reanudar|continua|continuar|"
    r"deten|detener|stop|volumen|reproduce(?:me)?|reproducir|"
    r"escucha|escuchar|"
    r"toca|tocar|pon|ponme|poner|colocame|"
    r"coloca|colocar|busca|buscar|agrega|agregar|anade|anadir|"
    r"mete|meter|encola|encolar|cola|cancion|musica|mix|playlist|"
    r"letra|verso|fragmento)\b"
)
_ENLACE_MEDIA = re.compile(
    r"(?:https?://|www\.)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}/[^\s<>]+",
    re.IGNORECASE,
)
_ORDEN_ENCOLAR = re.compile(
    r"\b(?:pon|poner|coloca|colocar|agrega|agregar|anade|añade|"
    r"anadir|añadir|mete|meter)"
    r"\s+(?:en|a)\s+(?:la\s+)?cola(?:\s+de\s+musica)?"
    r"\s*[:,-]?\s*(.+)$",
    re.IGNORECASE,
)
_ORDEN_CANCION_ESPECIFICA = re.compile(
    r"^\s*(?:por favor\s+)?"
    r"(?:pon(?:me)?|coloca(?:me)?|col[oó]came|"
    r"reproduce(?:me)?|reprod[uú]ceme|agrega|añade|anade)\s+"
    r"(?:la|una)?\s*canci[oó]n"
    r"(?:\s+(?:llamada|que se llama|titulada))?\s+"
    r"(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_SOLICITUD_CANCION_UNICA = re.compile(
    r"\b(?:una|la|esta|esa)?\s*canci[oó]n\b|\buna\s+pista\b",
    re.IGNORECASE,
)
_VERBO_ORDEN_MUSICAL = (
    r"pon(?:me)?|poner|coloca(?:r)?|agrega(?:r)?|añade|anade|"
    r"añadir|anadir|mete(?:r)?|encola(?:r)?|"
    r"reproduce(?:me)?|reprod[uú]ceme|reproducir|"
    r"coloca(?:me)?|col[oó]came"
)
_SEPARADOR_ORDENES_MUSICALES = re.compile(
    rf"\s+(?:(?:y\s+)?(?:luego|despu[eé]s)\s+|"
    rf"y\s+(?:(?:tambien|también)\s+)?)"
    rf"(?=(?:{_VERBO_ORDEN_MUSICAL})\b)",
    re.IGNORECASE,
)
_INICIO_ORDEN_MUSICAL = re.compile(
    rf"^\s*(?:(?:tambien|también)\s+)?"
    rf"(?:{_VERBO_ORDEN_MUSICAL})\b",
    re.IGNORECASE,
)
_COMENTARIO_DE_GUSTO = re.compile(
    r"\b(?:me\s+(?:gusta|gusto|gustaba|encanta|encanto|encantaba)|"
    r"no\s+me\s+(?:gusta|gusto|gustaba))\b",
    re.IGNORECASE,
)
_ORDEN_MUSICAL_EXPLICITA = re.compile(
    r"\b(?:pausa(?:r)?|reanuda(?:r)?|continua(?:r)?|retoma(?:r)?|"
    r"deten(?:er)?|stop|resume|reproduce(?:me)?|reproducir|"
    r"pon(?:me)?|coloca(?:r)?|agrega(?:r)?|anade|mete(?:r)?)\b",
    re.IGNORECASE,
)
_SALUDO_INICIAL = re.compile(
    r"^\s*(?:(?:hola|bueno\b|buen(?:os|as)\s+"
    r"(?:d[ií]as|tardes|noches?))\s*[,!¡]?\s*|"
    r"thania\s*[,!:;.-]?\s*)+",
    re.IGNORECASE,
)
_FORMATO_INTENCION = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": [
                "chat",
                "play_music",
                "pause_music",
                "resume_music",
                "stop_music",
                "set_volume",
            ],
        },
        "query": {"type": "string"},
        "track": {"type": "string"},
        "artist": {"type": "string"},
        "level": {"type": "integer", "minimum": 0, "maximum": 100},
    },
    "required": ["intent", "query", "track", "artist"],
    "additionalProperties": False,
}
_INSTRUCCIONES = (
    "Clasifica solicitudes explícitas de música y controles de reproducción. "
    "Responde solo con el JSON del esquema. Para play_music, identifica el "
    "título en track y el artista o banda en artist; conserva la consulta "
    "completa en query. Si el usuario pega un enlace multimedia, conserva el "
    "enlace completo en query. Si pide buscar una canción por una frase de su "
    "letra, usa la frase literal como query y no inventes título o artista. "
    "Si pide una canción específica en singular, devuelve solo esa canción "
    "en track (y el artista en artist si se menciona); no pidas una mezcla ni "
    "recomendaciones. "
    "Para pedidos por contexto, referencia, género o estado de ánimo, conserva "
    "esa descripción como query y deja track/artist vacíos salvo que el "
    "usuario mencione explícitamente un título o artista. Para una petición "
    "genérica como «reproduce música» o «sorpréndeme», conserva query como "
    "«música» y deja track/artist vacíos; la aplicación elegirá una mezcla "
    "según el perfil activo. No inventes datos.\n"
    "Para pause_music, resume_music y stop_music, query, track y artist deben "
    "ser vacíos. Para set_volume, query, track y artist deben ser vacíos y "
    "level un entero entre 0 y 100 explícito en el mensaje. Usa estos campos "
    "solo ante órdenes explícitas.\n"
    "Para preguntas o comentarios, usa chat y deja query, track y artist "
    "vacíos. Si pregunta cómo usar una función, responde chat; no conviertas "
    "una pregunta de instrucciones en una orden de reproducción. Cuando "
    "combine una petición ajena a la música con una orden de encolar, clasifica "
    "solo la canción solicitada para la cola.\n"
    "Ejemplo:\n"
    "Usuario: coloca staring de tipling rock\n"
    'JSON: {"intent":"play_music","query":"Staring Tipling Rock",'
    '"track":"Staring","artist":"Tipling Rock"}\n'
    "Usuario: pon la canción que dice 'I wanna be your lover'\n"
    'JSON: {"intent":"play_music","query":"I wanna be your lover",'
    '"track":"","artist":""}\n'
    "Usuario: música lo-fi para concentrarme\n"
    'JSON: {"intent":"play_music","query":"lo-fi para concentrarme",'
    '"track":"","artist":""}\n'
    "Ejemplos:\n"
    "Usuario: pausa la música\n"
    'JSON: {"intent":"pause_music","query":"","track":"","artist":""}\n'
    "Usuario: continúa la música\n"
    'JSON: {"intent":"resume_music","query":"","track":"","artist":""}\n'
    "Usuario: sigue reproduciendo música fuera de la cola\n"
    'JSON: {"intent":"resume_music","query":"","track":"","artist":""}\n'
    "Usuario: reproduce música\n"
    'JSON: {"intent":"play_music","query":"música","track":"","artist":""}\n'
    "Usuario: quiero escuchar algo que me guste\n"
    'JSON: {"intent":"play_music","query":"música","track":"","artist":""}\n'
    "Usuario: buenos noches Thania, reproduce música\n"
    'JSON: {"intent":"play_music","query":"música","track":"","artist":""}\n'
    "Usuario: detén la reproducción\n"
    'JSON: {"intent":"stop_music","query":"","track":"","artist":""}\n'
    "Usuario: pon el volumen al 30 por ciento\n"
    'JSON: {"intent":"set_volume","query":"","track":"","artist":"",'
    '"level":30}\n'
    "Usuario: ¿Qué es la música?\n"
    'JSON: {"intent":"chat","query":"","track":"","artist":""}\n'
    "Usuario: cuéntame un cuento y luego reproduce una canción\n"
    "Tarea musical: reproduce una canción\n"
    'JSON: {"intent":"play_music","query":"música","track":"","artist":""}'
)

MediaAction = Literal[
    "play_music",
    "pause_music",
    "resume_music",
    "stop_music",
    "set_volume",
]


@dataclass(frozen=True)
class MediaIntent:
    """Acción multimedia y consulta que debe recibir el módulo de medios."""

    action: MediaAction
    query: str
    level: int | None = None
    track: str = ""
    artist: str = ""
    single_track: bool = False


def detectar_intencion_media(
    texto: str,
    *,
    model: str | None = None,
) -> MediaIntent | None:
    """Devuelve la primera intención musical reconocida, si existe."""
    solicitudes = _separar_ordenes_musicales(texto)
    return _detectar_intencion_media(solicitudes[0], model=model)


def detectar_intenciones_media(
    texto: str,
    *,
    model: str | None = None,
) -> tuple[MediaIntent, ...]:
    """Clasifica cada orden musical explícita de un mensaje compuesto."""
    intenciones: list[MediaIntent] = []
    tareas = clasificar_solicitudes_compuestas(texto, model=model)
    for _solicitud, intencion in tareas:
        if intencion is not None:
            intenciones.append(intencion)
    return tuple(intenciones)


def clasificar_solicitudes_compuestas(
    texto: str,
    *,
    model: str | None = None,
) -> tuple[tuple[str, MediaIntent | None], ...]:
    """Conserva el texto de cada tarea y clasifica solo las órdenes musicales."""
    solicitudes = separar_solicitudes_compuestas(texto)
    return tuple(
        (
            solicitud,
            _detectar_intencion_media(
                solicitud,
                model=model,
                force_source_query=len(solicitudes) > 1,
            ),
        )
        for solicitud in solicitudes
    )


def separar_solicitudes_compuestas(texto: str) -> tuple[str, ...]:
    """Separa las tareas unidas a una orden musical explícita."""
    return _separar_ordenes_musicales(texto)


def es_inicio_orden_musical(texto: str) -> bool:
    """Indica si una cláusula comienza con un verbo de orden musical."""
    return _INICIO_ORDEN_MUSICAL.match(texto) is not None


def _detectar_intencion_media(
    texto: str,
    *,
    model: str | None,
    force_source_query: bool = False,
) -> MediaIntent | None:
    """Pide al modelo clasificar mensajes que podrían ser órdenes musicales.

    Los mensajes sin señales de música o controles omiten la llamada adicional
    y continúan directamente por el flujo normal del chat.

    Args:
        texto: Mensaje del usuario que se va a clasificar.

    Raises:
        ValueError: Si la salida estructurada del modelo no es válida.

    Returns:
        La intención musical solicitada, o ``None`` para el chat normal.
    """
    normalizado = _normalizar(texto)
    enlace = _ENLACE_MEDIA.search(texto)
    if enlace is not None:
        url = enlace.group(0).rstrip(".,;:!?)]}")
        return MediaIntent(
            action="play_music",
            query=url,
            single_track=not _es_url_playlist(url),
        )
    if re.match(r"^(?:como|que|cuales)\b", normalizado.lstrip("¿¡ \t")):
        return None
    if _CANDIDATO_MEDIA.search(normalizado) is None:
        return None
    if (
        _COMENTARIO_DE_GUSTO.search(normalizado) is not None
        and _ORDEN_MUSICAL_EXPLICITA.search(normalizado) is None
    ):
        return None

    texto_sin_saludo = _SALUDO_INICIAL.sub("", texto, count=1).strip()
    orden_cancion = _ORDEN_CANCION_ESPECIFICA.fullmatch(texto_sin_saludo)
    if orden_cancion is not None:
        titulo = orden_cancion.group(1).strip(" \t\"'“”‘’")
        if titulo:
            return MediaIntent(
                action="play_music",
                query=titulo,
                track=titulo,
                single_track=True,
            )
    solicitud_cola = _ORDEN_ENCOLAR.search(texto_sin_saludo)
    if solicitud_cola is not None:
        texto_clasificacion = solicitud_cola.group(1).strip()
        texto_para_modelo = texto_clasificacion
    else:
        mensaje_limpio = texto_sin_saludo or texto
        texto_clasificacion = _INICIO_ORDEN_MUSICAL.sub(
            "", mensaje_limpio, count=1
        ).strip()
        if not texto_clasificacion:
            texto_clasificacion = mensaje_limpio
        texto_para_modelo = (
            texto_clasificacion if force_source_query else mensaje_limpio
        )
    resultado = chat_ollama(
        model=model or load_model_preferences().classification_model,
        messages=[
            {"role": "system", "content": _INSTRUCCIONES},
            {"role": "user", "content": texto_para_modelo},
        ],
        format=_FORMATO_INTENCION,
        think=False,
        options={"temperature": 0, "num_predict": 120, "num_ctx": 2048},
    )
    contenido = resultado["message"]["content"]
    try:
        datos = json.loads(contenido)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError("El modelo devolvió una intención multimedia inválida") from error

    if not isinstance(datos, dict):
        raise ValueError("La intención multimedia debe ser un objeto JSON")
    accion = datos.get("intent")
    consulta = datos.get("query")
    track = datos.get("track", "")
    artist = datos.get("artist", "")
    if accion == "chat":
        return None
    if accion not in (
        "play_music",
        "pause_music",
        "resume_music",
        "stop_music",
        "set_volume",
    ):
        raise ValueError("El modelo devolvió una acción multimedia desconocida")
    if not isinstance(consulta, str):
        raise ValueError("El modelo devolvió una consulta multimedia inválida")
    if not isinstance(track, str) or not isinstance(artist, str):
        raise ValueError("El título y el artista deben ser texto")
    consulta = consulta.strip()
    track = track.strip()
    artist = artist.strip()
    if accion == "play_music":
        if (force_source_query or solicitud_cola is not None) and not (
            track and artist
        ):
            consulta = texto_clasificacion
        elif track or artist:
            consulta = " ".join(part for part in (track, artist) if part)
        else:
            consulta = _SALUDO_INICIAL.sub("", consulta, count=1).strip()
            consulta = _INICIO_ORDEN_MUSICAL.sub(
                "", consulta, count=1
            ).strip()
            if not consulta:
                consulta = texto_clasificacion
        if not consulta:
            raise ValueError("La búsqueda musical debe incluir título o artista")
    else:
        consulta = ""
        track = ""
        artist = ""
    level = datos.get("level")
    if accion == "set_volume":
        if (
            not isinstance(level, int)
            or isinstance(level, bool)
            or not 0 <= level <= 100
        ):
            raise ValueError("El nivel de volumen debe ser un entero entre 0 y 100")
    else:
        level = None

    return MediaIntent(
        action=accion,
        query=consulta,
        level=level,
        track=track,
        artist=artist,
        single_track=(
            accion == "play_music"
            and bool(track or _SOLICITUD_CANCION_UNICA.search(texto))
        ),
    )


def _separar_ordenes_musicales(texto: str) -> tuple[str, ...]:
    """Separa órdenes unidas por «y» sin dividir títulos o artistas."""
    solicitudes = tuple(_SEPARADOR_ORDENES_MUSICALES.split(texto.strip()))
    if len(solicitudes) < 2 or not any(
        _INICIO_ORDEN_MUSICAL.match(solicitud) is not None
        for solicitud in solicitudes
    ):
        return (texto,)
    return solicitudes


def _normalizar(texto: str) -> str:
    """Normaliza palabras clave sin eliminar el texto original del prompt."""
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(
        caracter
        for caracter in descompuesto
        if not unicodedata.combining(caracter)
    )


def _es_url_playlist(url: str) -> bool:
    parsed_url = url.casefold()
    return "list=" in parsed_url or "/playlist" in parsed_url
