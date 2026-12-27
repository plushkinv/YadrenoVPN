"""Telegram button captions measured in code points at whole emoji boundaries."""
from __future__ import annotations

import unicodedata
from typing import Any


MAX_LABEL_LENGTH = 64


def _continuation(char: str) -> bool:
    return (unicodedata.category(char).startswith('M') or char == '\u200d'
            or 0x1F3FB <= ord(char) <= 0x1F3FF or 0xE0020 <= ord(char) <= 0xE007F)


def label_boundary(text: str, end: int) -> bool:
    """Share the same emoji boundary for clipping and icon replacement."""
    if not end:
        return True
    if text[end - 1] == '\u200d':
        return False
    if end == len(text):
        return True
    if _continuation(text[end]):
        return False
    if 0x1F1E6 <= ord(text[end]) <= 0x1F1FF:
        start = end
        while start and 0x1F1E6 <= ord(text[start - 1]) <= 0x1F1FF:
            start -= 1
        return (end - start) % 2 == 0
    return True


def clip_label(text: str, limit: int = MAX_LABEL_LENGTH) -> str:
    """Keep the longest fitting prefix without cutting a joined emoji or a flag."""
    if len(text) <= limit:
        return text
    end = max(0, limit)
    while not label_boundary(text, end):
        end -= 1
    return text[:end].rstrip()


def prepare_label(value: str, target: str, warnings: list[dict[str, Any]],
                  *, literal_length: int | None = None) -> str:
    """Keep templates intact. Only static captions have a known final value."""
    if not isinstance(value, str) or not value.strip() or '\n' in value or '\r' in value:
        raise ValueError(f'{target} must be a non-empty single-line button label')
    size = len(value) if literal_length is None else literal_length
    if size <= MAX_LABEL_LENGTH:
        return value
    warning = {'target': target, 'limit': MAX_LABEL_LENGTH, 'reason': 'button label length limit'}
    if size < len(value):
        warnings.append({**warning, 'code': 'label_will_be_truncated', 'literal_length': size,
                         'message': 'Template preserved. The rendered label will be shortened.'})
        return value
    label = clip_label(value) or clip_label(value.lstrip()) or '…'
    warnings.append({**warning, 'code': 'label_truncated', 'original_length': size, 'label': label})
    return label
