"""Módulo Core para recuerdos locales y búsqueda semántica."""

import math
from collections.abc import Callable, Sequence

import requests

from core.contracts import EventHandler, ModuleRequest, ModuleResponse
from core.process_log import log_process
from modules.model_settings import (
    ModelPreferences,
    OLLAMA_URL,
    load_model_preferences,
)

from .database import MemoryDatabase
from .models import Memory

OLLAMA_EMBED_URL = f"{OLLAMA_URL}/api/embed"
MINIMUM_SIMILARITY = 0.35
MAX_MEMORY_LENGTH = 2000
EMBEDDING_BATCH_SIZE = 32
EmbeddingFunction = Callable[[str, str], Sequence[float]]
BatchEmbeddingFunction = Callable[
    [Sequence[str], str],
    Sequence[Sequence[float]],
]


class MemoryEmbeddingError(RuntimeError):
    """El modelo local no pudo generar un embedding utilizable."""


class MemoryModule:
    """Expone operaciones de memoria y conserva los vectores en SQLite local."""

    module_id = "memoria"

    def __init__(
        self,
        database: MemoryDatabase | None = None,
        *,
        embedding_model: str | None = None,
        model_preferences: ModelPreferences | None = None,
        embedder: EmbeddingFunction | None = None,
        batch_embedder: BatchEmbeddingFunction | None = None,
    ) -> None:
        self._database = database or MemoryDatabase()
        self._model_preferences = model_preferences
        if model_preferences is not None:
            embedding_model = model_preferences.embedding_model
        elif embedding_model is None:
            embedding_model = load_model_preferences().embedding_model
        self._embedding_model = embedding_model or None
        self._embedder = embedder or _embed_with_ollama
        self._batch_embedder = batch_embedder or (
            _embed_batch_with_ollama if embedder is None else None
        )

    def start(self) -> None:
        self._database.open()
        log_process("memory.adapter", "Memoria local preparada", status="OK")

    def stop(self) -> None:
        self._database.close()
        log_process("memory.adapter", "Memoria local cerrada", status="OK")

    def remember(self, content: str) -> Memory:
        texto = _validate_text(content, "El recuerdo")
        model = self._require_embedding_model()
        embedding = self._create_embedding(texto, is_query=False)
        return self._database.save(texto, model, embedding)

    def search(self, query: str, limit: int = 3) -> list[Memory]:
        texto = _validate_text(query, "La consulta", max_length=None)
        if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
            raise ValueError("El límite de recuerdos debe ser un entero positivo")
        model = self._selected_embedding_model()
        if model is None:
            return []
        missing = self._database.memories_without_embedding(model)
        if missing:
            log_process(
                "memory.adapter",
                f"Indexando {len(missing)} recuerdos para el modelo '{model}'",
                status="RUN",
            )
            self._index_memories(missing, model)
        if not self._database.has_memories(model):
            return []
        if len(texto) > MAX_MEMORY_LENGTH:
            log_process(
                "memory.adapter",
                "Consulta larga recortada para generar el embedding",
                status="WARN",
            )
            texto = texto[-MAX_MEMORY_LENGTH:]
        embedding = self._create_embedding(texto, is_query=True)
        return self._database.search(
            model,
            embedding,
            limit,
            MINIMUM_SIMILARITY,
        )

    def reindex(self) -> int:
        """Regenera los embeddings guardados con el modelo actualmente elegido."""
        memories = self._database.all_memories()
        if not memories:
            return 0
        model = self._require_embedding_model()
        log_process(
            "memory.adapter",
            f"Reindexando {len(memories)} recuerdos con '{model}'",
            status="RUN",
        )
        updated = self._index_memories(memories, model)
        log_process(
            "memory.adapter",
            f"Recuerdos reindexados: {updated}",
            status="OK",
        )
        return updated

    def handle(
        self,
        request: ModuleRequest,
        emit: EventHandler | None,
    ) -> ModuleResponse:
        _ = emit
        if request.action == "remember":
            content = _payload_text(request, "text")
            memory = self.remember(content)
            return ModuleResponse(
                {
                    "id": memory.id,
                    "text": f"Recuerdo guardado localmente (ID {memory.id}).",
                }
            )
        if request.action == "list":
            memories = self._database.list_memories()
            return ModuleResponse(
                {"memories": memories, "text": _format_memories(memories)}
            )
        if request.action == "search":
            query = _payload_text(request, "query")
            limit = request.payload.get("limit", 3)
            if not isinstance(limit, int) or isinstance(limit, bool):
                raise ValueError("El límite de recuerdos debe ser un entero")
            memories = self.search(query, limit=limit)
            return ModuleResponse(
                {"memories": memories, "text": _format_search_results(memories)}
            )
        if request.action == "reindex":
            count = self.reindex()
            return ModuleResponse(
                {
                    "count": count,
                    "text": (
                        f"Se reindexaron {count} recuerdos con "
                        f"'{self._require_embedding_model()}'."
                        if count
                        else "No hay recuerdos que reindexar."
                    ),
                }
            )
        if request.action == "delete":
            memory_id = request.payload.get("id")
            if not isinstance(memory_id, int) or isinstance(memory_id, bool):
                raise ValueError("El ID del recuerdo debe ser un entero")
            deleted = self._database.delete(memory_id)
            if not deleted:
                return ModuleResponse(
                    {"deleted": False, "text": f"No existe un recuerdo con ID {memory_id}."}
                )
            return ModuleResponse(
                {"deleted": True, "text": f"Recuerdo {memory_id} eliminado."}
            )
        if request.action == "command":
            return self._handle_command(_payload_text(request, "text"))
        raise ValueError(f"Acción de memoria no soportada: {request.action}")

    def _handle_command(self, command: str) -> ModuleResponse:
        parts = command.strip().split(maxsplit=2)
        if not parts or parts[0].casefold() != "/memoria":
            raise ValueError("Comando de memoria no válido")
        if len(parts) < 2:
            return ModuleResponse({"text": _memory_help()})

        operation = parts[1].casefold()
        if operation == "recordar" and len(parts) == 3:
            return self.handle(
                ModuleRequest("remember", {"text": parts[2]}),
                emit=None,
            )
        if operation == "buscar" and len(parts) == 3:
            return self.handle(
                ModuleRequest("search", {"query": parts[2]}),
                emit=None,
            )
        if operation == "listar" and len(parts) == 2:
            return self.handle(ModuleRequest("list"), emit=None)
        if operation == "reindexar" and len(parts) == 2:
            return self.handle(ModuleRequest("reindex"), emit=None)
        if operation == "borrar" and len(parts) == 3:
            try:
                memory_id = int(parts[2])
            except ValueError as error:
                raise ValueError("El ID del recuerdo debe ser un entero") from error
            return self.handle(
                ModuleRequest("delete", {"id": memory_id}),
                emit=None,
            )
        return ModuleResponse({"text": _memory_help()})

    def _create_embedding(
        self,
        text: str,
        *,
        is_query: bool,
    ) -> tuple[float, ...]:
        model = self._require_embedding_model()
        embedding_input = _embedding_input(text, model, is_query=is_query)
        try:
            values = self._embedder(embedding_input, model)
        except MemoryEmbeddingError:
            raise
        except (TypeError, ValueError) as error:
            raise MemoryEmbeddingError(
                "El modelo de embeddings devolvió un vector inválido."
            ) from error
        return _normalize_embedding(values)

    def _index_memories(
        self,
        memories: list[Memory],
        model: str,
    ) -> int:
        embeddings: dict[int, tuple[float, ...]] = {}
        for start in range(0, len(memories), EMBEDDING_BATCH_SIZE):
            batch = memories[start : start + EMBEDDING_BATCH_SIZE]
            vectors = self._create_document_embeddings(
                [memory.content for memory in batch],
                model,
            )
            embeddings.update(
                (memory.id, vector)
                for memory, vector in zip(batch, vectors)
            )
        return self._database.update_embeddings(model, embeddings)

    def _create_document_embeddings(
        self,
        contents: Sequence[str],
        model: str,
    ) -> list[tuple[float, ...]]:
        prepared = [
            _embedding_input(content, model, is_query=False)
            for content in contents
        ]
        if self._batch_embedder is None:
            return [
                self._create_embedding(content, is_query=False)
                for content in contents
            ]
        try:
            vectors = self._batch_embedder(prepared, model)
        except MemoryEmbeddingError:
            raise
        except (TypeError, ValueError) as error:
            raise MemoryEmbeddingError(
                "Ollama no devolvió embeddings válidos para el lote."
            ) from error
        if len(vectors) != len(contents):
            raise MemoryEmbeddingError(
                "Ollama devolvió una cantidad de embeddings distinta al lote."
            )
        return [_normalize_embedding(vector) for vector in vectors]

    def _require_embedding_model(self) -> str:
        model = self._selected_embedding_model()
        if model is None:
            raise MemoryEmbeddingError(
                "La memoria semántica está desactivada. Elige un modelo de "
                "embeddings en Ajustes de IA."
            )
        return model

    def _selected_embedding_model(self) -> str | None:
        if self._model_preferences is not None:
            return self._model_preferences.embedding_model or None
        return self._embedding_model


