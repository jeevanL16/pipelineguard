"""TOTP MFA service with Fernet secret encryption, replay protection, and single-use recovery codes."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import MetaData, Table, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from security.access.config import AccessPolicyConfig
from security.access.migrations.m002_mfa_enrollments import (
    MFA_ENROLLMENTS_TABLE_NAME,
    MFA_USED_TOKENS_TABLE_NAME,
)
from security.access.models import utc_now_epoch


class MfaError(ValueError):
    """Raised when MFA configuration, encryption key, or enrollment fails closed."""


@dataclass(frozen=True)
class MfaEnrollmentResult:
    """One-time enrollment payload returned to the user (never persisted in plaintext)."""

    actor: str
    provisioning_uri: str
    recovery_codes: tuple[str, ...]


def _hash_recovery_code(salt_hex: str, code: str) -> str:
    normalized = code.strip().upper().replace("-", "")
    material = f"{salt_hex}:{normalized}".encode("utf-8")
    return hashlib.sha256(material).hexdigest()


class MfaService:
    """Manages encrypted TOTP enrollments, clock-skew windows, replay rejection, and recovery codes."""

    def __init__(
        self,
        config: AccessPolicyConfig,
        session_factory: Callable[[], Session],
        *,
        clock: Callable[[], int] | None = None,
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._clock = clock or utc_now_epoch

    def _fernet(self) -> Fernet:
        env_var = self._config.mfa.encryption_key_env_var
        if not env_var:
            raise MfaError("mfa.encryption_key_env_var is not configured")
        key_raw = os.getenv(env_var, "").strip()
        if not key_raw:
            raise MfaError(f"MFA encryption key environment variable '{env_var}' is missing")
        try:
            return Fernet(key_raw.encode("utf-8"))
        except Exception as exc:
            raise MfaError("Configured MFA encryption key is not a valid Fernet key") from exc

    def _tables(self, session: Session) -> tuple[Table, Table]:
        bind = session.get_bind()
        names = set(inspect(bind).get_table_names())
        if MFA_ENROLLMENTS_TABLE_NAME not in names or MFA_USED_TOKENS_TABLE_NAME not in names:
            raise MfaError("MFA tables do not exist; run migration m002 upgrade")
        meta = MetaData()
        return (
            Table(MFA_ENROLLMENTS_TABLE_NAME, meta, autoload_with=bind),
            Table(MFA_USED_TOKENS_TABLE_NAME, meta, autoload_with=bind),
        )

    def enroll_actor(
        self,
        actor: str,
        *,
        num_recovery_codes: int = 8,
        secret_override: str | None = None,
    ) -> MfaEnrollmentResult:
        """Enroll an actor with an encrypted TOTP secret and salted-hashed recovery codes."""
        actor_clean = actor.strip()
        if not actor_clean:
            raise MfaError("actor must be non-empty")
        if not 0 <= num_recovery_codes <= 20:
            raise MfaError("num_recovery_codes must be between 0 and 20")

        fernet = self._fernet()
        secret = secret_override or pyotp.random_base32()
        encrypted_secret = fernet.encrypt(secret.encode("utf-8")).decode("utf-8")

        plaintext_codes: list[str] = []
        hashed_entries: list[dict[str, str]] = []
        for _ in range(num_recovery_codes):
            raw = secrets.token_hex(4).upper()
            formatted = f"{raw[:4]}-{raw[4:]}"
            salt = secrets.token_hex(16)
            plaintext_codes.append(formatted)
            hashed_entries.append({"salt": salt, "digest": _hash_recovery_code(salt, formatted)})

        now = self._clock()
        with self._session_factory() as session:
            enrollments, _ = self._tables(session)
            existing = session.execute(
                select(enrollments.c.id).where(enrollments.c.actor == actor_clean)
            ).first()
            values = {
                "actor": actor_clean,
                "encrypted_secret": encrypted_secret,
                "recovery_code_hashes": json.dumps(hashed_entries),
                "enabled": True,
                "created_at": now,
            }
            if existing is None:
                session.execute(enrollments.insert().values(**values))
            else:
                session.execute(
                    enrollments.update().where(enrollments.c.actor == actor_clean).values(**values)
                )
            session.commit()

        uri = pyotp.TOTP(secret).provisioning_uri(name=actor_clean, issuer_name=self._config.mfa.issuer)
        return MfaEnrollmentResult(
            actor=actor_clean,
            provisioning_uri=uri,
            recovery_codes=tuple(plaintext_codes),
        )

    def _consume_recovery_code(
        self,
        session: Session,
        enrollments: Table,
        actor: str,
        raw_hashes_json: str,
        presented_code: str,
    ) -> tuple[bool, str]:
        try:
            entries = json.loads(raw_hashes_json)
        except ValueError:
            return False, "Corrupted recovery store"
        if not isinstance(entries, list):
            return False, "Corrupted recovery store"

        matched_index: int | None = None
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict):
                continue
            salt = str(entry.get("salt", ""))
            expected_digest = str(entry.get("digest", ""))
            if not salt or not expected_digest:
                continue
            candidate_digest = _hash_recovery_code(salt, presented_code)
            if secrets.compare_digest(candidate_digest.encode("utf-8"), expected_digest.encode("utf-8")):
                matched_index = idx

        if matched_index is None:
            return False, "Invalid MFA code"

        remaining = [item for idx, item in enumerate(entries) if idx != matched_index]
        session.execute(
            enrollments.update()
            .where(enrollments.c.actor == actor)
            .values(recovery_code_hashes=json.dumps(remaining))
        )
        session.commit()
        return True, "Recovery code verified (single-use consumed)"

    def verify(self, actor: str, code: str | None) -> tuple[bool, str]:
        """Verify a 6-digit TOTP code (with replay protection & skew window) or recovery code."""
        if not code or not code.strip():
            return False, "MFA code is required"
        actor_clean = actor.strip()
        code_clean = code.strip()

        try:
            fernet = self._fernet()
        except MfaError as exc:
            return False, str(exc)

        with self._session_factory() as session:
            try:
                enrollments, used_tokens = self._tables(session)
            except MfaError as exc:
                return False, str(exc)

            row = session.execute(
                select(
                    enrollments.c.encrypted_secret,
                    enrollments.c.recovery_code_hashes,
                    enrollments.c.enabled,
                ).where(enrollments.c.actor == actor_clean)
            ).first()

            if row is None or not bool(row.enabled):
                return False, "Actor is not enrolled in MFA"

            # Check single-use recovery code if non-6-digit format
            if not (len(code_clean) == 6 and code_clean.isdigit()):
                return self._consume_recovery_code(
                    session,
                    enrollments,
                    actor_clean,
                    str(row.recovery_code_hashes),
                    code_clean,
                )

            try:
                secret = fernet.decrypt(str(row.encrypted_secret).encode("utf-8")).decode("utf-8")
            except (InvalidToken, UnicodeDecodeError):
                return False, "MFA secret decryption failed"

            totp = pyotp.TOTP(secret)
            now = self._clock()
            skew = self._config.mfa.valid_window
            matched_step: int | None = None
            for offset in range(-skew, skew + 1):
                candidate_time = now + (offset * totp.interval)
                if candidate_time < 0:
                    continue
                expected_otp = totp.at(candidate_time)
                if secrets.compare_digest(code_clean.encode("utf-8"), expected_otp.encode("utf-8")):
                    matched_step = int(candidate_time // totp.interval)
                    break

            if matched_step is None:
                return False, "Invalid or expired TOTP code"

            step_digest = hashlib.sha256(f"{actor_clean}:{matched_step}".encode("utf-8")).hexdigest()
            try:
                session.execute(
                    used_tokens.insert().values(
                        actor=actor_clean,
                        step_digest=step_digest,
                        used_at=now,
                    )
                )
                session.commit()
            except IntegrityError:
                session.rollback()
                return False, "TOTP code already used (replay rejected)"

            return True, "TOTP verified"
