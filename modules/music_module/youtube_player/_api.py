"""Cliente de YouTube Data API para busqueda y resolucion de cola."""

from typing import Any, Callable

import requests

from ._models import YouTubeQueueTrack
from ._webview import (
    YOUTUBE_PLAYLIST_ITEMS_URL,
    YOUTUBE_SEARCH_URL,
    YOUTUBE_VIDEOS_URL,
    _MAX_PLAYLIST_TRACKS,
    _VIDEO_ID_PATTERN,
)


class YouTubeDataAPI:
    def __init__(
        self,
        api_key: str | None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self._api_key = api_key
        self._on_status = on_status

    def set_api_key(self, api_key: str | None) -> None:
        self._api_key = api_key

    def _search_candidates(self, query: str) -> list[tuple[str, str]]:
        try:
            response = requests.get(
                YOUTUBE_SEARCH_URL,
                params={
                    "part": "snippet",
                    "q": query,
                    "type": "video",
                    "maxResults": 5,
                    "videoEmbeddable": "true",
                    "key": self._api_key,
                },
                timeout=(5, 15),
            )
        except requests.ConnectionError as error:
            raise RuntimeError(
                "No hay conexión a internet para buscar en YouTube."
            ) from error
        except requests.Timeout as error:
            raise RuntimeError(
                "La búsqueda de YouTube tardó demasiado. Inténtalo de nuevo."
            ) from error
        except requests.RequestException as error:
            raise RuntimeError(
                f"No se pudo consultar YouTube: {error}"
            ) from error

        if response.status_code >= 400:
            detail = ""
            try:
                detail = response.json().get("error", {}).get("message", "")
            except (AttributeError, ValueError):
                pass
            if response.status_code in (401, 403):
                raise RuntimeError(
                    "YouTube rechazó la API key o se agotó la cuota diaria."
                )
            message = f"YouTube respondió con HTTP {response.status_code}."
            if detail:
                message = f"{message} {detail}"
            raise RuntimeError(message)

        try:
            items = response.json().get("items", [])
        except (AttributeError, ValueError) as error:
            raise RuntimeError(
                "YouTube devolvió una respuesta de búsqueda inválida."
            ) from error
        if not items:
            raise RuntimeError(f"No encontré resultados para «{query}».")
        candidates = []
        seen_video_ids = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            video_id = item.get("id", {}).get("videoId")
            title = item.get("snippet", {}).get("title")
            if (
                not isinstance(video_id, str)
                or not video_id
                or video_id in seen_video_ids
            ):
                continue
            if not isinstance(title, str) or not title:
                title = query
            candidates.append((video_id, title))
            seen_video_ids.add(video_id)
        if not candidates:
            raise RuntimeError(
                "YouTube no devolvió videos reproducibles para esa búsqueda."
            )
        return candidates

    def _get_video_track(
        self,
        video_id: str,
        start_seconds: int = 0,
    ) -> YouTubeQueueTrack:
        items = self._data_api_items(
            YOUTUBE_VIDEOS_URL,
            {
                "part": "snippet",
                "id": video_id,
                "key": self._api_key,
            },
            "video",
        )
        if not items:
            raise RuntimeError(
                "El video no existe, es privado o no está disponible en YouTube."
            )
        snippet = items[0].get("snippet", {})
        title = snippet.get("title") if isinstance(snippet, dict) else None
        if not isinstance(title, str) or not title:
            raise RuntimeError("YouTube no devolvió el título del video.")
        return YouTubeQueueTrack(
            video_id=video_id,
            title=title,
            start_seconds=start_seconds,
        )

    def _get_playlist_tracks(self, playlist_id: str) -> list[YouTubeQueueTrack]:
        if not playlist_id:
            raise ValueError("El enlace no contiene un ID de playlist.")
        tracks: list[YouTubeQueueTrack] = []
        seen_video_ids: set[str] = set()
        page_token: str | None = None
        while len(tracks) < _MAX_PLAYLIST_TRACKS:
            parameters = {
                "part": "snippet",
                "playlistId": playlist_id,
                "maxResults": min(50, _MAX_PLAYLIST_TRACKS - len(tracks)),
                "key": self._api_key,
            }
            if page_token is not None:
                parameters["pageToken"] = page_token
            payload = self._data_api_payload(
                YOUTUBE_PLAYLIST_ITEMS_URL,
                parameters,
                "playlist",
            )
            for item in payload.get("items", []):
                if not isinstance(item, dict):
                    continue
                snippet = item.get("snippet", {})
                if not isinstance(snippet, dict):
                    continue
                resource_id = snippet.get("resourceId", {})
                video_id = (
                    resource_id.get("videoId")
                    if isinstance(resource_id, dict)
                    else None
                )
                title = snippet.get("title")
                if (
                    not isinstance(video_id, str)
                    or not _VIDEO_ID_PATTERN.fullmatch(video_id)
                    or video_id in seen_video_ids
                ):
                    continue
                if not isinstance(title, str) or not title:
                    title = video_id
                tracks.append(
                    YouTubeQueueTrack(video_id=video_id, title=title)
                )
                seen_video_ids.add(video_id)
            page_token = payload.get("nextPageToken")
            if page_token is None:
                break
            if not isinstance(page_token, str) or not page_token:
                raise RuntimeError("YouTube devolvió un token de página inválido.")

        if not tracks:
            raise RuntimeError(
                "No encontré videos disponibles en esa playlist de YouTube."
            )
        if page_token and self._on_status is not None:
            self._on_status(
                "La playlist supera el límite de 250 canciones; añadí las "
                "primeras 250."
            )
        return tracks

    def _data_api_items(
        self,
        url: str,
        parameters: dict[str, str | int],
        resource: str,
    ) -> list[dict[str, Any]]:
        return self._data_api_payload(url, parameters, resource).get("items", [])

    def _data_api_payload(
        self,
        url: str,
        parameters: dict[str, str | int],
        resource: str,
    ) -> dict[str, Any]:
        try:
            response = requests.get(url, params=parameters, timeout=(5, 15))
        except requests.ConnectionError as error:
            raise RuntimeError(
                "No hay conexión a internet para consultar YouTube."
            ) from error
        except requests.Timeout as error:
            raise RuntimeError(
                "La consulta de YouTube tardó demasiado. Inténtalo de nuevo."
            ) from error
        except requests.RequestException as error:
            raise RuntimeError(f"No se pudo consultar YouTube: {error}") from error

        if response.status_code >= 400:
            detail = ""
            try:
                detail = response.json().get("error", {}).get("message", "")
            except (AttributeError, ValueError):
                pass
            if response.status_code in (401, 403):
                raise RuntimeError(
                    "YouTube rechazó la API key o se agotó la cuota diaria."
                )
            message = f"YouTube respondió con HTTP {response.status_code}."
            if detail:
                message = f"{message} {detail}"
            raise RuntimeError(message)
        try:
            payload = response.json()
        except (AttributeError, ValueError) as error:
            raise RuntimeError(
                f"YouTube devolvió una respuesta de {resource} inválida."
            ) from error
        if not isinstance(payload, dict):
            raise RuntimeError(
                f"YouTube devolvió una respuesta de {resource} inválida."
            )
        items = payload.get("items", [])
        if not isinstance(items, list) or not all(
            isinstance(item, dict) for item in items
        ):
            raise RuntimeError(
                f"YouTube devolvió una lista de {resource} inválida."
            )
        return payload