def is_memory_command(text: str) -> bool:
    """Indica si el texto comienza con el comando `/memoria`."""
    parts = text.strip().split(maxsplit=1)
    return bool(parts) and parts[0].casefold() == "/memoria"


def _embed_with_ollama(text: str, model: str) -> Sequence[float]:
    embeddings = _request_embeddings(text, model)
    if not embeddings:
        raise MemoryEmbeddingError(
            "La respuesta de Ollama no contiene un embedding válido."
        )
    return embeddings[0]


def _embed_batch_with_ollama(
    texts: Sequence[str],
    model: str,
) -> Sequence[Sequence[float]]:
    embeddings = _request_embeddings(list(texts), model)
    if len(embeddings) != len(texts):
        raise MemoryEmbeddingError(
            "Ollama devolvió una cantidad de embeddings distinta al lote."
        )
    return embeddings


def _request_embeddings(
    input_text: str | list[str],
    model: str,
) -> list[list[float]]:
    try:
        response = requests.post(
            OLLAMA_EMBED_URL,
            json={"model": model, "input": input_text},
            timeout=60,
        )
        response.raise_for_status()
    except requests.HTTPError as error:
        status = error.response.status_code if error.response is not None else None
        if status == 404:
            raise MemoryEmbeddingError(
                f"Ollama devolvió HTTP 404 al generar embeddings con '{model}'. "
                f"Instala el modelo con: ollama pull {model}. "
                "Si el error persiste, actualiza Ollama a 0.11.10 o superior."
            ) from error
        raise MemoryEmbeddingError(
            f"Ollama rechazó la generación del embedding (HTTP {status})."
        ) from error
    except requests.RequestException as error:
        raise MemoryEmbeddingError(
            f"No se pudo conectar con Ollama para generar el embedding: {error}"
        ) from error

    try:
        data = response.json()
    except requests.exceptions.JSONDecodeError as error:
        raise MemoryEmbeddingError(
            "Ollama devolvió una respuesta JSON inválida para el embedding."
        ) from error
    embeddings = data.get("embeddings") if isinstance(data, dict) else None
    if (
        not isinstance(embeddings, list)
        or not embeddings
        or not all(isinstance(embedding, list) for embedding in embeddings)
    ):
        raise MemoryEmbeddingError(
            "La respuesta de Ollama no contiene un embedding válido."
        )
    return embeddings


