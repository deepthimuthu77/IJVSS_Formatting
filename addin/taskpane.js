const isBrowser = document.getElementById('workspace')?.dataset?.mode === 'web';
const button = document.getElementById('scan');
const engine = document.getElementById('engine');
const online = document.getElementById('online');
const searchTitles = document.getElementById('search-titles');
online.addEventListener('change', () => {
  document.getElementById('search-option').hidden = !online.checked;
  searchTitles.checked = false;
});
engine.addEventListener('change', () => {
  document.getElementById('online-option').hidden = !engine.value;
  online.checked = false;
  searchTitles.checked = false;
  document.getElementById('search-option').hidden = true;
});
const statusLine = document.getElementById('status');
const summary = document.getElementById('summary');
const results = document.getElementById('results');
const applyButton = document.getElementById('apply');
const clearButton = document.getElementById('clear-markup');
const markupTools = document.getElementById('markup-tools');
const corrections = document.getElementById('corrections');
const lookupButton = document.getElementById('lookup-dois');
const lookupStatus = document.getElementById('lookup-status');
const proposalList = document.getElementById('proposal-list');
let lastScan = null;
let filter = 'all';
let activeReference = null;
let working = false;
let canMarkup = false;

async function jumpToReference(ref) {
  await Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    const paragraph = verifiedParagraph(paragraphs.items, ref);
    if (!paragraph) {
      throw new Error('The document changed since the scan. Scan again before navigating.');
    }
    paragraph.select();
    await context.sync();
  });
}

function updateActions() {
  document.getElementById('auto-minor').disabled = working;
  document.getElementById('review-tools').inert = working;
  button.disabled = working;
  engine.disabled = online.disabled = searchTitles.disabled = working;
  const marked = canMarkup && hasMarkup();
  const hasFindings = lastScan?.references.some(ref => ref.findings.length);
  markupTools.hidden = !canMarkup || (!marked && !hasFindings);
  clearButton.disabled = working || !marked;
  applyButton.textContent = marked ? 'Refresh highlights' : 'Apply markup';
  applyButton.disabled = working || !canMarkup || !hasFindings;
  applyButton.title = working ? 'An operation is in progress' : !canMarkup ? 'Word markup tools are unavailable' : !hasFindings ? 'Scan references to find issues' : '';
  corrections.hidden = !lastScan;
  lookupButton.disabled = working || !lastScan;
}

function safeWordContent(xml, singleRun) {
  const doc = new DOMParser().parseFromString(xml, 'application/xml');
  const ns = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';
  const body = doc.getElementsByTagNameNS(ns, 'body')[0];
  const paragraphs = body?.getElementsByTagNameNS(ns, 'p');
  if (!body || paragraphs.length !== 1 || doc.getElementsByTagName('parsererror').length) return false;
  const runs = paragraphs[0].getElementsByTagNameNS(ns, 'r');
  if (!runs.length || (singleRun && runs.length !== 1)) return false;
  return Array.from(paragraphs[0].children).every(n => ['r', 'pPr'].includes(n.localName)) &&
    Array.from(runs).every(run => Array.from(run.children).every(n => ['t', 'rPr'].includes(n.localName)));
}

async function applyCorrection(proposal) {
  await Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    const paragraph = paragraphs.items[proposal.paragraph_index];
    if (!paragraph || paragraph.text.trim() !== proposal.reference_text) {
      throw new Error('This reference changed. Scan again before applying the correction.');
    }
    const whole = paragraph.getRange('Content').getOoxml();
    await context.sync();
    if (!safeWordContent(whole.value, false)) {
      throw new Error('This reference contains protected or complex Word content. Edit it manually.');
    }
    if (proposal.before) {
      const matches = paragraph.getRange().search(proposal.before, {matchCase: true, matchWildcards: false});
      matches.load('items/text');
      await context.sync();
      if (matches.items.length !== 1 || matches.items[0].text !== proposal.before) {
        throw new Error('Word could not locate the text uniquely. Review this correction manually.');
      }
      const target = matches.items[0];
      if (typeof proposal.italic === 'boolean') {
        target.font.italic = proposal.italic;
      } else {
        const fragment = target.getOoxml();
        await context.sync();
        if (!safeWordContent(fragment.value, true)) {
          throw new Error('This text spans multiple Word runs. Apply the change manually.');
        }
        target.insertText(proposal.after, Word.InsertLocation.replace);
      }
    } else {
      paragraph.getRange('Content').insertText(proposal.after, Word.InsertLocation.end);
    }
    await context.sync();
  });
}

