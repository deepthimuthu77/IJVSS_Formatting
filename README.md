# RefLint — IJVSS reference review

RefLint checks and formats the references section of IJVSS manuscripts. The
project has two deliverables: a Word task pane and a local-first web interface
for uploading `.docx` files and downloading a reviewed copy.

Both interfaces use the same Python validation engine. Manuscripts are not
stored permanently; uploaded files and temporary results are deleted when a
processing session ends.

## What it checks

- Journal/article, conference, book, chapter, thesis and technical-report types.
- Author punctuation, title separators and final full stops.
- Journal, book and proceedings italics and approved abbreviations.
- Volume, issue, page-range and article-number format.
- ISBN priority when page ranges are available.
- DOI syntax, hidden characters, HTTPS normalization and metadata matches.
- Missing, duplicate, uncited and incorrectly numbered references.

Crossref is used for DOI and bibliographic verification. A local SQLite cache
reduces repeated requests. Crossref metadata is evidence for identity; IJVSS
rules remain the source of formatting decisions.

## Correction levels

- **Automatic:** safe punctuation, spacing and DOI normalization.
- **Suggested:** journal abbreviation, italics, volume/issue and
  article-number changes, shown for editor approval.
- **Review only:** ambiguous type, conflicting metadata, uncertain DOI, or
  page-versus-article-number decisions.

Every correction records its rule, source, confidence and original text. The
Word add-in supports refresh, clear and undo-safe markup. Highlights are only
used for items requiring review.

## Word add-in

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
mkdir -p addin/certs
mkcert -install
mkcert -cert-file addin/certs/localhost.pem \
  -key-file addin/certs/localhost-key.pem localhost 127.0.0.1
PYTHONPATH=src .venv/bin/python -m reflint.addin_api \
  --cert addin/certs/localhost.pem \
  --key addin/certs/localhost-key.pem
```

Open `https://localhost:8765/health`, then sideload `addin/manifest.xml` in
Word for the web. Open a manuscript and select **Scan References**. The
document should have a standalone `References` heading and one reference per
paragraph.

The pane can apply safe corrections, refresh highlights, clear RefLint markup,
and navigate to each affected reference. Uncheck automatic corrections for a
read-only scan. If the ML model is unavailable, rule validation continues to
work.

### Optional GROBID extraction

The built-in parser reads the printed authors, date, title, source and
numbered suffix. It keeps character positions and competing title boundaries.
It works without Docker. With GROBID, the parser fills missing fields and
reports the two readings separately. Conflicting boundaries stay in review
unless resolved by independent evidence. The IJVSS checker controls edits.
Only a printed DOI can trigger direct lookup. A fragmented DOI is held for review.

For optional GROBID extraction, install Docker and choose a service in the
repository root. Each command downloads a pinned image on first use.

| Hardware preference | Installation and startup | Local port |
| --- | --- | --- |
| Lower memory | `docker compose up -d crf` | 18070 |
| Higher extraction accuracy on CPU | `docker compose up -d deep` | 18071 |
| Switch freely between both | `docker compose up -d crf deep` | Both |

Choose **Reference extraction** in the pane before scanning. Changing the
selection applies to the next scan. Both services run on the API host and
neither requires a GPU. To release memory, use `docker compose stop crf`
or `docker compose stop deep`. Changing the selection alone does not stop a
container. If a selected service is down, the pane reports incomplete
extraction and keeps the ordinary scan findings.

Extraction reads the final reference text after the optional punctuation
passes. The additional review is read-only. Clear the automatic punctuation
checkbox for a read-only scan. If you enable **Check supplied DOIs**, RefLint
looks up the printed identifiers in its cache and sends uncached identifiers
to Crossref while GROBID parses the text. Without that option no online
requests are made by extraction. References without a DOI use local rules
unless you also enable title search. That option sends unresolved extracted
titles to Crossref and caches the results locally. RefLint checks the returned
authors, dates and publication details before clearing a warning. It never
inserts a DOI during extraction.
The separate **Find and verify DOIs** action can search by title or citation.
An identity match does not certify IJVSS formatting or resolve every field.
After extraction, select a field in the review toolbar to inspect its extracted
value alongside available Crossref evidence. A reference can appear in several
filters. These checks leave the original warnings and the manuscript intact.

