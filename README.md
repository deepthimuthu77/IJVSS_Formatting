# RefLint — IJVSS reference review

RefLint checks and formats the references section of IJVSS manuscripts. The
project has two deliverables: a Word task pane and a local-first web interface
for uploading `.docx` files and downloading a reviewed copy.

Both interfaces use the same Python validation engine. To get started
without Word, [launch the local workspace](#local-web-interface) and choose
**Try an example**. The local server processes uploads in memory.

See the [editor workflow and feature gaps](docs/product-review.md) for web and Word coverage, limitations and priorities.

## What it checks

- Journal/article, conference, book, chapter, thesis and technical-report types.
- Author punctuation, title separators and final full stops.
- Direct italic formatting on identifiable journal, book and proceedings spans.
- Volume, issue, page-range and article-number format.
- DOI syntax, hidden characters, HTTPS normalization and metadata matches.

Crossref is used for DOI and bibliographic verification. A local SQLite cache
reduces repeated requests. Crossref metadata is evidence for identity; IJVSS
rules remain the source of formatting decisions.

## Correction levels

- **Opt-in corrections** cover high-confidence punctuation with a unique anchor.
- **Editor approval** covers proposals such as italicising a publication,
  using a known journal abbreviation, formatting volume and issue, putting
  a labelled volume before pages, keeping pages over an ISBN, and linking
  a verified DOI.
- **Review only** covers conflicting evidence, uncertain identifiers, and
  numeric locators that cannot be confirmed as article numbers.

The shared planner recognises journal, article, conference, book and thesis
layouts. For example, a printed `Vol. 12, No. 2, 45-53` can become
`12(2), 45-53` without changing the numbers. The proposal includes the
formatted reference, the exact edits and a separate list of evidence gaps.
Incomplete layouts still get field checks. Unidentified spans are left in
place. Other source types have checks but no complete formatting template.

Every correction records its rule, source, confidence and original text. The
Word add-in supports refresh, clear and undo-safe markup. Highlights are only
used for items requiring review.

## Review in the browser or Word

**Focus** lets you inspect one reference at a time. Use Alt + Left or Right
outside text inputs to navigate. Skip leaves the current reference unchanged.
The primary action covers the displayed number of remaining eligible edits.
Individual controls let you accept just one. Word navigates to the matching
text when the location is unique and otherwise selects the paragraph.

The three-dot menu jumps to the next edit, verification or field evidence.
Hover or focus an edit to highlight its location. Reduced motion turns off
animated navigation and pointer effects.

**Possible duplicates** appears in the field filter when references share a
printed DOI or repeat the same text after case and whitespace normalization.
Open Verification to jump to the related reference. The jump switches to the
duplicates filter if the other reference was hidden. A repeated DOI may be
a copied identifier. RefLint keeps both entries and leaves the check open.

**Table** compares originals with all eligible proposals. Expand a row for
individual edits. Pick a page or all filtered results across pages. Hidden
rows remain picked but are excluded from confirmation. **Review batch**
lists exactly what you picked. Approval leaves verification questions open.
**Mark reviewed** is a separate progress marker.

- In the browser, approval selects edits for a copy. Undo the last approval
  from its banner or change individual selections before downloading.
- In Word, confirm to write to the open document. RefLint clears its own
  review markup before editing, checks every selected range before sending
  replacements and rescans once afterward. A changed, ambiguous or complex
  target can stop the batch. Apply overlapping Word ranges individually.
  A Word error during writing can leave partial changes. Check the result
  and use Word Undo as needed.

## Check a manuscript and resume a review

- **Match in-text citations locally** checks paragraphs before References in
  a Word document. Open **Citations** to see missing and ambiguous matches.
  Word can select the corresponding body paragraph. The browser shows the
  paragraph number. The citation filter also surfaces possibly uncited entries.
  Author-year and bracketed-number citations are supported. Numbered citations
  use explicit labels when present and otherwise assume reference order.
  No uncited warnings are inferred if no supported citations are found.
  Pasted lists, footnotes and arbitrary table layouts lack this coverage.
- **Possible duplicates** also finds similar titles with the same first
  author and year. Compare the entries before deciding whether separate versions
  are intentional. RefLint never merges entries.
- **Verify printed DOIs with Crossref** checks publication notices too.
  A retraction or expression of concern stays visible in Verification.
  No reported notice is not proof that a work remains current.
  Enable title search for missing DOIs to compare up to five candidates.
  Selecting a preference and adding a reason records evidence only.
- **Import BibTeX, RIS or CSL JSON** accepts UTF-8 files up to 1 MB and
  1,000 records on the local server. Use **Review imported references** in
  the browser for a plain-text review, or load a library alongside a manuscript.
  Word exposes the importer in **Scan settings**. Compare records by DOI or title
  in Verification, or copy individual entries. The import does not insert
  fields into Word. Expand custom BibTeX macros first. Keep the source library
  for metadata that has no plain-text equivalent.
- **Session** saves the current document's review file. For restricted Word
  downloads, save the recovery text privately instead. Scan the same original
  with the same settings, open Session and load the file or paste its recovery
  text. RefLint checks the source and proposed edits. Restored edits return
  as picks. Inspect **Table** and approve again. Reimport any evidence library
  separately. The file holds decisions, DOI preferences and notes, so it may
  contain sensitive information. No background manuscript storage is added.
- The undo and redo arrows keep up to 50 review decisions per scan. In Word
  they are inside Session. Use native Word Undo and Redo for document changes,
  then rescan. A saved review file cannot revert an edited manuscript.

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
Word for the web. For desktop Word, use Microsoft's
[Windows sideloading instructions](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/create-a-network-shared-folder-catalog-for-task-pane-and-content-add-ins)
with the supplied PNG manifest icon. Open a manuscript and select **Scan references**. The
document should have a standalone `References` heading and one reference per
paragraph.

The pane opens the first reference directly. Choose **List**
to search or filter the list, then press Enter on a reference to return to
its details. The progress bar counts references marked reviewed. The pane
can apply safe corrections, refresh highlights, clear RefLint markup,
and navigate to each affected reference. Scans start read-only. Select a
proposed edit to apply it and rescan. Bulk punctuation
correction is opt-in under **Scan settings**. Complex Word runs can require
manual editing. The shared parser works with the optional classifier disabled.

The pane sends the References section in batches of up to 100 entries,
including formatting. It checks the returned text against the original Word
paragraphs before using the results for navigation or edits. Blank lines
keep their positions in the document. Separate DOI lookups use smaller
batches of up to 20 entries.

The Word API accepts browser requests from the local HTTPS pane by default.
For a separately hosted pane set `REFLINT_WORD_ORIGINS` on the API to its
exact HTTPS origin, including a nonstandard port if used. Separate multiple
origins with commas and omit trailing slashes. Configure the API address
in `addin/config.js`. Keep the local upload service on loopback. For remote use,
place the Word API behind an authenticated HTTPS gateway with request limits.
The origin check does not authenticate clients.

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

Choose **Reference parser** under **Scan settings** before scanning. Changing the
selection applies to the next scan. Both services run on the API host and
neither requires a GPU. To release memory, use `docker compose stop crf`
or `docker compose stop deep`. Changing the selection alone does not stop a
container. If a selected service is down, the pane reports incomplete
extraction and keeps the ordinary scan findings. In the browser, switch to
**RefLint · Local** and try again. A failed file does not block the rest of a batch.

Word rescans after each punctuation pass. If you enable
**Verify printed DOIs with Crossref**, RefLint
looks up the printed identifiers in its cache and sends uncached identifiers
to Crossref while GROBID parses the text. Without that option no online
requests are made by extraction. References without a DOI use local rules
unless you also enable title search. That option sends eligible extracted
titles, including those of otherwise clean references, to Crossref and caches the results locally. RefLint checks the returned
authors, dates and publication details before clearing a warning. A unique corroborated candidate can be approved as an HTTPS link.
The scan itself leaves the document unchanged.
The separate Word action **Find and verify DOIs** uses the same verification
and edit planner with the local parser. It queries printed DOIs or extracted
titles and never falls back to sending the entire citation.
For missing identifiers the candidate must be unique and agree on title,
author surnames and year. Supporting evidence depends on the source.
Journal articles require the venue and printed numeric details. Books need
a matching ISBN, conferences need the event name and place, and theses need
the institution listed as the dissertation publisher. Insufficient evidence
keeps the DOI out of the copy.
An empty or unavailable optional title search leaves local checks in place.
The verification panel shows the outcome. Multiple identity matches,
same-title discrepancies and unsupported DOI suggestions still need review.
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

Use the DOI filters in either editor to distinguish a failed request, an
absent Crossref record, an uncertain match and a conflict. A failed lookup
keeps the printed identifier unchanged and pending. Rescan to retry it.
The API exposes this distinction in `glassbox.doi_check`.

For matched DOIs, RefLint can recover a venue from a complete printed
layout when the title boundary and registered name agree. Registered
abbreviations require matching printed locators. Series letters and
conference editions remain significant. A provider-only issue stays omitted.

Both interfaces show one review panel per reference.
**Formatting** covers disputed operations and edits needing approval.
**Verification** covers unresolved bibliographic evidence.
**Needs review** counts their union once. Preview-only suggestions may
still take a manual action even when there is no unresolved decision.

The extraction response includes a `layout` of printed fields and offsets,
a versioned `plan` with proposed text and italic spans, and a `glassbox` with `operations`, `omitted`,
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
The **Changes** filter includes selectable edits and preview suggestions.
The API exposes pending approvals, disputes and previews through
`glassbox.needs_action`. Safe punctuation changes alone do not require review.

## Local web interface

From the repository root in PowerShell, run the first two commands once.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m reflint.addin_api --web --port 8767
```

Open [RefLint on this computer](http://127.0.0.1:8767/). On macOS or Linux
use `PYTHONPATH=src .venv/bin/python -m reflint.addin_api --web --port 8767`
after installing the requirements. Stop the server with Ctrl+C. The browser
mode binds to loopback, rejects cross-origin requests and loads local assets.
The HTTPS Word server and hosted configurations do not serve upload routes.

1. Choose one or more ordinary .docx files (20 MB each) or paste one
   citation per line. Documents need a standalone References heading and
   one citation per body paragraph. Plain text has no italic information.
2. Scan locally or opt into the extra checks above. In a batch, choose
   the document to review. Search by text or reference number, or filter by
   disputed field, high-confidence edits, review status or findings.
3. Compare formatting and verification separately. Open **Field evidence**
   to see the readings, agreements, omissions and unresolved details.
   Tab moves between controls, Enter opens a reference and Space toggles
   a change. **Mark reviewed** tracks progress without approving any edits.
4. Select individual changes, all proposed edits for one reference, or all
   eligible punctuation in this document. Preview and download a separate
   copy. An approval is tied to the exact file, paragraph, text, italics, links, edit and rule
   version. Rescan after restarting the server. A verified HTTP DOI can be
   upgraded to HTTPS when one whole link matches the printed identifier.
   RefLint preserves other links and refuses overlapping changes. Fields,
   annotations, tracked edits and mixed styles can require a manual edit.
   Check inherited styles and references inside tables in Word.
5. Before download, the workspace reopens the copy and checks the text,
   paragraph positions, italics and link targets against your selections.
   It then rescans the copy with the same lookup settings. Select
   **Review the downloaded copy** to see remaining work. The document
   picker keeps the original and the rescanned copy separate.
6. **Export report** saves the references, evidence and selections as JSON.
   After a successful rescan the original's report includes applied edits
   and remaining checks from the latest download. Download each document and report separately
   before leaving. Closing the page discards unsaved progress. Online
   metadata queries and responses use the existing local SQLite cache.

The first scan is read-only. A download without any selections returns
the original Word file. For pasted references the download is plain text.

## Repository layout

```text
addin/                 Word manifest and host configuration
  shared/              Review workspace, API client and styles
  word/                Office document access and markup
  web/                 Local upload and download workflow
src/reflint/           Entry points, pipeline and versioned IJVSS policy
  parsing/             Printed spans, identifiers and GROBID adapters
  verification/        Provider queries, evidence and reconciliation
  formatting/          IJVSS checks and correction plans
  documents/           Word document processing and annotations
  research/            Corpus, training and evaluation tools
tests/                 Engine, API, Word and browser regression suites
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

Optional browser checks use an installed Chrome, the running local workspace
on port 8767 and temporary test packages. In PowerShell run

```powershell
npm install --prefix "$env:TEMP\reflint-ui-tests" --ignore-scripts playwright-core axe-core
$env:NODE_PATH = "$env:TEMP\reflint-ui-tests\node_modules"
node --test tests/workspace.browser.cjs
```

Inspect one document as structured findings:

```bash
PYTHONPATH=src python3 -m reflint.highlight --findings-json path/to/paper.docx
```

The command-line workflow remains available for regression testing, but the
Word add-in and local web interface are the supported user-facing deliverables.

## Privacy and external lookups

The local web API returns a temporary `source_id` for each Word reference.
Pass these values in order as `source_ids` on extraction. Each selected edit
must include its returned receipt on export. Restarting the server or
changing the input file requires another scan. Files with embedded objects,
active controls or external resources such as linked templates cannot be
processed in the browser. Ordinary hyperlinks are supported.

Rule-only checks run locally. Online verification sends only extracted
bibliographic query text to Crossref.
The original manuscript is not uploaded to those services. Lookups have
timeouts and a local cache. Online lookups refresh cached records after 24 hours. A failed lookup leaves verification unresolved.
The review distinguishes an absent Crossref record, a timeout, a rate
limit, unreadable metadata and an actual conflict. A missing Crossref
record alone cannot establish that a DOI is invalid.

## Compare review decisions offline

Freeze the references, provider responses and independent field labels before
changing review logic. Run both versions on identical inputs. Keep the files
outside the repository. With `src` on the Python path, run

```powershell
python -m reflint.research.review_regression labels.json baseline.json candidate.json
```

Use JSON objects keyed by the same opaque sample IDs. Each run maps an ID to
its extraction result, including `fields` and `glassbox`. Labels can cover a
subset of samples. For example, a label file can contain
`{"r1":{"fields":{"year":"2024","authors":["Ray"]}},"r2":{"must_review":true}}`.
Word fields ignore spacing, case and punctuation. Numeric fields retain
leading zeros. Author order matters. DOI comparisons ignore case and the
HTTPS resolver prefix.

The command exits with status 1 for a lost field match, a missed required
review, a cleared label mismatch, an unlabelled release or a changed set of
automatic edits. Invalid inputs exit with status 2. Only labelled fields
are scored. Check editorial correctness of proposed changes separately.

## Model fallback

The logistic-regression model is used only when deterministic reference-type
rules are uncertain. It does not override formatting rules or metadata
verification. Predictions at or above 0.75 are labelled as suggestions.
Lower scores are withheld. Use `--no-ml` to disable the optional classifier.
