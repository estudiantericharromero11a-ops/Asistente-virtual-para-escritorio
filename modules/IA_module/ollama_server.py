"""Inicio, comprobación y cierre del servidor local de Ollama."""

import subprocess
import sys
import time

import requests

from core.process_log import log_process

URL = "http://localhost:11434"
TIEMPO_ESPERA_ARRANQUE = 60
INTERVALO_COMPROBACION = 0.5


def servidor_activo():
    """Comprueba si Ollama responde en la URL configurada.

    Returns:
        ``True`` si se obtiene una respuesta HTTP; ``False`` si falla la
        conexión.
    """
    try:
        requests.get(URL, timeout=1)
        return True
    except requests.exceptions.RequestException:
        return False


def iniciar_ollama():
    """Inicia Ollama si no está activo y espera a que el servidor responda.

    Returns:
        El proceso iniciado por esta función, o ``None`` si ya había un
        servidor activo.

    Raises:
        RuntimeError: Si el proceso termina durante el arranque o el servidor
            no responde dentro del tiempo límite.
    """
    if servidor_activo():
        log_process("ollama.server", "Servidor local ya activo", status="OK")
        return None

    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    log_process("ollama.server", "Iniciando proceso del servidor", status="RUN")
    try:
        proceso = subprocess.Popen(
            ["ollama", "serve"],
            creationflags=flags,
        )
    except OSError as error:
        log_process(
            "ollama.server",
            f"No se pudo iniciar: {type(error).__name__}",
            status="ERROR",
        )
        raise
    log_process("ollama.server", f"Proceso iniciado; pid={proceso.pid}", status="OK")

    limite = time.monotonic() + TIEMPO_ESPERA_ARRANQUE
    siguiente_aviso = time.monotonic() + 5
    while time.monotonic() < limite:
        if servidor_activo():
            log_process(
                "ollama.server", "Servidor listo en localhost:11434", status="OK"
            )
            return proceso
        codigo_salida = proceso.poll()
        if codigo_salida is not None:
            log_process(
                "ollama.server",
                f"El proceso terminó durante el arranque; código={codigo_salida}",
                status="ERROR",
            )
            raise RuntimeError(
                f"Ollama terminó durante el arranque (código {codigo_salida})"
            )
        if time.monotonic() >= siguiente_aviso:
            log_process(
                "ollama.server", "Esperando a que el servidor responda...", status="RUN"
            )
            siguiente_aviso = time.monotonic() + 5
        time.sleep(INTERVALO_COMPROBACION)

    log_process(
        "ollama.server",
        f"Tiempo de espera agotado ({TIEMPO_ESPERA_ARRANQUE} s)",
        status="ERROR",
    )
    proceso.terminate()
    try:
        proceso.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proceso.kill()
        proceso.wait()
    raise RuntimeError(
        f"Ollama no respondió en {TIEMPO_ESPERA_ARRANQUE} segundos"
    )


def detener_ollama(proceso):
    """Detiene un proceso iniciado por ``iniciar_ollama``.

    Args:
        proceso: Proceso de Ollama que debe terminar.

    Returns:
        None.
    """
    log_process("ollama.server", f"Deteniendo proceso; pid={proceso.pid}", status="RUN")
    proceso.terminate()
    try:
        proceso.wait(timeout=5)
    except subprocess.TimeoutExpired:
        log_process(
            "ollama.server", "El proceso no respondió; forzando cierre", status="WARN"
        )
        proceso.kill()
        proceso.wait()
    log_process("ollama.server", "Proceso detenido", status="OK")