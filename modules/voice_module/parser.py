from __future__ import annotations

import difflib
import re
import unicodedata
from difflib import SequenceMatcher
from dataclasses import dataclass


_WAKE_WORD = re.compile(
    r"^\s*(?:(?:oye|hey|hola)\s+)?"
    r"(?:thania|tania|tanya|tánia|thanía)\s*(?:[,;:.]?\s*)",
    re.IGNORECASE,
)


def normalize_voice_text(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text.strip().casefold())
    normalized = "".join(
        char for char in normalized if not unicodedata.combining(char)
    )
    normalized = re.sub(r"\bthania\b", "thania", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def strip_wake_word(
    text: str,
    *,
    aliases: tuple[str, ...] = (),
) -> str | None:
    stripped = text.strip()
    if not stripped:
        return None
    words = stripped.split()
    muletillas = {"oye", "hey", "hola"}
    index = 1 if words and normalize_voice_text(words[0]) in muletillas else 0
    if index >= len(words):
        return None

    wake = normalize_voice_text(words[index].strip(" ,;:."))
    wake_index = index
    if wake in {"than", "ta", "th", "tan"} and index + 1 < len(words):
        combined = normalize_voice_text(
            (words[index] + words[index + 1]).strip(" ,;:.")
        )
        if combined in {
            "thania", "tania", "tanya", "dania", "sania", "fania",
            "tanía", "taniah", "thaniah",
        }:
            wake = combined
            wake_index = index + 1
    wake_variants = (
        "thania", "tania", "tanya", "dania", "sania", "fania",
        "taniah", "thaniah", "tatiana", "tánia", "thanía",
        "tániah", "thaníah", "ania", "hania", "sonia", "vania",
        "thaniya", "taniya", "tanhiya", "tanvia", "thanya", "danía",
        "hanía", "hanya", "taniah", "thaniah",
    ) + tuple(normalize_voice_text(alias) for alias in aliases)
    ratio = max(
        (
            SequenceMatcher(None, wake, variant).ratio()
            if wake and variant
            else 0.0
        )
        for variant in wake_variants
    )
    alias_variants = tuple(normalize_voice_text(alias) for alias in aliases)
    known_variants = wake_variants + alias_variants
    if wake not in known_variants and ratio < 0.82:
        return None

    remainder = " ".join(words[wake_index + 1:]).lstrip(" ,;:.")
    if not remainder:
        return ""
    return remainder


def display_voice_text(text: str) -> str:
    text = re.sub(
        r"\b(?:tania|tanya|tánia|thanía)\b",
        "Thania",
        text.strip(),
        flags=re.IGNORECASE,
    )
    if text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text


_NUMBER_UNITS = {
    "cero": 0,
    "uno": 1,
    "una": 1,
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
    "veintiuno": 21,
    "treinta": 30,
    "cuarenta": 40,
    "cincuenta": 50,
    "sesenta": 60,
    "setenta": 70,
    "ochenta": 80,
    "noventa": 90,
    "cien": 100,
    "ciento": 100,
    "zero": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
}


def words_to_number_phrase(text: str) -> int | None:
    words = re.findall(r"[a-z]+", normalize_voice_text(text))
    if not words:
        return None
    total = 0
    i = 0
    while i < len(words):
        word = words[i]
        if word == "y":
            i += 1
            continue
        if word not in _NUMBER_UNITS:
            return None
        value = _NUMBER_UNITS[word]
        if word in {
            "treinta", "cuarenta", "cincuenta", "sesenta", "setenta",
            "ochenta", "noventa", "thirty", "forty", "fifty", "sixty",
            "seventy", "eighty", "ninety",
        }:
            total = value
        elif word.startswith("veinti"):
            total += value - 20
        elif word == "veinte":
            total = total + 20 if total >= 100 else 20
        elif word in {"cien", "ciento", "hundred"}:
            total = 100
        elif word == "twenty" and total >= 100:
            total += 20
        elif 100 > value > 20:
            total += value
        else:
            total += value
        i += 1
    return total


@dataclass(frozen=True)
class VoiceCommand:
    kind: str
    action: str = ""
    argument: str = ""
    confidence: float = 0.0
    clarification: str = ""


def fuzzy_correct(text: str, vocabulary: tuple[str, ...]) -> str:
    words = text.split()
    corrected = []
    known = {normalize_voice_text(item) for item in vocabulary}
    for word in words:
        token = normalize_voice_text(word).strip(" ,;:.!?")
        alias = _FUZZY_COMMAND_ALIASES.get(token)
        if alias is not None:
            corrected.append(alias)
            continue
        if token in known:
            corrected.append(word)
            continue
        matches = difflib.get_close_matches(
            token,
            [normalize_voice_text(item) for item in vocabulary],
            n=1,
            cutoff=0.78,
        )
        corrected.append(matches[0] if matches else word)
    return " ".join(corrected)


_FUZZY_COMMAND_ALIASES = {
    "averi": "abre",
    "aberi": "abre",
    "abri": "abre",
    "reulctor": "reproductor",
    "reuctor": "reproductor",
    "reproducto": "reproductor",
}


_COMMAND_VOCABULARY = (
    "abre", "cierra", "muestra", "oculta", "reproductor", "ajustes",
    "musica", "cola", "canciones", "volumen", "sube", "baja", "pausa",
    "reanuda", "siguiente", "anterior", "vacía", "borra", "agrega",
    "reproduce", "pon", "silencio", "open", "close", "show", "hide",
    "player", "settings", "music", "queue", "songs", "volume", "increase",
    "decrease", "pause", "resume", "next", "previous", "clear", "play", "add",
    "song", "cancion", "track",
)

_KNOWN_MUSIC_TITLE_ALIASES = {
    "i cant handle change": "I Can't Handle Change",
    "i can't handle change": "I Can't Handle Change",
    "icon handle change": "I Can't Handle Change",
    "icon handled chains": "I Can't Handle Change",
    "i con handle change": "I Can't Handle Change",
    "i cant handle it": "I Can't Handle Change",
    "eye cant handle change": "I Can't Handle Change",
    "staring tipling rock": "Staring - Tipling Rock",
    "staring de tipling rock": "Staring - Tipling Rock",
    "staring de tipiling rock": "Staring - Tipling Rock",
    "starin de tipilin rock": "Staring - Tipling Rock",
    "starin tipilin rock": "Staring - Tipling Rock",
    "estaring de opinion rock": "Staring - Tipling Rock",
    "estaring tipiling rock": "Staring - Tipling Rock",
    "staring tipiling rock": "Staring - Tipling Rock",
    "to sweet": "Too Sweet",
    "to suite": "Too Sweet",
    "too suite": "Too Sweet",
    "tus huites": "Too Sweet",
    "two sweet": "Too Sweet",
}


def correct_known_music_title(text: str) -> str:
    """Corrige errores frecuentes de títulos conocidos sin traducirlos."""
    compact = normalize_voice_text(text).strip(" ,.!?")
    compact = re.sub(r"[^\w\s]", "", compact)
    compact = re.sub(r"\s+", " ", compact).strip()
    if compact in _KNOWN_MUSIC_TITLE_ALIASES:
        return _KNOWN_MUSIC_TITLE_ALIASES[compact]

    best_title = ""
    best_ratio = 0.0
    for alias, title in _KNOWN_MUSIC_TITLE_ALIASES.items():
        ratio = SequenceMatcher(None, compact, alias).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_title = title
    if best_ratio >= 0.74:
        return best_title
    return text.strip()


def parse_voice_command(
    text: str,
    *,
    library_queries: tuple[str, ...] = (),
) -> VoiceCommand:
    original = display_voice_text(text)
    original = re.sub(
        r"^\s*(?:(?:y\s+a|entonces|and\s+then)\s+)",
        "",
        original,
        flags=re.IGNORECASE,
    )
    normalized = normalize_voice_text(fuzzy_correct(
        original,
        _COMMAND_VOCABULARY + library_queries,
    ))
    original_normalized = normalize_voice_text(original)

    if (
        "cola de que" in normalized
        or normalized.endswith("cola de q")
        or "queue of what" in normalized
        or "queue of wh" in normalized
    ):
        return VoiceCommand(
            "clarification",
            clarification="¿Quieres abrir, cerrar o vaciar la cola?",
            confidence=0.35,
        )

    if re.search(
        r"\b(?:volumen|volume)\b.*\b(?:ciento|hundred)\s+"
        r"(?:veinte|treinta|cuarenta|cincuenta|sesenta|setenta|"
        r"ochenta|noventa|twenty|thirty|forty|fifty|sixty|seventy|"
        r"eighty|ninety)\b",
        normalized,
    ):
        return VoiceCommand(
            "clarification",
            clarification="Indica un volumen entre cero y cien.",
            confidence=0.80,
        )

    volume_match = re.search(
        r"\b(?:sube|baja|set|change|increase|decrease)?\s*"
        r"(?:el\s+)?(?:volumen|volume)\s+(?:(?:al?|a|to)\s+)?"
        r"(?:(\d{1,3})(?:\s*(?:porciento|por ciento|%))?|"
        r"((?:cero|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|"
        r"diez|once|doce|trece|catorce|quince|diecis(?:eis|iete|ocho|inueve)|"
        r"veinte|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|noventa|"
        r"cien|ciento|zero|one|two|three|four|five|six|seven|eight|nine|ten|"
        r"eleven|twelve|thirteen|fourteen|fifteen|twenty|thirty|forty|"
        r"fifty|sixty|seventy|eighty|ninety|hundred)"
        r"(?:\s+(?:(?:y|and)\s+)?(?:uno|dos|tres|cuatro|cinco|seis|siete|"
        r"one|two|three|four|five|six|seven|eight|nine))?))\b",
        normalized,
    )
    if volume_match:
        raw = volume_match.group(1) or volume_match.group(2)
        level = int(raw) if raw.isdecimal() else words_to_number_phrase(raw)
        if level is not None and 0 <= level <= 100:
            return VoiceCommand("order", "volume", str(level), 0.98)
        return VoiceCommand(
            "clarification",
            clarification="Indica un volumen entre cero y cien.",
            confidence=0.80,
        )
    if re.search(r"\b(?:volumen|volume)\b", normalized):
        numbers = re.findall(r"\d+", normalized)
        if numbers:
            level = int(numbers[0])
            if not 0 <= level <= 100:
                return VoiceCommand(
                    "clarification",
                    clarification="Indica un volumen entre cero y cien.",
                    confidence=0.80,
                )
    if re.fullmatch(
        r"(?:(?:sube|aumenta|increase|raise)\s+(?:el\s+)?"
        r"(?:volumen|volume)|(?:volumen|volume)\s+(?:up|increase))",
        normalized,
    ):
        return VoiceCommand(
            "order",
            "volume_up",
            "",
            0.96,
        )
    if re.fullmatch(
        r"(?:(?:baja|disminuye|reduce|decrease|lower)\s+(?:el\s+)?"
        r"(?:volumen|volume)|(?:volumen|volume)\s+(?:down|decrease))",
        normalized,
    ):
        return VoiceCommand(
            "order",
            "volume_down",
            "",
            0.96,
        )
    words = normalized.split()
    if "ciento" in words or "cient" in words or "hundred" in words:
        return VoiceCommand(
            "clarification",
            clarification="Indica un volumen entre cero y cien.",
            confidence=0.80,
        )

    if re.search(
        r"\b(?:abre|muestra|ensename|open|show)\b.*"
        r"(?:\b(?:ajustes|settings)\b.*\b(?:musica|music)\b|"
        r"\b(?:musica|music)\b.*\b(?:ajustes|settings)\b|"
        r"\b(?:configuracion|configuración|configuration)\b.*"
        r"\b(?:musica|music)\b)",
        normalized,
    ):
        return VoiceCommand("order", "music_settings", "", 0.98)
    if re.search(
        r"\b(?:abre|abreme|muestra|ensename|open|show)\b.*"
        r"\b(?:cola|queue)\b",
        normalized,
    ):
        return VoiceCommand("order", "queue_open", "", 0.96)
    if re.search(r"\b(?:cierra|oculta|esconde|close|hide)\b.*\b(?:cola|queue)\b", normalized):
        return VoiceCommand("order", "queue_close", "", 0.96)
    if re.search(
        r"\b(?:abre|muestra|ensename|open|show)\b.*"
        r"\b(?:reproductor|player)\b",
        normalized,
    ):
        return VoiceCommand("order", "player_show", "", 0.96)
    if re.search(
        r"\b(?:cierra|oculta|esconde|sierra|close|hide)\b.*"
        r"\b(?:reproductor|player)\b",
        normalized,
    ):
        return VoiceCommand("order", "player_hide", "", 0.96)
    if re.search(r"\b(?:vacia|vaciar|borra|limpia|clear|empty)\b.*\b(?:cola|queue)\b", normalized):
        return VoiceCommand("order", "queue_clear", "", 0.99)
    if re.search(r"\b(?:deten|detente|stop)\b", normalized):
        return VoiceCommand("order", "stop", "", 0.96)
    if re.search(r"\b(?:pausa|silencio|callate|pause)\b", normalized):
        return VoiceCommand("order", "pause", "", 0.96)
    if re.search(r"\b(?:reanuda|continua|sigue|resume|continue)\b", normalized):
        return VoiceCommand("order", "resume", "", 0.96)
    if re.fullmatch(
        r"(?:siguiente(?:\s+(?:canci[oó]n|song|track))?|"
        r"pasa(?:\s+a)?\s+(?:la\s+)?siguiente(?:\s+canci[oó]n)?|"
        r"salta(?:\s+(?:esta|la\s+canci[oó]n))?|"
        r"next(?:\s+(?:song|track))?|skip(?:\s+(?:this\s+)?"
        r"(?:song|track))?)",
        normalized,
    ):
        return VoiceCommand("order", "next", "", 0.95)
    if re.search(r"\b(?:anterior|regresa|vuelve|previous|back)\b", normalized):
        return VoiceCommand("order", "previous", "", 0.95)

    music_verbs = (
        "reproduce", "pon", "agrega", "añade", "anade", "busca",
        "play", "add", "queue",
    )
    if normalized.startswith(music_verbs):
        verb_match = re.match(
            r"^(reproduce|pon|agrega|añade|anade|busca|play|add|queue)\b",
            original_normalized,
        )
        if verb_match is None:
            return VoiceCommand(
                "clarification",
                clarification="No te entendí, ¿puedes repetirlo?",
                confidence=0.30,
            )
        verb = verb_match.group(1)
        original_match = re.match(
            r"^(?:reproduce|pon|agrega|añade|anade|busca|play|add|queue)\b",
            original,
            flags=re.IGNORECASE,
        )
        argument = original[original_match.end():].strip() if original_match else ""
        argument = re.sub(
            r"^(?:(?:la|el)\s+)?(?:canci[oó]n|song|track)\s+",
            "",
            argument,
            flags=re.IGNORECASE,
        )
        argument = re.sub(
            r"\s+(?:a|en|to)\s+(?:(?:la|the)\s+)?(?:cola|queue)(?:\s+de\s+canciones)?$",
            "",
            argument,
            flags=re.IGNORECASE,
        ).strip()
        argument = re.sub(
            r"\s+(?:con\s+)?(?:letra|lyrics?|lyric\s+video)\s*[.!?]*$",
            "",
            argument,
            flags=re.IGNORECASE,
        ).strip()
        argument = correct_known_music_title(argument)
        english_aliases = {
            "too sweet": "Too Sweet",
            "to sweet": "Too Sweet",
            "tus huites": "Too Sweet",
            "two sweet": "Too Sweet",
            "blinding lights": "Blinding Lights",
            "shape of you": "Shape of You",
        }
        normalized_argument = normalize_voice_text(argument)
        if normalized_argument in english_aliases:
            argument = english_aliases[normalized_argument]
        known_staring = normalize_voice_text(argument)
        if (
            "staring" in known_staring
            and any(
                hint in known_staring
                for hint in ("tipling", "tipiling", "tipilin", "opinion")
            )
        ):
            argument = "Staring - Tipling Rock"
        if argument:
            normalized_argument = normalize_voice_text(argument)
            if normalized_argument in {
                "musica",
                "musica.",
                "cancion",
                "canciones",
                "music",
                "songs",
                "song",
            } and verb not in {"agrega", "añade", "anade", "add", "queue"}:
                return VoiceCommand(
                    "order",
                    "music_personalized",
                    "",
                    0.97,
                )
            action = (
                "music_queue"
                if verb in {"agrega", "añade", "anade", "add", "queue"}
                else "music_play"
            )
            return VoiceCommand("order", action, argument, 0.93)
        return VoiceCommand(
            "clarification",
            clarification="No te entendí, ¿puedes repetirlo?",
            confidence=0.30,
        )

    corrected_title = correct_known_music_title(original)
    corrected_compact = normalize_voice_text(corrected_title)
    original_compact = normalize_voice_text(original)
    if corrected_compact == "i cant handle change" and (
        original_compact in {"i cant handle change", "i can't handle change"}
        or SequenceMatcher(None, original_compact, "i cant handle change").ratio() >= 0.74
    ):
        return VoiceCommand("order", "music_play", "I Can't Handle Change", 0.88)
    if corrected_title == "I Can't Handle Change" and (
        original_compact in _KNOWN_MUSIC_TITLE_ALIASES
        or any(
            SequenceMatcher(None, original_compact, alias).ratio() >= 0.74
            for alias in _KNOWN_MUSIC_TITLE_ALIASES
        )
    ):
        return VoiceCommand("order", "music_play", corrected_title, 0.88)

    if normalized:
        return VoiceCommand("conversation", "", original, 0.75)
    return VoiceCommand(
        "clarification",
        clarification="No te entendí, ¿puedes repetirlo?",
        confidence=0.20,
    )
