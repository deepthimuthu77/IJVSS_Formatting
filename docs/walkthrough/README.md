# RefLint · Chrome walkthrough

[Back to the project](../../README.md) · [Quickstart](../../README.md#quickstart) · [Onboarding options](../../README.md#onboarding-options)

Select a screenshot to open it at full size. All references and documents in this walkthrough are synthetic.
For an offline gallery, open `Walkthrough.html` in this folder after downloading the project.

[Quick launch](#quick-launch) · [Guided tour](#guided-tour) · [First run on Windows](#first-run-on-windows) · [Review a sample batch](#review-a-sample-batch) · [Resume a review](#resume-a-review) · [Other inputs and DOCX export](#other-inputs-and-docx-export)

## Quick launch

On Windows, use the welcome screen to pin RefLint to Start or add a desktop shortcut.

| Find the Quick launch buttons |
| --- |
| [![Find the Quick launch buttons](quick-launch.png)](quick-launch.png) |

## Guided tour

Choose Start tutorial in the browser. The spotlight highlights the next control. You can try all 11 steps with the built-in examples.

| 01 · Load five sample references | 02 · Scan the examples |
| --- | --- |
| [![Load five sample references](spotlight-01.png)](spotlight-01.png) | [![Scan the examples](spotlight-02.png)](spotlight-02.png) |

| 03 · Switch to the comparison table | 04 · Select the filtered edits |
| --- | --- |
| [![Switch to the comparison table](spotlight-03.png)](spotlight-03.png) | [![Select the filtered edits](spotlight-04.png)](spotlight-04.png) |

| 05 · Review the batch | 06 · Approve two edits in one reference |
| --- | --- |
| [![Review the batch](spotlight-05.png)](spotlight-05.png) | [![Approve two edits in one reference](spotlight-06.png)](spotlight-06.png) |

| 07 · Inspect one reference in Focus view | 08 · Compare the corrected text |
| --- | --- |
| [![Inspect one reference in Focus view](spotlight-07.png)](spotlight-07.png) | [![Compare the corrected text](spotlight-08.png)](spotlight-08.png) |

| 09 · Download a separate copy | 10 · Rescan the download |
| --- | --- |
| [![Download a separate copy](spotlight-09.png)](spotlight-09.png) | [![Rescan the download](spotlight-10.png)](spotlight-10.png) |

| 11 · Finish the tutorial |
| --- |
| [![Finish the tutorial](spotlight-11.png)](spotlight-11.png) |

## First run on Windows

These screens show a clean installation of revision 806d9cf, before the spotlight and quick launch buttons were added. This example uses both GROBID engines and includes optional Word setup. For a simpler first run, choose Browser workspace and RefLint Local.

| 01 · Check the detected system | 02 · Create a local account |
| --- | --- |
| [![Check the detected system](01-welcome.png)](01-welcome.png) | [![Create a local account](02-local-sign-in.png)](02-local-sign-in.png) |

| 03 · Choose where to review | 04 · Continue with both workspaces |
| --- | --- |
| [![Choose where to review](03-workspace.png)](03-workspace.png) | [![Continue with both workspaces](04-parser.png)](04-parser.png) |

| 05 · Choose both GROBID engines | 06 · Start Docker and check the connection |
| --- | --- |
| [![Choose both GROBID engines](05-docker.png)](05-docker.png) | [![Start Docker and check the connection](06-services-stopped.png)](06-services-stopped.png) |

| 07 · Confirm both engines are ready | 08 · Set up a local certificate for Word |
| --- | --- |
| [![Confirm both engines are ready](07-connected.png)](07-connected.png) | [![Set up a local certificate for Word](08-word-connection.png)](08-word-connection.png) |

| 09 · Check the Word service response | 10 · Follow the sidebar installation instructions |
| --- | --- |
| [![Check the Word service response](09-word-health.png)](09-word-health.png) | [![Follow the sidebar installation instructions](10-word-sidebar.png)](10-word-sidebar.png) |

| 11 · Start the tutorial from setup |
| --- |
| [![Start the tutorial from setup](11-ready.png)](11-ready.png) |

## Review a sample batch

The earlier tutorial leaves the workspace visible. Follow one sample reference from the first scan through the downloaded copy.

| 12 · Load the examples | 13 · Run the scan |
| --- | --- |
| [![Load the examples](12-example.png)](12-example.png) | [![Run the scan](13-scan.png)](13-scan.png) |

| 14 · Open the results table | 15 · Select the filtered edits |
| --- | --- |
| [![Open the results table](14-table-view.png)](14-table-view.png) | [![Select the filtered edits](15-pick-filtered.png)](15-pick-filtered.png) |

| 16 · Review the selection | 17 · Confirm the two corrections |
| --- | --- |
| [![Review the selection](16-confirm-picks.png)](16-confirm-picks.png) | [![Confirm the two corrections](17-approve-picks.png)](17-approve-picks.png) |

| 18 · Switch to Focus view | 19 · Check the corrected preview |
| --- | --- |
| [![Switch to Focus view](18-focus-view.png)](18-focus-view.png) | [![Check the corrected preview](19-preview.png)](19-preview.png) |

| 20 · Download the text | 21 · Open the downloaded copy for review |
| --- | --- |
| [![Download the text](20-download.png)](20-download.png) | [![Open the downloaded copy for review](21-rescanned.png)](21-rescanned.png) |

| 22 · Check the rescan and finish |
| --- |
| [![Check the rescan and finish](22-tutorial-finish.png)](22-tutorial-finish.png) |

## Resume a review

Sign in at the same address in the same browser profile. Scan the original again with the same settings to recover your selections.

| 23 · Sign in locally | 24 · Check the last save |
| --- | --- |
| [![Sign in locally](23-sign-in.png)](23-sign-in.png) | [![Check the last save](24-last-save.png)](24-last-save.png) |

| 25 · Choose Resume saved review | 26 · Check the restored selections |
| --- | --- |
| [![Choose Resume saved review](25-resume.png)](25-resume.png) | [![Check the restored selections](26-recovered.png)](26-recovered.png) |

## Other inputs and DOCX export

Try a different parser or import a bibliography. The final three screens show a Word document reviewed in the browser, with three changes applied to a separate copy.

| 27 · Choose GROBID deep learning | 28 · Review the deep learning results |
| --- | --- |
| [![Choose GROBID deep learning](27-deep-input.png)](27-deep-input.png) | [![Review the deep learning results](28-deep-results.png)](28-deep-results.png) |

| 29 · Inspect an imported BibTeX reference | 30 · Check three proposed DOCX edits |
| --- | --- |
| [![Inspect an imported BibTeX reference](29-bibtex.png)](29-bibtex.png) | [![Check three proposed DOCX edits](30-docx.png)](30-docx.png) |

| 31 · Download the corrected Word copy | 32 · Verify the copy has no remaining suggestions |
| --- | --- |
| [![Download the corrected Word copy](31-corrected-docx.png)](31-corrected-docx.png) | [![Verify the copy has no remaining suggestions](32-final.png)](32-final.png) |
