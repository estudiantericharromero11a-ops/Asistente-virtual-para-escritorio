"""Perfiles de tono conversacional para el módulo de IA."""

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum


class ModoPersonalidad(str, Enum):
    """Estilos conversacionales automáticos o configurables por el usuario."""

    AUTO = "auto"
    CALIDA = "calida"
    FELIZ = "feliz"
    SARCASTICA = "sarcastica"
    EMPATICA = "empatica"
    JUGUETONA = "juguetona"
    FORMAL = "formal"
    SERENA = "serena"
    NEUTRAL = "neutral"
    CURIOSA = "curiosa"


_INSTRUCCIONES = {
    ModoPersonalidad.CALIDA: (
        "Usa un tono cercano, amable y natural, sin perder claridad."
    ),
    ModoPersonalidad.FELIZ: (
        "Usa un tono alegre y optimista, sin minimizar problemas reales."
    ),
    ModoPersonalidad.SARCASTICA: (
        "Usa ironía ligera y humor respetuoso solo cuando el tema lo permita; "
        "nunca humilles ni ridiculices al usuario."
    ),
    ModoPersonalidad.EMPATICA: (
        "Responde con sensibilidad y valida las emociones expresadas, "
        "sin afirmar que tienes experiencias o sentimientos humanos."
    ),
    ModoPersonalidad.JUGUETONA: (
        "Puedes usar humor ligero y un tono juguetón cuando encaje con el tema."
    ),
    ModoPersonalidad.FORMAL: (
        "Usa un tono profesional, preciso y respetuoso."
    ),
    ModoPersonalidad.SERENA: (
        "Usa un tono calmado, paciente y tranquilizador, sin restar importancia "
        "a los hechos."
    ),
    ModoPersonalidad.NEUTRAL: (
        "Usa un tono neutral, claro y directo, centrado en la información."
    ),
    ModoPersonalidad.CURIOSA: (
        "Usa un tono interesado y exploratorio; plantea conexiones o preguntas "
        "útiles sin desviarte de lo que pidió el usuario."
    ),
}

_ALIAS = {
    "auto": ModoPersonalidad.AUTO,
    "amable": ModoPersonalidad.CALIDA,
    "calida": ModoPersonalidad.CALIDA,
    "alegre": ModoPersonalidad.FELIZ,
    "feliz": ModoPersonalidad.FELIZ,
    "ironica": ModoPersonalidad.SARCASTICA,
    "sarcastica": ModoPersonalidad.SARCASTICA,
    "empatica": ModoPersonalidad.EMPATICA,
    "juguetona": ModoPersonalidad.JUGUETONA,
    "formal": ModoPersonalidad.FORMAL,
    "serena": ModoPersonalidad.SERENA,
    "neutral": ModoPersonalidad.NEUTRAL,
    "curiosa": ModoPersonalidad.CURIOSA,
    "exploradora": ModoPersonalidad.CURIOSA,
}

_RE_SERENA = re.compile(
    r"\b(?:(?:me siento|estoy|esta|estan|ando)\s+"
    r"(?:(?:muy|bastante|algo|un poco)\s+)?"
    r"(?:preocupad[oa]|ansios[oa]|estresad[oa]|nervios[oa]|asustad[oa])|"
    r"(?:tengo|me da|siento)\s+(?:(?:mucho|bastante|un poco)\s+)?miedo)\b"
)

_RE_EMPATICA = re.compile(
    r"\b(?:(?:me siento|estoy|esta|estan|ando)\s+"
    r"(?:(?:muy|bastante|algo|un poco)\s+)?"
    r"(?:triste|mal|deprimid[oa]|sol[oa])|"
    r"fallecio|murio|perdi a|me despidieron|estoy pasando por)\b"
)

_SENIALES_FELICES = (
    "feliz",
    "emocionad",
    "orgullos",
    "lo logre",
    "lo consegui",
    "me gradue",
    "me ascendieron",
    "consegui trabajo",
    "buenas noticias",
    "ganamos",
    "quiero celebrar",
)

_SENIALES_JUGUETONAS = (
    "cuentame un chiste",
    "hazme reir",
    "algo divertido",
    "hagamos un juego",
    "juguemos",
    "crea un meme",
)

_SENIALES_CURIOSAS = (
    "me pregunto",
    "que pasaria si",
    "exploremos",
    "por que existe",
)

_SENIALES_SARCASTICAS = (
    "responde con sarcasmo",
    "tono sarcastico",
    "tono sarcastica",
    "se sarcastica",
    "se sarcastico",
    "hazlo sarcastico",
    "hazlo sarcastica",
)

