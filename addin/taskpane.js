const button = document.getElementById('scan');
const statusLine = document.getElementById('status');
const summary = document.getElementById('summary');
const results = document.getElementById('results');
const filter = document.getElementById('filter');
let lastScan = null;

async function jumpToReference(ref) {
  await Word.run(async context => {
    const paragraphs = context.document.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    const paragraph = paragraphs.items[ref.paragraph_index];
    if (!paragraph || paragraph.text.trim() !== ref.text) {
      throw new Error('The document changed since the scan. Scan again before navigating.');
    }
    paragraph.select();
    await context.sync();
  });
}

function render() {
  results.replaceChildren();
  if (!lastScan) return;
  let shown = 0;
  for (const ref of lastScan.references) {
    const errors = ref.findings.some(f => f.severity === 'error');
    const warnings = ref.findings.some(f => f.severity === 'warning');
    if ((filter.value === 'errors' && !errors) ||
        (filter.value === 'warnings' && !warnings) ||
        (filter.value === 'clear' && ref.findings.length)) continue;
    shown++;
    const item = document.createElement('li');
    const title = document.createElement('strong');
    const type = ref.reference_type === 'unknown' ? 'type needs review' : ref.reference_type;
    const suggested = ref.reference_type_source === 'ml' ? ' (ML suggestion)' : '';
    title.textContent = `Reference ${ref.reference_number} · ${type}${suggested}`;
    const jump = document.createElement('button');
    jump.className = 'jump'; jump.textContent = 'Go to reference';
    jump.addEventListener('click', async () => {
      try { await jumpToReference(ref); statusLine.textContent = `Showing reference ${ref.reference_number} in Word.`; }
      catch (error) { statusLine.textContent = error.message; }
    });
    const citation = document.createElement('p');
    citation.textContent = ref.text;
    item.append(title, jump, citation);
    if (!ref.findings.length) {
      const clear = document.createElement('p'); clear.textContent = 'No text-format findings.'; item.append(clear);
    }
    for (const finding of ref.findings) {
      const detail = document.createElement('p');
      detail.className = finding.severity;
      const affected = finding.start !== null && finding.end !== null
        ? ref.text.slice(finding.start, finding.end) : '';
      detail.textContent = `${finding.severity}: ${finding.message}${affected ? ` [${affected}]` : ''}${finding.suggestion ? ` — ${finding.suggestion}` : ''}`;
      item.append(detail);
    }
    results.append(item);
  }
  if (!shown) {
    const empty = document.createElement('p'); empty.textContent = 'No references match this filter.'; results.append(empty);
  }
}

filter.addEventListener('change', render);

Office.onReady(info => {
  if (info.host !== Office.HostType.Word) {
    statusLine.textContent = 'Open this add-in inside Microsoft Word.';
    return;
  }
  button.disabled = false;
  statusLine.textContent = 'Ready to scan the open document.';
});

button.addEventListener('click', async () => {
  button.disabled = true;
  lastScan = null;
  summary.textContent = '';
  results.replaceChildren();
  statusLine.textContent = 'Reading document…';
  try {
    const paragraphs = await Word.run(async context => {
      const collection = context.document.body.paragraphs;
      collection.load('items/text');
      await context.sync();
      const ranges = collection.items.map(p => {
        const range = p.getRange();
        range.load('text');
        const words = range.getTextRanges([' '], false);
        words.load('items/text');
        return {range, words};
      });
      await context.sync();
      ranges.forEach(({words}) => words.items.forEach(word => word.font.load('italic')));
      await context.sync();
      return collection.items.map((p, index) => {
        const text = p.text;
        const italics = new Array(text.length).fill(false);
        let offset = 0;
        for (const word of ranges[index].words.items) {
          const wordText = word.text || '';
          const position = text.indexOf(wordText, offset);
          if (position < 0) continue;
          for (let i = position; i < position + wordText.length; i++) italics[i] = word.font.italic === true;
          offset = position + wordText.length;
        }
        return {text, italics};
      });
    });
    statusLine.textContent = 'Checking references…';
    const response = await fetch(`${window.REFLINT_API_BASE || ''}/scan`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({paragraphs}), signal: AbortSignal.timeout(30000)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || `Scan failed (${response.status}).`);
    summary.innerHTML = `<div class="stat"><strong>${data.summary.references}</strong><span>References</span></div><div class="stat error-card"><strong>${data.summary.errors}</strong><span>Errors</span></div><div class="stat warning-card"><strong>${data.summary.warnings}</strong><span>Warnings</span></div>`;
    lastScan = data;
    render();
    const suggestions = data.summary.ml_suggestions || 0;
    statusLine.textContent = suggestions
      ? `Scan complete. ML suggested ${suggestions} reference type${suggestions === 1 ? '' : 's'} for review.`
      : 'Scan complete.';
  } catch (error) {
    statusLine.textContent = error instanceof TypeError ? 'Cannot reach the local RefLint server. Check that it is running.' : error.message;
  } finally { button.disabled = false; }
});
