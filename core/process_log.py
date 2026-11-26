"""Salida uniforme para los mensajes de proceso de THANIA."""

import threading
from datetime import datetime


_BLOQUEO_SALIDA = threading.Lock()
_ANCHO = 78
_ESTADOS = {
    "RUN": ("INFO", "[RUN]"),
    "OK": ("INFO", "[OK]"),
    "WARN": ("WARN", "[WARN]"),
    "ERROR": ("ERROR", "[ERROR]"),
}


def log_process(
    component: str,
    message: str,
    *,
    status: str | None = None,
) -> None:
    """Imprime una línea de proceso con hora, componente y estado."""
    level, marker = _ESTADOS.get(status or "", ("INFO", ""))
    timestamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S,%f")[:-3]
    detail = f"{marker} {message}".strip()
    with _BLOQUEO_SALIDA:
        print(
            f"{timestamp} - {component:<22} - {level:<5} - {detail}",
            flush=True,
        )


def print_banner(title: str) -> None:
    """Imprime un encabezado visual para el inicio o cierre de la aplicación."""
    with _BLOQUEO_SALIDA:
        print("=" * _ANCHO, flush=True)
        print(f"  {title}", flush=True)
        print("=" * _ANCHO, flush=True)


def print_stage(current: int, total: int, description: str) -> None:
    """Imprime un separador de etapa como ``[1/3] Descripción``."""
    if total < 1 or current < 1 or current > total:
        raise ValueError("La etapa debe cumplir 1 <= actual <= total")
    with _BLOQUEO_SALIDA:
        print(flush=True)
        print(f"[{current}/{total}] {description}", flush=True)
        print("-" * _ANCHO, flush=True)
