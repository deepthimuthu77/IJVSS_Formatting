<p align="center">
  <img src="addin/icon.svg" width="72" height="72" alt="">
</p>

<h1 align="center">RefLint</h1>

<p align="center">
  <strong>Review IJVSS references in your browser, in Microsoft Word, or from the terminal.</strong>
</p>

<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="docs/walkthrough/README.md">Walkthrough</a> ·
  <a href="#onboarding-options">Onboarding</a> ·
  <a href="#command-line">CLI</a> ·
  <a href="#word-add-in">Word add-in</a> ·
  <a href="#privacy">Privacy</a> ·
  <a href="#contributing">Contributing</a> ·
  <a href="#license">License</a>
</p>

RefLint checks bibliographies for the *International Journal of Vehicle Structures and Systems*
(IJVSS). It shows each proposed edit beside the original text and explains which rule
triggered it. You can fix punctuation while leaving a disputed DOI open for verification.

The built-in parser runs locally. Crossref lookups and both GROBID engines are optional.

![RefLint showing five example references, with two punctuation fixes selected and a side-by-side preview](docs/review.png)

**[Follow the screenshot walkthrough](docs/walkthrough/README.md)** to see setup,
batch approval, recovery and a DOCX rescan in Chrome. To browse offline, open
`docs/walkthrough/Walkthrough.html` in the extracted project folder.

## Quickstart

**Start with the browser.** You need Python 3.11 and an internet connection
for the first installation. Word, Docker, Node.js and API keys are optional.

