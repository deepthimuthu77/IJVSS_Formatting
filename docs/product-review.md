# RefLint product review

This checklist covers the shared web and Word workflows, their limits and the checks exercised on disposable manuscripts.

## What an editor can do today

“Available” means the workflow is implemented. The Word column describes the task pane. The tests below distinguish simulated Office.js from desktop Word.

| As an editor, I want to… | Web | Word | What to expect |
| --- | --- | --- | --- |
| Start with no external metadata lookup | Available | Available | Local parser by default. Office itself loads Office.js. Online lookups are optional. |
| Review several manuscripts or pasted references | Available | Active document only | Browser decisions stay separate per file. Plain text has no italic information. |
| Find where the references end | Partial | Partial | Use a References heading and one entry per body paragraph. Check unusual headings, tables and split entries manually. |
| Choose local, CRF or deep learning extraction | Available | Available | GROBID variants need their respective services running. |
| Check IJVSS punctuation, italics, volumes, issues and pages | Available | Available | The engine proposes eligible changes. Ambiguous spans and complex formatting can require manual work. |
| See why a field is disputed | Available | Available | Field evidence shows the readings. Formatting approval leaves factual questions open. |
| Verify a printed DOI or find a missing one | Partial | Partial | Opt in to Crossref. A missing DOI is optional. Metadata outages remain distinct from conflicts. |
| See exactly what a correction changes | Available | Available | Compare the original and proposal. Hover or focus a correction to locate the source text. |
| Work down the list without losing my place | Available | Available | Focus, Skip and Alt + Left or Right navigate. Word selects a unique matching span or the paragraph. |
| Batch review with exceptions | Available | Available | Pick a page, all filtered rows, one row or individual edits. The confirmation lists the included edits. Hidden picks are excluded. |
| Approve only punctuation | Available | Available | Use the row menu on mixed rows or individual picks. The browser also has a document-wide punctuation selector. |
| Compare repeated entries | Available | Available | Same DOI, normalized text or similar titles with the same first author and year. Review the suggested pair without automatic merging. |
| Recover review decisions | Available | Available | Up to 50 undo and redo steps within a scan. Use native Word Undo for writes and rescan. |
| Protect a document that changed after scanning | Available | Partial | Browser approvals bind to the source file and paragraph. Word checks live text, links and ranges before writing. Concurrent edits can still race the write. |
| Inspect results after applying changes | Available | Available | The browser validates a separate copy before download and rescans it. Word batch approval rescans the open file and checks the result. |
| Mark up the manuscript for another editor | Missing | Available | The task pane can apply, refresh and clear RefLint markup. |
| Export a decision report | JSON | Missing | Browser report includes original text, evidence, selections and latest rescan results. Treat it as manuscript data. |
| Resume after closing the app | Available | Available | Save a private review file, rescan the original, load it and reapprove the picks. Changed sources and changed plans are rejected. |
| Match in-text citations | DOCX | Available | Opt-in. Detect missing, ambiguous and possibly uncited entries. Word also navigates to body paragraphs. |
| Check retractions | Online | Online | Crossref publication notices include the source, notice DOI and date when supplied. |
| Compare DOI candidates | Online | Online | Search by title, compare results, save a preference and record a reason. |
| Import a bibliography | Review or compare | Compare or copy | BibTeX, RIS and CSL JSON. Imported data cannot authorize a change. |
| Preserve protected ranges | Available | Available | Supported same-paragraph bookmarks, comments and fields remain intact. Unsafe overlaps, mixed styles and unrecognized structures can still require manual work. |
| Use keyboard controls and reduce motion | Available | Available | Keyboard menus, visible focus and reduced-motion support. Native assistive technology testing remains open. |

## Comparison with other tools

These are capabilities documented by each vendor. Pricing, accuracy and availability on every platform were outside this review.

| Editor need | Industry example | RefLint coverage and boundaries |
| --- | --- | --- |
| Match every citation to a bibliography entry | [Recite](https://reciteworks.com/help/what-recite-does) checks in-text citations against the reference list. | Optional local checks support author-year and bracketed references. Complex styles, notes and some grouped citations need manual inspection. |
| Warn about withdrawn research | [Paperpal](https://support.paperpal.com/support/solutions/articles/3000137228-how-does-paperpal-s-reference-checker-work-) describes retraction checks. | [Crossref notice metadata](https://www.crossref.org/documentation/retrieve-metadata/retraction-watch/) supplies alerts. The check distinguishes unavailable metadata from records with no reported notice. |
| Choose between plausible DOI matches | [Crossref Simple Text Query](https://www.crossref.org/documentation/retrieve-metadata/simple-text-query/) can list multiple possible matches. | The comparison shows title, authors, date, publication details and notices. An ambiguous choice remains unresolved. |
| Catch variant spellings of the same work | [Zotero duplicate detection](https://www.zotero.org/support/duplicate_detection) uses bibliographic fields to identify potential duplicates. | RefLint compares similar titles within the same first author and year, preserves numbers in titles, and links the closest match for review. |
| Keep citations connected to a library | [Zotero Word integration](https://www.zotero.org/support/word_processor_plugin_usage) refreshes linked citations and bibliographies. | Live synchronization is outside this release. Refresh linked citations in their original tool. |
| Bring structured references from other tools | [Zotero import](https://www.zotero.org/support/kb/import_from_clipboard) supports RIS, BibTeX and CSL JSON. | Imported references serve as local evidence. The web importer can also prepare plain text for review. |
| Change journal styles | [Zotero document preferences](https://www.zotero.org/support/word_processor_plugin_usage) support style selection. | Outside the current IJVSS scope. Defer until another journal has its own rules and acceptance examples. |

## Boundaries

The checker is designed for IJVSS editing. A successful review does not establish that every factual claim is supported or every paper is current. Coverage depends on the source, supported citation patterns and available metadata. Save a separate original before editing Word documents. Review files hold decisions for one scan and cannot restore a previous DOCX.

## Interaction and validation

The shared interface uses dark ink on solid reading panels, indigo actions, green proposed text and amber warnings with labels. Translucent controls sit outside the manuscript text. Primary button labels move at most 2.5 pixels horizontally and 1.5 pixels vertically with a fine pointer. The button hit area stays fixed. Reduced motion removes the movement. Right-click or use the three-dot button for the actions available on that reference.

The [browser suite](../tests/workspace.browser.cjs) exercises real Chrome, accessibility checks and a simulated Word API. It covers stale targets, filtered approvals, duplicate warnings across batches, error recovery and a 1,000-reference Word scan. A separate native Office.js test loaded the PNG manifest in desktop Word, scanned a synthetic document, located an in-text match, resumed review state, applied and refreshed highlights, cleared markup, rejected a stale batch and applied a fresh batch. The editor's bookmark survived and Word Undo restored both punctuation changes. Another check reopened a browser-exported DOCX in Word to verify its HTTPS DOI and surrounding content. The temporary developer registration was removed. These checks cover the tested Windows host and workflow. They do not estimate parser accuracy or a human-review rate.
