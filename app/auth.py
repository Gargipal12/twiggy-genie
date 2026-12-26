"""Password hashing and bearer tokens. Only hashes are stored."""
import hashlib
import hmac
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Token, User


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(s: Session, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    s.add(Token(token_hash=_h(token), user_id=user_id))
    return token


def user_for_token(s: Session, token: str) -> User | None:
    return s.scalar(select(User).join(Token, Token.user_id == User.id)
                    .where(Token.token_hash == _h(token)))
