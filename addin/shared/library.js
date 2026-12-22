// Imported data is supporting evidence. It never authorizes a Word edit.
let library = [];
const libraryInput = byId('library-file');
const libraryStatus = byId('library-status');

function showLibrary() {
  const view = byId('library-list');
  const needle = byId('library-query').value.trim().toLowerCase();
  view.replaceChildren();
  const matches = library.filter(r => r.text.toLowerCase().includes(needle));
  for (const item of matches.slice(0, 20)) {
    const line = element('li', item.text);
    line.append(control('Copy reference', async () => {
      try {
        await navigator.clipboard.writeText(item.text);
        copyNotice('Copied as plain text.');
      } catch { copyNotice('Select the reference and copy it manually.'); }
    }, 'link'));
    view.append(line);
  }
  libraryStatus.textContent = library.length ? 'Showing ' + Math.min(20, matches.length) + ' of ' +
    matches.length + ' matches · ' + library.length + ' imported' : '';
  byId('library-tools').hidden = !library.length;
}

function compareLibrary(host, ref) {
  const fields = ref.extraction?.fields;
  if (!library.length || !fields) return;
  const title = normalizeName(fields.title);
  const doi = String(fields.doi || '').toLowerCase();
  const matches = library.filter(record => (doi && record.doi.toLowerCase() === doi) ||
    (title && normalizeName(record.title) === title));
  if (!matches.length) return;
  const box = element('details');
  box.append(element('summary', 'Imported evidence (' + matches.length + ')'));
  for (const item of matches) box.append(element('p', item.text, 'finding'));
  host.append(box);
}

byId('library-query').oninput = showLibrary;
byId('clear-library').onclick = () => {
  library = [];
  showLibrary();
  if (lastScan) render();
};
byId('review-library')?.addEventListener('click', () => {
  if (textInput.value.trim() && !confirm('Replace pasted references with the imported library?')) return;
  switchMode(true);
  textInput.value = library.map(r => r.text).join('\n');
  byId('library').open = false;
  textInput.focus();
});
libraryInput.onchange = async () => {
  const file = libraryInput.files[0];
  if (!file) return;
  libraryInput.value = '';
  libraryInput.disabled = true;
  libraryStatus.textContent = 'Reading library…';
  try {
    const format = file.name.split('.').pop().toLowerCase();
    if (!['bib', 'ris', 'json'].includes(format) || !file.size || file.size > 1000000) {
      throw new Error('Choose a non-empty .bib, .ris or .json file up to 1 MB.');
    }
    const endpoint = new URL('/import', window.REFLINT_API_BASE || location.origin);
    if (!['localhost', '127.0.0.1', '[::1]'].includes(endpoint.hostname)) {
      throw new Error('Use the local RefLint server to import private libraries.');
    }
    const content = new TextDecoder('utf-8', {fatal: true}).decode(await file.arrayBuffer());
    const response = await fetch(endpoint, {method: 'POST', signal: AbortSignal.timeout(30000),
      headers: {'Content-Type': 'application/json'}, redirect: 'error', body: JSON.stringify({format, content})});
    const result = await readReply(response);
    if (!result.records?.length) throw new Error('The library contained no readable references.');
    library = result.records;
    byId('library-query').value = '';
    showLibrary();
    if (lastScan) render();
  } catch (e) {
    libraryStatus.textContent = (e instanceof TypeError ? 'Check UTF-8 encoding and the local service.' : e.message) +
      (library.length ? ' The previous library is still available.' : '');
  } finally { libraryInput.disabled = false; }
};
