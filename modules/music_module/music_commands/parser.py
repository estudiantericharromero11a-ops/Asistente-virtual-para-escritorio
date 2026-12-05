"""Parser de comandos rápidos para la cola musical de YouTube."""

from .models import MusicCommand


def parse_music_command(text: str) -> MusicCommand | None:
    """Interpreta comandos musicales conocidos sin consumir otros slash commands."""
    if not isinstance(text, str):
        return None
    command, _, remainder = text.strip().partition(" ")
    normalized_command = command.casefold()
    argument = remainder.strip()

    if normalized_command == "/play":
        return MusicCommand("play", argument)
    if normalized_command == "/queue":
        return MusicCommand("queue", argument) if argument else MusicCommand(
            "queue_list"
        )
    if normalized_command == "/skip" and not argument:
        return MusicCommand("skip")

    if normalized_command == "/music":
        preference_command, _, preference = argument.partition(" ")
        normalized_preference_command = preference_command.casefold()
        if normalized_preference_command in ("prefer", "preferencia"):
            return MusicCommand("remember_preference", preference.strip())
        if normalized_preference_command in ("preferences", "preferencias"):
            return MusicCommand("list_preferences")
    return None
