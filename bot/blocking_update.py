"""The ordered transition release also retains the database boundary."""
from web_tools.native import LEGACY, NATIVE
from web_tools.release import active_site

BLOCKING_MESSAGE = None


def web_transition_required() -> bool:
    return active_site().get('format_version') == LEGACY


def check_unblock_conditions() -> bool:
    from database.migrations import LATEST_VERSION, get_current_version

    return get_current_version() >= LATEST_VERSION and active_site().get('format_version') == NATIVE
