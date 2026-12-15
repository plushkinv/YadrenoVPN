"""Video guides shown on stock Telegram administrator screens."""

from localization import text as _tr

from bot.utils.text import escape_html


SETTINGS_OVERVIEW = ('_plVw1ynynw', 'admin_videos.settings')
MINI_APP_SETUP = ('Gct_DfnzMu0', 'admin_videos.mini_app')
SERVER_MIGRATION = ('zNtAzEcV-cI', 'admin_videos.migration')
AGENT_MODES = ('riXyrDivTa8', 'admin_videos.agent')
CUSTOMIZATION_GUIDES = (
    ('acEKzkScwwc', 'admin_videos.covers'),
    ('GC4o2DUSB6Q', 'admin_videos.emoji'),
)
SERVER_CONNECTION = ('BO1CGZ1W30k', 'admin_videos.server')
PLATEGA_PAYMENTS = ('sP5sVtbxbXI', 'admin_videos.platega')


def video_guides(*videos: tuple[str, str]) -> str:
    """Render a localized heading and one descriptive YouTube link per line."""
    lines = [_tr('admin_videos.heading')]
    for video_id, title_key in videos:
        title = escape_html(_tr(title_key))
        lines.append(f'<a href="https://www.youtube.com/watch?v={video_id}">{title}</a>')
    return '\n'.join(lines)
