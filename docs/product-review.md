# RefLint product review

An editor needs to know which changes are safe, which facts need evidence, and whether the manuscript survived the edit. My priority after the Word host test is citation matching. An approved bibliography can still omit a paper cited in the body.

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
| Find repeated entries without losing either one | Partial | Partial | Same printed DOI or same text ignoring case and whitespace. Jump between matches. No fuzzy matching or automatic merging. |
| Undo an approval | Partial | Partial | Browser offers immediate batch undo and editable selections. In Word use native Undo. A host error may leave partial edits. |
| Protect a document that changed after scanning | Available | Partial | Browser approvals bind to the source file and paragraph. Word checks live text, links and ranges before writing. Concurrent edits can still race the write. |
| Inspect results after applying changes | Available | Available | The browser validates a separate copy before download and rescans it. Word batch approval rescans the open file and checks the result. |
| Mark up the manuscript for another editor | Missing | Available | The task pane can apply, refresh and clear RefLint markup. |
| Export a decision report | JSON | Missing | Browser report includes original text, evidence, selections and latest rescan results. Treat it as manuscript data. |
| Resume after closing the app | Missing | Missing | Progress is session-only. The JSON report cannot restore a session. Word document edits persist when saved. |
| Use keyboard controls and reduce motion | Available | Available | Keyboard menus, visible focus and reduced-motion support. Native assistive technology testing remains open. |

## Where other tools go further

These are capabilities documented by each vendor. Pricing, accuracy and availability on every platform were outside this review.

| Editor need | Industry example | RefLint gap and recommended response |
| --- | --- | --- |
| Match every citation to a bibliography entry | [Recite](https://reciteworks.com/help/what-recite-does) checks in-text citations against the reference list. | Missing. Add optional local body analysis, flag missing and uncited entries separately, and show the sentence and candidate entry together. Treat ambiguous author-year matches as uncertain. |
| Warn about withdrawn research | [Paperpal](https://support.paperpal.com/support/solutions/articles/3000137228-how-does-paperpal-s-reference-checker-work-) describes retraction checks. | Missing. Display the notice, source and check date. Distinguish unavailable coverage from a completed check. Never delete a citation automatically. |
| Choose between plausible DOI matches | [Crossref Simple Text Query](https://www.crossref.org/documentation/retrieve-metadata/simple-text-query/) can list multiple possible matches. | Partial. RefLint verifies and searches, but lacks an editor-facing candidate comparison with a leave-unresolved option and recorded rationale. |
| Catch variant spellings of the same work | [Zotero duplicate detection](https://www.zotero.org/support/duplicate_detection) uses bibliographic fields to identify potential duplicates. | Partial. Add side-by-side comparisons for similar titles, authors and years. Keep conference and journal versions distinct until confirmed. |
| Keep citations connected to a library | [Zotero Word integration](https://www.zotero.org/support/word_processor_plugin_usage) refreshes linked citations and bibliographies. | Missing. Respect live fields. Explain how to refresh through the originating tool before considering direct integration. |
| Bring structured references from other tools | [Zotero import](https://www.zotero.org/support/kb/import_from_clipboard) supports RIS, BibTeX and CSL JSON. | Missing. Import as optional evidence while preserving the printed reference and field provenance. |
| Change journal styles | [Zotero document preferences](https://www.zotero.org/support/word_processor_plugin_usage) support style selection. | Outside the current IJVSS scope. Defer until another journal has its own rules and acceptance examples. |

## Recommended order

1. **Prove Word safety in the actual add-in.** On disposable manuscripts, sideload the production manifest, select across pages, modify the last target before confirmation and confirm that no earlier target changes. Exercise fields, tracked changes, bookmarks, links, mixed italics and Undo. Verify keyboard and screen-reader navigation in the host.
2. **Match citations locally.** Test missed citations, uncited entries, suffixes such as 2024a and 2024b, multiple works in one parenthesis and legitimate exceptions. Keep body text out of external requests.
3. **Make factual decisions traceable.** Add a DOI candidate comparison and dated retraction evidence. Record why an editor selected, skipped or rejected a candidate.
4. **Support interrupted reviews and handoff.** Offer a user-saved review file, validate the source document on reopening, recheck changes before reapproval and export a readable summary from either interface. Avoid storing manuscripts by default.
5. **Improve interoperability.** Add structured import and near-duplicate review before investing in a library manager or additional journal styles.

## Interaction and validation

The shared interface uses dark ink on solid reading panels, indigo actions, green proposed text and amber warnings with labels. Translucent controls sit outside the manuscript text. Primary button labels move at most 2.5 pixels horizontally and 1.5 pixels vertically with a fine pointer. The button hit area stays fixed. Reduced motion removes the movement. Right-click or use the three-dot button for the actions available on that reference.

The [browser suite](../tests/workspace.browser.cjs) exercises real Chrome, accessibility checks and a simulated Word API. It covers stale targets, filtered approvals, duplicate warnings across batches, error recovery and a 1,000-reference Word scan. A separate desktop Word check opened disposable input and exported DOCX files to inspect content and links. These exercises measure workflow behavior. They do not establish parser accuracy, a human-review rate or native Office.js compatibility.
