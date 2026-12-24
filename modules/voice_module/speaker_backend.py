"""Backends de embeddings de hablantes."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Protocol


class SpeakerEmbeddingBackend(Protocol):
    name: str

    def embed(self, audio: Sequence[float]) -> list[float]:
        ...


class SpeechBrainECAPABackend:
    """ECAPA-TDNN de SpeechBrain para embeddings de hablantes."""

    name = "speechbrain_ecapa_tdnn"

    def __init__(
        self,
        *,
        source: str = "speechbrain/spkrec-ecapa-voxceleb",
        savedir: Path | None = None,
    ) -> None:
        self._source = source
        self._savedir = savedir
        self._classifier = None

    def _load(self) -> object:
        if self._classifier is not None:
            return self._classifier
        try:
            from speechbrain.inference.speaker import EncoderClassifier
            from speechbrain.utils.fetching import LocalStrategy
        except ImportError as error:
            raise RuntimeError(
                "Instala speechbrain para habilitar la identificación de voz."
            ) from error
        if self._savedir is None:
            raise RuntimeError(
                "Se requiere una carpeta local para el modelo ECAPA."
            )
        self._savedir.mkdir(parents=True, exist_ok=True)
        self._classifier = EncoderClassifier.from_hparams(
            source=self._source,
            savedir=str(self._savedir),
            run_opts={"device": "cpu"},
            local_strategy=LocalStrategy.COPY_SKIP_CACHE,
        )
        return self._classifier

    def embed(self, audio: Sequence[float]) -> list[float]:
        import numpy as np
        import torch

        classifier = self._load()
        values = np.asarray(audio, dtype=np.float32).reshape(-1)
        if values.size < 1600:
            raise ValueError("El audio de identificación es demasiado corto.")
        wavs = torch.from_numpy(values).unsqueeze(0)
        embedding = classifier.encode_batch(wavs)
        vector = embedding.squeeze().detach().cpu().numpy()
        vector = np.asarray(vector, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(vector))
        if norm <= 0:
            raise RuntimeError("El modelo no produjo un embedding válido.")
        return (vector / norm).tolist()
