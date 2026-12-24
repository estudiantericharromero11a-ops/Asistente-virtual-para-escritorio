"""Servicio local de identificación y autorización por voz."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from .biometric_store import (
    BiometricProfile,
    BiometricStore,
    default_biometric_paths,
    default_speaker_model_path,
)
from .permissions import (
    authorize_action,
    hash_pin,
    permissions_for_role,
    verify_pin,
)
from .speaker_backend import SpeakerEmbeddingBackend, SpeechBrainECAPABackend


@dataclass(frozen=True)
class AudioQuality:
    duration_seconds: float
    rms: float
    peak: float
    clipping_ratio: float
    silence_ratio: float
    quality_score: float
    acceptable: bool
    issues: tuple[str, ...]

    def public(self) -> dict[str, object]:
        return {
            "duration_seconds": self.duration_seconds,
            "rms": self.rms,
            "peak": self.peak,
            "clipping_ratio": self.clipping_ratio,
            "silence_ratio": self.silence_ratio,
            "quality_score": self.quality_score,
            "acceptable": self.acceptable,
            "issues": list(self.issues),
        }


@dataclass(frozen=True)
class IdentityResult:
    profile_id: str | None
    name: str
    role: str
    confidence: float
    reason: str
    pad_status: str

    @property
    def recognized(self) -> bool:
        return self.profile_id is not None


@dataclass(frozen=True)
class EnrollmentResult:
    profile: BiometricProfile
    quality: AudioQuality
    consistency: float


def analyze_audio_quality(
    audio: Sequence[float],
    *,
    sample_rate: int = 16000,
) -> AudioQuality:
    values = np.asarray(audio, dtype=np.float32).reshape(-1)
    if values.size == 0:
        return AudioQuality(0, 0, 0, 0, 1, 0, False, ("audio vacío",))
    duration = values.size / sample_rate
    rms = float(np.sqrt(np.mean(values * values)))
    peak = float(np.max(np.abs(values)))
    clipping_ratio = float(np.mean(np.abs(values) >= 0.98))
    silence_ratio = float(np.mean(np.abs(values) < 0.006))
    issues: list[str] = []
    if duration < 1.0:
        issues.append("muestra demasiado corta")
    if rms < 0.008:
        issues.append("señal demasiado baja")
    if peak > 0.98:
        issues.append("saturación del micrófono")
    if clipping_ratio > 0.01:
        issues.append("recorte excesivo")
    if silence_ratio > 0.75:
        issues.append("demasiado silencio")
    score = max(
        0.0,
        min(
            1.0,
            0.35 * min(duration / 2.0, 1.0)
            + 0.25 * min(rms / 0.025, 1.0)
            + 0.25 * (1.0 - min(clipping_ratio / 0.05, 1.0))
            + 0.15 * (1.0 - min(silence_ratio, 1.0)),
        ),
    )
    return AudioQuality(
        duration_seconds=duration,
        rms=rms,
        peak=peak,
        clipping_ratio=clipping_ratio,
        silence_ratio=silence_ratio,
        quality_score=score,
        acceptable=not issues and score >= 0.45,
        issues=tuple(issues),
    )


def presentation_attack_check(audio: Sequence[float]) -> tuple[str, float]:
    values = np.asarray(audio, dtype=np.float32).reshape(-1)
    if values.size < 1600:
        return "unknown", 0.0
    clipped = float(np.mean(np.abs(values) >= 0.98))
    if clipped > 0.08:
        return "suspect", 0.85
    centered = values - float(np.mean(values))
    spectrum = np.abs(np.fft.rfft(centered))
    if spectrum.size < 2:
        return "unknown", 0.0
    flatness = float(
        np.exp(np.mean(np.log(spectrum + 1e-12)))
        / (np.mean(spectrum) + 1e-12)
    )
    if flatness > 0.55:
        return "suspect", 0.70
    return "unknown", 0.30


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    a = np.asarray(left, dtype=np.float32)
    b = np.asarray(right, dtype=np.float32)
    if a.size != b.size or a.size == 0:
        return -1.0
    denominator = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denominator <= 0:
        return -1.0
    return float(np.dot(a, b) / denominator)


def _normalized_embedding(values: Sequence[float]) -> tuple[float, ...]:
    vector = np.asarray(values, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if norm <= 0:
        raise RuntimeError("El modelo no produjo un embedding válido.")
    return tuple((vector / norm).tolist())


def calculate_speaker_metrics(
    genuine_scores: Sequence[float],
    impostor_scores: Sequence[float],
) -> dict[str, float]:
    """Calcula FAR, FRR y EER con umbrales reales de prueba."""
    genuine = np.asarray(genuine_scores, dtype=np.float32)
    impostor = np.asarray(impostor_scores, dtype=np.float32)
    if genuine.size == 0 or impostor.size == 0:
        raise ValueError("Se requieren puntuaciones genuinas y falsas.")
    thresholds = np.unique(
        np.concatenate((genuine, impostor))
    )
    far_values = []
    frr_values = []
    for threshold in thresholds:
        far_values.append(float(np.mean(impostor >= threshold)))
        frr_values.append(float(np.mean(genuine < threshold)))
    far_array = np.asarray(far_values)
    frr_array = np.asarray(frr_values)
    eer_index = int(np.argmin(np.abs(far_array - frr_array)))
    return {
        "far": float(far_array[eer_index]),
        "frr": float(frr_array[eer_index]),
        "eer": float(
            (far_array[eer_index] + frr_array[eer_index]) / 2.0
        ),
        "threshold": float(thresholds[eer_index]),
    }


class SpeakerIdentityService:
    def __init__(
        self,
        *,
        backend: SpeakerEmbeddingBackend | None = None,
        store: BiometricStore | None = None,
        threshold: float = 0.85,
        min_margin: float = 0.05,
    ) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError("El umbral biométrico debe estar entre 0 y 1.")
        if not 0.0 <= min_margin <= 1.0:
            raise ValueError("El margen biométrico debe estar entre 0 y 1.")
        self._threshold = threshold
        self._min_margin = min_margin
        self._backend = backend or SpeechBrainECAPABackend(
            savedir=default_speaker_model_path()
        )
        database_path, key_path = default_biometric_paths()
        self._store = store or BiometricStore(
            database_path=database_path,
            key_path=key_path,
        )
        self._lock = threading.RLock()
        self._store.open()

    def close(self) -> None:
        self._store.close()

    def list_profiles(self) -> list[dict[str, object]]:
        return self._store.list_profiles()

    def _embedding(self, audio: Sequence[float]) -> tuple[float, ...]:
        return _normalized_embedding(self._backend.embed(audio))

    def _quality(self, audio: Sequence[float]) -> AudioQuality:
        return analyze_audio_quality(audio)

    def enroll_owner(
        self,
        *,
        name: str,
        samples: Sequence[Sequence[float]],
        consent: bool,
        admin_pin: str,
    ) -> EnrollmentResult:
        if not consent:
            raise PermissionError("Se requiere consentimiento explícito.")
        if any(
            profile["role"] == "owner"
            for profile in self._store.list_profiles()
        ):
            raise PermissionError("Ya existe un propietario registrado.")
        return self._enroll(
            name=name,
            role="owner",
            samples=samples,
            consent=True,
            pin=admin_pin,
        )

    def enroll_authorized(
        self,
        *,
        name: str,
        samples: Sequence[Sequence[float]],
        owner_pin: str,
        permissions: dict[str, bool] | None = None,
    ) -> EnrollmentResult:
        owner = next(
            (
                profile
                for profile in self._store.list_profiles()
                if profile["role"] == "owner"
            ),
            None,
        )
        if owner is None:
            raise PermissionError("Primero registra al propietario.")
        owner_profile = self._store.get_profile(owner["profile_id"])
        if owner_profile is None or not verify_pin(owner_pin, owner_profile.pin_hash):
            raise PermissionError("El PIN del propietario no es válido.")
        result = self._enroll(
            name=name,
            role="authorized",
            samples=samples,
            consent=True,
            pin=None,
        )
        if permissions is not None:
            profile = result.profile
            profile = BiometricProfile(
                **{
                    **profile.__dict__,
                    "permissions": {
                        key: bool(value)
                        for key, value in permissions.items()
                    },
                }
            )
            self._store.save_profile(profile)
            return EnrollmentResult(
                profile=profile,
                quality=result.quality,
                consistency=result.consistency,
            )
        return result

    def _enroll(
        self,
        *,
        name: str,
        role: str,
        samples: Sequence[Sequence[float]],
        consent: bool,
        pin: str | None,
    ) -> EnrollmentResult:
        cleaned_name = " ".join(name.strip().split())
        if not cleaned_name:
            raise ValueError("El nombre del perfil es obligatorio.")
        if len(samples) < 3:
            raise ValueError("Se requieren al menos tres muestras.")
        qualities = [self._quality(sample) for sample in samples]
        unacceptable = [
            quality
            for quality in qualities
            if not quality.acceptable
        ]
        if unacceptable:
            issues = sorted(
                {
                    issue
                    for quality in unacceptable
                    for issue in quality.issues
                }
            )
            raise ValueError(
                "Las muestras no cumplen calidad: " + ", ".join(issues)
            )
        embeddings = [self._embedding(sample) for sample in samples]
        similarities = [
            _cosine(embeddings[index], embeddings[index + 1])
            for index in range(len(embeddings) - 1)
        ]
        consistency = float(np.mean(similarities))
        if consistency < 0.55:
            raise ValueError(
                "Las muestras no son consistentes; repite el registro."
            )
        mean_embedding = np.mean(
            np.asarray(embeddings, dtype=np.float32),
            axis=0,
        )
        now = datetime.now(timezone.utc).isoformat()
        profile = BiometricProfile(
            profile_id=str(uuid.uuid4()),
            name=cleaned_name,
            role=role,
            embedding=_normalized_embedding(mean_embedding),
            permissions=permissions_for_role(role),
            quality={
                "score": float(np.mean([q.quality_score for q in qualities])),
                "samples": [q.public() for q in qualities],
                "consistency": consistency,
            },
            consent=consent,
            pin_hash=hash_pin(pin) if pin is not None else None,
            created_at=now,
            updated_at=now,
        )
        self._store.save_profile(profile)
        self._store.record_event(
            profile_id=profile.profile_id,
            event="enrolled",
            reason="Registro biométrico autorizado.",
        )
        return EnrollmentResult(
            profile=profile,
            quality=qualities[0],
            consistency=consistency,
        )

    def identify(
        self,
        audio: Sequence[float],
        *,
        threshold: float | None = None,
    ) -> IdentityResult:
        quality = self._quality(audio)
        if not quality.acceptable:
            self._store.record_event(
                profile_id=None,
                event="rejected",
                reason="Calidad insuficiente: " + ", ".join(quality.issues),
            )
            return IdentityResult(
                None,
                "",
                "unknown",
                0,
                "Calidad insuficiente.",
                "unknown",
            )
        pad_status, pad_score = presentation_attack_check(audio)
        if pad_status == "suspect":
            self._store.record_event(
                profile_id=None,
                event="rejected",
                reason="Señal sospechosa de reproducción.",
            )
            return IdentityResult(
                None,
                "",
                "unknown",
                pad_score,
                "Señal sospechosa.",
                pad_status,
            )
        embedding = self._embedding(audio)
        limit = self._threshold if threshold is None else threshold
        candidates: list[tuple[float, BiometricProfile]] = []
        for metadata in self._store.list_profiles():
            if metadata["suspended"]:
                continue
            profile = self._store.get_profile(metadata["profile_id"])
            if profile is None:
                continue
            similarity = _cosine(embedding, profile.embedding)
            candidates.append((similarity, profile))
        candidates.sort(key=lambda item: item[0], reverse=True)
        if not candidates or candidates[0][0] < limit:
            self._store.record_event(
                profile_id=None,
                event="unknown",
                reason="No hubo coincidencia suficiente.",
            )
            return IdentityResult(
                None,
                "",
                "unknown",
                0,
                "Hablante desconocido.",
                pad_status,
            )
        similarity, profile = candidates[0]
        if (
            len(candidates) > 1
            and similarity - candidates[1][0] < self._min_margin
        ):
            self._store.record_event(
                profile_id=None,
                event="ambiguous",
                reason=(
                    f"Mejor={similarity:.3f}; "
                    f"segundo={candidates[1][0]:.3f}"
                ),
            )
            return IdentityResult(
                None,
                "",
                "unknown",
                similarity,
                "Identidad ambigua.",
                pad_status,
            )
        now = datetime.now(timezone.utc).isoformat()
        self._store.save_profile(
            BiometricProfile(
                **{
                    **profile.__dict__,
                    "last_verified_at": now,
                    "updated_at": now,
                }
            )
        )
        self._store.record_event(
            profile_id=profile.profile_id,
            event="identified",
            reason=f"Coincidencia={similarity:.3f}",
        )
        return IdentityResult(
            profile.profile_id,
            profile.name,
            profile.role,
            similarity,
            "Identidad reconocida.",
            pad_status,
        )

    def verify(
        self,
        profile_id: str,
        audio: Sequence[float],
        *,
        threshold: float | None = None,
    ) -> IdentityResult:
        profile = self._store.get_profile(profile_id)
        if profile is None:
            return IdentityResult(
                None,
                "",
                "unknown",
                0,
                "Perfil inexistente.",
                "unknown",
            )
        quality = self._quality(audio)
        if not quality.acceptable:
            return IdentityResult(
                None,
                "",
                "unknown",
                0,
                "Calidad insuficiente.",
                "unknown",
            )
        embedding = self._embedding(audio)
        similarity = _cosine(embedding, profile.embedding)
        limit = self._threshold if threshold is None else threshold
        if similarity < limit or profile.suspended:
            return IdentityResult(
                None,
                "",
                "unknown",
                similarity,
                "No corresponde al perfil.",
                "unknown",
            )
        return IdentityResult(
            profile.profile_id,
            profile.name,
            profile.role,
            similarity,
            "Verificación correcta.",
            "unknown",
        )

    def authorize(
        self,
        identity: IdentityResult,
        action: str,
        *,
        second_factor: str | None = None,
    ) -> bool:
        if identity.profile_id is None:
            return False
        profile = self._store.get_profile(identity.profile_id)
        if profile is None:
            return False
        decision = authorize_action(
            role=profile.role,
            suspended=profile.suspended,
            permissions=profile.permissions,
            action=action,
            second_factor=second_factor,
            pin_hash=profile.pin_hash,
        )
        self._store.record_event(
            profile_id=profile.profile_id,
            event="authorization",
            reason=decision.reason,
        )
        return decision.allowed

    def set_permissions(
        self,
        *,
        profile_id: str,
        permissions: dict[str, bool],
        owner_pin: str,
    ) -> None:
        owner = self._owner_profile()
        if owner is None or not verify_pin(owner_pin, owner.pin_hash):
            raise PermissionError("Se requiere el PIN del propietario.")
        profile = self._store.get_profile(profile_id)
        if profile is None:
            raise KeyError("Perfil biométrico inexistente.")
        updated = BiometricProfile(
            **{
                **profile.__dict__,
                "permissions": {
                    key: bool(value)
                    for key, value in permissions.items()
                },
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.save_profile(updated)

    def update_profile(
        self,
        *,
        profile_id: str,
        samples: Sequence[Sequence[float]],
        owner_pin: str,
    ) -> EnrollmentResult:
        owner = self._owner_profile()
        if owner is None or not verify_pin(owner_pin, owner.pin_hash):
            raise PermissionError("Se requiere el PIN del propietario.")
        profile = self._store.get_profile(profile_id)
        if profile is None:
            raise KeyError("Perfil biométrico inexistente.")
        if len(samples) < 3:
            raise ValueError("Se requieren al menos tres muestras.")
        qualities = [self._quality(sample) for sample in samples]
        if any(not quality.acceptable for quality in qualities):
            raise ValueError("Las nuevas muestras no cumplen calidad.")
        embeddings = [self._embedding(sample) for sample in samples]
        consistency = float(
            np.mean(
                [
                    _cosine(embeddings[index], embeddings[index + 1])
                    for index in range(len(embeddings) - 1)
                ]
            )
        )
        if consistency < 0.55:
            raise ValueError("Las nuevas muestras no son consistentes.")
        mean_embedding = np.mean(
            np.asarray(embeddings, dtype=np.float32),
            axis=0,
        )
        updated = BiometricProfile(
            **{
                **profile.__dict__,
                "embedding": _normalized_embedding(mean_embedding),
                "quality": {
                    "score": float(
                        np.mean([quality.quality_score for quality in qualities])
                    ),
                    "samples": [quality.public() for quality in qualities],
                    "consistency": consistency,
                },
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.save_profile(updated)
        self._store.record_event(
            profile_id=profile_id,
            event="updated",
            reason="Perfil actualizado con autorización del propietario.",
        )
        return EnrollmentResult(
            profile=updated,
            quality=qualities[0],
            consistency=consistency,
        )

    def suspend(
        self,
        *,
        profile_id: str,
        suspended: bool,
        owner_pin: str,
    ) -> None:
        owner = self._owner_profile()
        if owner is None or not verify_pin(owner_pin, owner.pin_hash):
            raise PermissionError("Se requiere el PIN del propietario.")
        profile = self._store.get_profile(profile_id)
        if profile is None:
            raise KeyError("Perfil biométrico inexistente.")
        updated = BiometricProfile(
            **{
                **profile.__dict__,
                "suspended": suspended,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        self._store.save_profile(updated)

    def delete_profile(
        self,
        *,
        profile_id: str,
        owner_pin: str,
    ) -> None:
        owner = self._owner_profile()
        if owner is None or not verify_pin(owner_pin, owner.pin_hash):
            raise PermissionError("Se requiere el PIN del propietario.")
        if owner.profile_id == profile_id:
            raise PermissionError("No se puede eliminar al propietario.")
        if not self._store.delete_profile(profile_id):
            raise KeyError("Perfil biométrico inexistente.")

    def _owner_profile(self) -> BiometricProfile | None:
        for metadata in self._store.list_profiles():
            if metadata["role"] == "owner":
                return self._store.get_profile(metadata["profile_id"])
        return None
