# RefLint IJVSS reference checker

## Word add-in preview

The `addin/` folder contains a Word task pane. It scans the open document's
References section and shows reference types, findings, counts, and suggestions.
Filter the list by errors or warnings, or select **Go to reference** to find the
corresponding paragraph in Word. If the document changes, scan again before
navigating. Findings with exact text locations show the affected excerpt.
This first live scan reads paragraph text; italics are checked by the existing
DOCX workflow, not by the task pane yet.

Create and trust a local development certificate for `localhost`, then start
the HTTPS server from the repository root. For example, with `mkcert` installed:

```bash
mkdir -p addin/certs
mkcert -install
mkcert -cert-file addin/certs/localhost.pem -key-file addin/certs/localhost-key.pem localhost 127.0.0.1
PYTHONPATH=src python3 -m reflint.addin_api --cert addin/certs/localhost.pem --key addin/certs/localhost-key.pem
```

Open `https://localhost:8765/health` and confirm the browser trusts the local
server. The task pane is served from `https://localhost:8765/taskpane.html`.
Sideload `addin/manifest.xml` in Word, open a manuscript, and select
**Scan References**. The add-in expects a standalone References heading and one
reference per paragraph. The task pane is read-only in this version.

The repository is organized into `src/reflint` for application code, `tests` for automated tests, `manuscripts/originals` for source Word files, `outputs` for review copies, and `data` for local training data.

Run commands from the repository root with `PYTHONPATH=src`.

To create the first editorial review dataset, run:

```bash
PYTHONPATH=src python3 -m reflint.training_dataset manuscripts/originals
```

This writes one JSONL record per reference to
`data/training_examples.jsonl`. Records include candidate fields, text offsets,
italic flags, duplicate groups and empty editor labels. Reviewers can fill
`editor_label`, `error_categories` and `corrected_reference` after checking
the reference against the approved templates.

To verify DOI and article-number candidates against Crossref, run

```bash
PYTHONPATH=src python3 -m reflint.crossref_verify "manuscripts/originals/paper.docx"
```

The command prints one JSON result per reference. Verified matches include an
HTTPS DOI link and, when possible, a locator type. Uncertain matches remain
marked for review. Crossref responses are stored in a local
`crossref_cache.sqlite3` file, which Git ignores. This step sends extracted
bibliographic search text to Crossref when no DOI exists.

To extract reference fields from all manuscripts in a folder, run

```bash
PYTHONPATH=src python3 -m reflint.reference_parser manuscripts/originals
```

You can also supply a single Word file. The JSON output includes candidate reference
types, field text, original character offsets and italic flags. Single numeric
locators remain ambiguous until metadata confirms whether they are pages or article
numbers. Conference locations and book/thesis boundaries may need review.
Extracted fields carry an unverified status until bibliographic checks are available.

The approved reference policies are recorded in `ijvss_rules.json`.
To inspect findings for one document as JSON, run

```bash
PYTHONPATH=src python3 -m reflint.highlight --findings-json "manuscripts/originals/paper.docx"
```

Each finding includes a rule ID, severity, reference text offsets, message and suggested action. Offsets are relative to the trimmed reference text and may be null when manual review is needed. DOI lookup and verification of article numbers still require metadata integration.

I built this to save time checking italics, commas and full stops in the references section of IJVSS papers. It highlights the parts that need attention and adds a comment in Word explaining what to check.

## How I use it

I put source `.docx` files in `manuscripts/originals`.

```bash
PYTHONPATH=src python3 -m reflint.highlight manuscripts/originals
```

Each paper gets its own folder inside `reviews/`. Running the command again creates a numbered copy. The original paper stays untouched.

For a single paper, I use `PYTHONPATH=src python3 -m reflint.highlight "manuscripts/originals/paper.docx"`.

## Fixing and reviewing references

To fix common punctuation errors and italicise journal names across all the papers, I run

```bash
PYTHONPATH=src python3 -m reflint.highlight --autofix manuscripts/originals
```

For example, it changes `et al., 2024.` to `et al. 2024.` when it can identify the author list and year. It also italicises names like `IEEE Access` when the surrounding title, volume and page range or article number make the boundaries clear. It checks a small list of journal names and recognises common “Journal of” titles. I still review unfamiliar abbreviations, book chapters and punctuation around DOI links myself.

I open the copies in `needs_review/`, go through the Word comments and save my edits. Then I check what's left without changing any files.

```bash
PYTHONPATH=src python3 -m reflint.highlight --verify outputs/needs_review
```

Once I've reviewed the warnings, I run

```bash
PYTHONPATH=src python3 -m reflint.highlight --clean outputs/needs_review
```

This removes the checker's comments and highlights and checks the references again. Papers with errors go back to `needs_review/` with fresh comments. The rest go to `cleaned/`, even if they still have warnings.

## A few things to keep in mind

- Python 3 is all you need. I tested it with Python 3.15.
- Keep the References heading on its own line and each reference in a separate paragraph.
- The checker reads italics applied directly in Word. It can miss italics inherited from a style.
- By default, it accepts a comma or a full stop after the article title. Use `--title comma` or `--title period` to check for one consistently.
- Run `PYTHONPATH=src python3 -m unittest discover -s tests` to run the tests.

## Netlify plus Render deployment

Publish `addin/` as a Netlify site and deploy `render.yaml` as the Render web
service. After Render gives you an API URL, set it in `addin/config.js` as
`window.REFLINT_API_BASE`, then set the Netlify URL in `addin/manifest.xml` for
`SourceLocation`, `IconUrl`, and `SupportUrl`. Upload the updated manifest once
in Word for the web. Render terminates HTTPS and passes its `PORT` to the Python
API; the service runs with `--no-tls` behind that proxy.

## Logistic Regression model

Install the optional ML dependencies in the project virtual environment and
train the reference-type classifier:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m reflint.train_logistic \
  data/suggested_labels.jsonl \
  --model data/reference_type_logistic.joblib
```

The training command prints accuracy, macro F1, class names, and a confusion
matrix. The model is a fallback for uncertain reference-type detection; the
deterministic IJVSS rules remain the source of formatting decisions.
