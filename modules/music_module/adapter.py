"""Contrato del módulo de música y detección de comandos de reproducción."""

import webbrowser
from urllib.parse import quote

import yt_dlp

from core.contracts import EventHandler, ModuleRequest, ModuleResponse
from core.process_log import log_process


class MusicModule:
    """Busca la primera coincidencia de YouTube y la abre en el navegador."""

    module_id = "musica"

    def start(self) -> None:
        """Registra el inicio del módulo, que no requiere recursos persistentes."""
        log_process("music", "Módulo de música preparado", status="OK")

    def handle(
        self, request: ModuleRequest, emit: EventHandler | None
    ) -> ModuleResponse:
        """Procesa una orden de búsqueda y reproducción.

        Args:
            request: Debe usar la acción ``play`` y un campo ``query``.
            emit: Callback genérico no usado por este módulo.

        Raises:
            ValueError: Si la acción no está soportada o la consulta no es texto.
            LookupError: Si YouTube no devuelve un vídeo reproducible.
            RuntimeError: Si no se puede abrir el navegador.

        Returns:
            Texto que informa al usuario del resultado de la operación.
        """
        _ = emit
        if request.action != "play":
            raise ValueError(f"Accion de musica no soportada: {request.action}")

        consulta = request.payload.get("query")
        if not isinstance(consulta, str):
            raise ValueError("La solicitud de musica requiere una consulta")
        if not consulta.strip():
            return ModuleResponse(
                {
                    "text": (
                        "¿Qué canción o video quieres buscar? Prueba: "
                        "«pon música Africa de Toto» o "
                        "«coloca animales en YouTube»."
                    )
                }
            )

        log_process(
            "music", "Buscando el primer resultado en YouTube", status="RUN"
        )
        opciones = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "skip_download": True,
        }
        with yt_dlp.YoutubeDL(opciones) as youtube:
            resultado = youtube.extract_info(
                f"ytsearch1:{consulta.strip()}",
                download=False,
            )

        entradas = resultado.get("entries", []) if resultado else []
        video = next(
            (entrada for entrada in entradas if isinstance(entrada, dict)),
            None,
        )
        if video is None:
            raise LookupError(
                f"No encontré resultados para «{consulta.strip()}» en YouTube."
            )

        video_id = video.get("id")
        if not isinstance(video_id, str) or not video_id:
            raise LookupError("El resultado de YouTube no contiene un video válido")

        titulo = video.get("title")
        if not isinstance(titulo, str) or not titulo.strip():
            titulo = consulta.strip()

        url = (
            "https://www.youtube.com/watch?v="
            f"{quote(video_id, safe='')}&autoplay=1"
        )
        if not webbrowser.open(url, new=2, autoraise=True):
            raise RuntimeError("No se pudo abrir YouTube en el navegador")

        log_process("music", "Video abierto en el navegador", status="OK")
        return ModuleResponse(
            {
                "text": (
                    f"Abriendo «{titulo}» en YouTube. Si el navegador bloquea "
                    "la reproducción automática, pulsa Reproducir."
                )
            }
        )

    def stop(self) -> None:
        """Registra el cierre del módulo."""
        log_process("music", "Módulo de música cerrado", status="OK")
