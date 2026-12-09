"""Inicio, comprobación y cierre del servidor local de Ollama."""

import subprocess
import sys
import threading
import time

import requests

from core.process_log import log_process
from modules.model_settings import OLLAMA_URL as URL

TIEMPO_ESPERA_ARRANQUE = 60
INTERVALO_COMPROBACION = 0.5
_BLOQUEO_OLLAMA = threading.RLock()
_PROCESO_OLLAMA: subprocess.Popen | None = None


def servidor_activo():
    """Comprueba si Ollama responde en la URL configurada.

    Returns:
        ``True`` si responde el endpoint raíz de Ollama; ``False`` en caso
        contrario.
    """
    try:
        respuesta = requests.get(URL, timeout=2)
        return (
            respuesta.status_code == 200
            and respuesta.text.strip().casefold() == "ollama is running"
        )
    except requests.exceptions.RequestException:
        return False


def iniciar_ollama(
    *,
    cancel_event: threading.Event | None = None,
) -> subprocess.Popen | None:
    """Inicia Ollama si no está activo y espera a que el servidor responda.

    Returns:
        El proceso iniciado por esta función, o ``None`` si ya había un
        servidor activo.

    Raises:
        RuntimeError: Si el proceso termina durante el arranque o el servidor
            no responde dentro del tiempo límite.
    """
    global _PROCESO_OLLAMA
    with _BLOQUEO_OLLAMA:
        if cancel_event is not None and cancel_event.is_set():
            raise RuntimeError("El arranque de Ollama fue cancelado")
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
        log_process(
            "ollama.server", f"Proceso iniciado; pid={proceso.pid}", status="OK"
        )

        limite = time.monotonic() + TIEMPO_ESPERA_ARRANQUE
        siguiente_aviso = time.monotonic() + 5
        while time.monotonic() < limite:
            if cancel_event is not None and cancel_event.is_set():
                log_process(
                    "ollama.server",
                    "Arranque cancelado por el cierre de THANIA",
                    status="WARN",
                )
                _terminar_proceso(proceso)
                raise RuntimeError("El arranque de Ollama fue cancelado")
            if servidor_activo():
                if cancel_event is not None and cancel_event.is_set():
                    _terminar_proceso(proceso)
                    raise RuntimeError("El arranque de Ollama fue cancelado")
                _PROCESO_OLLAMA = proceso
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
                    "ollama.server",
                    "Esperando a que el servidor responda...",
                    status="RUN",
                )
                siguiente_aviso = time.monotonic() + 5
            time.sleep(INTERVALO_COMPROBACION)

        log_process(
            "ollama.server",
            f"Tiempo de espera agotado ({TIEMPO_ESPERA_ARRANQUE} s)",
            status="ERROR",
        )
        _terminar_proceso(proceso)
        raise RuntimeError(
            f"Ollama no respondió en {TIEMPO_ESPERA_ARRANQUE} segundos"
        )


def asegurar_ollama() -> None:
    """Inicia o recupera Ollama si dejó de responder durante la sesión."""
    with _BLOQUEO_OLLAMA:
        if servidor_activo():
            return
        iniciar_ollama()


def chat_ollama(**kwargs: object) -> object:
    """Verifica el servidor y reintenta una vez si se perdió la conexión."""
    asegurar_ollama()
    import ollama

    kwargs.setdefault("keep_alive", -1)
    try:
        return ollama.chat(**kwargs)
    except Exception:
        if servidor_activo():
            raise
        log_process(
            "ollama.server",
            "Se perdió la conexión durante la solicitud; reiniciando Ollama",
            status="WARN",
        )
        try:
            asegurar_ollama()
            return ollama.chat(**kwargs)
        except Exception as retry_error:
            model = kwargs.get("model", "configurado")
            raise RuntimeError(
                "No se pudo reconectar con Ollama. Comprueba que el servicio "
                f"esté disponible en {URL} y que el modelo '{model}' "
                "esté instalado."
            ) from retry_error


def precargar_modelo(model: str) -> None:
    """Mantiene un modelo cargado hasta el cierre de THANIA."""
    asegurar_ollama()
    import ollama

    log_process("ollama.model", f"Cargando modelo '{model}'", status="RUN")
    try:
        ollama.chat(
            model=model,
            messages=[{"role": "user", "content": "Responde solo: OK"}],
            stream=False,
            keep_alive=-1,
            options={"temperature": 0, "num_predict": 1, "num_ctx": 512},
        )
    except Exception as error:
        raise RuntimeError(
            f"No se pudo precargar el modelo de IA '{model}'"
        ) from error
    log_process("ollama.model", f"Modelo '{model}' listo y activo", status="OK")


