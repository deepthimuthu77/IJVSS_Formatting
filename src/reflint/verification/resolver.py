"""Generalized metadata resolver with confidence-based outcomes."""
from dataclasses import dataclass, asdict
from .crossref_verify import verify


@dataclass(frozen=True)
class Resolution:
    status: str
    confidence: str
    doi: str | None
    source: str
    reasons: list[str]

    def to_dict(self):
        return asdict(self)


class CrossrefAdapter:
    name = 'Crossref'

    def resolve(self, parsed, connection):
        result = verify(parsed, connection)
        if result.get('status') == 'verified':
            return Resolution('verified', 'high', result.get('doi'), self.name,
                              result.get('reasons', []))
        reasons = result.get('reasons', [])
        # A metadata mismatch is useful as a suggestion, but not safe to apply.
        if result.get('doi'):
            return Resolution('needs_approval', 'medium', result['doi'], self.name, reasons)
        return Resolution('unresolved', 'low', None, self.name, reasons)


class Resolver:
    """Run metadata adapters in order and return the strongest resolution."""

    def __init__(self, adapters=None):
        self.adapters = adapters or [CrossrefAdapter()]

    def resolve(self, parsed, connection):
        results = [adapter.resolve(parsed, connection) for adapter in self.adapters]
        rank = {'high': 3, 'medium': 2, 'low': 1}
        best = max(results, key=lambda result: rank[result.confidence],
                   default=Resolution('unresolved', 'low', None, 'none', ['No resolver configured']))
        if best.confidence == 'low' and not best.reasons:
            best = Resolution('no_verified_doi', 'low', None, best.source,
                              ['No verified DOI found'])
        return best
