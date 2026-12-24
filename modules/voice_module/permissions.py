"""Políticas de permisos independientes del reconocedor biométrico."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass


OWNER_PERMISSIONS = frozenset({
    "general_query",
    "music_play",
    "music_volume",
    "music_controls",
    "personal_memory",
    "manage_users",
    "admin_settings",
    "delete_information",
})

AUTHORIZED_PERMISSIONS = frozenset({
    "general_query",
    "music_play",
    "music_volume",
    "music_controls",
})

SENSITIVE_ACTIONS = frozenset({
    "manage_users",
    "admin_settings",
    "delete_information",
    "delete_profile",
    "set_permissions",
})

ACTION_PERMISSIONS = {
    "music_play": "music_play",
    "music_queue": "music_play",
    "music_personalized": "music_play",
    "volume": "music_volume",
    "pause": "music_controls",
    "stop": "music_controls",
    "next": "music_controls",
    "previous": "music_controls",
    "queue_open": "music_controls",
    "queue_close": "music_controls",
    "player_show": "music_controls",
    "player_hide": "music_controls",
    "music_settings": "music_controls",
    "memory": "personal_memory",
    "general": "general_query",
}


@dataclass(frozen=True)
class PermissionDecision:
    allowed: bool
    reason: str
    requires_second_factor: bool = False


def hash_pin(pin: str) -> str:
    if not isinstance(pin, str) or len(pin) < 4 or len(pin) > 64:
        raise ValueError("El PIN debe tener entre 4 y 64 caracteres.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        pin.encode("utf-8"),
        salt,
        120_000,
    )
    return f"pbkdf2_sha256$120000${salt.hex()}${digest.hex()}"


def verify_pin(pin: str, stored_hash: str | None) -> bool:
    if not isinstance(stored_hash, str) or not stored_hash:
        return False
    try:
        algorithm, rounds_text, salt_hex, digest_hex = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(rounds_text)
        candidate = hashlib.pbkdf2_hmac(
            "sha256",
            pin.encode("utf-8"),
            bytes.fromhex(salt_hex),
            rounds,
        )
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


def permissions_for_role(role: str) -> dict[str, bool]:
    allowed = OWNER_PERMISSIONS if role == "owner" else AUTHORIZED_PERMISSIONS
    return {
        permission: permission in allowed
        for permission in (
            "general_query",
            "music_play",
            "music_volume",
            "music_controls",
            "personal_memory",
            "manage_users",
            "admin_settings",
            "delete_information",
        )
    }


def permission_for_action(action: str) -> str:
    if action in {
        "general_query",
        "music_play",
        "music_volume",
        "music_controls",
        "personal_memory",
        "manage_users",
        "admin_settings",
        "delete_information",
    }:
        return action
    return ACTION_PERMISSIONS.get(action, "general_query")


def authorize_action(
    *,
    role: str,
    suspended: bool,
    permissions: dict[str, object],
    action: str,
    second_factor: str | None,
    pin_hash: str | None,
) -> PermissionDecision:
    if suspended:
        return PermissionDecision(False, "Perfil suspendido.")
    permission = permission_for_action(action)
    if permissions.get(permission) is not True:
        return PermissionDecision(False, "Permiso no concedido.")
    if action in SENSITIVE_ACTIONS:
        if second_factor is None or not verify_pin(second_factor, pin_hash):
            return PermissionDecision(
                False,
                "Se requiere un segundo factor válido.",
                requires_second_factor=True,
            )
    return PermissionDecision(True, "Autorizado.")
