"""Structured results for the existing reference checker."""
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
import re
from .check import check
from .crossref_verify import normal
from .doi import find_doi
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


def validate_reference(text, italics, separator=None, *, doi_titles=None):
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
    doi = find_doi(text)
    if doi:
        prefix = RULES['doi_prefix']
        if doi.malformed:
            suggestion = prefix + doi.identifier if doi.identifier else 'Verify the DOI against the publisher'
            results.append(Finding('DOI_MALFORMED', 'error', doi.start, doi.end,
                                   'Malformed DOI. Check for hidden characters or an incomplete identifier.',
                                   suggestion, 'yellow'))
        elif doi.prefix != prefix:
            results.append(Finding('DOI_HTTPS', 'error', doi.identifier_start, doi.end,
                                   'DOI must use the HTTPS doi.org prefix',
                                   prefix + doi.identifier, 'yellow'))
        published_title = (doi_titles or {}).get((doi.identifier or '').casefold())
        if published_title and doi_title_mismatch(text[:doi.start], published_title):
            results.append(Finding('DOI_TITLE_MISMATCH', 'error', doi.start, doi.end,
                                   f'Review DOI mismatch. Crossref lists the title “{published_title}”.',
                                   'Verify the intended work before replacing the DOI', 'yellow'))
    else:
        results.append(Finding('DOI_LOOKUP', 'warning', None, None,
                               'No DOI found. Verify through Crossref before adding one.',
                               None, 'yellow'))
    # IJVSS author policy: do not insert a serial comma before the final "and".
    year = re.search(r'\b(?:19|20)\d{2}\b', text)
    author_end = year.start() if year else min(len(text), 220)
    author_text = text[:author_end]
    serial = re.search(r',\s+and\s+', author_text, re.I)
    if serial:
        results.append(Finding('AUTHOR_SERIAL_COMMA', 'error', serial.start(), serial.end(),
                               'Comma present before and in author list',
                               'Remove the comma before and', 'yellow'))
    # Volume/issue and article-number tokens have a strict abbreviated form.
    if re.search(r'\bvol(?:ume)?\.?\s*\d+|\bno\.?\s*\d+', text, re.I):
        results.append(Finding('VOLUME_ISSUE_FORMAT', 'error', None, None,
                               'Incorrect volume and issue format',
                               'Use numeric format: volume(issue), volume, or volume(issue), article', 'yellow'))
    if re.search(r'\bArt\.?\s*no\.?\s*\d+', text, re.I):
        results.append(Finding('ARTICLE_NUMBER_FORMAT', 'error', None, None,
                               'Incorrect article number format',
                               'Use the article number as digits only', 'yellow'))
    return results


def doi_title_mismatch(citation, published_title):
    year = re.search(r'\b(?:19|20)\d{2}\b', citation)
    if not year:
        return False
    cited = normal(citation[year.end():])
    published = normal(published_title)
    if len(cited) < 20 or len(published) < 20 or f' {published} ' in f' {cited} ':
        return False
    # The title normally follows the year. Compare prefixes so that abbreviated
    # containers, subtitles, and other citation fields do not dominate the score.
    words = len(published.split())
    words_in_citation = cited.split()
    best = max(SequenceMatcher(None, published, ' '.join(words_in_citation[:count])).ratio()
               for count in range(max(1, words - 2), words + 3))
    return best < .72
