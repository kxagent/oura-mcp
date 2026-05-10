"""Log redaction — strips tokens, refresh tokens, auth codes from log records."""

from __future__ import annotations

import logging
import re


_REDACT_PATTERNS = [
    re.compile(r"Bearer\s+\S+", re.IGNORECASE),
    re.compile(r'"(access|refresh)_token"\s*:\s*"[^"]+"'),
    re.compile(r"code=\S+"),
    re.compile(r"code_verifier=\S+"),
]
_REDACTED = "[REDACTED]"


def _redact(s: str) -> str:
    for pat in _REDACT_PATTERNS:
        s = pat.sub(_REDACTED, s)
    return s


class RedactingFilter(logging.Filter):
    """Strip bearer tokens, refresh tokens, auth codes from msg + args."""

    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        if isinstance(record.msg, str):
            record.msg = _redact(record.msg)
        if record.args:
            try:
                record.args = tuple(
                    _redact(a) if isinstance(a, str) else a for a in record.args
                )
            except TypeError:
                # record.args may be a dict; redact string values
                if isinstance(record.args, dict):
                    record.args = {
                        k: (_redact(v) if isinstance(v, str) else v)
                        for k, v in record.args.items()
                    }
        return True


def install_redacting_filter() -> None:
    """Install RedactingFilter on the root logger."""
    logging.getLogger().addFilter(RedactingFilter())
