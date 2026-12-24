"""Interpretación directa de instrucciones musicales en lenguaje natural."""

from __future__ import annotations

import json
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Literal

from .catalog import MUSIC_COMMAND_CATALOG
from .models import MusicCommand, MusicTasteAdjustment

_PLAY_ARTIST = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"quiero escuchar|toca)\s+"
    r"(?:m[uú]sica|canciones|temas)\s+(?:de|del)\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_PLAY_EXPLICIT_ARTIST = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"quiero escuchar|toca|dale play a)\s+"
    r".*?\b(?:al|del|de la)\s+artista\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_PLAY_SIMILAR_ARTIST = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"quiero escuchar|toca)\s+"
    r"(?:m[uú]sica\s+)?parecida\s+(?:a|al)\s+artista\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_PLAY_PLAYLIST = re.compile(
    r"^(?:pon|ponme|reproduce|coloca|toca)\s+"
    r"(?:(?:mi|la)\s+)?playlists?\s+(.+?)"
    r"\s*(?:en\s+(?:modo\s+)?aleatorio)?\s*[.!?]*$",
    re.IGNORECASE,
)
_IMPORT_YOUTUBE_PLAYLIST = re.compile(
    r"^(?:coloca|oloca|guarda|importa|agrega|añade|anade|mete|pon(?:me)?)\s+"
    r"(?:(?:las\s+)?canciones\s+de\s+(?:esta\s+)?playlist\s+"
    r"(?:en\s+(?:la\s+)?base\s+de\s+datos\s+de\s+m[uú]sica\s+"
    r"para\s+mi\s+perfil|"
    r"en\s+los\s+gustos\s+del\s+perfil\s+de\s+"
    r"(?P<profile>.+?))|"
    r"estas\s+canciones\s+(?:a|en)\s+los\s+gustos\s+"
    r"(?:del\s+perfil\s+de\s+|de\s+)(?P<profile_alt>.+?)|"
    r"estas\s+canciones\s+(?:para|en)\s+(?:el\s+)?perfil\s+"
    r"(?:de\s+)?(?P<profile_direct>.+?))\s+"
    r"(?P<url>https?://\S+)\s*[.!?]*$",
    re.IGNORECASE,
)
_IMPORT_YOUTUBE_PLAYLIST_PROFILE_SUFFIX = re.compile(
    r"^(?:coloca|oloca|guarda|importa|agrega|añade|anade|mete|pon(?:me)?)\s+"
    r"(?:(?:las\s+)?canciones\s+de\s+(?:esta\s+)?playlist|"
    r"estas\s+canciones)\s+"
    r"(?P<url>https?://\S+)\s+"
    r"(?:(?:en|para)\s+(?:el\s+)?perfil|al\s+perfil)\s+"
    r"(?:de\s+)?(?P<profile>.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_CREATE_PLAYLIST = re.compile(
    r"^(?:crea|crear)\s+(?:una\s+)?playlist\s+(?:llamada\s+)?(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_ADD_PLAYLIST = re.compile(
    r"^(?:agrega|añade|anade|mete)\s+(.+?)\s+a\s+"
    r"(?:mi\s+)?playlist\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_ADD_PLAYLIST_INCOMPLETE = re.compile(
    r"^(?:agrega|añade|anade|mete)\s+"
    r"(?:(?:m[uú]sica|canci[oó]n|canciones|tema|temas)\s+)?"
    r"(?:a|en)\s+(?:(?:la|mi)\s+)?playlist"
    r"(?:\s+(.+?))?\s*[.!?]*$",
    re.IGNORECASE,
)
_REMOVE_PLAYLIST = re.compile(
    r"^(?:quita|elimina|borra|saca)\s+(.+?)\s+de\s+"
    r"(?:mi\s+)?playlist\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_LIST_PLAYLIST_CONTENTS = re.compile(
    r"^(?:muestra|mu[eé]strame|lista|ens[eé]ñame|ver)\s+"
    r"(?:"
    r"(?:la\s+)?playlist\s+de\s+canciones|"
    r"(?:la\s+)?playlist|"
    r"(?:la\s+)?lista\s+de\s+canciones\s+(?:de|en)\s+(?:la\s+)?playlist|"
    r"(?:las?\s+)?canciones\s+(?:de|en)\s+(?:la\s+)?playlist"
    r")"
    r"(?:\s+(?:(?:llamada|que\s+se\s+llama)\s+)?(.+?))?\s*[.!?]*$",
    re.IGNORECASE,
)
_LIST_PLAYLISTS = re.compile(
    r"^(?:muestra|mu[eé]strame|lista|ens[eé]ñame|ver)\s+"
    r"(?:(?:mis|las)\s+)?playlists?\s*[.!?]*$",
    re.IGNORECASE,
)
_GENERIC_PLAY = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"toca|activa|busca(?:r)?|buscame)\s+"
    r"(?:(?:la|una)\s+)?(?:canci[oó]n(?:es)?|tema(?:s)?|m[uú]sica)\b"
    r"(?:\s+(?:llamada|del|de\b|que dice)\s*)?(.+?)?\s*[.!?]*$",
    re.IGNORECASE,
)
_LISTEN = re.compile(
    r"^quiero escuchar\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_PLAY_QUERY = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"toca|activa|play|"
    r"busca(?:r)?|buscame)\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_MUSIC_SETTINGS_REQUEST = re.compile(
    r"\b(?:"
    r"ajustes?\s+de\s+musica|"
    r"(?:valor(?:es)?|variedad)\s+de\s+(?:la\s+)?mezcla|"
    r"(?:proporcion|cantidad)\s+de\s+canciones\s+nuevas|"
    r"duracion\s+de\s+la\s+sesion|"
    r"valores\s+de\s+sesion|"
    r"(?:configura|cambia|pon|limita)\s+(?:la\s+)?sesion"
    r"(?:\s+(?:a|en|por|durante)\s+\d+|\s+en\s+modo\s+infinito)?|"
    r"(?:pon|configura|cambia)\s+(?:la\s+)?mezcla\s+(?:en|a)\s+\d+|"
    r"mezcla\s+\d+\s*/\s*\d+|"
    r"(?:aumenta|sube|baja|reduce|cambia|restablece|activa|desactiva|"
    r"configura)\s+(?:la\s+)?mezcla(?:\s+(?:en\s+\d+\s+puntos?|"
    r"al\s+maximo|automatica))?|"
    r"(?:donde|puedo)\s+cambi(?:ar|o)\s+(?:la\s+)?mezcla"
    r")\b",
    re.IGNORECASE,
)
_SHOW_PLAYER = re.compile(
    r"^(?:abre|abrir|muestra|mostrar|ensename)\s+"
    r"(?:el\s+)?reproductor(?:\s+de)?(?:\s+musica)?\s*[.!?]*$",
    re.IGNORECASE,
)
_HIDE_PLAYER = re.compile(
    r"^(?:cierra|cerrar|oculta|ocultar|esconde|esconder|sierra|serra)\s+"
    r"(?:el\s+)?reproductor(?:\s+de)?(?:\s+musica)?\s*[.!?]*$",
    re.IGNORECASE,
)
_UNSPECIFIED_PLAY = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"toca|activa|play|"
    r"busca(?:r)?|buscame)\s*[.!?]*$",
    re.IGNORECASE,
)
_PROFILE_LIST = re.compile(
    r"^(?:muestra|mu[eé]strame|lista|ens[eé]ñame|ver)\s+"
    r"(?:los\s+)?perfiles?\s*(?:existentes?|disponibles?)?\s*[.!?]*$",
    re.IGNORECASE,
)
_LIST_MUSIC_PREFERENCES = re.compile(
    r"^[¿¡]?(?:"
    r"(?:hablame|cuentame|dime|describe(?:me)?|muestrame|muestra|"
    r"resume(?:me)?|lista|consulta)\s+"
    r"(?:(?:un\s+poco|algo)\s+)?(?:de\s+)?(?:mis\s+)?"
    r"(?:gustos|preferencias)\s+musicales"
    r"|cuales?\s+son\s+(?:mis\s+)?(?:gustos|preferencias)\s+musicales"
    r"|que\s+sabes\s+(?:de|sobre)\s+(?:mis\s+)?"
    r"(?:gustos|preferencias)\s+musicales"
    r")\s*[.!?]*$",
    re.IGNORECASE,
)
_LIST_BLOCKED_MUSIC = re.compile(
    r"^(?:(?:que|cuales)\s+|"
    r"(?:muestra(?:me)?|lista|dime|ver|ensename)\s+"
    r"(?:(?:mis|los|las)\s+)?)?"
    r"(?P<entity>artistas?|canciones?|generos?)"
    r"(?:\s+(?:tengo|estan|esta))?\s+"
    r"(?:bloquead[oa]s?|banead[oa]s?|excluid[oa]s?|vetad[oa]s?)"
    r"\s*[.!?]*$|"
    r"^(?:que|cuales)\s+(?:tengo|he\s+dejado)\s+"
    r"(?:bloqueado|baneado|excluido|vetado)s?\s*[.!?]*$",
    re.IGNORECASE,
)
_PROFILE_FAVORITES = re.compile(
    r"^(?:(?:cu[aá]les?\s+son|dime|muestra(?:me)?|lista|"
    r"ens[eé]ñame|ver)\s+)?(?:las\s+)?canciones\s+"
    r"(?:guardadas|favoritas)\s+(?:en|del)\s+"
    r"(?:el\s+)?perfil\s+(?:de\s+)?(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_PROFILE_USE = re.compile(
    r"^(?:activa|selecciona|elige|usa)\s+(?:el\s+)?perfil\s+"
    r"(?:de\s+)?(.+?)\s*[.!?]*$|"
    r"^cambia\s+(?:al\s+)?perfil\s+(?:de|a)\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_PERSONALIZED_PLAY = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"toca|activa|dale play a|"
    r"quiero escuchar|sorpr[eé]ndeme con)\s+"
    r"(?:(?:la|una)\s+)?(?:mi\s+)?"
    r"(?:m[uú]sica(?:\s+(?:favorita|que\s+me\s+gust[ae]|"
    r"seg[uú]n\s+mis\s+(?:gustos|preferencias)|"
    r"de\s+acuerdo\s+con\s+mis\s+(?:gustos|preferencias)|"
    r"que\s+vaya\s+con\s+mis\s+(?:gustos|preferencias)))?|canci[oó]n|"
    r"algo(?:\s+de)?\s+m[uú]sica|algo\s+que\s+me\s+guste|"
    r"algo\s+bueno|lo\s+que\s+sea|cualquier\s+cosa|"
    r"m[uú]sica\s+(?:aleatoria|al\s+azar)|"
    r"mix\s+diario|mix\s+personal)"
    r"(?:\s+favorita)?\s*[.!?]*$",
    re.IGNORECASE,
)
_PERSONALIZED_SHORTCUT = re.compile(
    r"^(?:pon(?:me)?|reproduce(?:me)?|coloca(?:me)?|col[oó]came|"
    r"toca|activa|dale play a)\s+"
    r"(?:mi\s+)?(?:m[uú]sica|algo|lo\s+que\s+sea)"
    r"(?:\s+(?:favorita|que\s+me\s+guste|bueno|de\s+m[uú]sica))?"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_NON_ARTIST_SOURCES = {
    "alegre", "al azar", "aleatoria", "bachata", "baladas", "boleros",
    "canciones infantiles", "champeta", "clasica", "clásica", "clasicos",
    "clásicos", "cocinar", "concentrarme", "cumbia", "decembrina", "electronica",
    "electrónica", "ejercicio", "fiesta", "fondo", "gaitas", "infancia",
    "instrumental", "jazz", "karaoke", "limpiar la casa", "meditar",
    "merengue", "musica", "música", "musica clasica", "música clásica",
    "musica de fondo", "música de fondo", "musica electronica",
    "música electrónica", "musica para bailar", "música para bailar",
    "musica para dormir", "música para dormir", "musica para estudiar",
    "música para estudiar", "musica para trabajar", "música para trabajar",
    "musica tranquila", "música tranquila", "musica suave", "música suave",
    "musica urbana", "música urbana", "navidad", "ochenta", "pop",
    "regueton", "reguetón", "romantica", "romántica", "rock en español",
    "aguinaldos", "rancheras", "salsa", "salsa brava", "triste", "vallenato",
    "villancicos", "viaje", "viejita", "mi infancia", "los 80", "los 90",
    "los 2000",
    "rock en espanol",
}
_MUSIC_COMMAND_CUES = frozenset(
    {
        "abrir",
        "abre",
        "agrega",
        "anade",
        "anadir",
        "anterior",
        "artista",
        "artistas",
        "bloquea",
        "bloquear",
        "bloqueos",
        "cancion",
        "canciones",
        "cola",
        "cierra",
        "deten",
        "detener",
        "esconde",
        "favorita",
        "favoritas",
        "favorito",
        "favoritos",
        "historial",
        "lista",
        "mezcla",
        "muestra",
        "muestrame",
        "musica",
        "oculta",
        "pausa",
        "pausar",
        "perfil",
        "perfiles",
        "pon",
        "ponme",
        "playlist",
        "playlists",
        "preferencia",
        "preferencias",
        "recomendacion",
        "recomendaciones",
        "recomienda",
        "reproduce",
        "reproducir",
        "reproductor",
        "reanuda",
        "reanudar",
        "ensename",
        "mostrar",
        "repite",
        "repetir",
        "sesion",
        "siguiente",
        "silencia",
        "shuffle",
        "stop",
        "tema",
        "temas",
        "toca",
        "volumen",
    }
)
_MUSIC_ACTION_CUES = frozenset(
    {
        "abrir",
        "abre",
        "agrega",
        "anade",
        "anadir",
        "bloquea",
        "bloquear",
        "cierra",
        "deten",
        "detener",
        "esconde",
        "lista",
        "mezcla",
        "muestra",
        "muestrame",
        "oculta",
        "ensename",
        "mostrar",
        "pausa",
        "pausar",
        "pon",
        "ponme",
        "recomienda",
        "reproduce",
        "reproducir",
        "reanuda",
        "reanudar",
        "repite",
        "repetir",
        "silencia",
        "siguiente",
        "toca",
        "volumen",
    }
)
_MUSIC_QUERY_CUES = frozenset(
    {
        "bloqueos",
        "cola",
        "favorita",
        "favoritas",
        "favorito",
        "favoritos",
        "historial",
        "perfil",
        "perfiles",
        "playlist",
        "playlists",
        "preferencia",
        "preferencias",
        "recomendacion",
        "recomendaciones",
        "sesion",
    }
)
_MUSIC_COMMAND_FORMAT = {
    "type": "object",
    "properties": {
        "command": {"type": "string"},
    },
    "required": ["command"],
    "additionalProperties": False,
}
_MUSIC_COMMAND_CATALOG = MUSIC_COMMAND_CATALOG
_MUSIC_COMMAND_INSTRUCTIONS = (
    "Interpreta una orden directa sobre música en español y tradúcela a una "
    "sola línea que sea un comando slash válido de THANIA. Acepta paráfrasis, "
    "errores de ortografía y palabras sin tilde; corrige el verbo o término "
    "de la orden y errores evidentes en títulos o artistas cuando la corrección "
    "sea inequívoca. Conserva exactamente nombres de perfiles, playlists y "
    "URLs; nunca inventes ni completes nombres. "
    "Si el texto es conversación, una pregunta sobre cómo usar THANIA, o no "
    "expresa una acción musical clara, devuelve command vacío. No elijas "
    "borrar perfiles, quitar elementos, bloquear preferencias ni vaciar colas "
    "si eso no se pide explícitamente.\n"
    "Comandos disponibles:\n"
    + _MUSIC_COMMAND_CATALOG
    + "\n"
    "Una petición genérica de música se expresa como /play música. "
    "Ejemplos: «muestrame mis favorittos» -> /favorites; "
    "«reprodusir [título]» -> /play [título]; "
    "«no me recomiendes música» -> /music recommendations off; "
    "«abre el reproductor» -> /player show; "
    "«cierra el reproductor» -> /player hide. Devuelve únicamente JSON "
    "según el esquema."
)
_COMPOUND_MUSIC_SEPARATOR = re.compile(
    r"\s+(?:y(?:\s+(?:luego|despu[eé]s|tambi[eé]n|adem[aá]s))?|"
    r"luego|despu[eé]s|tambi[eé]n|adem[aá]s)\s+|[,;]\s*",
    re.IGNORECASE,
)
_COMPOUND_MUSIC_CUES = frozenset(
    {
        "activa",
        "aumenta",
        "baja",
        "bloquea",
        "borra",
        "cambia",
        "crea",
        "desactiva",
        "desbloquea",
        "elimina",
        "elige",
        "gusta",
        "guarda",
        "marca",
        "quita",
        "reduce",
        "selecciona",
        "sube",
        "usa",
    }
)
_ASSISTANT_PREFIX = re.compile(
    r"^(?:(?:oye|hey|hola)\s+)?"
    r"(?:thania|tania|tanya|t[aá]nia|than[ií]a)"
    r"(?:[,;:.]?\s*)",
    re.IGNORECASE,
)
_TASTE_WORDS = re.compile(
    r"\b(?:m[uú]sica|canciones|temas|mix|cl[aá]sicos|[ée]xitos|"
    r"top\s+\d+|lanzamientos|aleatoria|al\s+azar|favorita|"
    r"lo\s+que\s+sea|algo\s+que\s+me\s+guste)\b",
    re.IGNORECASE,
)
_TASTE_CONTEXT = re.compile(
    r"\b(?:para|de fondo|cuna|infantil|tranquila|tranquilo|suave|"
    r"movida|alegre|rom[aá]ntica|triste|viejita|infancia|decembrina|"
    r"villancicos|bailar|cocinar|ejercicio|estudiar|dormir|trabajar|"
    r"meditar|viaje|fiesta|cena|asado|levantarme|animarme|"
    r"[áa]nimo)\b",
    re.IGNORECASE,
)
_MUSIC_ORDER_PREFIX = re.compile(
    r"^(?:pon(?:me)?|reproduce|coloca|toca|activa|busca(?:r)?|buscame|"
    r"dale play a|quiero escuchar|despi[eé]rtame|despierta(?:me)?)\b",
    re.IGNORECASE,
)
_UNSUPPORTED_MUSIC_FEATURE = re.compile(
    r"\b(?:despi[eé]rtame|a las \d{1,2}(?::\d{2})?|"
    r"todos los d[ií]as|cada d[ií]a|"
    r"por \d+\s+(?:minutos?|horas?)|"
    r"en \d+\s+(?:minutos?|horas?)|"
    r"ap[aá]gala\s+en|hasta que me duerma|"
    r"en (?:todos los dispositivos|la sala|la cocina)|"
    r"todos los dispositivos)\b",
    re.IGNORECASE,
)
_NEXT = re.compile(
    r"^(?:siguiente|otra canci[oó]n|pasa esta|pasa a la siguiente|"
    r"salta esta|skip)\s*[.!?]*$",
    re.IGNORECASE,
)
_PREVIOUS = re.compile(
    r"^(?:anterior|(?:la\s+)?canci[oó]n anterior|vuelve a la anterior|"
    r"regresa a la canci[oó]n anterior|vuelve a la canci[oó]n anterior)\s*[.!?]*$",
    re.IGNORECASE,
)
_PAUSE = re.compile(
    r"^(?:pausa(?: la m[uú]sica)?|pon(?: la m[uú]sica)? en pausa)\s*[.!?]*$",
    re.IGNORECASE,
)
_RESUME = re.compile(
    r"^(?:reanuda(?: la m[uú]sica)?|contin[uú]a(?: la m[uú]sica)?|"
    r"sigue reproduciendo(?:\s+(?:la\s+)?m[uú]sica)?)\s*[.!?]*$",
    re.IGNORECASE,
)
_STOP = re.compile(
    r"^(?:det[eé]n(?: la m[uú]sica| la reproducci[oó]n)?|"
    r"para(?: la m[uú]sica)?|stop)\s*[.!?]*$",
    re.IGNORECASE,
)
_SHUFFLE = re.compile(
    r"^(?:(?:activa|desactiva|pon|quita)\s+)?"
    r"(?:(?:el|la)\s+)?(?:modo\s+)?(?:aleatorio|shuffle)"
    r"(?:\s+(on|off|activado|desactivado))?\s*[.!?]*$|"
    r"^(?:mezcla|revuelve)(?:\s+(?:(?:la|las)\s+)?"
    r"(?:cola|playlist|lista|canciones|m[uú]sica))?\s*[.!?]*$",
    re.IGNORECASE,
)
_REPEAT = re.compile(
    r"^(?:(?:activa|desactiva)\s+)?(?:la\s+)?repetici[oó]n"
    r"(?:\s+(?:de\s+)?(la\s+)?(canci[oó]n|playlist|cola))?"
    r"(?:\s+(on|off|activada|desactivada))?\s*[.!?]*$",
    re.IGNORECASE,
)
_REPEAT_VERB = re.compile(
    r"^(?:repite|repetir)\s+(?:la\s+)?"
    r"(?:canci[oó]n(?:\s+actual)?|pista(?:\s+actual)?|playlist|cola)"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_REPLAY_LAST = re.compile(
    r"^(?:vuelve a poner|reproduce de nuevo|repite)"
    r"\s+(?:la\s+)?(?:[uú]ltima\s+canci[oó]n|[uú]ltima)\s*[.!?]*$",
    re.IGNORECASE,
)
_VOLUME_UP = re.compile(
    r"^(?:sube|aumenta|incrementa)\s+(?:el\s+)?volumen\s*[.!?]*$",
    re.IGNORECASE,
)
_VOLUME_DOWN = re.compile(
    r"^(?:baja|disminuye|reduce)\s+(?:el\s+)?volumen\s*[.!?]*$",
    re.IGNORECASE,
)
_MUTE = re.compile(
    r"^(?:silencia|mutea)(?:\s+la\s+m[uú]sica)?\s*[.!?]*$",
    re.IGNORECASE,
)
_FAVORITE_CURRENT = re.compile(
    r"^(?:me gust(?:a|o|aba)(?:\s+mucho)?\s+"
    r"(?:(?:esta|la)\s+)?canci[oó]n"
    r"(?:\s+que\s+esta\s+sonando)?|"
    r"me encant(?:a|o|aba)\s+(?:(?:esta|la)\s+)?canci[oó]n|"
    r"marca esta canci[oó]n como favorita|"
    r"agrega esta canci[oó]n a favoritos)\s*[.!?]*$",
    re.IGNORECASE,
)
_LIST_FAVORITES = re.compile(
    r"^(?:muestra|lista|ens[eé]ñame|ver)\s+(?:mis\s+)?favoritas?\s*[.!?]*$",
    re.IGNORECASE,
)
_LIST_HISTORY = re.compile(
    r"^(?:muestra(?:me)?|lista|ver|consulta|dime)\s+"
    r"(?:el\s+|mi\s+)?historial"
    r"(?:\s+(?:de\s+)?(?:canciones|pistas|m[uú]sica|reproducci[oó]n))?"
    r"(?:\s+(?:reciente|recientes))?"
    r"(?:\s+(\d+))?\s*[.!?]*$",
    re.IGNORECASE,
)
_CLEAR_HISTORY = re.compile(
    r"^(?:borra|limpia|elimina)\s+(?:(?:el|mi)\s+)?historial"
    r"(?:\s+(?:de\s+)?(?:m[uú]sica|canciones|reproducciones))?"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_LISTENING_METRICS = re.compile(
    r"^(?:muestra(?:me)?|dime|consulta|ver)\s+(?:las\s+)?"
    r"m[eé]tricas(?:\s+(?:de\s+)?(?:escucha|m[uú]sica))?\s*[.!?]*$",
    re.IGNORECASE,
)
_REMOVE_FAVORITE = re.compile(
    r"^(?:quita|elimina|borra)\s+(.+?)\s+de\s+(?:mis\s+)?favoritos?\s*[.!?]*$",
    re.IGNORECASE,
)
_RECOMMEND = re.compile(
    r"^(?:(?:recomiendame|sugiereme)\s+(?:musica|canciones|algo)|"
    r"que me recomiendas escuchar|que deberia escuchar)\s*[.!?]*$",
    re.IGNORECASE,
)
_RECOMMENDATIONS_DISABLED = re.compile(
    r"^(?:por favor\s+)?(?:ya\s+)?(?:no\s+(?:me\s+)?recomiendes\s+"
    r"(?:(?:m[aá]s|ning[uú]n[oa]?|cualquier)\s+)?"
    r"(?:m[uú]sica|canciones?|artistas?|cantantes?|"
    r"g[eé]neros?|nada)|"
    r"no\s+quiero\s+(?:recomendaciones?\s+de|"
    r"que\s+me\s+recomiendes)\s+"
    r"(?:m[uú]sica|canciones?|artistas?|cantantes?|g[eé]neros?)|"
    r"desactiva\s+(?:las\s+)?recomendaciones)"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_RECOMMENDATIONS_ENABLED = re.compile(
    r"^(?:activa\s+(?:las\s+)?recomendaciones|"
    r"vuelve\s+a\s+recomendar(?:me)?(?:\s+(?:m[uú]sica|canciones?|algo))?|"
    r"ya\s+puedes\s+recomendarme\s+(?:m[uú]sica|canciones?|algo))"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_SESSION_START = re.compile(
    r"^(?:inicia|iniciar|comienza|comenzar|empieza|empezar)\s+"
    r"(?:una\s+)?sesi[oó]n(?:\s+musical)?"
    r"(?:\s+(?:con|de)\s+(.+?))?\s*[.!?]*$",
    re.IGNORECASE,
)
_SESSION_CONTINUE = re.compile(
    r"^(?:contin[uú]a|reanuda|sigue con)\s+(?:la\s+)?"
    r"sesi[oó]n(?:\s+musical)?\s*[.!?]*$",
    re.IGNORECASE,
)
_SESSION_STOP = re.compile(
    r"^(?:det[eé]n|para|cancela)\s+(?:la\s+)?"
    r"sesi[oó]n(?:\s+musical)?\s*[.!?]*$",
    re.IGNORECASE,
)
_SESSION_STATUS = re.compile(
    r"^(?:estado de la sesi[oó]n|c[oó]mo va la sesi[oó]n)"
    r"(?:\s+musical)?\s*[.!?]*$",
    re.IGNORECASE,
)
_FEEDBACK_LIKE_STRONG = re.compile(
    r"^(?:me encanta(?: esta canci[oó]n)?|me fascina|me gusta mucho)$",
    re.IGNORECASE,
)
_FEEDBACK_LIKE = re.compile(
    r"^(?:s[ií](?:,?\s+me gusta)?|me gusta(?: esta canci[oó]n)?|"
    r"s[ií],? esa me gusta)$",
    re.IGNORECASE,
)
_FEEDBACK_DISLIKE = re.compile(
    r"^(?:no|no me gusta(?: esta canci[oó]n)?|"
    r"esa no me gusta|no,?\s+esa no me gusta|"
    r"no me gusta esa(?: canci[oó]n)?)$",
    re.IGNORECASE,
)
_FEEDBACK_NEUTRAL = re.compile(
    r"^(?:m[aá]s o menos|regular|ni fu ni fa)$",
    re.IGNORECASE,
)
_CONFIRMATION_YES = re.compile(r"^(?:s[ií]|claro|confirmo|adelante)$", re.IGNORECASE)
_CONFIRMATION_NO = re.compile(
    r"^(?:no|cancelar|mejor no)$",
    re.IGNORECASE,
)
_LIST_QUEUE = re.compile(
    r"^(?:mu[eé]strame|muestra|abre|ens[eé]ñame|ver)\s+"
    r"(?:(?:el|la|los|las)\s+)?"
    r"(?:cola|lista|listado|playlist(?!\s+de\s+(?:las?\s+)?canciones)|"
    r"canciones)"
    r"(?:\s+de\s+(?:(?:la\s+)?m[uú]sica|reproducci[oó]n|"
    r"(?:las?\s+)?canciones))?"
    r"(?:\s+(?:que\s+)?(?:se\s+)?(?:est[aá]n\s+)?"
    r"(?:sonando|suenan|reproduciendo|reproduci[eé]ndose|escuchando))?"
    r"(?:\s+en\s+reproducci[oó]n)?"
    r"\s*[.!?]*$|^qu[eé]\s+sigue\s*[.!?]*$",
    re.IGNORECASE,
)
_CLOSE_QUEUE = re.compile(
    r"^(?:cierra|oculta|esconde)\s+(?:(?:el|la|los|las)\s+)?"
    r"(?:cola|lista|listado)\b.*[.!?]*$",
    re.IGNORECASE,
)
_QUEUE_ADD = re.compile(
    r"^(?:pon(?:me)?|coloca(?:me)?|agrega|añade|anade|mete)\s+"
    r"(?:(?:en|a)\s+(?:la\s+)?cola(?:\s+de\s+m[uú]sica)?\s+"
    r"(?:a\s+)?(.+?)|"
    r"(.+?)\s+(?:en|a)\s+(?:la\s+)?cola(?:\s+de\s+m[uú]sica)?)"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_QUEUE_NEXT = re.compile(
    r"^(?:agrega|a[nñ]ade|anade|pon|reproduce)\s+(.+?)\s+"
    r"(?:a continuaci[oó]n|despu[eé]s de la actual)\s*[.!?]*$",
    re.IGNORECASE,
)
_QUEUE_MOVE_FIRST = re.compile(
    r"^(?:pon|coloca|mueve)\s+(.+?)\s+"
    r"(?:de primera|al principio)(?:\s+de la cola)?\s*[.!?]*$",
    re.IGNORECASE,
)
_QUEUE_REMOVE_TITLE = re.compile(
    r"^(?:quita|elimina|saca)\s+(.+?)\s+de la cola\s*[.!?]*$",
    re.IGNORECASE,
)
_QUEUE_CLEAR = re.compile(
    r"^(?:limpia|vac[ií]a|borra|quita)\s+(?:la\s+)?"
    r"(?:cola|lista|todo)\s*[.!?]*$",
    re.IGNORECASE,
)
_SLEEP_DURATION = re.compile(
    r"^(?:pon(?:me)?|reproduce|coloca|toca|activa)\s+.+?\s+"
    r"(?:(?:por)\s+(\d+|una|un|media)\s+(minutos?|horas?)|"
    r"y\s+ap[aá]gala\s+en\s+(\d+|una|un|media)\s+(minutos?|horas?))"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_REMOVAL = re.compile(
    r"^(?:(?:quita|saca|elimina|borra|cambia|pasa)\s+(.+?)|"
    r"quitala|sacala|eliminala|cambiala|pasala)\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_TEMPORARY = re.compile(
    r"^(?:en esta lista no|por ahora no pongas|hoy no quiero|"
    r"esta semana no quiero|por un rato no pongas)\s+(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_PERMANENT = re.compile(
    r"^(?:no quiero volver a escuchar|no vuelvas a poner|"
    r"nunca mas pongas|bloquea|odio|detesto|ya me canse de|"
    r"no me gust(?:a|an)|tampoco me gust(?:a|an)|"
    r"no(?: me)? recomiendes|"
    r"(?:tampoco|ni)\s+(?:me\s+)?(?:recomiendes|sugieras)|"
    r"no\s+(?:me\s+)?(?:sugieras|recomiendes)|"
    r"no quiero recomendaciones? de|no quiero que me recomiendes|"
    r"deja de recomendarme|evita recomendarme|"
    r"no me pongas|no pongas(?:\s+mas)?|no me vuelvas a recomendar|"
    r"no vuelvas a recomendarme)\s+"
    r"(?:mas\s+|más\s+)?(.+?)\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_PERMANENT_TRAILING = re.compile(
    r"^(?:y\s+)?(.+?)\s+tampoco\s+me\s+gust(?:a|an)\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_PERMANENT_MULTI = re.compile(
    r"^(?:anota(?:\s+esto)?[,:]?\s*)?"
    r"(?:no me gusta|no quiero escuchar|no quiero volver a escuchar)\s+"
    r"(?:la\s+)?musica\s+(.+?)\s+(?:y\s+menos|ni)\s+"
    r"(?:las\s+canciones\s+de\s+|menos\s+|a\s+)?(.+?)"
    r"\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_UNDO = re.compile(
    r"^(?:deshaz eso|deshazlo|no,? dejala|mejor dejala|"
    r"vuelve a poner a\s+(.+?)|ya si me gusta\s+(.+?)|"
    r"desbloquea(?: a)?\s+(.+?))\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_SCOPE_REPLY = re.compile(
    r"^(?:solo esta vez|no,? solo esta vez|por ahora|"
    r"no la pongas mas|nunca mas)\s*[.!?]*$",
    re.IGNORECASE,
)
_TASTE_RESTORE_REPLY = re.compile(
    r"^(?:mejor dejala|no,? dejala|mejor dejalo|no,? dejalo)\s*[.!?]*$",
    re.IGNORECASE,
)
_REMOVE_CURRENT_FAVORITE = re.compile(
    r"^(?:(?:quita|saca|elimina)\s+(?:esta|esa|la)\s+"
    r"(?:cancion|pista)?\s*(?:de mis favoritas|de favoritos|"
    r"de mis me gusta)|"
    r"(?:quitala|sacala|eliminala)\s+de\s+(?:mis favoritas|"
    r"mis me gusta))\s*[.!?]*$",
    re.IGNORECASE,
)
_REMOVE_MUSIC = re.compile(
    r"^(?:quita|saca|elimina)\s+(?:la musica|el sonido)\s*[.!?]*$",
    re.IGNORECASE,
)
_AMBIGUOUS_REMOVE = re.compile(
    r"^(?:quita eso|quit[aá]lo)\s*[.!?]*$",
    re.IGNORECASE,
)
_REMOVE_VOLUME = re.compile(
    r"^(?:quita|elimina)\s+(?:el )?volumen\s*[.!?]*$",
    re.IGNORECASE,
)
_KNOWN_GENRES = {
    "bachata", "baladas", "boleros", "champeta", "clasica", "cumbia",
    "corridos", "corridos de mexico", "electronica", "jazz", "merengue",
    "pop", "regueton", "rancheras", "rock", "salsa", "trap", "vallenato",
    "urbana",
}


def _parse_taste_adjustment(
    phrase: str,
    normalized: str,
) -> MusicTasteAdjustment | None:
    if _REMOVE_MUSIC.fullmatch(normalized):
        return MusicTasteAdjustment(
            "pause", "", phrase=phrase, scope="queue", intensity="soft"
        )
    if _AMBIGUOUS_REMOVE.fullmatch(normalized):
        return MusicTasteAdjustment("clarify", "", phrase=phrase)
    if _REMOVE_CURRENT_FAVORITE.fullmatch(normalized):
        return MusicTasteAdjustment(
            "remove_favorite",
            "song",
            reference="current",
            scope="queue",
            phrase=phrase,
        )

    multi_match = _TASTE_PERMANENT_MULTI.fullmatch(normalized)
    if multi_match is not None:
        genre = _original(phrase, multi_match, 1).strip()
        genre = re.sub(
            r"^(?:(?:de|del)\s+)?(?:la|el)\s+|^(?:de|del)\s+",
            "",
            genre,
            flags=re.IGNORECASE,
        ).strip()
        artist = _original(phrase, multi_match, 2).strip()
        targets: list[dict[str, str]] = []
        if genre:
            targets.append({"entity_type": "genre", "value": genre})
        if artist:
            targets.append({"entity_type": "artist", "value": artist})
        if targets:
            return MusicTasteAdjustment(
                "block_many",
                "",
                scope="permanent",
                intensity="strong",
                phrase=phrase,
                targets=targets,
            )

    match = _TASTE_PERMANENT_TRAILING.fullmatch(normalized)
    if match is not None:
        target = _original(phrase, match, 1).strip()
        target_type, reference, value, position = _resolve_taste_target(target)
        if target_type == "genre":
            return MusicTasteAdjustment(
                "block",
                target_type,
                reference=reference,
                value=value,
                position=position,
                scope="permanent",
                intensity="strong",
                phrase=phrase,
            )

    if _TASTE_RESTORE_REPLY.fullmatch(normalized):
        return MusicTasteAdjustment("restore", "", phrase=phrase)

    match = _TASTE_SCOPE_REPLY.fullmatch(normalized)
    if match is not None:
        scope = (
            "permanent"
            if normalized in ("no la pongas mas", "nunca mas")
            else "session"
        )
        return MusicTasteAdjustment(
            "confirm_scope",
            "",
            scope=scope,
            intensity="strong" if scope == "permanent" else "soft",
            phrase=phrase,
        )

    match = _TASTE_UNDO.fullmatch(normalized)
    if match is not None:
        value = ""
        for index in (1, 2, 3):
            if match.group(index):
                value = _original(phrase, match, index)
                break
        return MusicTasteAdjustment(
            "unblock" if value else "undo",
            "artist" if value else "",
            reference="name" if value else "",
            value=value,
            scope="permanent" if value else "",
            intensity="strong" if value else "",
            phrase=phrase,
        )

    match = _TASTE_TEMPORARY.fullmatch(normalized)
    if match is not None:
        target = _original(phrase, match, 1)
        if normalized.startswith("hoy "):
            duration_hours = 24
            scope = "temporary"
        elif normalized.startswith("esta semana "):
            duration_hours = 168
            scope = "temporary"
        elif normalized.startswith("por un rato "):
            duration_hours = 1
            scope = "temporary"
        else:
            duration_hours = None
            scope = "session"
        target_type, reference, value, position = _resolve_taste_target(target)
        return MusicTasteAdjustment(
            "block",
            target_type,
            reference=reference,
            value=value,
            position=position,
            scope=scope,
            duration_hours=duration_hours,
            intensity="medium",
            phrase=phrase,
        )

    match = _TASTE_PERMANENT.fullmatch(normalized)
    if normalized in ("no la soporto", "nunca mas"):
        return MusicTasteAdjustment(
            "block",
            "song",
            reference="current",
            scope="permanent",
            intensity="strong",
            phrase=phrase,
        )
    if match is not None:
        target = _original(phrase, match, 1) if match.group(1) else "esta"
        target_type, reference, value, position = _resolve_taste_target(target)
        return MusicTasteAdjustment(
            "block",
            target_type,
            reference=reference,
            value=value,
            position=position,
            scope="permanent",
            intensity="strong",
            phrase=phrase,
        )

    match = _TASTE_REMOVAL.fullmatch(normalized)
    if match is None:
        return None
    target = _original(phrase, match, 1)
    lowered_target = _normalize(target)
    if lowered_target in ("la musica", "el sonido"):
        return MusicTasteAdjustment(
            "pause", "", scope="queue", intensity="soft", phrase=phrase
        )
    if lowered_target.startswith("la cola") or lowered_target.startswith("todo"):
        return None
    scope = "queue"
    for suffix in (" de la cola", " de esta lista", " en esta lista"):
        if lowered_target.endswith(suffix):
            target = target[: -len(suffix)].strip()
            lowered_target = _normalize(target)
            if suffix != " de la cola":
                scope = "session"
            break
    target_type, reference, value, position = _resolve_taste_target(target)
    ask_scope = scope == "queue" and reference == "current"
    return MusicTasteAdjustment(
        "remove",
        target_type,
        reference=reference,
        value=value,
        position=position,
        scope=scope,
        intensity="soft",
        ask_scope=ask_scope,
        phrase=phrase,
    )


def _resolve_taste_target(
    target: str,
) -> tuple[
    Literal["song", "artist", "genre", ""],
    Literal["current", "next", "previous", "position", "name", ""],
    str,
    int | None,
]:
    normalized = _normalize(target).strip(" .,!?:;\"'“”‘’")
    if normalized in {
        "esta", "esa", "esta cancion", "esa cancion", "la que suena",
        "la cancion que suena", "sacala", "quit ala", "esa pista",
    }:
        return "song", "current", "", None
    if normalized in {"la siguiente", "la que sigue", "siguiente"}:
        return "song", "next", "", None
    if normalized in {"la anterior", "la de antes", "anterior"}:
        return "song", "previous", "", None
    position_match = re.search(
        r"(?:la\s+)?(?:numero\s+|n[uú]mero\s+)?"
        r"(primera|segunda|tercera|cuarta|quinta|\d+)",
        normalized,
    )
    if position_match is not None:
        labels = {
            "primera": 1,
            "segunda": 2,
            "tercera": 3,
            "cuarta": 4,
            "quinta": 5,
        }
        position_value = position_match.group(1)
        position = labels.get(position_value)
        if position is None and position_value.isdecimal():
            position = int(position_value)
        if position is not None and 1 <= position <= 100:
            return "song", "position", "", position
    if normalized in {
        "ese artista",
        "este artista",
        "ese cantante",
        "este cantante",
        "ese man",
    }:
        return "artist", "current", "", None
    music_of_match = re.match(r"^(?:la )?musica de (.+)$", normalized)
    if music_of_match is not None:
        genre = music_of_match.group(1).strip()
        prefix_length = (
            len("la musica de ")
            if normalized.startswith("la musica de ")
            else len("musica de ")
        )
        value = target[prefix_length:].strip()
        return (
            ("genre", "name", value, None)
            if genre in _KNOWN_GENRES
            else ("artist", "name", value, None)
        )
    for cue in (
        "artista ",
        "el artista ",
        "la artista ",
        "artistas de ",
        "cantante ",
        "el cantante ",
        "la cantante ",
        "cantantes de ",
    ):
        if normalized.startswith(cue):
            return "artist", "name", target[len(cue):].strip(), None
    if normalized.startswith("a "):
        return "artist", "name", target[2:].strip(), None
    if normalized.startswith("todo lo de "):
        return "artist", "name", target[len("todo lo de "):].strip(), None
    for cue in (
        "la musica de ",
        "canciones de ",
        "las canciones de ",
        "temas de ",
        "los temas de ",
    ):
        if normalized.startswith(cue):
            return "artist", "name", target[len(cue):].strip(), None
    for cue in (
        "musica ",
        "la musica ",
        "genero ",
        "el genero ",
        "generos ",
        "los generos ",
        "estilo ",
        "el estilo ",
    ):
        if normalized.startswith(cue):
            return "genre", "name", target[len(cue):].strip(), None
    for article in ("el ", "la ", "los ", "las "):
        if (
            normalized.startswith(article)
            and normalized[len(article):] in _KNOWN_GENRES
        ):
            return "genre", "name", target[len(article):].strip(), None
    if normalized in _KNOWN_GENRES:
        return "genre", "name", target.strip(), None
    for prefix in ("la cancion ", "el tema ", "cancion ", "tema "):
        if normalized.startswith(prefix):
            return "song", "name", target[len(prefix):].strip(" \"'“”‘’"), None
    if normalized in {"la que suena", "la cancion actual"}:
        return "song", "current", "", None
    return "song", "name", target.strip(" \"'“”‘’"), None


def interpret_music_text(text: str) -> MusicCommand | None:
    """Interpreta una orden musical directa, incluso si tiene errores claros."""
    command = _interpret_music_text_rules(text)
    if command is not None or not _is_music_command_candidate(text):
        return command
    return _interpret_music_text_with_model(text)


def interpret_compound_music_commands(
    text: str,
) -> tuple[MusicCommand, ...] | None:
    """Interpreta órdenes musicales compuestas y conserva el orden original."""
    if not isinstance(text, str):
        return None
    stripped_text = text.strip()
    separator = (
        re.compile(r"[;\r\n]+")
        if stripped_text.startswith("/")
        else _COMPOUND_MUSIC_SEPARATOR
    )
    clauses = [
        clause.strip()
        for clause in separator.split(stripped_text)
        if clause.strip()
    ]
    if len(clauses) < 2:
        return None
    if len(clauses) > 12:
        raise ValueError("Se admiten hasta 12 órdenes musicales por mensaje.")
    from .parser import parse_music_command

    parsed_slash_commands = {
        clause: parse_music_command(clause)
        for clause in clauses
        if clause.startswith("/")
    }
    if any(command is None for command in parsed_slash_commands.values()):
        raise ValueError("Uno de los comandos slash de música no es válido.")
    if not all(
        clause in parsed_slash_commands
        or _interpret_music_text_rules(clause) is not None
        or _is_music_command_candidate(clause)
        or any(
            word in _COMPOUND_MUSIC_CUES
            for word in re.findall(r"[a-z0-9]+", _normalize(clause))
        )
        for clause in clauses
    ):
        return None
    commands = []
    for clause in clauses:
        command = parsed_slash_commands.get(clause)
        if command is None:
            command = _interpret_music_text_rules(clause)
        if command is None:
            command = _interpret_music_text_with_model(clause)
        if command is None:
            raise ValueError(
                "No se pudo identificar una de las órdenes musicales."
            )
        commands.append(command)
    return tuple(commands)


def _interpret_music_text_rules(text: str) -> MusicCommand | None:
    """Interpreta primero las órdenes deterministas sin llamar al modelo."""
    if not isinstance(text, str):
        return None


    phrase = text.strip()
    if not phrase or phrase.startswith("/"):
        return None
    phrase = _ASSISTANT_PREFIX.sub("", phrase, count=1).strip()
    if not phrase:
        return None
    normalized = _normalize(phrase)

    if _MUSIC_SETTINGS_REQUEST.search(normalized):
        return MusicCommand("settings_help")

    if _SHOW_PLAYER.fullmatch(normalized):
        return MusicCommand("player_show")
    if _HIDE_PLAYER.fullmatch(normalized):
        return MusicCommand("player_hide")

    match = _LIST_BLOCKED_MUSIC.fullmatch(normalized.lstrip("¿¡ \t"))
    if match is not None:
        entity = (match.group("entity") or "")
        entity_type = {
            "artista": "artist",
            "artistas": "artist",
            "cancion": "song",
            "canciones": "song",
            "genero": "genre",
            "generos": "genre",
        }.get(entity, "")
        return MusicCommand("blocked_list", mode=entity_type)

    match = _PROFILE_FAVORITES.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "profile_favorites",
            name=_original(phrase, match, 1),
        )

    if _LIST_MUSIC_PREFERENCES.fullmatch(normalized):
        return MusicCommand("list_preferences")

    if _PROFILE_LIST.fullmatch(normalized):
        return MusicCommand("profile_list")

    match = _PROFILE_USE.fullmatch(normalized)
    if match is not None:
        group = 1 if match.group(1) is not None else 2
        return MusicCommand(
            "profile_use",
            name=_original(phrase, match, group),
        )

    if _REMOVE_VOLUME.fullmatch(normalized):
        return MusicCommand("volume", "0")

    if _CONFIRMATION_YES.fullmatch(normalized):
        return MusicCommand("confirmation_reply", mode="yes")
    if _CONFIRMATION_NO.fullmatch(normalized):
        return MusicCommand("confirmation_reply", mode="no")

    match = _LIST_PLAYLISTS.fullmatch(normalized)
    if match is not None:
        return MusicCommand("playlist_list")

    if _LIST_QUEUE.fullmatch(normalized):
        return MusicCommand("queue_list")
    if _CLOSE_QUEUE.fullmatch(normalized):
        return MusicCommand("queue_close")
    match = _QUEUE_ADD.fullmatch(normalized)
    if match is not None:
        group = 1 if match.group(1) is not None else 2
        query = re.sub(
            r"^(?:(?:la|una)\s+)?(?:canci[oó]n|tema)\s+",
            "",
            _original(phrase, match, group),
            flags=re.IGNORECASE,
        ).strip(" \t\"'“”‘’")
        if query:
            mode = (
                "taste"
                if _TASTE_WORDS.search(query)
                or _TASTE_CONTEXT.search(query)
                else ""
            )
            return MusicCommand("queue", query, mode=mode)
    match = _QUEUE_NEXT.fullmatch(normalized)
    if match is not None:
        return MusicCommand("play_next", _original(phrase, match, 1))
    match = _QUEUE_MOVE_FIRST.fullmatch(normalized)
    if match is not None:
        return MusicCommand("queue_move_title", _original(phrase, match, 1))
    match = _QUEUE_REMOVE_TITLE.fullmatch(normalized)
    if match is not None:
        return MusicCommand("queue_remove_title", _original(phrase, match, 1))
    if _QUEUE_CLEAR.fullmatch(normalized):
        return MusicCommand("queue_clear")
    match = _SLEEP_DURATION.fullmatch(normalized)
    if match is not None:
        amount = match.group(1) or match.group(3)
        unit = match.group(2) or match.group(4)
        if amount == "media":
            minutes = 30 if unit.startswith("hora") else 0
        else:
            numeric_amount = 1 if amount in ("una", "un") else int(amount)
            minutes = numeric_amount * (60 if unit.startswith("hora") else 1)
        if 1 <= minutes <= 720:
            return MusicCommand("session_start", mode=str(minutes))

    if _FAVORITE_CURRENT.fullmatch(normalized):
        return MusicCommand("favorite_toggle")

    if _FEEDBACK_LIKE_STRONG.fullmatch(normalized):
        return MusicCommand("feedback_reply", mode="like_strong")
    if _FEEDBACK_LIKE.fullmatch(normalized):
        return MusicCommand("feedback_reply", mode="like")
    if _FEEDBACK_DISLIKE.fullmatch(normalized):
        return MusicCommand("feedback_reply", mode="dislike")
    if _FEEDBACK_NEUTRAL.fullmatch(normalized):
        return MusicCommand("feedback_reply", mode="neutral")

    if (
        _MUSIC_ORDER_PREFIX.match(normalized)
        and _UNSUPPORTED_MUSIC_FEATURE.search(normalized)
    ):
        return MusicCommand("unsupported")

    if _LIST_FAVORITES.fullmatch(normalized):
        return MusicCommand("favorite_list")

    if _CLEAR_HISTORY.fullmatch(normalized):
        return MusicCommand("history_clear")
    if _LISTENING_METRICS.fullmatch(normalized):
        return MusicCommand("listening_metrics")

    match = _LIST_HISTORY.fullmatch(normalized)
    if match is not None:
        return MusicCommand("history_list", match.group(1) or "20")

    match = _REMOVE_FAVORITE.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "favorite_remove",
            _original(phrase, match, 1),
        )

    if _RECOMMEND.fullmatch(normalized):
        return MusicCommand("recommendations_list")
    if _RECOMMENDATIONS_DISABLED.fullmatch(normalized):
        return MusicCommand("recommendations_toggle", mode="off")
    if _RECOMMENDATIONS_ENABLED.fullmatch(normalized):
        return MusicCommand("recommendations_toggle", mode="on")

    match = _IMPORT_YOUTUBE_PLAYLIST.fullmatch(normalized)
    if match is None:
        match = _IMPORT_YOUTUBE_PLAYLIST_PROFILE_SUFFIX.fullmatch(normalized)
        profile_group = "profile"
    else:
        profile_group = next(
            (
                group
                for group in ("profile", "profile_alt", "profile_direct")
                if match.group(group) is not None
            ),
            "",
        )
    if match is not None:
        profile = match.group(profile_group) if profile_group else None
        return MusicCommand(
            "playlist_import",
            _original(phrase, match, "url"),
            mode="favorites" if profile is not None else "",
            name=(
                _original(phrase, match, profile_group)
                if profile is not None
                else ""
            ),
        )

    match = _SESSION_START.fullmatch(normalized)
    if match is not None:
        source = _original(phrase, match, 1) if match.group(1) else ""
        return MusicCommand("session_start", source)

    if _SESSION_CONTINUE.fullmatch(normalized):
        return MusicCommand("session_continue")

    if _SESSION_STOP.fullmatch(normalized):
        return MusicCommand("session_stop")

    if _SESSION_STATUS.fullmatch(normalized):
        return MusicCommand("session_status")

    match = _LIST_PLAYLIST_CONTENTS.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "playlist_show",
            name=_original(phrase, match, 1) if match.group(1) else "",
        )

    match = _CREATE_PLAYLIST.fullmatch(normalized)
    if match is not None:
        return MusicCommand("playlist_create", name=_original(phrase, match, 1))

    match = _ADD_PLAYLIST.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "playlist_add",
            argument=_original(phrase, match, 1),
            name=_original(phrase, match, 2),
        )
    match = _ADD_PLAYLIST_INCOMPLETE.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "playlist_add",
            name=_original(phrase, match, 1) if match.group(1) else "",
        )

    match = _REMOVE_PLAYLIST.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "playlist_remove",
            argument=_original(phrase, match, 1),
            name=_original(phrase, match, 2),
        )

    taste_adjustment = _parse_taste_adjustment(phrase, normalized)
    if taste_adjustment is not None:
        return MusicCommand(
            "taste_adjust",
            argument=phrase,
            taste=taste_adjustment,
        )

    match = _PLAY_PLAYLIST.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "playlist_play",
            name=_original(phrase, match, 1),
            mode="shuffle" if "aleatorio" in normalized else "",
        )

    match = _NEXT.fullmatch(normalized)
    if match is not None:
        return MusicCommand("skip")

    match = _PREVIOUS.fullmatch(normalized)
    if match is not None:
        return MusicCommand("previous")

    if _PAUSE.fullmatch(normalized):
        return MusicCommand("pause")
    if _RESUME.fullmatch(normalized):
        return MusicCommand("resume")
    if _STOP.fullmatch(normalized):
        return MusicCommand("stop")
    if _REPLAY_LAST.fullmatch(normalized):
        return MusicCommand("replay")
    match = _REPEAT_VERB.fullmatch(normalized)
    if match is not None:
        mode = (
            "playlist"
            if "playlist" in normalized or "cola" in normalized
            else "track"
        )
        return MusicCommand("repeat", mode)
    if _VOLUME_UP.fullmatch(normalized):
        return MusicCommand("volume_up")
    if _VOLUME_DOWN.fullmatch(normalized):
        return MusicCommand("volume_down")
    if _MUTE.fullmatch(normalized):
        return MusicCommand("volume", "0")

    match = _SHUFFLE.fullmatch(normalized)
    if match is not None:
        state = (match.group(1) or "").casefold()
        enabled = (
            state not in ("off", "desactivado")
            and not normalized.startswith("desactiva")
            and not normalized.startswith("quita")
        )
        return MusicCommand("shuffle", "on" if enabled else "off")

    match = _REPEAT.fullmatch(normalized)
    if match is not None:
        target = (match.group(2) or "").casefold()
        state = (match.group(3) or "").casefold()
        if state in ("off", "desactivada"):
            mode = "off"
        elif target == "playlist":
            mode = "playlist"
        elif target == "cola":
            mode = "playlist"
        elif normalized.startswith("desactiva"):
            mode = "off"
        else:
            mode = "track"
        return MusicCommand("repeat", mode)

    if (
        _PERSONALIZED_PLAY.fullmatch(normalized)
        or _PERSONALIZED_SHORTCUT.fullmatch(normalized)
        or _UNSPECIFIED_PLAY.fullmatch(normalized)
    ):
        return MusicCommand("play_personalized")

    match = _PLAY_SIMILAR_ARTIST.fullmatch(normalized)
    if match is not None:
        return MusicCommand(
            "play",
            f"música parecida a {_original(phrase, match, 1)}",
            mode="taste",
        )

    match = _PLAY_EXPLICIT_ARTIST.fullmatch(normalized)
    if match is not None:
        return MusicCommand("play_artist", _original(phrase, match, 1))

    match = _PLAY_ARTIST.fullmatch(normalized)
    if match is not None:
        artist = _original(phrase, match, 1)
        if _normalize(artist) not in _NON_ARTIST_SOURCES:
            return MusicCommand("play_artist", artist)
        return MusicCommand("play", f"música de {artist}", mode="taste")

    match = _GENERIC_PLAY.fullmatch(normalized)
    if match is not None:
        query = (
            _original(phrase, match, 1)
            if match.group(1)
            else ""
        )
        if not query or _normalize(query) in {"musica", "cancion", "tema"}:
            return MusicCommand("play_personalized")
        mode = (
            "taste"
            if _TASTE_WORDS.search(normalized)
            or _TASTE_CONTEXT.search(normalized)
            else ""
        )
        return MusicCommand("play", query, mode=mode)

    match = _LISTEN.fullmatch(normalized)
    if match is not None:
        query = _original(phrase, match, 1)
        if _normalize(query) in {"musica", "canciones", "algo de musica"}:
            return MusicCommand("play_personalized")
        return MusicCommand("play", query)

    match = _PLAY_QUERY.fullmatch(normalized)
    if match is not None:
        query = _original(phrase, match, 1)
        if query:
            if _normalize(query) in {"muisca", "muscia"}:
                return MusicCommand("play_personalized")
            if _normalize(query) in _NON_ARTIST_SOURCES or _TASTE_WORDS.search(query):
                return MusicCommand("play", query, mode="taste")
            return MusicCommand("play", query)

    return None