async function applyWordOperation(ref, op) {
  if (working || !op.change || !lastScan?.references.includes(ref)) return;
  working = true;
  updateActions();
  try {
    if (canMarkup && hasMarkup()) await clearReviewMarkup();
    await applyCorrection({paragraph_index: ref.paragraph_index, reference_text: ref.text,
      before: op.edit?.before ?? op.original, after: op.edit?.after, italic: op.change.italic});
  } catch (error) {
    statusLine.textContent = error.message;
    statusLine.tabIndex = -1;
    statusLine.focus();
    return;
  } finally {
    working = false;
    updateActions();
  }
  await scanWord(ref.reference_number);
}

function renderProposals(items) {
  proposalList.replaceChildren();
  const offered = items.filter(item => item.status === 'proposed');
  const unresolved = items.filter(item => item.status === 'unresolved');
  lookupStatus.textContent = `${offered.length} verified DOI corrections · ${unresolved.length} unresolved`;
  for (const proposal of items.filter(item => item.status !== 'already_correct')) {
    const card = document.createElement('div');
    card.className = 'proposal';
    const heading = document.createElement('strong');
    heading.textContent = `Reference ${proposal.reference_number} · ${proposal.status === 'proposed' ? 'Verified by Crossref' : 'Needs review'}`;
    const reason = document.createElement('p');
    reason.textContent = proposal.reason;
    card.append(heading, reason);
    if (proposal.status === 'proposed') {
      const before = document.createElement('p'); before.className = 'before';
      before.textContent = proposal.before || 'Missing DOI';
      const after = document.createElement('p'); after.className = 'after'; after.textContent = proposal.after;
      const apply = document.createElement('button'); apply.textContent = 'Apply DOI correction';
      apply.addEventListener('click', async () => {
        if (working) return;
        working = true; updateActions();
        let applied = false;
        try {
          if (canMarkup && hasMarkup()) await clearReviewMarkup();
          await applyCorrection(proposal);
          lookupStatus.textContent = `Applied DOI correction to reference ${proposal.reference_number}. Verifying…`;
          card.remove();
          lastScan = null; updateActions();
          applied = true;
        } catch (error) { lookupStatus.textContent = error.message; }
        finally {
          working = false;
          updateActions();
          if (applied) button.click();
        }
      });
      card.append(before, after, apply);
    }
    proposalList.append(card);
  }
}

lookupButton?.addEventListener('click', async () => {
  if (!lastScan || working) return;
  working = true; updateActions();
  lookupStatus.textContent = `Checking DOI metadata for ${lastScan.references.length} references…`;
  try {
    const response = await fetch(`${window.REFLINT_API_BASE || ''}/proposals`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({references: lastScan.references.map(ref => ({
        text: ref.text, paragraph_index: ref.paragraph_index, reference_number: ref.reference_number,
        extraction: {doi_status: ref.extraction?.doi_status, review: ref.extraction?.review}
      }))}), signal: AbortSignal.timeout(180000)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `DOI lookup failed (${response.status}).`);
    renderProposals(data.proposals);
  } catch (error) { lookupStatus.textContent = error.message; }
  finally { working = false; updateActions(); }
});

function matchesFilter(ref, category) {
  if (category === 'done') return Boolean(ref.done);
  if (category === 'open') return !ref.done;
  if (category === 'selected') return Boolean(ref.extraction?.glassbox?.operations.some(op => op.selected));
  if (category === 'high') return Boolean(ref.extraction?.glassbox?.operations.some(op => op.confidence === 'high'));
  if (category === 'changes') return Boolean(ref.extraction?.glassbox?.operations.some(op => op.change || op.action === 'preview'));
  if (category === 'all') return true;
  const box = ref.extraction?.glassbox;
  if (category === 'manual') return box?.needs_review ?? Boolean(ref.extractionFailed);
  if (category === 'action') return box?.needs_action ?? Boolean(ref.extractionFailed);
  if (category === 'formatting') return Boolean(box?.formatting_review);
  if (category === 'verification') return Boolean(box?.verification.length);
  if (category.startsWith('field-')) {
    return Boolean(ref.extraction?.review_fields?.some(entry => entry.field === category.slice(6)));
  }
  if (category === 'extraction') return Boolean(ref.extraction?.review.length);
  if (category === 'clear') return !ref.extractionFailed && !box?.needs_action && ref.findings.length === 0;
  return ref.findings.some(f => f.severity === category);
}