def _embedding_input(text: str, model: str, *, is_query: bool) -> str:
    model_name = model.casefold().rsplit("/", maxsplit=1)[-1]
    if not model_name.startswith("embeddinggemma"):
        return text
    if is_query:
        return f"task: search result | query: {text}"
    return f"title: none | text: {text}"


def _normalize_embedding(values: Sequence[float]) -> tuple[float, ...]:
    try:
        vector = tuple(float(value) for value in values)
    except (TypeError, ValueError) as error:
        raise MemoryEmbeddingError(
            "El modelo de embeddings devolvió un vector inválido."
        ) from error
    if not vector or any(not math.isfinite(value) for value in vector):
        raise MemoryEmbeddingError(
            "El modelo de embeddings devolvió un vector vacío o no finito."
        )
    return vector


def _validate_text(
    value: str,
    label: str,
    *,
    max_length: int | None = MAX_MEMORY_LENGTH,
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} debe ser texto no vacío")
    texto = value.strip()
    if max_length is not None and len(texto) > max_length:
        raise ValueError(
            f"{label} no puede superar {max_length} caracteres"
        )
    return texto


def _payload_text(request: ModuleRequest, key: str) -> str:
    value = request.payload.get(key)
    if not isinstance(value, str):
        raise ValueError(f"El campo '{key}' debe ser texto")
    return value


def _format_memories(memories: list[Memory]) -> str:
    if not memories:
        return "Todavía no hay recuerdos guardados."
    lines = ["Recuerdos guardados:"]
    lines.extend(f"- [{memory.id}] {memory.content}" for memory in memories)
    return "\n".join(lines)


def _format_search_results(memories: list[Memory]) -> str:
    if not memories:
        return "No encontré recuerdos relevantes para esa consulta."
    lines = ["Recuerdos relevantes:"]
    for memory in memories:
        porcentaje = round((memory.similarity or 0.0) * 100)
        lines.append(f"- [{memory.id}] {memory.content} ({porcentaje}% de similitud)")
    return "\n".join(lines)


def _memory_help() -> str:
    return (
        "Comandos de memoria:\n"
        "/memoria recordar <dato>\n"
        "/memoria buscar <consulta>\n"
        "/memoria listar\n"
        "/memoria borrar <id>\n"
        "/memoria reindexar"
    )