def _is_music_command_candidate(text: str) -> bool:
    normalized = _normalize(text)
    if re.match(
        r"^\s*[¿¡]?\s*(?:como\b|que\s+(?:es|significa)\b|"
        r"por\s+que\b|para\s+que\s+sirve\b|que\s+opinas\b|"
        r"que\s+piensas\b|que\s+te\s+parece\b|te\s+gusta\b)",
        normalized,
    ):
        return False
    words = re.findall(r"[a-z0-9]+", normalized)
    exact_cues: set[str] = set()
    fuzzy_cues: set[str] = set()
    strong_fuzzy_queries: set[str] = set()
    for word in words:
        if word in _MUSIC_COMMAND_CUES:
            exact_cues.add(word)
        else:
            for cue in _MUSIC_COMMAND_CUES:
                if not _matches_music_cue(word, cue):
                    continue
                fuzzy_cues.add(cue)
                if (
                    cue in _MUSIC_QUERY_CUES
                    and SequenceMatcher(None, word, cue).ratio() >= 0.88
                ):
                    strong_fuzzy_queries.add(cue)
    fuzzy_actions = fuzzy_cues & _MUSIC_ACTION_CUES
    has_query_cue = bool(
        (exact_cues | fuzzy_cues) & _MUSIC_QUERY_CUES
    )
    return bool(
        exact_cues & _MUSIC_ACTION_CUES
        or exact_cues & _MUSIC_QUERY_CUES
        or (
            fuzzy_actions
            and (
                any(len(cue) >= 4 for cue in fuzzy_actions)
                or has_query_cue
                or "musica" in (exact_cues | fuzzy_cues)
            )
        )
        or strong_fuzzy_queries
        or (
            fuzzy_cues & _MUSIC_QUERY_CUES
            and len(fuzzy_cues) > 1
        )
        or (
            ("musica" in exact_cues or "musica" in fuzzy_cues)
            and _TASTE_CONTEXT.search(normalized) is not None
        )
    )


