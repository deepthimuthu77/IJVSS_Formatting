# RefLint for IJVSS

RefLint checks references against the IJVSS style rules. Start with the offline
examples, then review a manuscript in your browser or inside Word. The terminal
can also produce a read-only report for a file.

| I want to | Start here |
| --- | --- |
| See a correction without using my manuscript | [Install and run the demo](#install-and-run-the-demo) |
| Review a list or download a corrected Word copy | [Browser walkthrough](#browser-walkthrough) |
| Scan a file from a script | [Terminal walkthrough](#terminal-walkthrough) |
| Navigate and edit inside Word | [Word on Windows](#word-on-windows) |
| Compare extraction engines | [Optional GROBID services](#optional-grobid-services) |
| Decide which references to check first | [Review queues](#review-queues) |

## Install and run the demo

Use Git and Python 3.11. Run the commands from the repository root. Docker,
Word and Node.js are optional for the local demo and browser app.

If you already have this repository, skip the clone and open its folder.

~~~sh
git clone https://github.com/deepthimuthu77/RefLint--IJVSS_Formatting.git
cd RefLint--IJVSS_Formatting
~~~

### Windows PowerShell

~~~powershell
py -3.11 -m venv .venv
$env:PYTHONPATH = (Resolve-Path src).Path
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m reflint demo
~~~

In a new PowerShell window, repeat the `$env:PYTHONPATH` and `$python` lines.
These commands use the virtual environment directly, so activation is optional.

### macOS or Linux

~~~bash
python3.11 -m venv .venv
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
python -m pip install -r requirements.txt
python -m reflint demo
~~~

Repeat the activation and `export` lines in each new shell. For the remaining
PowerShell examples, replace `& $python` with `python` in an activated shell.

### Check your first result

Look for `3 references | Editorial 1 | Verify only 1`. The first example
previews `2024.` where the input had `2024,`. The second has an unverified DOI.
The third needs an editorial decision. The examples are synthetic and stay
offline. No files are written by the demo.

## Browser walkthrough

~~~powershell
& $python -m reflint web
~~~

Open [the local workspace](http://127.0.0.1:8767/) and keep the terminal
running. [Health](http://127.0.0.1:8767/health) should return `"status": "ok"`.
If port 8767 is busy, use `& $python -m reflint web --port 0` and open the
address printed in the terminal. Press Ctrl+C to stop the server.

1. Choose **Take a quick tour**. With empty input and the default offline
   settings, choose **Load example** on the last step. You can also choose
   **Try an example** on the input screen.
2. Keep **RefLint · Local** selected and choose **Scan references**. You
   should see five references. Inspect the first original and preview.
3. Choose an individual edit or **Select safe punctuation**. Check the
   proposed wording before downloading. **Clear selection** lets you start over.
4. For a batch, switch to **Table**, filter the rows and choose individual
   edits or **Select filtered**. Choose **Review batch**, inspect the count
   and details, then **Approve for copy**. Hidden picks are excluded from
   this confirmation. Check the overall selection before export.
5. Choose **Download copy**. RefLint checks the selected edits against the
   source and rescans the copy. Choose **Review the downloaded copy** to
   inspect remaining issues. **Export report** saves the findings and
   decisions separately as JSON.

Use **Back to input** for your own document. Choose one or more standard
`.docx` files up to 20 MiB each. Give the bibliography its own **References**
heading and put one entry in each paragraph. For plain text, choose
**Paste text** and enter one reference per line. Plain text cannot show whether
a journal was italicized. Download each document and save any pending review
before closing the tab.

## Terminal walkthrough

~~~powershell
& $python -m reflint
~~~

Press Enter for the demo, choose **2** to check a TXT or DOCX offline, or
choose **3** for the web server. Without an interactive terminal, the command
prints help. Direct commands work in either setting.

~~~powershell
& $python -m reflint check --help
& $python -m reflint check ".\references.txt"
& $python -m reflint check ".\paper.docx" --engine local
& $python -m reflint check ".\paper.docx" --json
~~~

Replace the paths with your files. Use UTF-8 text with one entry per line and
an optional first line reading `References`. DOCX uses the heading convention
above. The CLI accepts up to 1,000 entries of 10,000 characters each and files
up to 20 MiB. It reports proposed changes and leaves the file untouched.
`--json` prints reference text, parsed fields, operation details and routes to
standard output. Keep this output private.

A successful check can still have pending reviews. In JSON, inspect `editorial`,
`verify_only` and each reference's `route`. The CLI conservatively flags Word
ranges with protection. Use the browser or Word for document-wide citation
matching, duplicate detection, selecting individual edits and saving a review.

## Review queues

**Needs review** counts each pending reference once. Start with **Editorial**
and follow with **Verify only**. In the Word pane, open **List** to see these
filters.

| Queue | Example | What to do |
| --- | --- | --- |
| Editorial | Printed pages disagree with verified metadata, a publication alert appears, or an edit needs approval | Compare the original, evidence and proposed change. Resolve conflicts before accepting anything. |
| Verify only | A lookup timed out or the reader cannot confirm where the title ends | Retry verification or consult the source. The reference remains pending. |
| No mandatory review | A punctuation preview is available with no unresolved checks | Inspect any optional edits. A clean local scan alone cannot prove identity. |

An item with both kinds of issue goes into **Editorial**. The evidence remains
visible. **Formatting** and **Verification** are overlapping views of the
underlying findings. Their counts cannot be added to estimate the workload.

The glassbox shows the original fields, evidence, rules and proposed operations.
A missing optional issue can be omitted. An ambiguous page or article number
stays open. A matching DOI does not authorize a journal abbreviation, italics
or a change to the volume. **Mark reviewed** tracks progress only.

## Word on Windows

The local add-in uses HTTPS on `localhost:8765`. The supplied
[manifest](addin/manifest.xml) expects that exact host and port. Install
[mkcert](https://github.com/FiloSottile/mkcert) if needed. The install command
adds a local development certificate authority to your trust store. Follow
your organization's certificate policy and keep private keys local.

~~~powershell
New-Item -ItemType Directory -Force -Path addin/certs
mkcert -install
mkcert -cert-file addin/certs/localhost.pem -key-file addin/certs/localhost-key.pem localhost 127.0.0.1
& $python -m reflint.addin_api --host 127.0.0.1 --port 8765 --cert addin/certs/localhost.pem --key addin/certs/localhost-key.pem
~~~

1. Keep the service running. Open [the Word health endpoint](https://localhost:8765/health)
   and confirm a successful response without a certificate warning.
2. For local testing, follow [Microsoft's shared catalog instructions](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/create-a-network-shared-folder-catalog-for-task-pane-and-content-add-ins).
   Place only `addin/manifest.xml` in a dedicated shared catalog folder.
   In Word, add the folder's network path under **File > Options > Trust Center >
   Trust Center Settings > Trusted Add-in Catalogs**. Enable **Show in Menu**,
   then restart Word.
3. Open **Home > Add-ins > Advanced**, choose the shared folder and add
   **RefLint**. Use a disposable manuscript copy for the first scan.
4. Choose **Take a quick tour** and **Open settings**. Leave **Apply safe
   punctuation during the scan** off for read-only scanning. With it enabled,
   Word writes eligible corrections and rescans during the scan.
5. Choose **Scan references**. Use **Focus** for one entry, **Go to reference
   in Word** to locate it, or **List** to filter. **Table > Review batch >
   Apply in Word** changes the open document and triggers a rescan.
6. **Highlights > Apply markup** adds review highlights. Use **Clear RefLint
   markup** to remove tracked highlights. For document edits use Word Undo,
   then rescan. Save the document under a separate name.

The web workspace works independently of the add-in. Do not point the Word
manifest at the plain HTTP browser server.

## Optional GROBID services

The built-in parser runs without Docker. For another reading of each entry,
start Docker with Compose and choose one of these commands. The first run
downloads the pinned images in [compose.yaml](compose.yaml).

| Choice | Start from the repository root | Health check |
| --- | --- | --- |
| Lower-memory CRF | `docker compose up -d crf` | [Port 18070](http://127.0.0.1:18070/api/isalive) |
| Deep learning | `docker compose up -d deep` | [Port 18071](http://127.0.0.1:18071/api/isalive) |
| Both | `docker compose up -d crf deep` | Check both URLs |

Wait for `true` at the relevant health URL. Choose the matching **Reference
parser** in **Scan settings** before the next scan, or run one of these checks.

~~~powershell
& $python -m reflint check ".\references.txt" --engine crf
& $python -m reflint check ".\references.txt" --engine deep
~~~

Each enabled parser receives the reference text on loopback. Selecting a
different engine leaves the containers running. Use `docker compose ps` to
inspect them and `docker compose stop crf deep` to release their memory.

## Evidence and privacy

- **Offline** is the default. Local extraction does not contact Crossref.
  Previously cached DOI titles can still inform local checks. The Word host
  loads Microsoft's Office.js separately. Keep the server on loopback.
- **Verify printed DOIs with Crossref** sends identifiers for lookup.
  **Also search by title for missing DOIs** additionally sends eligible
  extracted titles. Word's **Find and verify DOIs** initiates a separate
  online check. Use online features only when permitted for the manuscript.
- Online checks cache provider results and query keys locally for reuse.
  Entries refresh after 24 hours on lookup. Set `REFLINT_DOI_CACHE` to a
  private, writable SQLite path to change `data/crossref_cache.sqlite3`.
  A timeout, rate limit or missing record cannot establish a wrong DOI.
- Up to five DOI candidates can be compared. A preference records evidence.
  Adding a corroborated DOI requires approval. Publication notices depend
  on provider coverage. Absence of an alert does not rule out retraction.

The equivalent online terminal commands are

~~~powershell
& $python -m reflint check ".\references.txt" --online
& $python -m reflint check ".\references.txt" --engine deep --online --search-titles
~~~

### Document checks and recovery

- **Match in-text citations locally** checks text before the References
  section for author-year and bracketed numeric citations. Inspect ambiguous,
  missing and potentially uncited entries. Footnotes and complex tables have
  limited coverage. Compare possible duplicates by DOI, text or similar title
  with matching first author and year. RefLint never merges entries.
- **Import BibTeX, RIS or CSL JSON** accepts a UTF-8 library of up to 1 MB
  and 1,000 records. Expand custom BibTeX macros first. Compare against the
  manuscript or choose **Review imported references** in the browser.
- **Session > Save review file** stores decisions and notes for one document.
  Save recovery text privately if downloads are blocked. To resume, scan the
  same original with the same settings, choose **Session > Resume from review
  file** or use recovery text, then inspect and reconfirm restored picks in
  **Table**. Reimport any library separately. Undo and redo keep up to 50
  review decisions per scan.
- The browser verifies selected edits against the scanned Word file. Restarting
  the service or changing the source requires a fresh scan. Protected spans may
  require manual edits in Word. Use ordinary unsigned DOCX files without
  macros, encryption, embedded objects or external templates.

## Troubleshooting

| Symptom | Next step |
| --- | --- |
| `No module named reflint` | Return to the repository root and set `PYTHONPATH` again in the current shell. |
| Port busy or an old interface appears | Stop your earlier server with Ctrl+C or use `web --port 0`. Open the newly printed address. |
| GROBID unavailable | Check `docker compose ps` and the health URL, or switch to Local and rescan. |
| No references found | Put `References` on a standalone line and start a new paragraph for each entry. |
| Classifier unavailable or version warning | Use `& $python -m reflint web --no-ml` or add `--no-ml` to the Word service command. The optional type classifier is separate from GROBID. |
| Word cannot connect | Check the trusted HTTPS health URL, manifest port and running server. Keep certificate keys outside the catalog. |

## Development and validation

The [pipeline](src/reflint/pipeline.py) combines the parser and optional
GROBID reading with verification. [Formatting rules](src/reflint/ijvss_rules.json)
and [edit plans](src/reflint/formatting/templates.py) determine what can change.
[Routing](src/reflint/verification/routing.py) prioritizes pending checks after
planning. The [shared interface](addin/shared) serves both clients. The
optional classifier suggests a type only when rules are inconclusive and its
score reaches 0.75. Load only trusted model files.

Run the Python and Node.js tests from the repository root.

~~~powershell
& $python -m unittest discover -s tests
node --test tests/review_markup.test.cjs
~~~

For browser and accessibility checks, install Chrome, start the web workspace
on port 8767, then run these commands in a second PowerShell window with the
environment variables from setup. For another port, set `$env:REFLINT_TEST_PORT`
to its number first.

~~~powershell
npm install --prefix "$env:TEMP\reflint-ui-tests" --ignore-scripts playwright-core axe-core
$env:NODE_PATH = "$env:TEMP\reflint-ui-tests\node_modules"
$env:PYTHON = (Resolve-Path $python).Path
node --test tests/workspace.browser.cjs
~~~

The browser suite simulates Office APIs. Also test scan, apply, refresh,
clear and undo in desktop Word before shipping changes to the add-in.

For a regression comparison, freeze the same inputs and provider responses
for both versions. Keep real samples and labels outside the repository.

~~~powershell
& $python -m reflint.research.review_regression labels.json baseline.json candidate.json
~~~

Use JSON objects keyed by sample ID. Each run maps IDs to extraction rows with
`fields` and `glassbox`. A label file can cover a subset, for example
`{"a":{"fields":{"year":"2024"}},"b":{"must_review":true}}`.
Exit 1 flags regressions, false clears, unlabelled releases or changed automatic
edits. Exit 2 means invalid input. Score only labelled fields and report both
review queues. Moving work between queues cannot establish an accuracy gain.
