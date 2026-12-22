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
  button.disabled = working;
  engine.disabled = online.disabled = searchTitles.disabled = working;
  const marked = canMarkup && hasMarkup();
  const hasFindings = lastScan?.references.some(ref => ref.findings.length);
  markupTools.hidden = !canMarkup || (!marked && !hasFindings);
  applyButton.disabled = working || !canMarkup || marked || !hasFindings;
  clearButton.disabled = working || !marked;
  applyButton.textContent = marked ? 'Refresh highlights' : 'Apply markup';
  applyButton.disabled = working || !canMarkup || !hasFindings;
  applyButton.title = working ? 'An operation is in progress' : !canMarkup ? 'Word markup tools are unavailable' : !hasFindings ? 'Scan references to find issues' : '';
  corrections.hidden = !lastScan;
  lookupButton.disabled = working || !lastScan;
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
    if (proposal.before) {
      const matches = paragraph.getRange().search(proposal.before, {matchCase: true, matchWildcards: false});
      matches.load('items/text');
      await context.sync();
      if (matches.items.length !== 1 || matches.items[0].text !== proposal.before) {
        throw new Error('Word could not locate the DOI uniquely. Review this correction manually.');
      }
      matches.items[0].insertText(proposal.after, Word.InsertLocation.replace);
    } else {
      paragraph.getRange().insertText(proposal.after, Word.InsertLocation.end);
    }
    await context.sync();
  });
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

lookupButton.addEventListener('click', async () => {
  if (!lastScan || working) return;
  working = true; updateActions();
  lookupStatus.textContent = `Checking DOI metadata for ${lastScan.references.length} references…`;
  try {
    const response = await fetch(`${window.REFLINT_API_BASE || ''}/proposals`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({references: lastScan.references}), signal: AbortSignal.timeout(180000)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `DOI lookup failed (${response.status}).`);
    renderProposals(data.proposals);
  } catch (error) { lookupStatus.textContent = error.message; }
  finally { working = false; updateActions(); }
});

function matchesFilter(ref, category) {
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
  if (category === 'clear') return ref.findings.length === 0;
  return ref.findings.some(f => f.severity === category);
}