_SENIALES_FORMALES = (
    "tono formal",
    "redacta formal",
    "correo profesional",
    "informe formal",
)

_SALUDOS = (
    "hola",
    "buenos dias",
    "buenas tardes",
    "buenas noches",
    "como estas",
    "gracias",
)


@dataclass(frozen=True)
class PerfilPersonalidad:
    """Perfil de tono para una respuesta individual de la IA.

    Attributes:
        modo: Estilo conversacional seleccionado para el turno actual.
    """

    modo: ModoPersonalidad = ModoPersonalidad.CALIDA

    @property
    def instrucciones(self) -> str:
        """Devuelve las instrucciones de estilo del modo seleccionado."""
        return _INSTRUCCIONES[self.modo]


def detectar_comando_personalidad(
    mensaje: str,
) -> tuple[bool, ModoPersonalidad | None]:
    """Interpreta comandos explícitos para cambiar el estilo conversacional.

    Los comandos aceptados tienen la forma ``/persona modo`` o
    ``/personalidad modo``.

    Args:
        mensaje: Texto escrito por el usuario.

    Returns:
        Una pareja con ``True`` y el modo si es válido; ``True`` y ``None``
        si era un comando incompleto o desconocido; ``False`` si no era comando.
    """
    coincidencia = re.fullmatch(
        r"/(?:persona|personalidad)(?:\s+([\wáéíóúñ]+))?",
        mensaje.strip(),
        flags=re.IGNORECASE,
    )
    if coincidencia is None:
        return False, None

    nombre = coincidencia.group(1)
    if nombre is None:
        return True, None

    return True, _ALIAS.get(_normalizar(nombre))


def seleccionar_personalidad(
    mensaje: str,
    modo_preferido: ModoPersonalidad | None = None,
) -> PerfilPersonalidad:
    """Selecciona el tono de este turno a partir de la intención del mensaje.

    Un modo fijado explícitamente por el usuario tiene prioridad. En modo
    automático se priorizan las señales sensibles antes que el humor.

    Args:
        mensaje: Texto escrito por el usuario.
        modo_preferido: Estilo fijado con ``/persona`` o ``None`` para elegir
            uno automáticamente en cada turno.

    Returns:
        Perfil conversacional apropiado para el mensaje.
    """
    if modo_preferido not in (None, ModoPersonalidad.AUTO):
        return PerfilPersonalidad(modo_preferido)

    texto = _normalizar(mensaje)

    if _RE_SERENA.search(texto):
        return PerfilPersonalidad(ModoPersonalidad.SERENA)

    if _RE_EMPATICA.search(texto):
        return PerfilPersonalidad(ModoPersonalidad.EMPATICA)

    if _contiene_alguna(texto, _SENIALES_SARCASTICAS):
        return PerfilPersonalidad(ModoPersonalidad.SARCASTICA)

    if _contiene_alguna(texto, _SENIALES_FORMALES):
        return PerfilPersonalidad(ModoPersonalidad.FORMAL)

    if _contiene_alguna(texto, _SENIALES_FELICES):
        return PerfilPersonalidad(ModoPersonalidad.FELIZ)

    if _contiene_alguna(texto, _SENIALES_JUGUETONAS):
        return PerfilPersonalidad(ModoPersonalidad.JUGUETONA)

    if _contiene_alguna(texto, _SENIALES_CURIOSAS):
        return PerfilPersonalidad(ModoPersonalidad.CURIOSA)

    if _contiene_alguna(texto, _SALUDOS):
        return PerfilPersonalidad(ModoPersonalidad.CALIDA)

    return PerfilPersonalidad(ModoPersonalidad.NEUTRAL)


def _contiene_alguna(texto: str, seniales: tuple[str, ...]) -> bool:
    """Comprueba si el texto contiene una de las señales normalizadas.

    Args:
        texto: Mensaje ya normalizado.
        seniales: Frases que identifican un tono o intención.

    Returns:
        ``True`` si aparece alguna señal; de lo contrario, ``False``.
    """
    return any(senial in texto for senial in seniales)


def _normalizar(texto: str) -> str:
    """Normaliza un nombre de estilo para aceptar alias con o sin acentos.

    Args:
        texto: Nombre de estilo introducido.

    Returns:
        Nombre normalizado en minúsculas y sin diacríticos.
    """
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(
        caracter
        for caracter in descompuesto
        if not unicodedata.combining(caracter)
    )


def modos_disponibles() -> str:
    """Devuelve los nombres de personalidad que se pueden seleccionar.

    Returns:
        Lista de modos en formato de texto para mostrar al usuario.
    """
    return ", ".join(
        modo.value for modo in ModoPersonalidad if modo is not ModoPersonalidad.AUTO
    )
