# Shared helper functions. Pure, stateless, imported wherever needed.
from datetime import UTC, datetime


def utcnow():
    """Timezone-aware current UTC timestamp."""
    return datetime.now(UTC)


def tail(text, lines=30):
    """Last `lines` non-blank lines of `text`, for readable error messages."""
    kept = [line for line in (text or "").splitlines() if line.strip()]
    return "\n".join(kept[-lines:])
