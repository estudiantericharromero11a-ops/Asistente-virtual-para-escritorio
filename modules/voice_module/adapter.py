from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable
from dataclasses import replace

from core.contracts import ModuleRequest, ModuleResponse
from core.process_log import log_process
from .biometric import IdentityResult, SpeakerIdentityService
from .audio_filter import (
    human_speech_detected,
    is_playback_echo,
    resolve_physical_input_devices,
)
from .parser import (
    VoiceCommand,
    normalize_voice_text,
    parse_voice_command,
    strip_wake_word,
)
from .settings import (
    VOICE_ENROLLMENT_PHRASES,
    VoiceSettings,
    load_voice_settings,
    save_voice_settings,
)

class VoiceModule:
    module_id = "voz"

    def __init__(
        self,
        utterance_callback: Callable[[str], None] | None = None,
        status_callback: Callable[[dict[str, object]], None] | None = None,
        command_callback: Callable[[VoiceCommand, str], None] | None = None,
        music_state_provider: Callable[[], dict[str, object]] | None = None,
        biometric_service: SpeakerIdentityService | None = None,
    ) -> None:
        self._utterance_callback = utterance_callback
        self._status_callback = status_callback
        self._command_callback = command_callback
        self._music_state_provider = music_state_provider
        self._biometric_service = biometric_service or SpeakerIdentityService()
        self._settings = load_voice_settings()
        self._stop_event = threading.Event()
        self._worker: threading.Thread | None = None
        self._enrollment_worker: threading.Thread | None = None
        self._enrollment_stop_event = threading.Event()
        self._last_utterance: tuple[str, float] | None = None
        self._confirm_deadline: float = 0.0

    def start(self) -> None:
        if not self._settings.listening:
            return
        self._stop_event.clear()
        self._worker = threading.Thread(
            target=self._listen_loop,
            name="thania-voice-input",
            daemon=True,
        )
        self._worker.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._enrollment_stop_event.set()
        worker = self._worker
        if worker is not None and worker.is_alive():
            worker.join(timeout=1)
        self._worker = None
        enrollment_worker = self._enrollment_worker
        if enrollment_worker is not None and enrollment_worker.is_alive():
            enrollment_worker.join(timeout=1)
        self._enrollment_worker = None

    def set_settings(self, settings: VoiceSettings) -> None:
        previous = self._settings
        worker_running = self._worker is not None and self._worker.is_alive()
        self._settings = settings
        save_voice_settings(settings)
        input_changed = (
            previous.microphone != settings.microphone
            or previous.language != settings.language
            or previous.monitor_enabled != settings.monitor_enabled
            or previous.biometric_enabled != settings.biometric_enabled
            or previous.biometric_threshold != settings.biometric_threshold
        )
        if settings.listening and worker_running and input_changed:
            self.stop()
            self.start()
        elif settings.listening and not worker_running:
            self.start()
        elif not settings.listening:
            self.stop()
            self._publish_status("paused", 0)

    def _publish_status(
        self,
        state: str,
        level: float,
        message: str = "",
    ) -> None:
        if self._status_callback is not None:
            self._status_callback({
                "state": state,
                "level": max(0.0, min(1.0, float(level))),
                "message": message,
            })

    def is_busy(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    def _listen_loop(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as error:
            self._publish_status(
                "no_microphone",
                0,
                f"Escucha no disponible: {error}",
            )
            log_process(
                "voice.adapter",
                f"Escucha no disponible: faltan dependencias ({error})",
                status="WARN",
            )
            return

        try:
            self._publish_status(
                "loading",
                0,
                "Cargando el modelo de voz local...",
            )
            recognizer = self._create_recognizer()
        except Exception as error:
            self._publish_status("error", 0, str(error))
            log_process(
                "voice.adapter",
                f"No se pudo cargar el reconocedor: {error}",
                status="WARN",
            )
            return

        selected = self._settings.microphones or (self._settings.microphone,)
        if not selected:
            selected = ("default",)

        from collections import deque

        frames: list[object] = []
        preroll: deque[object] = deque(maxlen=15)
        silence_chunks = 0
        active = False
        noise_samples: list[float] = []
        noise_floor = 0.012
        monitor_stream = None
        monitor_error_logged = False
        try:
            resolved_devices = resolve_physical_input_devices(sd, selected)
            streams = [
                sd.InputStream(
                    device=device,
                    samplerate=16000,
                    channels=1,
                    dtype="int16",
                    blocksize=1600,
                )
                for device in resolved_devices
            ]
            for stream in streams:
                stream.start()
            if self._settings.monitor_enabled:
                try:
                    monitor_stream = sd.OutputStream(
                        samplerate=16000,
                        channels=1,
                        dtype="float32",
                        blocksize=1600,
                    )
                    monitor_stream.start()
                except Exception as error:
                    monitor_stream = None
                    monitor_error_logged = True
                    log_process(
                        "voice.monitor",
                        f"No se pudo iniciar la monitorización: {error}",
                        status="WARN",
                    )
            try:
                self._publish_status(
                    "listening",
                    0,
                    "Escuchando; dime «Thania».",
                )
                while not self._stop_event.is_set():
                    audio_parts = []
                    for stream in streams:
                        data, overflow = stream.read(1600)
                        if not overflow:
                            audio_parts.append(
                                np.asarray(data, dtype=np.float32).reshape(-1) / 32768.0
                            )
                    if not audio_parts:
                        continue
                    audio = np.max(
                        np.stack(
                            [
                                np.pad(part, (0, max(0, 1600 - len(part))))[:1600]
                                for part in audio_parts
                            ]
                        ),
                        axis=0,
                    )
                    if monitor_stream is not None:
                        try:
                            gain = self._settings.monitor_volume / 100.0
                            monitor_stream.write(
                                np.clip(
                                    audio * gain,
                                    -1.0,
                                    1.0,
                                ).reshape(-1, 1)
                            )
                        except Exception as error:
                            if not monitor_error_logged:
                                monitor_error_logged = True
                                log_process(
                                    "voice.monitor",
                                    f"No se pudo enviar audio al monitor: {error}",
                                    status="WARN",
                                )
                    preroll.append(audio.copy())
                    rms = float(np.sqrt(np.mean(audio * audio)))
                    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
                    level = min(1.0, max(rms * 8.0, peak))
                    self._publish_status("listening", level)
                    if len(noise_samples) < 40:
                        noise_samples.append(rms)
                        noise_floor = float(np.median(noise_samples))
                        continue
                    threshold = max(0.002, min(0.025, noise_floor * 1.5))
                    if rms > threshold or peak > max(0.004, threshold * 2.5):
                        active = True
                        silence_chunks = 0
                        if not frames:
                            frames.extend(chunk.copy() for chunk in preroll)
                        frames.append(audio.copy())
                    elif active:
                        silence_chunks += 1
                        frames.append(audio.copy())
                        if silence_chunks >= 8:
                            self._publish_status(
                                "processing",
                                level,
                                "Procesando la orden...",
                            )
                            self._recognize_frames(recognizer, frames)
                            frames = []
                            active = False
                            silence_chunks = 0
            finally:
                for stream in streams:
                    stream.stop()
                    stream.close()
                if monitor_stream is not None:
                    monitor_stream.stop()
                    monitor_stream.close()
        except Exception as error:
            self._publish_status("no_microphone", 0, str(error))
            log_process(
                "voice.adapter",
                f"El micrófono no está disponible: {error}",
                status="ERROR",
            )

    def _create_recognizer(self) -> object:
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise RuntimeError(
                "Instala faster-whisper y ctranslate2 para reconocimiento local."
            ) from error

        language = (
            None
            if self._settings.language in {"auto", "es-en"}
            else self._settings.language
        )
        return WhisperModel(
            "tiny",
            device="cpu",
            compute_type="int8",
            download_root=None,
        ), language

    def _recognize_frames(self, recognizer: object, frames: list[object]) -> None:
        try:
            import numpy as np

            model, language = recognizer
            audio = np.concatenate(frames)
            if self._settings.noise_suppression:
                audio = self._suppress_noise(audio)
            peak = float(np.max(np.abs(audio))) if audio.size else 0.0
            if peak <= 0.0001:
                return
            audio = np.clip(audio / peak, -1.0, 1.0)
            state = self._music_state()
            active_music = (
                state.get("active") is True
                and state.get("paused") is not True
            )
            vad_threshold = self._settings.vad_threshold
            if active_music:
                vad_threshold = min(0.95, vad_threshold + 0.15)
            if not human_speech_detected(
                audio,
                threshold=vad_threshold,
                min_speech_duration_ms=self._settings.vad_min_speech_ms,
            ):
                log_process(
                    "voice.vad",
                    "Segmento descartado por no-voz/VAD.",
                    status="WARN",
                )
                self._publish_status(
                    "listening",
                    0,
                    "Escuchando; dime «Thania».",
                )
                return
            identity = self._identify_audio(audio)
            segments, info = model.transcribe(
                audio,
                language=language,
                vad_filter=False,
                beam_size=5,
                best_of=5,
                temperature=0.0,
                initial_prompt=(
                    "Thania, Thania, Thania. Spanish and English commands: "
                    "volumen, volume, "
                    "pausa, pause, reanuda, resume, siguiente, next, anterior, "
                    "previous, abre, open, cierra, close, ajustes de música, "
                    "music settings, cola de canciones, music queue. "
                    "English song titles: Too Sweet, Blinding Lights, "
                    "I Can't Handle Change, Shape of You, Bohemian Rhapsody."
                ),
            )
            text = " ".join(segment.text.strip() for segment in segments).strip()
            if not text:
                self._publish_status("listening", 0, "Escuchando; dime «Thania».")
                return
            self._handle_transcription(text, identity)
        except Exception as error:
            log_process(
                "voice.recognition",
                f"No se pudo reconocer la frase: {error}",
                status="ERROR",
            )

    def _suppress_noise(self, audio: object) -> object:
        """Aplica resta espectral ligera para reducir ruido estacionario."""
        try:
            import numpy as np

            samples = np.asarray(audio, dtype=np.float32).reshape(-1)
            if samples.size < 1024:
                return samples
            frame_size = 512
            hop = 256
            frame_spectra = []
            frame_rms = []
            for start in range(0, samples.size - frame_size + 1, hop):
                frame = samples[start:start + frame_size]
                frame_rms.append(float(np.sqrt(np.mean(frame * frame))))
                frame_spectra.append(
                    np.abs(np.fft.rfft(frame))
                )
            if not frame_spectra:
                return samples
            frame_count = min(
                max(4, len(frame_spectra) // 4),
                64,
            )
            quiet_indices = np.argsort(frame_rms)[:frame_count]
            noise_spectrum = np.median(
                np.stack(
                    [
                        frame_spectra[index]
                        for index in quiet_indices
                    ]
                ),
                axis=0,
            )
            strength = self._settings.noise_strength / 100.0
            alpha = 0.25 + (1.75 * strength)
            floor = 0.08 + (0.12 * (1.0 - strength))

            window = np.hanning(frame_size).astype(np.float32)
            output = np.zeros(samples.size + frame_size, dtype=np.float32)
            weight = np.zeros(samples.size + frame_size, dtype=np.float32)
            for start in range(0, samples.size - frame_size + 1, hop):
                frame = samples[start:start + frame_size] * window
                spectrum = np.fft.rfft(frame)
                magnitude = np.abs(spectrum)
                phase = np.angle(spectrum)
                cleaned = np.maximum(
                    magnitude - alpha * noise_spectrum,
                    floor * magnitude,
                )
                cleaned_frame = np.fft.irfft(cleaned * np.exp(1j * phase), frame_size)
                output[start:start + frame_size] += cleaned_frame * window
                weight[start:start + frame_size] += window * window
            if np.any(weight > 1e-6):
                output = output[:samples.size]
                weight = weight[:samples.size]
                output = np.divide(
                    output,
                    weight,
                    out=np.zeros_like(output),
                    where=weight > 1e-6,
                )
                return output.astype(np.float32)
            return samples
        except Exception as error:
            log_process(
                "voice.noise_suppression",
                f"No se pudo aplicar la supresión: {error}",
                status="WARN",
            )
            return audio

    def _handle_transcription(
        self,
        text: str,
        identity: IdentityResult | None = None,
    ) -> None:
        remainder = strip_wake_word(text, aliases=self._settings.aliases)
        if remainder is None:
            if not self._is_explicit_control(text):
                self._publish_status(
                    "no_activation",
                    0,
                    "No se detectó el nombre de activación.",
                )
                log_process(
                    "voice.activation",
                    f"Frase ignorada por no comenzar con Thania: '{text}'",
                    status="WARN",
                )
                return
            remainder = text
        explicit_control = self._is_explicit_control(text)
        state = self._music_state()
        if (
            not explicit_control
            and is_playback_echo(text, state)
        ):
            log_process(
                "voice.echo",
                "Transcripción descartada por eco de reproducción.",
                status="WARN",
            )
            self._publish_status(
                "listening",
                0,
                "Escuchando; dime «Thania».",
            )
            return
        log_process(
            "voice.recognition",
            f"Transcripción='{text}'",
            status="OK",
        )
        if not remainder:
            log_process(
                "voice.activation",
                f"Nombre detectado sin orden: '{text}'",
                status="WARN",
            )
            if self._command_callback is not None:
                self._command_callback(
                    VoiceCommand(
                        "clarification",
                        clarification="Dime qué quieres hacer.",
                        confidence=0.40,
                    ),
                    "",
                )
            return
        command = parse_voice_command(remainder)
        if self._settings.biometric_enabled:
            if identity is None:
                identity = IdentityResult(
                    None,
                    "",
                    "unknown",
                    0,
                    "Sin identidad biométrica.",
                    "unknown",
                )
            if not identity.recognized:
                log_process(
                    "voice.identity",
                    "Orden descartada: solo se aceptan voces registradas.",
                    status="WARN",
                )
                self._publish_status(
                    "no_identity",
                    0,
                    "Solo se aceptan voces registradas.",
                )
                return
            action = command.action or "general"
            if (
                identity.recognized
                and not self._biometric_service.authorize(
                    identity,
                    action,
                )
            ):
                log_process(
                    "voice.identity",
                    f"Permiso denegado para '{action}'.",
                    status="WARN",
                )
                self._publish_status(
                    "permission_denied",
                    0,
                    "No tienes permiso para esa acción.",
                )
                return
        now = time.monotonic()
        key = normalize_voice_text(remainder)
        if self._last_utterance is not None:
            previous, timestamp = self._last_utterance
            if previous == key and now - timestamp < 1.5:
                log_process(
                    "voice.antirepeat",
                    "Orden repetida ignorada.",
                    status="WARN",
                )
                return
        self._last_utterance = (key, now)
        if self._confirm_deadline > now and key in {"si", "sí", "yes", "no"}:
            self._confirm_deadline = 0.0
            if self._utterance_callback is not None:
                self._utterance_callback(
                    "sí" if key in {"si", "sí", "yes"} else "no"
                )
            return
        if command.kind in {"order", "clarification"}:
            log_process(
                "voice.command",
                f"Clase={command.kind}; acción={command.action or 'aclarar'}; "
                f"confianza={command.confidence:.2f}",
                status="OK",
            )
            if self._command_callback is not None:
                self._command_callback(command, remainder)
                return
        if self._utterance_callback is not None:
            self._utterance_callback(remainder)

    def _is_explicit_control(self, text: str) -> bool:
        remainder = strip_wake_word(text, aliases=self._settings.aliases)
        control_text = text if remainder is None else remainder
        command = parse_voice_command(control_text)
        return command.action in {"pause", "stop", "next", "previous"}

    def _music_state(self) -> dict[str, object]:
        if self._music_state_provider is None:
            return {}
        try:
            state = self._music_state_provider()
        except Exception as error:
            log_process(
                "voice.echo",
                f"No se pudo consultar el reproductor: {error}",
                status="ERROR",
            )
            return {}
        return state if isinstance(state, dict) else {}

    def _identify_audio(self, audio: object) -> IdentityResult:
        if not self._settings.biometric_enabled:
            return IdentityResult(
                None,
                "",
                "unknown",
                0,
                "Identificación biométrica desactivada.",
                "unknown",
            )
        try:
            return self._biometric_service.identify(
                audio,
                threshold=self._settings.biometric_threshold,
            )
        except Exception as error:
            log_process(
                "voice.identity",
                f"No se pudo identificar al hablante: {error}",
                status="ERROR",
            )
            return IdentityResult(
                None,
                "",
                "unknown",
                0,
                "Identificación no disponible.",
                "unknown",
            )

    def handle(self, request: ModuleRequest, emit: object) -> ModuleResponse:
        if request.action == "get_settings":
            return ModuleResponse({
                "settings": {
                    "microphone": self._settings.microphone,
                    "listening": self._settings.listening,
                    "tts": self._settings.tts,
                    "language": self._settings.language,
                    "aliases": list(self._settings.aliases),
                    "microphones": list(self._settings.microphones),
                    "noise_suppression": self._settings.noise_suppression,
                    "noise_strength": self._settings.noise_strength,
                    "monitor_enabled": self._settings.monitor_enabled,
                    "monitor_volume": self._settings.monitor_volume,
                    "vad_threshold": self._settings.vad_threshold,
                    "vad_min_speech_ms": self._settings.vad_min_speech_ms,
                    "biometric_enabled": self._settings.biometric_enabled,
                    "biometric_threshold": self._settings.biometric_threshold,
                    "allow_unknown_conversation": (
                        self._settings.allow_unknown_conversation
                    ),
                }
            })
        if request.action == "set_settings":
            settings_value = request.payload.get("settings")
            if not isinstance(settings_value, dict):
                raise TypeError("Los ajustes de voz deben ser un objeto")
            settings = VoiceSettings(
                microphone=settings_value.get("microphone", "default"),
                listening=settings_value.get("listening", False),
                tts=settings_value.get("tts", False),
                language=str(settings_value.get("language", "es")),
                noise_suppression=bool(
                    settings_value.get("noise_suppression", True)
                ),
                noise_strength=int(
                    settings_value.get("noise_strength", 70)
                ),
                monitor_enabled=bool(
                    settings_value.get("monitor_enabled", False)
                ),
                monitor_volume=int(
                    settings_value.get("monitor_volume", 70)
                ),
                vad_threshold=float(
                    settings_value.get("vad_threshold", 0.35)
                ),
                vad_min_speech_ms=int(
                    settings_value.get("vad_min_speech_ms", 180)
                ),
                biometric_enabled=bool(
                    settings_value.get("biometric_enabled", False)
                ),
                biometric_threshold=float(
                    settings_value.get("biometric_threshold", 0.85)
                ),
                allow_unknown_conversation=bool(
                    settings_value.get("allow_unknown_conversation", False)
                ),
                aliases=tuple(
                    alias
                    for alias in settings_value.get("aliases", ("Thania",))
                    if isinstance(alias, str)
                ),
                microphones=tuple(
                    device
                    for device in settings_value.get(
                        "microphones",
                        (settings_value.get("microphone", "default"),),
                    )
                    if isinstance(device, str)
                ),
            )
            if not isinstance(settings.listening, bool) or not isinstance(settings.tts, bool):
                raise TypeError("Los interruptores de voz deben ser booleanos")
            self.set_settings(settings)
            return ModuleResponse({"handled": True})
        if request.action == "biometric_status":
            return ModuleResponse({
                "profiles": self._biometric_service.list_profiles(),
                "enabled": self._settings.biometric_enabled,
                "threshold": self._settings.biometric_threshold,
            })
        if request.action == "biometric_enroll_owner":
            samples = request.payload.get("samples")
            if not isinstance(samples, (list, tuple)):
                self._start_enrollment(
                    role="owner",
                    name=str(request.payload.get("name", "")),
                    consent=request.payload.get("consent") is True,
                    admin_pin=str(request.payload.get("admin_pin", "")),
                )
                return ModuleResponse({"handled": True, "async": True})
            result = self._biometric_service.enroll_owner(
                name=str(request.payload.get("name", "")),
                samples=self._payload_samples(request.payload),
                consent=request.payload.get("consent") is True,
                admin_pin=str(request.payload.get("admin_pin", "")),
            )
            return ModuleResponse({
                "handled": True,
                "profile": result.profile.public(),
                "consistency": result.consistency,
            })
        if request.action == "biometric_enroll_authorized":
            samples = request.payload.get("samples")
            if not isinstance(samples, (list, tuple)):
                self._start_enrollment(
                    role="authorized",
                    name=str(request.payload.get("name", "")),
                    owner_pin=str(request.payload.get("owner_pin", "")),
                )
                return ModuleResponse({"handled": True, "async": True})
            result = self._biometric_service.enroll_authorized(
                name=str(request.payload.get("name", "")),
                samples=self._payload_samples(request.payload),
                owner_pin=str(request.payload.get("owner_pin", "")),
                permissions=request.payload.get("permissions"),
            )
            return ModuleResponse({
                "handled": True,
                "profile": result.profile.public(),
                "consistency": result.consistency,
            })
        if request.action == "biometric_set_permissions":
            permissions = request.payload.get("permissions")
            if not isinstance(permissions, dict):
                raise TypeError("Los permisos deben ser un objeto.")
            self._biometric_service.set_permissions(
                profile_id=str(request.payload.get("profile_id", "")),
                permissions=permissions,
                owner_pin=str(request.payload.get("owner_pin", "")),
            )
            return ModuleResponse({"handled": True})
        if request.action == "biometric_update":
            result = self._biometric_service.update_profile(
                profile_id=str(request.payload.get("profile_id", "")),
                samples=self._payload_samples(request.payload),
                owner_pin=str(request.payload.get("owner_pin", "")),
            )
            return ModuleResponse({
                "handled": True,
                "profile": result.profile.public(),
                "consistency": result.consistency,
            })
        if request.action == "biometric_suspend":
            self._biometric_service.suspend(
                profile_id=str(request.payload.get("profile_id", "")),
                suspended=request.payload.get("suspended") is True,
                owner_pin=str(request.payload.get("owner_pin", "")),
            )
            return ModuleResponse({"handled": True})
        if request.action == "biometric_delete":
            self._biometric_service.delete_profile(
                profile_id=str(request.payload.get("profile_id", "")),
                owner_pin=str(request.payload.get("owner_pin", "")),
            )
            return ModuleResponse({"handled": True})
        if request.action == "biometric_identify":
            audio = self._payload_audio(request.payload)
            identity = self._biometric_service.identify(
                audio,
                threshold=self._settings.biometric_threshold,
            )
            return ModuleResponse({
                "handled": True,
                "identity": {
                    "profile_id": identity.profile_id,
                    "name": identity.name,
                    "role": identity.role,
                    "confidence": identity.confidence,
                    "reason": identity.reason,
                    "pad_status": identity.pad_status,
                },
            })
        if request.action == "biometric_verify":
            audio = self._payload_audio(request.payload)
            identity = self._biometric_service.verify(
                str(request.payload.get("profile_id", "")),
                audio,
                threshold=self._settings.biometric_threshold,
            )
            return ModuleResponse({
                "handled": True,
                "identity": {
                    "profile_id": identity.profile_id,
                    "name": identity.name,
                    "role": identity.role,
                    "confidence": identity.confidence,
                    "reason": identity.reason,
                    "pad_status": identity.pad_status,
                },
            })
        if request.action == "process_text":
            text = request.payload.get("text")
            if not isinstance(text, str):
                raise TypeError("El texto de voz debe ser texto")
            remainder = strip_wake_word(text, aliases=self._settings.aliases)
            if remainder is None:
                return ModuleResponse({"handled": False})
            self._handle_transcription(text)
            return ModuleResponse({"handled": True, "text": remainder})
        if request.action == "mark_confirmation":
            seconds = request.payload.get("seconds", 15)
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
                raise TypeError("El tiempo de confirmación debe ser numérico")
            self._confirm_deadline = time.monotonic() + float(seconds)
            return ModuleResponse({"handled": True})
        if request.action == "test_microphone":
            worker = threading.Thread(
                target=self._test_microphone,
                name="thania-voice-microphone-test",
                daemon=True,
            )
            worker.start()
            return ModuleResponse({"handled": True})
        raise ValueError(f"Acción de voz no soportada: {request.action}")

    def _payload_audio(self, payload: dict[str, object]) -> object:
        audio = payload.get("audio")
        if not isinstance(audio, (list, tuple)):
            raise TypeError("El audio biométrico debe ser una lista.")
        return audio

    def _payload_samples(self, payload: dict[str, object]) -> list[object]:
        samples = payload.get("samples")
        if not isinstance(samples, (list, tuple)):
            raise TypeError("Las muestras biométricas deben ser una lista.")
        return list(samples)

    def _start_enrollment(
        self,
        *,
        role: str,
        name: str,
        consent: bool = False,
        admin_pin: str = "",
        owner_pin: str = "",
    ) -> None:
        if self._enrollment_worker is not None and self._enrollment_worker.is_alive():
            raise RuntimeError("Ya hay un registro biométrico en curso.")
        self._enrollment_stop_event.clear()
        self._enrollment_worker = threading.Thread(
            target=self._enrollment_loop,
            args=(role, name, consent, admin_pin, owner_pin),
            name="thania-voice-enrollment",
            daemon=True,
        )
        self._enrollment_worker.start()

    def _enrollment_loop(
        self,
        role: str,
        name: str,
        consent: bool,
        admin_pin: str,
        owner_pin: str,
    ) -> None:
        try:
            import numpy as np
            import sounddevice as sd

            selected = self._settings.microphones or (
                self._settings.microphone,
            )
            resolved = resolve_physical_input_devices(sd, selected)
            stream = sd.InputStream(
                device=resolved[0],
                samplerate=16000,
                channels=1,
                dtype="int16",
                blocksize=1600,
            )
            stream.start()
            samples: list[np.ndarray] = []
            try:
                for index, phrase in enumerate(
                    VOICE_ENROLLMENT_PHRASES,
                    start=1,
                ):
                    if self._enrollment_stop_event.is_set():
                        return
                    self._publish_status(
                        "enrollment",
                        0,
                        (
                            f"Muestra {index}/{len(VOICE_ENROLLMENT_PHRASES)}: "
                            f"{phrase}"
                        ),
                    )
                    time.sleep(1.0)
                    chunks = []
                    for _ in range(30):
                        if self._enrollment_stop_event.is_set():
                            return
                        data, overflow = stream.read(1600)
                        if not overflow:
                            chunks.append(
                                np.asarray(data, dtype=np.float32).reshape(-1)
                                / 32768.0
                            )
                    samples.append(np.concatenate(chunks))
            finally:
                stream.stop()
                stream.close()
            if role == "owner":
                result = self._biometric_service.enroll_owner(
                    name=name,
                    samples=samples,
                    consent=consent,
                    admin_pin=admin_pin,
                )
            else:
                result = self._biometric_service.enroll_authorized(
                    name=name,
                    samples=samples,
                    owner_pin=owner_pin,
                )
            self._publish_status(
                "biometric_enrolled",
                1,
                f"Perfil biométrico creado: {result.profile.name}.",
            )
            log_process(
                "voice.biometric",
                f"Perfil biométrico registrado: {result.profile.name}",
                status="OK",
            )
        except Exception as error:
            self._publish_status("error", 0, str(error))
            log_process(
                "voice.biometric",
                f"No se pudo registrar el perfil: {error}",
                status="ERROR",
            )

    def _test_microphone(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as error:
            self._publish_status("no_microphone", 0, str(error))
            return

        selected = self._settings.microphones or (self._settings.microphone,)

        try:
            resolved_devices = resolve_physical_input_devices(sd, selected)
            input_streams = [
                sd.InputStream(
                    device=device,
                    samplerate=16000,
                    channels=1,
                    dtype="float32",
                    blocksize=1600,
                )
                for device in resolved_devices
            ]
            output_stream = None
            if self._settings.monitor_enabled:
                output_stream = sd.OutputStream(
                    samplerate=16000,
                    channels=1,
                    dtype="float32",
                    blocksize=1600,
                )
            for stream in input_streams:
                stream.start()
            if output_stream is not None:
                output_stream.start()
            try:
                self._publish_status(
                    "testing",
                    0,
                    "Prueba del micrófono: habla ahora.",
                )
                for _ in range(38):
                    parts = []
                    for stream in input_streams:
                        data, overflow = stream.read(1600)
                        if overflow:
                            continue
                        parts.append(
                            np.asarray(data, dtype=np.float32).reshape(-1)
                        )
                    if not parts:
                        continue
                    audio = np.max(
                        np.stack([
                            np.pad(part, (0, max(0, 1600 - len(part))))[:1600]
                            for part in parts
                        ]),
                        axis=0,
                    )
                    if output_stream is not None:
                        gain = self._settings.monitor_volume / 100.0
                        output_stream.write(
                            np.clip(audio * gain, -1.0, 1.0).reshape(-1, 1)
                        )
                    rms = float(np.sqrt(np.mean(audio * audio)))
                    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
                    level = min(1.0, max(rms * 8.0, peak))
                    if peak > 0.94:
                        message = "La entrada está saturada."
                    elif peak < 0.01:
                        message = "Señal demasiado baja."
                    else:
                        message = "Entrada de audio detectada."
                    self._publish_status("testing", level, message)
            finally:
                for stream in input_streams:
                    stream.stop()
                    stream.close()
                if output_stream is not None:
                    output_stream.stop()
                    output_stream.close()
            self._publish_status("paused", 0, "Prueba finalizada.")
        except Exception as error:
            self._publish_status("no_microphone", 0, str(error))