const fieldLabels = {doi: 'DOI', authors: 'Authors', year: 'Year', title: 'Title', venue: 'Publication',
  volume: 'Volume', issue: 'Issue', pages: 'Pages or article number', source: 'Source details'};

function fieldValue(value) {
  if (Array.isArray(value)) return value.join(', ') || 'Not extracted';
  return String(value || 'Not extracted');
}

function searchLabel(extraction) {
  if (extraction.search_status === 'candidate' && extraction.unverified_doi) {
    return 'Unverified DOI suggestion · ' + extraction.unverified_doi +
      ' · Check publication details before use.';
  }
  return 'Crossref title search · ' + extraction.search_status +
    (extraction.candidate_doi ? ' · Candidate DOI ' + extraction.candidate_doi : '');
}

function renderFieldChecks(details, checks, category) {
  for (const entry of checks || []) {
    if (category.startsWith('field-') && category !== 'field-' + entry.field) continue;
    const check = document.createElement('p');
    check.className = 'finding review';
    const label = document.createElement('strong');
    label.textContent = fieldLabels[entry.field] || 'Reference';
    check.append(label);
    if (entry.field !== 'source') check.append(' · ' + fieldValue(entry.value));
    if (entry.crossref && fieldValue(entry.crossref) !== 'Not extracted') {
      check.append('\nCrossref · ' + fieldValue(entry.crossref));
    }
    details.append(check);
  }
}

if (!isBrowser) {
const startupTimer = setTimeout(() => {
  statusLine.textContent = 'RefLint couldn’t connect to Word. Close and reopen the pane.';
}, 10000);

if (!window.Office) {
  clearTimeout(startupTimer);
  statusLine.textContent = 'Word’s add-in tools couldn’t load. Close and reopen the pane.';
} else Office.onReady(info => {
  clearTimeout(startupTimer);
  if (info.host !== Office.HostType.Word) {
    statusLine.textContent = 'Open this add-in inside Microsoft Word.';
    return;
  }
  if (typeof hasMarkup !== 'function') {
    statusLine.textContent = 'RefLint’s review tools couldn’t load. Restart the RefLint server and reopen the pane.';
    return;
  }
  canMarkup = Boolean(Office.context.document?.settings) &&
    Office.context.requirements.isSetSupported('WordApi', '1.4');
  statusLine.textContent = '';
  updateActions();
}).catch(() => {
  clearTimeout(startupTimer);
  canMarkup = false;
  markupTools.hidden = true;
  statusLine.textContent = button.disabled
    ? 'RefLint couldn’t start. Close and reopen the pane.'
    : 'Scanning is available. Word could not open the markup controls.';
});

}

async function readReferences(context) {
  const collection = context.document.body.paragraphs;
  collection.load('items/text');
  await context.sync();

  // Keep the same heading and end markers as the scan endpoint.
  const heading = collection.items.findIndex(({text}) => {
    const normalized = text.replace(/[\u00a0\t\r\n]+/gu, ' ').trim()
      .replace(/^(?:\d+[.)]?|[IVXLC]+[.)]?)\s*/i, '');
    return /^references(?:\s*[:.]?\s*(?:\(\s*\d+\s*\)|\d+)?)?$/i.test(normalized);
  });
  if (heading < 0) return [];

  // Blank entries preserve the original Word paragraph indexes for Go to reference and markup.
  const paragraphs = Array(heading).fill('');
  paragraphs.push(collection.items[heading].text);
  const ranges = [];
  for (let index = heading + 1; index < collection.items.length; index++) {
    const paragraph = collection.items[index];
    const text = paragraph.text;
    if (/^(?:appendi(?:x|ces)|acknowledg(?:e)?ments?|author biographies|ijvss authors checklist|points to check before submission|s\.\s*no\.?|supplement|declarations|funding|conflict of interest)\b/i.test(text.trim())) break;
    paragraphs.push(text);
    if (!text.trim()) continue;
    ranges.push({index, paragraph});
  }
  if (!ranges.length) return paragraphs;
  const batchSize = 20;
  for (let batchStart = 0; batchStart < ranges.length; batchStart += batchSize) {
    const batch = ranges.slice(batchStart, batchStart + batchSize);
    statusLine.textContent = `Reading formatting: ${batchStart} of ${ranges.length} reference paragraphs…`;
    for (const entry of batch) {
      entry.words = entry.paragraph.getRange().getTextRanges([' '], false);
      entry.words.load({text: true, font: {italic: true}});
    }
    await context.sync();

    for (const {index, words} of batch) {
      const text = paragraphs[index];
      const italics = new Array(text.length).fill(null);
      let offset = 0;
      for (const word of words.items) {
        const wordText = word.text || '';
        if (!wordText) continue;
        const position = text.indexOf(wordText, offset);
        if (position < 0) continue;
        const value = typeof word.font.italic === 'boolean' ? word.font.italic : null;
        if (/^\s*$/u.test(text.slice(offset, position))) italics.fill(value, position, position + wordText.length);
        offset = position + wordText.length;
      }
      let codeUnit = 0;
      paragraphs[index] = {text, italics: Array.from(text, char => {
        const italic = italics[codeUnit];
        codeUnit += char.length;
        return italic;
      })};
    }
  }
  return paragraphs;
}

