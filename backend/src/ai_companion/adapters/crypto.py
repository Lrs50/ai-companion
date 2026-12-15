import json
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from ai_companion.domain.errors import ValidationError


class FernetSecretCipher:
    def __init__(self, key: bytes) -> None:
        self._fernet = Fernet(key)

    def encrypt(self, plaintext: str) -> str:
        return self._fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self._fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValidationError(
                "Unable to decrypt stored extension credentials. Check ENCRYPTION_KEY."
            ) from exc

    def encrypt_dict(self, data: dict[str, str]) -> str:
        return self.encrypt(json.dumps(data, sort_keys=True))

    def decrypt_dict(self, ciphertext: str | None) -> dict[str, str]:
        if not ciphertext:
            return {}
        raw = self.decrypt(ciphertext)
        loaded = json.loads(raw)
        if not isinstance(loaded, dict):
            return {}
        return {str(k): str(v) for k, v in loaded.items()}


def resolve_fernet_cipher(configured_key: str, key_file: Path) -> FernetSecretCipher:
    trimmed = configured_key.strip()
    if trimmed:
        return FernetSecretCipher(trimmed.encode("ascii"))

    if key_file.is_file():
        existing = key_file.read_text(encoding="utf-8").strip()
        if existing:
            return FernetSecretCipher(existing.encode("ascii"))

    generated = Fernet.generate_key()
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_text(generated.decode("ascii"), encoding="utf-8")
    return FernetSecretCipher(generated)
