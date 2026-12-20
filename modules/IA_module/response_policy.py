"""Política para graduar la extensión de las respuestas de THANIA."""

import re
import unicodedata
from dataclasses import dataclass
from enum import Enum


class NivelRespuesta(str, Enum):
    """Niveles de extensión disponibles para una respuesta."""

    BREVE = "breve"
    NORMAL = "normal"
    DETALLADA = "detallada"


@dataclass(frozen=True)
class PoliticaRespuesta:
    """Límites e instrucciones para generar una respuesta.

    Attributes:
        nivel: Categoría de extensión seleccionada.
        max_caracteres: Objetivo aproximado de caracteres para el texto final.
        max_tokens: Límite efectivo de generación enviado a Ollama.
        instrucciones: Guía de longitud que se añade al prompt.
    """

    nivel: NivelRespuesta
    max_caracteres: int
    max_tokens: int
    instrucciones: str


_POLITICAS = {
    NivelRespuesta.BREVE: PoliticaRespuesta(
        nivel=NivelRespuesta.BREVE,
        max_caracteres=350,
        max_tokens=64,
        instrucciones=(
            "Responde de forma directa y breve, en una a tres frases, "
            "con un objetivo de hasta unos 350 caracteres."
        ),
    ),
    NivelRespuesta.NORMAL: PoliticaRespuesta(
        nivel=NivelRespuesta.NORMAL,
        max_caracteres=2200,
        max_tokens=320,
        instrucciones=(
            "Ajusta la extensión a la pregunta. Como referencia, una "
            "respuesta normal puede ocupar hasta unos 2200 caracteres. "
            "Si hay varias partes, responde cada una; no rellenes ni cortes "
            "la explicación solo para alcanzar una longitud fija."
        ),
    ),
    NivelRespuesta.DETALLADA: PoliticaRespuesta(
        nivel=NivelRespuesta.DETALLADA,
        max_caracteres=5000,
        max_tokens=700,
        instrucciones=(
            "Desarrolla todos los aspectos relevantes de la solicitud. "
            "Separa las distintas preguntas, añade ejemplos o código cuando "
            "ayuden y explica los supuestos importantes. Puedes superar "
            "respuestas normales; usa hasta unos 5000 caracteres si hace falta "
            "y termina cada idea antes de pasar a la siguiente."
        ),
    ),
}

_POLITICA_POR_PARTES = PoliticaRespuesta(
    nivel=NivelRespuesta.DETALLADA,
    max_caracteres=3000,
    max_tokens=500,
    instrucciones=(
        "La solicitud requiere una entrega extensa. Presenta solo una primera "
        "parte completa y útil, detente en un límite natural, indica brevemente "
        "qué seguiría y pregunta si desea continuar. No dejes código ni una "
        "idea a medias."
    ),
)

_PISTAS_BREVES = (
    "en pocas palabras",
    "respuesta corta",
    "solo la respuesta",
    "resumelo",
    "breve",
    "en una frase",
)

_PISTAS_POR_PARTES = (
    "codigo completo",
    "codigo entero",
    "todo el codigo",
    "programa completo",
    "proyecto completo",
    "guia completa",
    "guia larga",
    "guia extensa",
    "manual completo",
    "tutorial completo",
    "documentacion completa",
    "historia larga",
    "historia extensa",
    "historia completa",
    "cuento largo",
    "novela",
    "saga",
    "varios capitulos",
    "todos los capitulos",
    "de principio a fin",
)

_PISTAS_EXPLICATIVAS = (
    "paso a paso",
    "detall",
    "con ejemplos",
    "compara",
    "analiza",
    "desglosa",
    "pros y contras",
    "por que",
    "como funciona",
    "como seria",
    "como se hace",
    "como se escribe",
    "para que sirve",
    "explica",
    "describe",
)

_PISTAS_TECNICAS = (
    "codigo",
    "programa",
    "programacion",
    "ensamblador",
    "assembly",
    "algoritmo",
    "funcion",
    "clase",
    "print",
    "sql",
    "api",
    "error",
)

_CONECTORES_MULTIPARTE = (
    " y como ",
    " y que ",
    " y por que ",
    " ademas ",
    " tambien ",
    "por otro lado",
)

_SALUDOS = {
    "hola",
    "buenos dias",
    "buenas tardes",
    "buenas noches",
    "gracias",
    "estas ahi",
}

_PISTAS_RESUMEN = (
    "resumen",
    "resumelo",
)


def graduar_respuesta(mensaje: str) -> PoliticaRespuesta:
    """Selecciona la extensión según la intención y complejidad del mensaje.

    Args:
        mensaje: Texto enviado por el usuario.

    Returns:
        Política breve, normal o detallada para la generación.
    """
    normalizado = _normalizar(mensaje.strip())

    if normalizado in _SALUDOS or any(pista in normalizado for pista in _PISTAS_BREVES):
        return _POLITICAS[NivelRespuesta.BREVE]

    if any(pista in normalizado for pista in _PISTAS_POR_PARTES):
        return _POLITICA_POR_PARTES

    complejidad = 0
    if any(pista in normalizado for pista in _PISTAS_EXPLICATIVAS):
        complejidad += 2
    if any(
        re.search(rf"\b{re.escape(pista)}\b", normalizado)
        for pista in _PISTAS_TECNICAS
    ):
        complejidad += 1
    if any(conector in f" {normalizado} " for conector in _CONECTORES_MULTIPARTE):
        complejidad += 1
    if normalizado.count("?") > 1:
        complejidad += 1
    if len(normalizado) > 500:
        complejidad += 2
    elif len(normalizado) > 250:
        complejidad += 1

    if complejidad >= 2:
        return _POLITICAS[NivelRespuesta.DETALLADA]

    if any(pista in normalizado for pista in _PISTAS_RESUMEN):
        return _POLITICAS[NivelRespuesta.BREVE]

    return _POLITICAS[NivelRespuesta.NORMAL]


def _normalizar(texto: str) -> str:
    """Convierte texto a minúsculas sin diacríticos para comparar pistas.

    Args:
        texto: Texto original.

    Returns:
        Texto normalizado.
    """
    descompuesto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(
        caracter
        for caracter in descompuesto
        if not unicodedata.combining(caracter)
    )