function applyDecisions(ref, data) {
  const box = ref.extraction.glassbox;
  if (!box) {
    ref.minor_corrections = [];
    ref.extractionFailed = true;
    return;
  }
  ref.findings = ref.findings.filter(finding => {
    const skipped = box.operations.some(op => ['skip', 'linked'].includes(op.action) && op.rule === finding.rule_id &&
      op.start === finding.start && op.end === finding.end);
    if (skipped) data.summary[finding.severity === 'error' ? 'errors' : 'warnings']--;
    return !skipped;
  });
  // Rescan after one unique edit per paragraph so positions cannot drift.
  const ready = box.operations.find(op => op.action === 'auto' && op.edit);
  ref.minor_corrections = ready ? [{...ready.edit, paragraph_index: ref.paragraph_index,
    reference_number: ref.reference_number, reference_text: ref.text}] : [];
}

async function extractReferences(data, paragraphs = [], controller = null) {
  data.engine = engine.options[engine.selectedIndex].textContent;
  const size = searchTitles.checked ? 8 : 20;
  for (let offset = 0; offset < data.references.length; offset += size) {
    const batch = data.references.slice(offset, offset + size);
    statusLine.textContent = `Extracting references ${offset + 1}–${offset + batch.length} of ${data.references.length}…`;
    const response = await fetch(`${window.REFLINT_API_BASE || ''}/extract`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({engine: engine.value, online: online.checked,
        search_titles: searchTitles.checked, texts: batch.map(ref => ref.text),
        italics: batch.map(ref => {
          if (ref.italics) return ref.italics;
          const p = paragraphs[ref.paragraph_index];
          if (!p?.italics) return null;
          const start = Array.from(p.text.slice(0, p.text.length - p.text.trimStart().length)).length;
          return p.italics.slice(start, start + Array.from(ref.text).length);
        })}),
      signal: controller ? AbortSignal.any([controller.signal, AbortSignal.timeout(240000)]) : AbortSignal.timeout(240000)
    });
    const payload = await response.json();
    if (controller) document.getElementById('meter').value = offset + batch.length;
    if (!response.ok) throw new Error(payload.error || 'Extraction failed');
    if (payload.results.length !== batch.length) throw new Error('Incomplete extraction. Rescan the references.');
    batch.forEach((ref, index) => {
      const paragraph = paragraphs[ref.paragraph_index];
      if (paragraph?.italics) {
        const leading = Array.from(paragraph.text).length - Array.from(paragraph.text.trimStart()).length;
        ref.italics = paragraph.italics.slice(leading, leading + Array.from(ref.text).length);
      }
      ref.extraction = payload.results[index];
      applyDecisions(ref, data);
      const tasks = ref.extraction.glassbox?.verification || ref.extraction.review;
      for (const message of tasks) {
        if (ref.findings.some(f => f.message === message ||
          (message === 'Malformed DOI' && f.rule_id === 'DOI_MALFORMED'))) continue;
        ref.findings.push({severity: 'warning', rule_id: 'EXTRACTION_REVIEW', message,
          start: null, end: null, color: 'blue'});
        data.summary.warnings++;
      }
    });
  }
}

if (!isBrowser) button.addEventListener('click', () => scanWord());