def detener_ollama(proceso: subprocess.Popen | None = None) -> None:
    """Detiene el proceso local de Ollama, aunque ya estuviera activo.

    Args:
        proceso: Proceso iniciado por THANIA, si se conoce.

    Returns:
        None.
    """
    global _PROCESO_OLLAMA
    with _BLOQUEO_OLLAMA:
        proceso_objetivo = _PROCESO_OLLAMA
        if proceso_objetivo is None or proceso_objetivo.poll() is not None:
            proceso_objetivo = proceso or proceso_objetivo
        if proceso_objetivo is not None and proceso_objetivo.poll() is None:
            log_process(
                "ollama.server",
                f"Deteniendo proceso; pid={proceso_objetivo.pid}",
                status="RUN",
            )
            _terminar_proceso(proceso_objetivo)
        if sys.platform == "win32":
            _detener_servidor_windows()
        if servidor_activo():
            raise RuntimeError("El servidor de Ollama sigue activo después del cierre")
        if proceso_objetivo is _PROCESO_OLLAMA:
            _PROCESO_OLLAMA = None
        log_process("ollama.server", "Servidor y procesos de Ollama detenidos", status="OK")


def _detener_servidor_windows() -> None:
    """Cierra todas las instancias de Ollama y sus procesos hijos en Windows."""
    script = r"""
$ErrorActionPreference = 'Stop'
$processes = @(Get-CimInstance Win32_Process)
$ollamaProcesses = @(
    $processes | Where-Object {
        $_.Name -match '(?i)^ollama(?:[ _-].*)?\.exe$' -or
            $_.ExecutablePath -match '(?i)\\ollama(?:[ _-].*)?\.exe$'
    }
)
if ($ollamaProcesses.Count -eq 0) {
    Write-Output 'NOT_RUNNING'
    exit 0
}
$seen = [System.Collections.Generic.HashSet[int]]::new()
$descendants = [System.Collections.Generic.List[int]]::new()
$frontier = @($ollamaProcesses | ForEach-Object { [int]$_.ProcessId })
foreach ($processId in $frontier) {
    [void]$seen.Add([int]$processId)
}
while ($frontier.Count -gt 0) {
    $children = @(
        $processes | Where-Object {
            $frontier -contains [int]$_.ParentProcessId -and
                -not $seen.Contains([int]$_.ProcessId)
        }
    )
    $frontier = @()
    foreach ($child in $children) {
        $childId = [int]$child.ProcessId
        if ($seen.Add($childId)) {
            $descendants.Add($childId)
            $frontier += $childId
        }
    }
}
for ($index = $descendants.Count - 1; $index -ge 0; $index--) {
    Stop-Process -Id $descendants[$index] -Force -ErrorAction SilentlyContinue
}
foreach ($process in $ollamaProcesses) {
    Stop-Process -Id ([int]$process.ProcessId) -Force -ErrorAction SilentlyContinue
}
for ($attempt = 0; $attempt -lt 50; $attempt++) {
    $remaining = @(
        Get-CimInstance Win32_Process | Where-Object {
            $_.Name -match '(?i)^ollama(?:[ _-].*)?\.exe$' -or
                $_.ExecutablePath -match '(?i)\\ollama(?:[ _-].*)?\.exe$'
        }
    )
    if ($remaining.Count -eq 0) {
        break
    }
    Start-Sleep -Milliseconds 100
}
if ($remaining.Count -gt 0) {
    Write-Error "Quedaron procesos de Ollama activos: $($remaining.ProcessId -join ', ')"
    exit 1
}
Write-Output 'STOPPED'
"""
    resultado = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            script,
        ],
        capture_output=True,
        text=True,
        timeout=10,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=False,
    )
    if resultado.returncode != 0:
        detalle = (resultado.stderr or resultado.stdout).strip()
        raise RuntimeError(
            "No se pudieron cerrar todos los procesos de Ollama: "
            f"{detalle or 'PowerShell devolvió un error'}"
        )


def _terminar_proceso(proceso: subprocess.Popen) -> None:
    proceso.terminate()
    try:
        proceso.wait(timeout=5)
    except subprocess.TimeoutExpired:
        log_process(
            "ollama.server", "El proceso no respondió; forzando cierre", status="WARN"
        )
        proceso.kill()
        proceso.wait()