function renderSummary() {
  document.getElementById('review-tools').hidden = !lastScan;
  summary.replaceChildren();
  if (!lastScan) return;
  const filters = [['all', 'All references'], ['error', 'With errors'],
                   ['warning', 'With warnings'], ['clear', 'No findings']];
  if (lastScan.engine) {
    filters.push(['manual', 'Any human review'], ['action', 'Review or preview action'],
      ['formatting', 'Formatting review'],
      ['verification', 'Verification review']);
    for (const [key, label] of Object.entries(fieldLabels)) {
      const category = 'field-' + key;
      if (lastScan.references.some(ref => matchesFilter(ref, category))) filters.push([category, label]);
    }
  }
  for (const [value, label] of filters) {
    const count = lastScan.references.filter(ref => matchesFilter(ref, value)).length;
    const tile = document.createElement('button');
    tile.type = 'button';
    tile.className = `stat ${value}`;
    tile.textContent = `${label} (${count})`;
    tile.setAttribute('aria-pressed', String(value === filter));
    tile.addEventListener('click', () => {
      filter = value;
      for (const sibling of summary.children) sibling.setAttribute('aria-pressed', String(sibling === tile));
      render();
    });
    summary.append(tile);
  }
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

function renderOperations(details, box) {
  if (!box) return;
  const labels = {skip: 'Skipped', linked: 'Linked check', review: 'Check', approve: 'Approval needed',
    auto: 'Eligible for minor corrections', preview: 'Preview only'};
  const heading = document.createElement('strong');
  heading.textContent = box.formatting_review ? 'Formatting needs attention' : 'Formatting checks complete';
  details.append(heading);
  if (box.omitted?.length) {
    const skipped = document.createElement('p');
    skipped.textContent = 'Omitted as printed · ' + box.omitted.join(', ');
    details.append(skipped);
  }
  for (const op of box.operations) {
    const line = document.createElement('p');
    const change = op.edit ? [op.edit.before, op.edit.after] :
      op.replacement != null ? [op.original, op.replacement || 'remove'] : [];
    line.textContent = [labels[op.action], op.rule, op.reason, change.join(' → ')].filter(Boolean).join(' · ');
    details.append(line);
  }
  const verify = document.createElement('strong');
  verify.textContent = box.verification.length ? 'Verification needs attention' : 'No pending verification checks';
  details.append(verify);
  for (const [field, state] of Object.entries(box.evidence || {})) {
    const line = document.createElement('p');
    line.textContent = (fieldLabels[field] || field) + ' · ' + state.replaceAll('_', ' ');
    details.append(line);
  }
}

function render() {
  results.replaceChildren();
  if (!lastScan) return;
  let shown = 0;
  for (const ref of lastScan.references) {
    if (!matchesFilter(ref, filter)) continue;
    shown++;
    const item = document.createElement('li');
    item.dataset.reference = ref.reference_number;
    item.classList.toggle('active-reference', activeReference === ref.reference_number);
    const details = document.createElement('details');
    const title = document.createElement('summary');
    const type = ref.reference_type === 'unknown' ? 'unclassified' : ref.reference_type;
    const suggested = ref.reference_type_source === 'ml' ? ' (ML suggestion)' : '';
    title.textContent = `Ref. ${ref.reference_number} · ${type}${suggested} · ${ref.findings.length} findings`;
    const jump = document.createElement('button');
    jump.className = 'jump'; jump.textContent = 'Go to reference';
    jump.addEventListener('click', async () => {
      try {
        await jumpToReference(ref);
        activeReference = ref.reference_number;
        for (const row of results.children) row.classList.toggle('active-reference', row === item);
        statusLine.textContent = `Showing reference ${ref.reference_number} in Word.`;
      }
      catch (error) { statusLine.textContent = error.message; }
    });
    jump.setAttribute('aria-label', `Go to reference ${ref.reference_number}`);
    const preview = document.createElement('p');
    preview.className = 'citation-preview';
    preview.textContent = ref.text;
    const citation = document.createElement('p');
    citation.textContent = ref.text;
    details.append(title, citation);
    if (ref.extractionFailed) {
      const notice = document.createElement('p');
      notice.textContent = 'Extraction incomplete. Check this reference or rescan.';
      details.append(notice);
    }
    if (ref.extraction) {
      renderOperations(details, ref.extraction.glassbox);
      renderFieldChecks(details, ref.extraction.review_fields, filter);
      const extracted = document.createElement('p');
      const {fields, doi_status} = ref.extraction;
      const doiLabel = doi_status === 'no_doi' ? 'No DOI' : 'DOI ' + doi_status;
      extracted.textContent = [lastScan.engine, fields.authors.join(', '), fields.title, fields.venue,
        fields.year, fields.volume, fields.issue, fields.pages, doiLabel].filter(Boolean).join(' · ');
      details.append(extracted);
      if (ref.extraction.search_status) {
        const search = document.createElement('p');
        search.textContent = searchLabel(ref.extraction);
        details.append(search);
      }
    }
    item.append(details, preview, jump);
    if (!ref.findings.length && !ref.extractionFailed) {
      const clear = document.createElement('p'); clear.textContent = 'No findings in this scan.'; details.append(clear);
    }
    for (const finding of ref.findings) {
      const detail = document.createElement('p');
      detail.className = `finding ${findingStyle(finding)}`;
      const affected = findingExcerpt(ref, finding);
      detail.textContent = [finding.message, affected ? `“${affected}”` : '', finding.suggestion, finding.markupStatus ? `Not highlighted: ${finding.markupStatus}` : ''].filter(Boolean).join(' · ');
      details.append(detail);
    }
    results.append(item);
  }
  document.getElementById('queue-count').textContent = shown
    ? `Showing ${shown} of ${lastScan.references.length} references`
    : 'No references match this filter.';
}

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

async function extractReferences(data, paragraphs = []) {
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
          const p = paragraphs[ref.paragraph_index];
          if (!p?.italics) return null;
          const start = Array.from(p.text.slice(0, p.text.length - p.text.trimStart().length)).length;
          return p.italics.slice(start, start + Array.from(ref.text).length);
        })}),
      signal: AbortSignal.timeout(240000)
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || 'Extraction failed');
    if (payload.results.length !== batch.length) throw new Error('Incomplete extraction. Rescan the references.');
    batch.forEach((ref, index) => {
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

button.addEventListener('click', async () => {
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
            if (!ref.extraction) ref.extractionFailed = true;
          }
          break;
        }
      }
      const edits = data.references.flatMap(ref => ref.minor_corrections || []);
      if (!document.getElementById('auto-minor').checked || !edits.length || pass === 9) break;
      if (hasMarkup()) await clearReviewMarkup();
      for (const edit of edits) {
        statusLine.textContent = `Applying safe punctuation correction ${corrected + 1}…`;
        await applyCorrection(edit);
        corrected++;
      }
    }
    lastScan = data;
    filter = data.summary.errors ? 'error' : data.summary.warnings ? 'warning' : 'all';
    button.textContent = 'Rescan references';
    renderSummary();
    render();
    const suggestions = data.summary.ml_suggestions || 0;
    statusLine.textContent = suggestions
      ? `Scan complete. ML suggested ${suggestions} reference type${suggestions === 1 ? '' : 's'} for review.`
      : 'Scan complete.';
    if (corrected) statusLine.textContent += ` Applied and rescanned ${corrected} punctuation corrections.`;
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
});

applyButton.addEventListener('click', async () => {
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

clearButton.addEventListener('click', async () => {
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