async function scanWord(resume) {
  const previous = lastScan;
  working = true;
  lastScan = null;
  proposalList.replaceChildren();
  lookupStatus.textContent = '';
  activeReference = null;
  updateActions();
  renderSummary();
  results.replaceChildren();
  statusLine.textContent = 'Finding the References section…';
  try {
    let corrected = 0;
    let data;
    let extractionError;
    const skipped = new Set();
    for (let pass = 0; pass < 10; pass++) {
      const paragraphs = await Word.run(readReferences);
      const count = paragraphs.filter(p => typeof p === 'object').length;
      statusLine.textContent = `Checking ${count} reference paragraphs; this may take a moment…`;
      const response = await fetch(`${window.REFLINT_API_BASE || ''}/scan`, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({paragraphs}), signal: AbortSignal.timeout(30000)
      });
      data = await response.json();
      if (!response.ok) throw new Error(data.error || `Scan failed (${response.status}).`);
      if (engine.value) {
        try { await extractReferences(data, paragraphs); }
        catch (error) {
          extractionError = error.message;
          for (const ref of data.references) {
            if (!ref.extraction) {
              ref.extractionFailed = true;
              ref.minor_corrections = [];
            }
          }
          break;
        }
      }
      const edits = data.references.flatMap(ref => ref.minor_corrections || [])
        .filter(edit => !skipped.has(edit.paragraph_index));
      if (resume || !document.getElementById('auto-minor').checked || !edits.length || pass === 9) break;
      if (canMarkup && hasMarkup()) await clearReviewMarkup();
      for (const edit of edits) {
        statusLine.textContent = `Applying safe punctuation correction ${corrected + 1}…`;
        try {
          await applyCorrection(edit);
          corrected++;
        } catch (error) {
          skipped.add(edit.paragraph_index);
        }
      }
    }
    lastScan = data;
    for (const ref of data.references) {
      if (skipped.has(ref.paragraph_index)) ref.protected = 'Could not safely locate or edit this Word text. Check it manually.';
      const old = previous?.references[ref.reference_number - 1];
      if (resume && old?.done && old.text === ref.text && ref.reference_number !== resume) ref.done = true;
    }
    resetView();
    if (resume) {
      activeReference = resume;
      page = Math.floor((resume - 1) / pageSize);
    }
    button.textContent = 'Rescan references';
    renderSummary();
    render();
    const suggestions = data.summary.ml_suggestions || 0;
    statusLine.textContent = suggestions
      ? `Scan complete. ML suggested ${suggestions} reference type${suggestions === 1 ? '' : 's'} for review.`
      : 'Scan complete.';
    if (corrected) statusLine.textContent += ` Applied and rescanned ${corrected} punctuation corrections.`;
    if (skipped.size) statusLine.textContent += ' Skipped ' + skipped.size + ' references that could not be edited safely.';
    if (extractionError) {
      statusLine.textContent += ` Extraction incomplete. ${extractionError}`;
    } else if (data.engine) {
      const pending = data.references.filter(ref => matchesFilter(ref, 'manual')).length;
      statusLine.textContent += ` ${pending} references need human review.`;
    }
  } catch (error) {
    statusLine.textContent = error instanceof TypeError ? 'Cannot reach the local RefLint server. Check that it is running.' : error.message;
  } finally {
    working = false;
    updateActions();
  }
  if (resume) document.getElementById('current')?.focus();
}

applyButton?.addEventListener('click', async () => {
  if (!lastScan || working) return;
  working = true;
  updateActions();
  statusLine.textContent = 'Applying markup to the scanned references…';
  try {
    if (hasMarkup()) await clearReviewMarkup();
    const result = await applyReviewMarkup(lastScan.references);
    render();
    statusLine.textContent = [
      `Added ${result.highlights} highlights.`,
      result.skipped ? `${result.skipped} findings could not be highlighted. Open a reference below for details.` : ''
    ].filter(Boolean).join(' ');
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    working = false;
    updateActions();
  }
});

clearButton?.addEventListener('click', async () => {
  working = true;
  updateActions();
  try {
    const preserved = await clearReviewMarkup();
    statusLine.textContent = preserved
      ? 'Cleared RefLint markup. Changed highlights were preserved.'
      : 'Cleared RefLint markup.';
  } catch (error) {
    statusLine.textContent = error.message;
  } finally {
    working = false;
    updateActions();
  }
});
