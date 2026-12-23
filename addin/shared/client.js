const isBrowser = document.getElementById('workspace')?.dataset?.mode === 'web';
const button = document.getElementById('scan');
const engine = document.getElementById('engine');
const online = document.getElementById('online');
const searchTitles = document.getElementById('search-titles');
function updateModeBadge() {
  const mode = document.getElementById('mode');
  mode.textContent = online.checked ? (isBrowser ? 'Crossref enabled' : 'Crossref') : 'Offline';
  mode.classList.toggle('online', online.checked);
}
online.addEventListener('change', () => {
  document.getElementById('search-option').hidden = !online.checked;
  searchTitles.checked = false;
  updateModeBadge();
});
engine.addEventListener('change', () => {
  document.getElementById('online-option').hidden = !engine.value;
  online.checked = false;
  searchTitles.checked = false;
  document.getElementById('search-option').hidden = true;
  updateModeBadge();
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

async function readReply(response) {
  let payload;
  if (response.headers.get('Content-Type')?.includes('application/json')) {
    try { payload = await response.json(); }
    catch (error) {
      if (error.name === 'AbortError' || error.name === 'TimeoutError') throw error;
    }
  }
  if (!response.ok || !payload || typeof payload !== 'object') {
    throw new Error(payload?.error || 'RefLint could not read the server response (HTTP ' +
      response.status + '). Check the service and retry.');
  }
  return payload;
}

// Compare within a single manuscript, after all extraction batches have arrived.
// A repeated identifier may be a citation mistake. Never merge or remove entries.
function flagRepeats(refs) {
  const groups = new Map();
  for (const ref of refs) {
    delete ref.repeat;
    const printed = ref.text.normalize('NFC').trim().replace(/\s+/gu, ' ').toLowerCase();
    const doi = ref.extraction?.fields?.doi;
    const id = typeof doi === 'string' ? doi.trim().toLowerCase() : '';
    const byDoi = /^10\.\d{4,9}\/\S+$/.test(id) && printed.includes(id);
    if (!printed) continue;
    const key = byDoi ? 'doi:' + id : 'text:' + printed;
    if (!groups.has(key)) groups.set(key, {byDoi, members: []});
    groups.get(key).members.push(ref);
  }
  for (const {byDoi, members} of groups.values()) {
    if (members.length < 2) continue;
    members.forEach((ref, i) => {
      ref.repeat = {reason: byDoi ? 'Same printed DOI' : 'Same reference text',
        next: members[(i + 1) % members.length].reference_number, count: members.length};
    });
  }
}

function reviewRoute(ref) {
  if (!matchesFilter(ref, 'manual')) return null;
  const box = ref.extraction?.glassbox;
  if (ref.citationIssue || ref.repeat || ref.similar || ref.protected || ref.extractionFailed ||
      ref.extraction?.extraction_error || box?.operations?.some(op => op.manual_only)) return 'editorial';
  return box?.review_route === 'verify-only' ? 'verify-only' : 'editorial';
}

function matchesFilter(ref, category) {
  if (category === 'editorial' || category === 'verify-only') return reviewRoute(ref) === category;
  if (category.startsWith('doi-')) return ref.extraction?.glassbox?.doi_check === category.slice(4);
  if (category === 'notices') return Boolean(ref.extraction?.publication?.notices.length);
  if (category === 'candidates') return Boolean(ref.extraction?.candidates?.length);
  if (category === 'citations') return Boolean(ref.citationIssue);
  if (category === 'repeats') return Boolean(ref.repeat || ref.similar);
  if ((ref.citationIssue || ref.similar) && ['manual', 'verification', 'action'].includes(category)) return true;
  if ((ref.citationIssue || ref.similar) && category === 'clear') return false;
  if (ref.repeat && ['manual', 'verification', 'action'].includes(category)) return true;
  if (ref.repeat && category === 'clear') return false;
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
  if (category === 'clear') return !ref.extractionFailed && !box?.needs_action &&
    !box?.operations.some(op => op.change) && ref.findings.length === 0;
  return ref.findings.some(f => f.severity === category);
}

const fieldLabels = {doi: 'DOI', authors: 'Authors', year: 'Year', title: 'Title', venue: 'Publication',
  volume: 'Volume', issue: 'Issue', pages: 'Pages or article number', source: 'Source details'};

function fieldValue(value) {
  if (Array.isArray(value)) return value.join(', ') || 'Not extracted';
  return String(value || 'Not extracted');
}

function searchLabel(extraction) {
  const note = {
    insufficient_fields: 'Too little information to search by title.',
    unavailable: 'Crossref title search unavailable.',
    unconfirmed: 'No confirmed match from the title search.'
  }[extraction.search_status];
  if (note) return note + ' No DOI will be added.';
  if (extraction.search_status === 'candidate' && extraction.unverified_doi) {
    return 'Unverified DOI suggestion · ' + extraction.unverified_doi +
      ' · Check publication details before use.';
  }
  return 'Crossref title search · ' + extraction.search_status.replaceAll('_', ' ') +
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

function overlapsBarrier(spans, start, end) {
  return spans.some(([a, b]) => start === end ? a <= start && start <= b : start < b && end > a);
}

function applyDecisions(ref, data) {
  const box = ref.extraction.glassbox;
  if (!box) {
    ref.minor_corrections = [];
    ref.extractionFailed = true;
    return;
  }
  for (const op of box.operations) {
    if (!op.change) continue;
    const blocked = !isBrowser && ref.barriers?.length ?
      intersectsWordSpan(ref.barriers, wordProposal(ref, op)) :
      overlapsBarrier(ref.barriers || [], op.change.start, op.change.end);
    if (blocked) {
      op.manual_only = true;
      op.reason = 'This edit touches a protected Word range. Check it manually.';
      box.needs_review = box.needs_action = box.formatting_review = true;
    }
  }
  ref.findings = ref.findings.filter(finding => {
    const skipped = box.operations.some(op => ['skip', 'linked'].includes(op.action) && op.rule === finding.rule_id &&
      op.start === finding.start && op.end === finding.end);
    if (skipped) data.summary[finding.severity === 'error' ? 'errors' : 'warnings']--;
    return !skipped;
  });
  for (const op of box.operations) {
    if (!op.change || ref.findings.some(f => f.rule_id === op.rule && f.start === op.start)) continue;
    ref.findings.push({severity: 'warning', rule_id: op.rule, message: op.reason,
      start: op.start, end: op.end, color: 'yellow'});
    data.summary.warnings++;
  }
  // Rescan after one unique edit per paragraph so positions cannot drift.
  const ready = box.operations.find(op => !ref.protected && !op.manual_only && op.action === 'auto' && op.edit);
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
        source_ids: batch.map(ref => ref.source_id ?? null),
        links: batch.map(ref => ref.links ?? paragraphs[ref.paragraph_index]?.links ?? null),
        italics: batch.map(ref => {
          if (ref.italics) return ref.italics;
          const p = paragraphs[ref.paragraph_index];
          if (!p?.italics) return null;
          const start = Array.from(p.text.slice(0, p.text.length - p.text.trimStart().length)).length;
          return p.italics.slice(start, start + Array.from(ref.text).length);
        })}),
      signal: controller ? AbortSignal.any([controller.signal, AbortSignal.timeout(240000)]) : AbortSignal.timeout(240000)
    });
    const payload = await readReply(response);
    if (controller) document.getElementById('meter').value = offset + batch.length;
    if (!Array.isArray(payload.results) || payload.results.length !== batch.length ||
        payload.results.some(row => !row?.glassbox || !Array.isArray(row.glassbox.operations))) {
      throw new Error('Incomplete extraction. Rescan the references.');
    }
    batch.forEach((ref, index) => {
      const paragraph = paragraphs[ref.paragraph_index];
      if (paragraph?.links) ref.links = paragraph.links;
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
  flagRepeats(data.references);
  documentChecks(data, data.body);
  if (isBrowser) delete data.body;
}
