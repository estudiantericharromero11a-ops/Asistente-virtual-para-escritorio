"""Detección semántica y ligera de órdenes de música o búsqueda en YouTube."""

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

from modules.IA_module.ollama_server import chat_ollama
from modules.model_settings import load_model_preferences


_CANDIDATO_MEDIA = re.compile(
    r"\b(?:musica|cancion|canciones|youtube|videos?|escucha|escuchar|"
    r"reproduce|reproducir|pon|ponme|poner|coloca|colocar|busca|buscar|"
    r"suena|toca|play)\b"
)
_FORMATO_INTENCION = {
    "type": "object",
    "properties": {
        "intent": {
            "type": "string",
            "enum": ["chat", "play_music", "youtube_search"],
        },
        "query": {"type": "string"},
    },
    "required": ["intent", "query"],
    "additionalProperties": False,
}
_INSTRUCCIONES = (
    "Clasifica si el usuario pide reproducir música, buscar un video en "
    "YouTube o conversar. Responde solo con el JSON del esquema.\n"
    "Para play_music, query debe ser SOLO el nombre de una canción real y su "
    "artista cuando corresponda. Si no indicó título, elige una canción "
    "conocida. Nunca repitas el nombre Thania ni la orden del usuario; no "
    "incluyas letras.\n"
    "Para youtube_search, query es solo el tema que se buscará.\n"
    "Para preguntas o comentarios, usa chat y query vacío.\n"
    "Ejemplos:\n"
    "Usuario: Thania, pon música\n"
    'JSON: {"intent":"play_music","query":"Dreams - Fleetwood Mac"}\n'
    "Usuario: pon música: Viva la Vida de Coldplay\n"
    'JSON: {"intent":"play_music","query":"Viva la Vida - Coldplay"}\n'
    "Usuario: coloca animales en YouTube\n"
    'JSON: {"intent":"youtube_search","query":"animales"}\n'
    "Usuario: ¿Qué es la música?\n"
    'JSON: {"intent":"chat","query":""}'
)

MediaAction = Literal["play_music", "youtube_search"]


@dataclass(frozen=True)
class MediaIntent:
    """Acción multimedia y consulta que debe recibir el módulo de medios."""

    action: MediaAction
    query: str


def detectar_intencion_media(
    texto: str,
    *,
    model: str | None = None,
) -> MediaIntent | None:
    """Pide al modelo clasificar mensajes que podrían ser órdenes multimedia.

    Los mensajes sin señales de música, reproducción o YouTube omiten esta
    llamada adicional y continúan directamente por el flujo normal del chat.

    Args:
        texto: Mensaje del usuario que se va a clasificar.

    Raises:
        ValueError: Si la salida estructurada del modelo no es válida.

    Returns:
        La acción de música/YouTube y su consulta, o ``None`` para el chat normal.
    """
    normalizado = _normalizar(texto)
    if _CANDIDATO_MEDIA.search(normalizado) is None:
        return None

    resultado = chat_ollama(
        model=model or load_model_preferences().classification_model,
        messages=[
            {"role": "system", "content": _INSTRUCCIONES},
            {"role": "user", "content": texto},
        ],
        format=_FORMATO_INTENCION,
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
    if accion == "chat":
        return None
    if accion not in ("play_music", "youtube_search"):
        raise ValueError("El modelo devolvió una acción multimedia desconocida")
    if not isinstance(consulta, str) or not consulta.strip():
        raise ValueError("El modelo no proporcionó una canción o búsqueda")

    return MediaIntent(action=accion, query=consulta.strip())


def _normalizar(texto: str) -> str:
    """Normaliza palabras clave sin eliminar el texto original del prompt."""
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(
        caracter
        for caracter in descompuesto
        if not unicodedata.combining(caracter)
    )
