"""Human-readable capture times; exact instants remain in capture metadata."""
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def capture_time(value, timezone='America/Los_Angeles'):
    raw = str(value or '')
    try:
        instant = datetime.fromisoformat(raw.replace('Z', '+00:00'))
        if len(raw) == 10:
            return instant.strftime('%b %-d, %Y')
        if instant.tzinfo is None:
            return raw  # An offset-free timestamp does not establish an instant.
        return instant.astimezone(ZoneInfo(timezone)).strftime('%b %-d, %Y at %-I:%M %p %Z')
    except (ValueError, ZoneInfoNotFoundError):
        return raw
