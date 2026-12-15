"""Read-only facts used by installed customization inspection."""
from localization import LANGUAGES, language
from web_tools import paths
from web_tools.editor_files import checked_info


def describe(project_root=None):
    code = language()
    catalog_directory = 'src/i18n/locales'
    catalog_path = f'custom_web/{catalog_directory}/{code}.json'
    try:
        catalog_file = paths.local_path(project_root or paths.PROJECT_ROOT, catalog_path)
        checked_info(catalog_file.lstat(), path=catalog_file)
    except (OSError, ValueError):
        catalog_path = None

    return {
        'installation_language': code,
        'web_catalog_path': catalog_path,
        'installation_language_mutable': False,
        'supported_languages': list(LANGUAGES),
        'telegram_storage': ['pages', 'user_ui_texts', 'settings'],
        'application_template': {
            'catalog_directory': catalog_directory,
            'runtime': 'src/i18n/runtime.ts',
            'sdk': '@ui/i18n',
            'settings_field': 'language',
            'settings_field_readonly': True,
            'application_language_override': 'setApplicationLanguage',
        },
        'system_catalogs_mutable': False,
    }
