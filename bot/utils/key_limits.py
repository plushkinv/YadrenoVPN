"""Shared display labels for key duration and traffic limits."""

from localization import text as _tr


def format_duration_days(days: int) -> str:
    """Return a localized validity label; zero means unlimited."""
    normalized = int(days)
    if normalized > 0:
        return _tr(
            "key_plans.duration_text.2",
            p0=f"{normalized}",
            count=normalized,
        )
    return _tr("key_plans.duration_text.1")


def format_traffic_gb(gigabytes: int) -> str:
    """Return a localized traffic label; zero means unlimited."""
    normalized = int(gigabytes)
    if normalized > 0:
        return _tr("key_plans.traffic_text.2", p0=f"{normalized}")
    return _tr("key_plans.traffic_text.1")


__all__ = ["format_duration_days", "format_traffic_gb"]