def _matches_music_cue(word: str, cue: str) -> bool:
    if word == cue:
        return True
    if len(word) >= 3 and len(cue) >= 3 and _one_edit_apart(word, cue):
        return True
    return (
        len(word) >= 4
        and len(cue) >= 4
        and abs(len(word) - len(cue)) <= 2
        and SequenceMatcher(None, word, cue).ratio() >= 0.82
    )


def _one_edit_apart(first: str, second: str) -> bool:
    if abs(len(first) - len(second)) > 1:
        return False
    if len(first) == len(second):
        differences = [
            index
            for index, (left, right) in enumerate(zip(first, second))
            if left != right
        ]
        if len(differences) == 1:
            return True
        return (
            len(differences) == 2
            and differences[1] == differences[0] + 1
            and first[differences[0]] == second[differences[1]]
            and first[differences[1]] == second[differences[0]]
        )

    shorter, longer = (
        (first, second) if len(first) < len(second) else (second, first)
    )
    short_index = 0
    long_index = 0
    skipped = False
    while short_index < len(shorter) and long_index < len(longer):
        if shorter[short_index] == longer[long_index]:
            short_index += 1
            long_index += 1
        elif skipped:
            return False
        else:
            skipped = True
            long_index += 1
    return True


def _interpret_music_text_with_model(text: str) -> MusicCommand | None:
    from modules.IA_module.ollama_server import chat_ollama
    from modules.model_settings import load_model_preferences
    from .parser import parse_music_command

    result = chat_ollama(
        model=load_model_preferences().classification_model,
        messages=[
            {"role": "system", "content": _MUSIC_COMMAND_INSTRUCTIONS},
            {"role": "user", "content": text},
        ],
        format=_MUSIC_COMMAND_FORMAT,
        think=False,
        options={"temperature": 0, "num_predict": 120, "num_ctx": 2048},
    )
    content = result["message"]["content"]
    try:
        response = json.loads(content)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError("El modelo devolvió una orden musical inválida") from error
    if not isinstance(response, dict) or not isinstance(
        response.get("command"), str
    ):
        raise ValueError("El modelo devolvió un comando musical inválido")

    command_text = response["command"].strip()
    if not command_text:
        return None
    if not command_text.startswith("/") or "\n" in command_text:
        return None
    command = parse_music_command(command_text)
    return command


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    )


def _original(text: str, match: re.Match[str], group: int | str) -> str:
    start, end = match.span(group)
    return text[start:end].strip(" \t.,;:!?")
