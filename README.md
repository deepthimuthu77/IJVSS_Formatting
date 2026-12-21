# IJVSS reference checker

To verify DOI and article-number candidates against Crossref, run

```bash
python3 crossref_verify.py "paper.docx"
```

The command prints one JSON result per reference. Verified matches include an
HTTPS DOI link and, when possible, a locator type. Uncertain matches remain
marked for review. Crossref responses are stored in a local
`crossref_cache.sqlite3` file, which Git ignores. This step sends extracted
bibliographic search text to Crossref when no DOI exists.

To extract reference fields from all manuscripts in a folder, run

```bash
python3 reference_parser.py .
```

You can also supply a single Word file. The JSON output includes candidate reference
types, field text, original character offsets and italic flags. Single numeric
locators remain ambiguous until metadata confirms whether they are pages or article
numbers. Conference locations and book/thesis boundaries may need review.
Extracted fields carry an unverified status until bibliographic checks are available.

The approved reference policies are recorded in `ijvss_rules.json`.
To inspect findings for one document as JSON, run

```bash
python3 highlight.py --findings-json "paper.docx"
```

Each finding includes a rule ID, severity, reference text offsets, message and suggested action. Offsets are relative to the trimmed reference text and may be null when manual review is needed. DOI lookup and verification of article numbers still require metadata integration.

I built this to save time checking italics, commas and full stops in the references section of IJVSS papers. It highlights the parts that need attention and adds a comment in Word explaining what to check.

## How I use it

I put the `.docx` files in the same folder as `highlight.py` and run this from that folder.

```bash
python3 highlight.py
```

Each paper gets its own folder inside `reviews/`. Running the command again creates a numbered copy. The original paper stays untouched.

For a single paper, I use `python3 highlight.py paper.docx`.

## Fixing and reviewing references

To fix common punctuation errors and italicise journal names across all the papers, I run

```bash
python3 highlight.py --autofix
```

For example, it changes `et al., 2024.` to `et al. 2024.` when it can identify the author list and year. It also italicises names like `IEEE Access` when the surrounding title, volume and page range or article number make the boundaries clear. It checks a small list of journal names and recognises common “Journal of” titles. I still review unfamiliar abbreviations, book chapters and punctuation around DOI links myself.

I open the copies in `needs_review/`, go through the Word comments and save my edits. Then I check what's left without changing any files.

```bash
python3 highlight.py --verify
```

Once I've reviewed the warnings, I run

```bash
python3 highlight.py --clean
```

This removes the checker's comments and highlights and checks the references again. Papers with errors go back to `needs_review/` with fresh comments. The rest go to `cleaned/`, even if they still have warnings.

## A few things to keep in mind

- Python 3 is all you need. I tested it with Python 3.15.
- Keep the References heading on its own line and each reference in a separate paragraph.
- The checker reads italics applied directly in Word. It can miss italics inherited from a style.
- By default, it accepts a comma or a full stop after the article title. Use `--title comma` or `--title period` to check for one consistently.
- Run `python3 -m unittest` to run the tests.
