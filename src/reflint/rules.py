"""Approved IJVSS policy shared by validation and editing."""
import json
from pathlib import Path

RULES = json.loads(Path(__file__).with_name('ijvss_rules.json').read_text(encoding='utf8'))
TITLE_SEPARATOR = {'comma': ',', 'period': '.'}


def title_separator():
    return next(name for name, value in TITLE_SEPARATOR.items()
                if value == RULES['title_separator'])