The extraction API returns a `decisions` map alongside the extracted fields.
It records what matched Crossref, what is equivalent, what was only observed
in print and what remains unresolved. For example, a journal abbreviation can
be equivalent even when the page range disagrees. An issue omitted in print
stays omitted. DOI identity, source formatting and editorial approval remain
separate checks. An identity conflict always stays in review.

With either GROBID variant, the pane shows one glassbox per reference.
**Formatting review** covers disputed operations and edits needing approval.
**Verification review** covers unresolved bibliographic evidence.
**Any human review** counts their union once. Preview-only suggestions may
still take a manual action even when there is no unresolved decision.

The extraction response includes a `glassbox` with `operations`, `omitted`,
`verification`, `formatting_review` and `needs_review`. Each operation records
its rule, dependencies, original span, reason, source and confidence.
Only `auto` operations are eligible for the existing opt-in minor corrections.
Word applies at most one per paragraph before rescanning. An independent
year punctuation fix can proceed while the page range remains disputed.
`preview` shows a suggestion, `approve` requires editorial consent, `review`
holds a disputed operation and `skip` leaves the text alone. A missing DOI
does not require formatting. A confirmed omitted issue stays omitted even
when Crossref lists one. Printed discrepancies and missing essential fields
still need verification. Rules-only scans do not require GROBID.

The `applicability` map distinguishes fields that are present, optional,
inapplicable, missing and required, or still uncertain. The glassbox
`evidence` map distinguishes provider gaps from disagreements and equivalent
values. For example, a printed book with a recognized publisher can be
recognized without adding a publication city. A spelling variant in a DOI
title needs a matching year, authors, journal and printed numeric details.
An ambiguous year or different surname remains a verification concern.

A `linked` formatting warning points to a shared verification task. Its
original scan finding and field evidence remain available for diagnosis.
The **Review or preview action** filter includes suggestions awaiting manual
action, even when no unresolved editorial decision remains. The API exposes
this broader count through the per-reference `glassbox.needs_action` flag.

## Local web interface

The web interface will provide the same workflow without Word:

```text
Upload .docx → scan locally → review corrections → download .docx
```

It will support single and batch uploads, offline rule checks, optional online
Crossref verification, confidence filters, per-reference approval, and a
downloadable audit report. No hosted service is required for local processing.
Netlify and Render remain optional demo/deployment targets only.

## Repository layout

```text
addin/                 Word task pane and manifest
src/reflint/           Shared parser, rules, API and correction engine
tests/                 Python and Word-markup tests
data/ijvss_bibliography_samples.jsonl
data/reference_type_logistic.joblib
```

Generated reports, caches, review documents, training exports, Python caches,
and temporary uploads are ignored and are not part of the deliverable.

## Development commands

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
node --test tests/review_markup.test.cjs
```

Inspect one document as structured findings:

```bash
PYTHONPATH=src python3 -m reflint.highlight --findings-json path/to/paper.docx
```

The command-line workflow remains available for regression testing, but the
Word add-in and local web interface are the supported user-facing deliverables.

## Privacy and external lookups

Rule-only checks run locally. Online verification sends only extracted
bibliographic query text to Crossref or another configured metadata provider.
The original manuscript is not uploaded to those services. Lookups have
timeouts, retries, caching and an offline fallback.

## Model fallback

The logistic-regression model is used only when deterministic reference-type
rules are uncertain. It does not override formatting rules or metadata
verification. A prediction below the confidence threshold is shown as a
suggestion rather than applied automatically.
