"""Cooperative cancellation for employment searches."""

from threading import Event


class JobSearchCancelled(Exception):
    """Raised when the user stops an active employment search."""


def check_search_cancelled(cancel_event: Event | None) -> None:
    """Stop the current search step when its cancellation event is set."""
    if cancel_event is not None and cancel_event.is_set():
        raise JobSearchCancelled("Búsqueda detenida por el usuario.")
