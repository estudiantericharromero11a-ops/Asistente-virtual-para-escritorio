"""Control compartido para cancelar generaciones de la IA."""

import re
import threading
import unicodedata


class ControlGeneracion:
    """Permite detener una respuesta desde la UI o desde un comando."""

    def __init__(self) -> None:
        self._evento = threading.Event()

    def reiniciar(self) -> None:
        """Permite iniciar una nueva generación."""
        self._evento.clear()

    def solicitar_detencion(self) -> None:
        """Marca la generación actual como detenida."""
        self._evento.set()

    def esta_detenida(self) -> bool:
        """Indica si la generación vigente debe terminar."""
        return self._evento.is_set()


_FRASES_SILENCIO = (
    "silencio",
    "silenciar",
    "cállate",
    "callate",
    "detente",
    "detener",
    "para ya",
    "alto",
    "stop",
)


def es_comando_silencio(texto: str) -> bool:
    """Detecta si el usuario pidió detener o silenciar la conversación."""
    descompuesto = unicodedata.normalize("NFKD", texto.strip().casefold())
    normalizado = "".join(
        caracter
        for caracter in descompuesto
        if not unicodedata.combining(caracter)
    )
    normalizado = re.sub(r"[^\w\s]", " ", normalizado)
    normalizado = " ".join(normalizado.split())
    if not normalizado:
        return False

    for prefijo in ("por favor ", "quiero que ", "ya "):
        if normalizado.startswith(prefijo):
            normalizado = normalizado[len(prefijo):].strip()

    if normalizado == "para":
        return True

    return any(
        normalizado == frase
        or normalizado.startswith(frase + " ")
        for frase in _FRASES_SILENCIO
    )
