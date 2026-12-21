"""Structured results for the existing reference checker."""
from dataclasses import asdict, dataclass
import re
from .check import check
from .rules import RULES, title_separator


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: str
    start: int | None
    end: int | None
    message: str
    suggestion: str | None
    color: str

    def to_dict(self):
        return asdict(self)


def validate_reference(text, italics, separator=None):
    """Offsets index the stripped reference text. Unknown locations are null."""
    marks = []
    messages = check(text, italics, separator or title_separator(), marks)
    results = []
    covered = set()
    for start, end, color, message in marks:
        if message in ('Check journal italics', 'Review italics in article title'):
            rule = 'JOURNAL_ITALICS' if message == 'Check journal italics' else 'TITLE_ITALICS'
            suggestion = 'Italicise journal name' if rule == 'JOURNAL_ITALICS' else None
        elif 'before year' in message or 'after year' in message:
            rule, suggestion = 'YEAR_PUNCTUATION', 'Use a full stop'
        elif 'title' in message:
            rule, suggestion = 'TITLE_SEPARATOR', 'Use a comma after the title'
        elif 'volume' in message:
            rule, suggestion = 'VOLUME_SEPARATOR', 'Check the comma separator'
        elif 'final full stop' in message:
            rule, suggestion = 'FINAL_STOP', 'Add a full stop'
        else:
            rule, suggestion = 'REFERENCE_REVIEW', None
        results.append(Finding(rule, 'warning' if message.startswith('Review') else 'error',
                               start, end, message, suggestion, color))
        covered.add(message)
    for message in messages:
        base = message.split(' [', 1)[0]
        if base not in covered:
            results.append(Finding('REFERENCE_REVIEW', 'warning', None, None,
                                   message, None, 'yellow'))
    doi = re.search(r'10\.\d{4,9}/[^\s]+', text)
    if doi:
        start = doi.start()
        prefix = RULES['doi_prefix']
        if text[max(0,start-len(prefix)):start] != prefix:
            results.append(Finding('DOI_HTTPS', 'error', start, doi.end(),
                                   'DOI must use the HTTPS doi.org prefix',
                                   prefix + doi.group().rstrip('.,'), 'yellow'))
    else:
        results.append(Finding('DOI_LOOKUP', 'warning', None, None,
                               'No DOI found. Verify through Crossref before adding one.',
                               None, 'yellow'))
    return results