1. [Download the ZIP](https://github.com/deepthimuthu77/RefLint--IJVSS_Formatting/archive/refs/heads/main.zip)
   and extract it to a writable folder. Open the folder containing `start.py`.
2. Start RefLint using the instructions for your computer below.
3. Keep the terminal open. On the first run, RefLint creates `.venv` in that
   folder and installs [the required Python packages](requirements.txt).
   Your browser opens automatically. If it stays closed, open the address printed
   in the terminal. Press Ctrl+C there to stop RefLint.

| Computer | Start RefLint |
| --- | --- |
| [Windows](#windows) | Double-click **Start RefLint.cmd** or run `py -3.11 start.py` in PowerShell. |
| [macOS](#macos) | Double-click **Start RefLint.command**. If the file lacks execute permission, open Terminal in the folder and run `sh "Start RefLint.command"`. |
| [Linux](#linux) or [other Unix systems](#other-unix-systems) | Open a terminal in that folder and run `sh "Start RefLint.command"`. |

Use the same launcher next time. For a terminal-only walkthrough, run
`python3 start.py guide` on Unix-like systems or `py -3.11 start.py guide`
on Windows. For a server without automatic browser launch, use `start.py web --no-browser`
with the same Python command.

### Quick launch

The normal web launcher creates a personal shortcut. Look for **Quick launch**
on the welcome and final setup screens. You can return through **Guided setup**.
Keep the project folder and its `.venv` in place.

| Platform | Open RefLint next time | Optional pin button |
| --- | --- | --- |
| Windows | Search for **RefLint** in Start. | Choose **Pin to Start**. If File Explorer opens, right-click the selected shortcut and choose **Pin to Start** if available. **Add to desktop** creates a separate desktop icon. |
| macOS | Double-click **RefLint.command** on your desktop. | **Pin to Dock** uses [dockutil](https://github.com/kcrawford/dockutil) if installed. Otherwise drag the selected file in Finder to the [Dock beside the Trash](https://support.apple.com/guide/mac-help/open-apps-from-the-dock-mh35859/mac). |
| Linux or Unix desktop | Search your applications menu for **RefLint**. | **Pin to favorites** adds it to GNOME favorites when supported. Other desktops show instructions for their menu. |

The shortcut starts the server and opens your default browser. If the same
copy is running, it reopens its address. The launcher remembers the last
port in the project's virtual environment. Keep using the same browser
profile to reach your local saves. Explicit ports, terminal checks and
`--no-browser` runs leave shortcuts alone.

### Your first session

**Welcome to RefLint** opens in the browser. Check the operating system shown
on the first screen. Change it if needed, then choose **Get started**.

**Local sign-in is required in the browser and Word sidebar.** Choose a
name and a unique password of at least 12 characters. Write down the recovery
code and keep it somewhere safe. Confirm you saved it, then continue. No email
or RefLint cloud account is involved. Browser and Word use separate local
profiles. Set up each workspace the first time you open it.

| Platform | Recommended workspace | Recommended parsers |
| --- | --- | --- |
| Windows | Browser and Microsoft Word | GROBID CRF and deep learning |
| macOS | Browser, with optional Word setup | GROBID CRF and deep learning |
| Linux and other Unix systems | Browser | GROBID CRF and deep learning where Docker is available |

### Onboarding options

**For a first try without Docker or Word**, choose **Browser workspace**,
then **RefLint Local** and **Start tutorial**. You can add other options later.

These screens show the Windows recommendations. Select either image to enlarge it.

| 1. Choose your workspace | 2. Choose your parser |
| --- | --- |
| [![Browser, Microsoft Word or both workspaces](docs/onboarding-workspaces.png)](docs/onboarding-workspaces.png) | [![Both GROBID engines, CRF, deep learning or RefLint Local](docs/onboarding-parsers.png)](docs/onboarding-parsers.png) |

| Workspace | When to choose it |
| --- | --- |
| **Browser workspace** | Paste references or upload DOCX files. Review changes in a table and download a separate copy. |
| **Microsoft Word** | Work through references inside an open document. The wizard walks you through the local certificate and [Word add-in](#word-add-in) on Windows or macOS. |
| **Both workspaces** | Use the browser for batches and Word for individual edits. Choose **Set up Word later** to start in the browser immediately. |

A parser identifies the authors, title, year and other fields. All four options
use the same formatting rules. The [reference-type classifier](#optional-reference-type-classifier)
works independently of this choice.

| Parser | What you need |
| --- | --- |
| **Both GROBID engines** | Docker and enough memory for two services. Choose one engine per scan and switch later without reinstalling. |
| **GROBID CRF** | Docker and less memory than the deep learning engine. |
| **GROBID deep learning** | Docker and more memory. Try this for unusually structured references. |
| **RefLint Local** | The built-in parser is ready immediately after installation. |

If you choose GROBID, follow the Docker instructions and select **Check
connection**. Choose **Use Local instead** if the service is unavailable.
Online verification stays off until you enable it.

Select **Start tutorial** under **Review references** in the browser or
**Reference review** in the Word sidebar. A spotlight moves between the live
controls and blurs the surrounding page. Follow the numbered tips and click
the highlighted control. Use **Next** for steps that only explain something.
The tour respects your system’s reduced motion setting.
You can also [preview all 11 tutorial steps](docs/walkthrough/README.md#guided-tour)
before launching RefLint.

In the browser, load five
sample references, scan them, approve a batch, compare the preview and
download the sample text. In Word, explore the sidebar without editing your
document. Choose **Skip tutorial** to start on your own, or **End tutorial**
or Escape to stop a walkthrough. Nothing downloads automatically.

The browser remembers setup completion and your chosen parser for this site.
Use **Guided setup** to change those choices or **Start tutorial** to replay
the walkthrough. If you already have a draft or online verification enabled,
the browser opens the tutorial in a separate tab.

**Prefer the terminal?** Run `py -3.11 start.py guide` on Windows or
`python3 start.py guide` on macOS, Linux or Unix. Choose **1** to try three
examples offline, **2** to check a TXT or DOCX file offline, or **3** to
open the browser workspace. See [Command line](#command-line) for direct commands.

### Local sign-in and recovery

Use the **same profile and address** next time, including the port number.
In the browser the usual address is [localhost:8767](http://localhost:8767/).
If that port is busy, the launcher tries the next available port. Every port
has its own storage. A new sign-up screen can mean you opened a different
address. Close the extra server and reopen the original address.

- **Quick sign-in** is available when the host supports a platform passkey
  with the [WebAuthn PRF extension](https://github.com/w3c/webauthn/blob/main/explainers/prf-extension.md).
  Choose **Set up** on the recovery screen or under **Local account**. Approve
  the system prompts. Wait for the confirmation before relying on it.
  On a supported Mac, choose **Sign in with Touch ID** next time and touch
  the sensor. No RefLint password is needed. On Windows look for **Windows
  Hello**. On Linux look for **screen lock**. The system chooses how to verify
  you. Support varies by browser, device and Word host. Your passkey provider
  may sync the passkey. RefLint keeps review saves in this profile.
  If setup says **Quick sign-in was not enabled**, use your local password.
  Some providers can create a passkey but cannot supply the encryption key
  RefLint needs. Setup checks both steps before enabling device recovery.
  The provider may retain a passkey even if that check fails.
- **Forgot password?** Choose your local name. Use the previously enrolled
  device or your recovery code. Set a new password and keep the replacement
  code. Without either recovery method, a forgotten password cannot be reset.
- **Sign out** through **Local account** when leaving a shared computer.
  Sign out of every open tab. Avoid private browsing. Removing site data,
  losing the profile or clearing Word's add-in storage can erase local saves.
  A recovery code cannot recreate erased data. Keep an encrypted file backup.

Local sign-in protects the saved reviews in the graphical workspaces. CLI
checks and the local processing service run separately without an account.

## Manual installation

Use **Git and Python 3.11** for the tested setup. Install any missing tools
before cloning the repository.

| System | Prerequisites |
| --- | --- |
| Windows | Git and Python 3.11 with the Python launcher |
| Debian or Ubuntu | `sudo apt update` then `sudo apt install git python3 python3-venv` including [venv support](https://packages.ubuntu.com/noble/python3-venv) |
| Fedora | `sudo dnf install git python3.11` with [Python 3.11](https://packages.fedoraproject.org/pkgs/python3.11/python3.11/) |
| macOS with Homebrew | `brew install git python@3.11` with [Python 3.11](https://formulae.brew.sh/formula/python@3.11) |
| Other Unix systems | Use your package manager for Git and Python 3.11 with [venv and pip](https://docs.python.org/3.11/library/venv.html). |

If you already have this repository or the extracted ZIP, open its root directory
and skip the clone step.

~~~sh
git clone https://github.com/deepthimuthu77/RefLint--IJVSS_Formatting.git
cd RefLint--IJVSS_Formatting
~~~

### Windows

Run these commands in PowerShell.

~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONPATH = (Resolve-Path src).Path
python -m pip install -r requirements.txt
python -m reflint web
~~~

If PowerShell blocks activation, set `PYTHONPATH` as shown and use
`.\.venv\Scripts\python.exe` in place of `python`.

### Linux

Check `python3 --version` first. These commands use the distribution's Python
on Debian or Ubuntu with Python 3.11 or newer. On Fedora or if your default
Python is older, use `python3.11 -m venv .venv` for the first line after
installing Python 3.11 and its matching venv package.

~~~sh
python3 -m venv .venv
. .venv/bin/activate
export PYTHONPATH="$PWD/src"
python -m pip install -r requirements.txt
python -m reflint demo
python -m reflint web
~~~

### macOS

Open Terminal and run these commands from the repository root using zsh or Bash.

~~~bash
python3.11 -m venv .venv
source .venv/bin/activate
export PYTHONPATH="$PWD/src"
python -m pip install -r requirements.txt
python -m reflint demo
python -m reflint web
~~~

For the desktop Word workflow, see [Word on macOS](#word-on-macos).

### Other Unix systems

Use a POSIX shell such as `sh`. If your interpreter is named `python3`, check its
version and substitute that name for `python3.11` below.

~~~sh
python3.11 -m venv .venv
. .venv/bin/activate
export PYTHONPATH="$PWD/src"
python -m pip install -r requirements.txt
python -m reflint demo
python -m reflint web
~~~

On systems such as FreeBSD, package availability varies. If pip needs to
compile a dependency, check your platform's build requirements for that
package. For a terminal-only session, stop after the demo and use the
[CLI commands](#command-line).

### Open the workspace

Open [the workspace](http://localhost:8767/) and keep the terminal running.
Use the exact address printed at startup. For a fixed alternate port, use
`python -m reflint web --port 8768` each time.
Stop the server with Ctrl+C.

In a new terminal, return to the repository root and repeat the activation
and `PYTHONPATH` steps. On Linux, macOS and Unix you can also launch directly
without activating the environment.

~~~sh
PYTHONPATH="$PWD/src" .venv/bin/python -m reflint web
~~~

### Reproduce the preview

1. Choose **Try an example** and then **Scan references**. You should see five entries.
2. Choose **Select safe punctuation**. The first reference now has two proposed edits.
3. Compare the two versions, then choose **Download text** to save the result.

~~~diff
- A. Rao. 2024, Road safety in cities, Transport Dynamics, 15, 12–23
+ A. Rao. 2024. Road safety in cities, Transport Dynamics, 15, 12–23.
~~~

Open **Editorial** to see why the last entry needs a closer look. Its page
range runs backwards. RefLint flags it and leaves the numbers for you to verify.

## Review a manuscript

| Input | How to prepare it | What you can do |
| --- | --- | --- |
| Word documents | Use a standalone **References** heading and one entry per body paragraph. Choose standard `.docx` files up to 20 MiB each. | Check text, italics and links. Download a separate reviewed copy for each file. |
| Plain text | Paste one reference per line. | Check wording and punctuation. Plain text carries no italic formatting. |
| BibTeX, RIS or CSL JSON | Import a UTF-8 `.bib`, `.ris` or `.json` library up to 1 MB and 1,000 records. | Compare records with a manuscript or start a text review in the browser. |

Use **Focus** to inspect one entry. Hover over a change or focus it with the keyboard
to locate the relevant text. Expand **Field evidence** to compare the extracted
values with available metadata.

For a batch, open **Table**, filter the list and pick edits. **Select filtered**
selects eligible changes across the filtered results. **Review batch** shows exactly
which edits will be included. Choose **Approve for copy** in the browser or
**Apply in Word** in the add-in. Hidden picks are excluded from that confirmation.

### Understand the queues

**Needs review** counts each pending reference once, even when it has several issues.

| Queue | Example | Next action |
| --- | --- | --- |
| **Editorial** | A page range disagrees with the source, a publication has a retraction notice, or a journal abbreviation needs approval. | Inspect the evidence and decide which edits to accept. |
| **Verify only** | A lookup timed out or RefLint could not establish where a title ends. | Retry the lookup or check the publication directly. |

An entry with both kinds of issue appears in **Editorial**. **Formatting** and
**Verification** show overlapping sets of findings. **Mark reviewed** records
progress. It neither accepts edits nor resolves factual questions.

### Check citations and save progress

- Enable **Match in-text citations locally** for author-year and bracketed numeric
  citations in Word documents. Inspect possible duplicates by DOI, text or similar
  title with the same first author and year. RefLint leaves both entries in place.
- In the browser, choose **Download Word copy** to save a DOCX. RefLint validates the
  selected changes and rescans the copy. **Export report** saves a separate JSON
  record of the findings and decisions.
- Review decisions save automatically. Choose **Quick Save** and wait for
  **Saved locally** before leaving. After a power loss, sign in and check the
  last save time. Scan the same original with the same settings. Reimport any
  evidence library separately. Choose **Resume saved review** and reconfirm
  restored picks in **Table**. A new scan pauses autosave if a save exists.
  Changed proposals or evidence block restoration. In Word, save document
  edits in Word too. A write in progress during a crash can be lost.
- For a portable backup, open **Session**, choose a separate file password
  of at least 12 characters and choose **Save review file**. Store that
  password separately. To load this file or the encrypted recovery text,
  enter its password first. Device recovery applies only to local accounts.
  Older unencrypted review files can still be imported.

> [!NOTE]
> Check split entries, footnotes, tables and unusual section headings manually.
> Protected fields, links and annotations can prevent an edit. The browser rejects
> encrypted or signed documents, macros, embedded objects and external templates.

## Command line

Run `python -m reflint` in an interactive terminal to open the browser or
`python -m reflint guide` for the guided CLI menu.
Use the subcommands directly for scripts and repeatable checks.

~~~sh
python -m reflint demo
python -m reflint check references.txt
python -m reflint check paper.docx --json
python -m reflint check --help
~~~

The offline demo ends with `3 references | Editorial 1 | Verify only 1`.
The `check` command leaves the source untouched. It accepts UTF-8 TXT or DOCX up
to 20 MiB, with at most 1,000 references of 10,000 characters each.

A successful command can still report pending reviews. In JSON, inspect
`editorial`, `verify_only` and each item's `route` in `references`. A null route
means no mandatory review. Optional edits may still be available. Use the graphical
interfaces for document-wide citation matching, duplicate checks and approvals.

## Optional integrations

### Crossref

Enable **Verify printed DOIs with Crossref** to compare identities and check for
publication notices. For missing DOIs, enable **Also search by title for missing DOIs** to compare
up to five candidates. Recording a preference leaves the citation unchanged.
A corroborated DOI still needs approval before insertion.

~~~sh
python -m reflint check references.txt --online
python -m reflint check references.txt --online --search-titles
~~~

A missing Crossref record alone cannot establish that a DOI is wrong. Publication
notices depend on provider coverage, so a scan without alerts cannot rule out retraction.

### Optional reference-type classifier

The browser and Word sidebar can suggest a publication type when the rules
leave it uncertain. For example, a score of 0.82 can suggest a journal
reference. Below 0.75 the classifier makes no suggestion. A suggestion alone
never authorizes an edit.

The [bundled classifier](data/reference_type_logistic.npz) stores the vocabulary
and learned weights as data. RefLint builds the classifier with your installed
scikit-learn, avoiding [version-dependent model loading](https://scikit-learn.org/stable/model_persistence.html).
Python 3.11 still works. No separate model download or Docker setup is needed.

After starting RefLint, open `/health` at the address printed in the terminal
(usually [localhost:8767/health](http://localhost:8767/health)). Look for
`"ml_fallback_enabled": true`. To run without suggestions, use
`python -m reflint web --no-ml`. This leaves the parser and rule checks available.

### GROBID

Start Docker with Compose and choose a service. The first run downloads the
[pinned images](compose.yaml). Wait for the health check to return `true`.

| Engine | Start | Health | CLI flag |
| --- | --- | --- | --- |
| Built-in parser | Ready after installation | No service required | `--engine local` |
| GROBID CRF, lower memory | `docker compose up -d crf` | [18070](http://127.0.0.1:18070/api/isalive) | `--engine crf` |
| GROBID deep learning | `docker compose up -d deep` | [18071](http://127.0.0.1:18071/api/isalive) | `--engine deep` |

Start both with `docker compose up -d crf deep` to switch between them from
**Scan settings > Reference parser**. Changing the selection affects the next
scan. Stop the containers with `docker compose stop crf deep` to free memory.

### Word add-in

The [Word manifest](addin/manifest.xml) points to `https://localhost:8765`.
Run the HTTPS service separately from the browser workspace.
On Linux and other Unix systems, use the browser to review DOCX files and
download corrected copies.

<details>
<summary><strong>Set up the add-in for local testing on Windows</strong></summary>

Install [mkcert](https://github.com/FiloSottile/mkcert) and use the environment
from the quickstart. The command `mkcert -install` adds a local certificate authority
to your trust store. Follow your organization's certificate policy.

~~~powershell
New-Item -ItemType Directory -Force -Path addin/certs
mkcert -install
mkcert -cert-file addin/certs/localhost.pem -key-file addin/certs/localhost-key.pem localhost 127.0.0.1
python -m reflint.addin_api --host 127.0.0.1 --port 8765 --cert addin/certs/localhost.pem --key addin/certs/localhost-key.pem
~~~

1. Check [the HTTPS health endpoint](https://localhost:8765/health). It should open
   without a certificate warning. Keep the server running.
2. Follow [Microsoft's shared catalog guide](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/create-a-network-shared-folder-catalog-for-task-pane-and-content-add-ins).
   Copy only `addin/manifest.xml` to a dedicated shared folder. Keep certificate
   keys private.
3. In Word, add the folder's network path under **File > Options > Trust Center >
   Trust Center Settings > Trusted Add-in Catalogs**. Enable **Show in Menu** and
   restart Word.
4. Open **Home > Add-ins > Advanced**, select the shared folder and add **RefLint**.
   Open a disposable manuscript copy and choose **Start tutorial**.

</details>

#### Word on macOS

Quit Word. In Terminal, activate the environment and set `PYTHONPATH` as in the
[macOS quickstart](#macos). Install [mkcert](https://github.com/FiloSottile/mkcert)
with `brew install mkcert` if needed. The `mkcert -install` command adds a
local certificate authority to your trust store. Follow your organization's
certificate policy and keep the private key out of Word's add-in folder.

~~~sh
mkdir -p addin/certs
mkcert -install
mkcert -cert-file addin/certs/localhost.pem -key-file addin/certs/localhost-key.pem localhost 127.0.0.1
wef="$HOME/Library/Containers/com.microsoft.Word/Data/Documents/wef"
mkdir -p "$wef"
cp -i addin/manifest.xml "$wef/RefLint.xml"
python -m reflint.addin_api --host 127.0.0.1 --port 8765 \
  --cert addin/certs/localhost.pem --key addin/certs/localhost-key.pem
~~~

Keep the service running and check [the HTTPS health endpoint](https://localhost:8765/health).
Reopen Word, open a disposable copy of a document and choose **Home > Add-ins >
RefLint**. See [Microsoft's Mac sideloading guide](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-an-office-add-in-on-mac)
if the add-in does not appear.

#### Review in Word

Leave **Apply safe punctuation during the scan** off for a read-only scan.
**Apply in Word** writes to the open document. Use Word Undo for document edits,
then rescan. Review history only restores review decisions. **Highlights** lets
you apply or clear RefLint's tracked markup.

## Privacy

| Setting | Where the data goes |
| --- | --- |
| Default local scan | The parser runs on your computer. The browser connects to a loopback server. Word loads Office.js from Microsoft. |
| Local GROBID | Reference text goes to the selected local container. |
| Crossref lookup | Printed DOI queries go to Crossref. Title search additionally sends eligible extracted titles. Word's **Find and verify DOIs** starts a separate online lookup. |
| Reports and copies | JSON reports contain reference text. Downloaded reports and edited documents are outside local account encryption. |
| Local accounts | Local names are visible on the sign-in screen. IndexedDB stores encrypted review progress, including notes, DOI choices and review position. RefLint keeps the manuscript out of these saves. |
| Encryption | Web Crypto uses AES-GCM with random 96-bit IVs. PBKDF2-SHA-256 with 600,000 iterations and random salts protects the local review key and portable files. See [password derivation guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [AES-GCM parameters](https://developer.mozilla.org/en-US/docs/Web/API/AesGcmParams). |
| Setup preferences | The browser stores a completion flag and the parser selected during setup. The tutorial uses the same scan and export controls as a normal review. |

Online queries and responses are cached in `data/crossref_cache.sqlite3`.
Set `REFLINT_DOI_CACHE` to change the database path. Online lookups refresh stale
records after 24 hours. Offline checks can use cached DOI titles.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `No module named reflint` | Run from the repository root with the virtual environment active and `PYTHONPATH` set to `src`. |
| The browser shows an older version | Stop the previous server and restart on the same address to retain access to your local account. |
| Classifier unavailable or an old version warning persists | Stop the previous server. Check that `data/reference_type_logistic.npz` is present, run `python -m pip install -r requirements.txt` in the active environment and restart. Use only trusted legacy `.joblib` models with the exact scikit-learn version that created them. |
| GROBID unavailable | Run `docker compose ps` and check the service URL, or choose **RefLint · Local** and rescan. |
| The source changed after scanning | Rescan the current file before approving or exporting edits. |

## Contributing

Start with a [bug report or feature request](https://github.com/deepthimuthu77/RefLint--IJVSS_Formatting/issues).
For a parsing or formatting issue, include a **synthetic reference**, the expected
result, the actual result and the selected engine. Keep manuscripts, provider
responses, local caches and private review files out of issues and pull requests.

### Project structure

| Area | Entry points |
| --- | --- |
| Extraction and reconciliation | [Pipeline](src/reflint/pipeline.py), [parsers](src/reflint/parsing), [verification](src/reflint/verification) |
| Editorial decisions | [IJVSS rules](src/reflint/ijvss_rules.json), [edit planner](src/reflint/formatting/templates.py), [review routing](src/reflint/verification/routing.py) |
| Word document handling | [DOCX processing](src/reflint/documents), [local server](src/reflint/addin_api.py) |
| User interfaces | [CLI](src/reflint/__main__.py), [shared controls](addin/shared), [web](addin/web), [Word](addin/word) |

### Test a change

Run the Python suite and the Node.js tests from the project root.

~~~sh
python -m unittest discover -s tests
node --test tests/review_markup.test.cjs
~~~

For rule changes, include a failing example, a similar entry that should remain
unchanged and a second pass over the corrected result. Mock provider responses.
In the pull request, describe the user-visible change and the checks you ran.

<details>
<summary><strong>Browser, accessibility and regression checks</strong></summary>

With Chrome installed and the web workspace running on port 8767, open a second
terminal and repeat the activation and `PYTHONPATH` steps. If using a different
port, set `REFLINT_TEST_PORT` to its number in that terminal.

**Windows PowerShell**

~~~powershell
npm install --prefix "$env:TEMP\reflint-ui-tests" --ignore-scripts playwright-core axe-core
$env:NODE_PATH = "$env:TEMP\reflint-ui-tests\node_modules"
$env:PYTHON = (Get-Command python).Source
node --test tests/workspace.browser.cjs
~~~

**Linux, macOS and Unix systems with Google Chrome**

~~~sh
test_dir=$(mktemp -d)
npm install --prefix "$test_dir" --ignore-scripts playwright-core axe-core
NODE_PATH="$test_dir/node_modules" PYTHON="$PWD/.venv/bin/python" \
  node --test tests/workspace.browser.cjs
~~~

The browser tests simulate Office APIs. For Word changes, also check scan, apply,
refresh, clear and undo on a disposable document in desktop Word.

Compare two saved pipeline runs with identical inputs and frozen provider responses.

~~~sh
python -m reflint.research.review_regression labels.json baseline.json candidate.json
~~~

Use sample IDs as JSON keys. Each run maps IDs to extraction rows containing
`fields` and `glassbox`. Labels may cover a subset, such as
`{"a":{"fields":{"year":"2024"}},"b":{"must_review":true}}`.
The [comparison tool](src/reflint/research/review_regression.py) flags lost field
matches, false clearances, unlabelled releases and changes to automatic edits.

</details>

## License

This repository does not yet specify a license for the project.
