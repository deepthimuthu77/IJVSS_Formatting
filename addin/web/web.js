let pasteMode = false;
let files = [];
let reports = [];
let running;
const picker = byId('document');
const upload = byId('files');
const textInput = byId('text');
const exportStatus = byId('export-status');
const scanSettings = byId('setup');

function switchMode(paste) {
  pasteMode = paste;
  byId('check-body').disabled = paste;
  byId('upload').hidden = paste;
  byId('paste').hidden = !paste;
  byId('files-tab').setAttribute('aria-pressed', String(!paste));
  byId('paste-tab').setAttribute('aria-pressed', String(paste));
  statusLine.textContent = '';
}

function setFiles(incoming) {
  if (incoming.some(file => !/\.docx$/i.test(file.name) || !file.size || file.size > 20 * 1024 * 1024)) {
    statusLine.textContent = 'Choose non-empty .docx files up to 20 MB each.';
    statusLine.focus();
    return;
  }
  files = incoming;
  statusLine.textContent = '';
  byId('drop-label').textContent = files.length ? files.length + ' selected' : 'Drop Word files here';
  byId('choose').textContent = files.length ? 'Change files' : 'Choose files';
  byId('filenames').replaceChildren(...files.map((file, index) => {
    const li = element('li', file.name, 'row');
    const remove = control('Remove', () => {
      setFiles(files.filter(item => item !== file));
      byId('choose').focus();
    }, 'link');
    remove.setAttribute('aria-label', 'Remove file ' + (index + 1) + ', ' + file.name);
    li.append(remove);
    return li;
  }));
}

byId('help').onclick = () => byId('guide').showModal();
byId('files-tab').onclick = () => switchMode(false);
byId('paste-tab').onclick = () => switchMode(true);
byId('choose').onclick = () => upload.click();
upload.onchange = () => { if (upload.files.length) setFiles([...upload.files]); upload.value = ''; };
const drop = byId('drop');
drop.ondragover = event => { event.preventDefault(); drop.classList.add('over'); };
drop.ondragleave = () => drop.classList.remove('over');
drop.ondrop = event => {
  event.preventDefault();
  drop.classList.remove('over');
  setFiles([...event.dataTransfer.files]);
};
byId('example').onclick = () => {
  if (textInput.value.trim() && !confirm('Replace the pasted text with example references?')) return;
  switchMode(true);
  textInput.value = [
    'A. Rao. 2024, Road safety in cities, Transport Dynamics, 15, 12–23',
    'M. Lin and B. Roy. 2022. Lightweight vehicle frames, IEEE Access, 8(2), 004512.',
    'F. Costa. 2023. Adaptive vehicle control, Journal of Transport, 21, 37–48.',
    'S. Roy. 2021. Wind tunnel testing, Proc. AeroTech Congress, Brighton, UK.',
    'N. Das. 2020. Advances in braking, IEEE Access, 7, 95–84.'
  ].join('\n');
  textInput.focus();
};
function updateMode() {
  byId('engine-hint').textContent = {
    local: 'Runs on this computer. No additional setup needed.',
    crf: 'Uses less memory. Start the local GROBID CRF service before scanning.',
    deep: 'Uses more memory. Start the local GROBID deep learning service before scanning.'
  }[engine.value];
  byId('privacy-note').textContent = online.checked
    ? (searchTitles.checked ? 'Printed DOIs and eligible titles' : 'Printed DOIs') +
      ' go to Crossref. Results are cached locally.'
    : 'Offline by default. Online checks send selected details to Crossref and cache results locally.';
}
searchTitles.addEventListener('change', updateMode);
engine.addEventListener('change', updateMode);
online.addEventListener('change', updateMode);
online.checked = searchTitles.checked = false;

function selectDocument() {
  lastScan = reports[picker.selectedIndex];
  byId('inspect-copy').hidden = !lastScan.rescan;
  exportStatus.textContent = '';
  byId('info').textContent = lastScan.name + ' · ' + lastScan.references.length + ' references · ' +
    lastScan.engine + (lastScan.file ? '' : ' · Text only');
  byId('download').textContent = lastScan.file ? 'Download Word copy' : 'Download text';
  resetView();
  renderSummary();
  render();
}
picker.onchange = selectDocument;

function selectedOps(ref) {
  return ref.extraction.glassbox.operations.filter(op => op.selected);
}

function updateSelection() {
  for (const row of results.querySelectorAll('button')) {
    const ref = lastScan.references[Number(row.id.slice(4)) - 1];
    if (ref && selectedOps(ref).length) row.dataset.selected = 'true';
    else delete row.dataset.selected;
  }
  const count = lastScan.references.reduce((sum, ref) => sum + selectedOps(ref).length, 0);
  byId('selected').textContent = count + (count === 1 ? ' change selected' : ' changes selected');
  byId('reset-selection').disabled = !count;
  byId('select-minor').disabled = !lastScan.references.some(ref =>
    available(ref).some(op => op.action === 'auto'));
  exportStatus.textContent = '';
}

function bulk(select) {
  remember();
  clearFeedback();
  for (const ref of lastScan.references) {
    for (const op of editable(ref)) {
      if (!select || op.action === 'auto') {
        op.selected = select;
        picks.delete(op);
      }
    }
  }
  updateSelection();
  render();
  byId('review-heading').focus();
}
byId('select-minor').onclick = () => bulk(true);
byId('reset-selection').onclick = () => bulk(false);

byId('restart').onclick = () => {
  if (reports.some(data => data.references.some(ref => ref.done || ref.preference || ref.rationale || selectedOps(ref).length || available(ref).some(op => picks.has(op)))) &&
      !confirm('Leave this review? All document selections and review progress will be cleared.')) return;
  setTable(false);
  clearFeedback();
  reports = [];
  lastScan = null;
  visible = [];
  picker.replaceChildren();
  results.replaceChildren();
  byId('detail').replaceChildren();
  byId('session').hidden = byId('review-tools').hidden = true;
  document.body.classList.remove('reviewing');
  statusLine.textContent = '';
  scanSettings.hidden = false;
  button.focus();
};

byId('cancel').onclick = () => running?.abort();

async function readInput(file, signal, pasted = textInput.value) {
  const lines = file ? [] : pasted.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
  if (!file && /^references\s*[:.]?$/i.test(lines[0])) lines.shift();
  const response = await fetch(file ? '/document' : '/scan', {
    method: 'POST', signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(60000)]) : AbortSignal.timeout(60000),
    headers: {'Content-Type': file ? 'application/octet-stream' : 'application/json',
      ...(file && byId('check-body').checked ? {'Check-Citations': 'yes'} : {})},
    body: file || JSON.stringify({paragraphs: ['References', ...lines]})
  });
  const data = await readReply(response);
  if (!Array.isArray(data.references) || !data.references.length) throw new Error('No references returned. Check the References heading.');
  return data;
}

button.onclick = async () => {
  if (running) return;
  if (pasteMode ? !textInput.value.trim() : !files.length) {
    statusLine.textContent = pasteMode ? 'Paste references first, one per line.' : 'Choose a Word file or switch to Paste text.';
    (pasteMode ? textInput : byId('choose')).focus();
    return;
  }
  const inputs = pasteMode ? [null] : files;
  running = new AbortController();
  reports = [];
  picker.replaceChildren();
  const failures = [];
  scanSettings.hidden = true;
  byId('progress').hidden = false;
  byId('cancel').focus();
  try {
    for (const file of inputs) {
      const name = file?.name || 'Pasted references';
      byId('meter').removeAttribute('value');
      statusLine.textContent = 'Reading ' + name + '…';
      try {
        const data = await readInput(file, running.signal);
        byId('meter').max = data.references.length;
        await extractReferences(data, [], running);
        if (data.references.some(ref => !ref.extraction?.glassbox)) throw new Error('Incomplete review. Scan again.');
        reports.push({...data, file, name});
        picker.add(new Option(name, String(reports.length - 1)));
      } catch (error) {
        if (running.signal.aborted) throw error;
        const message = error.name === 'TimeoutError' ? 'Scan timed out. Check the service or retry with the local parser.' :
          error instanceof TypeError ? 'Cannot reach RefLint. Check the local server.' : error.message;
        failures.push(name + ' — ' + message);
      }
    }
    statusLine.textContent = failures.join(' ');
    if (reports.length) {
      byId('document-picker').hidden = reports.length < 2;
      byId('session').hidden = false;
      selectDocument();
      byId('review-heading').focus();
    } else {
      scanSettings.hidden = false;
      statusLine.focus();
    }
  } catch (error) {
    reports = [];
    scanSettings.hidden = false;
    statusLine.textContent = running.signal.aborted ? 'Scan cancelled. No files were changed.' : error.message;
    button.focus();
  } finally {
    running = null;
    byId('progress').hidden = true;
    document.dispatchEvent(new Event('reflint-scan-end'));
  }
};

function save(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = element('a');
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

function stem(data) {
  return data.file ? data.name.replace(/\.docx$/i, '') : 'References';
}

byId('report').onclick = () => {
  const data = {document: lastScan.name, engine: lastScan.engine, online: online.checked,
    latestExport: lastScan.exportReport, citations: lastScan.citationReport,
    searchTitles: searchTitles.checked, references: lastScan.references.map(ref => ({
      number: ref.reference_number, text: ref.text, reviewed: Boolean(ref.done),
      reviewRoute: reviewRoute(ref),
      citations: ref.citations, citationIssue: ref.citationIssue, similar: ref.similar,
      preference: ref.preference, rationale: ref.rationale, protected: ref.protected, repeat: ref.repeat, extraction: ref.extraction
    }))};
  save(new Blob([JSON.stringify(data, (k, v) => k === 'receipt' ? undefined : v, 2)],
    {type: 'application/json'}), stem(lastScan) + '-report.json');
  exportStatus.textContent = 'JSON report prepared with original text, checks and selected changes.';
};

byId('inspect-copy').onclick = () => {
  const next = lastScan.rescan;
  let index = reports.indexOf(next);
  if (index < 0) {
    index = reports.push(next) - 1;
    picker.add(new Option(next.name, String(index)));
  }
  picker.selectedIndex = index;
  byId('document-picker').hidden = false;
  selectDocument();
  byId('review-heading').focus();
};

function matchesSelection(original, actual) {
  const parts = transformed(original);
  if (actual.text !== parts.map(p => p.text).join('').trim()) return false;
  if (!original.italics) return true;
  if (original.paragraph_index !== actual.paragraph_index) return false;
  const flags = parts.flatMap(p => Array.from(p.text, () => Boolean(p.italic)));
  if (!actual.italics || actual.italics.length !== flags.length ||
      flags.some((italic, i) => actual.italics[i] !== italic)) return false;
  const links = [...original.links];
  for (const {change} of selectedOps(original)) {
    if (change.previous_url) links[links.indexOf(change.previous_url)] = change.url;
    else if (change.url) links.push(change.url);
  }
  return links.length === actual.links?.length && links.every((url, i) => actual.links[i] === url);
}

async function verifyCopy(data, file, name, text, onValidated) {
  const copy = await readInput(file, undefined, text);
  if (copy.references.length !== data.references.length || copy.references.some((ref, index) =>
    !matchesSelection(data.references[index], ref))) {
    throw new Error('The copy does not match the selected changes. Check the original.');
  }
  onValidated();
  await extractReferences(copy);
  const applied = data.references.flatMap(ref => selectedOps(ref).map(op =>
    ({reference: ref.reference_number, rule: op.rule, original: op.original, change: op.change,
      source: op.source, confidence: op.confidence})));
  const remaining = copy.references.filter(ref => matchesFilter(ref, 'action') ||
    matchesFilter(ref, 'changes')).map(ref => ({reference: ref.reference_number,
      text: ref.text, repeat: ref.repeat, checks: ref.extraction.glassbox}));
  data.rescan = {...copy, name, file};
  data.exportReport = {name, applied, remaining};
  byId('inspect-copy').hidden = false;
  exportStatus.textContent = applied.length + (applied.length === 1 ? ' edit applied.' : ' edits applied.') +
    ' Rescanned ' + copy.references.length + (copy.references.length === 1 ? ' reference.' : ' references.') +
    ' References with remaining checks or suggestions · ' + remaining.length + '. The original is unchanged.';
}

byId('download').onclick = async () => {
  const data = lastScan;
  const controls = [byId('session'), byId('review-tools')];
  controls.forEach(node => { node.inert = true; });
  const previousStatus = statusLine.textContent;
  statusLine.textContent = 'Preparing a separate copy…';
  let prepared = false;
  try {
    let text, file;
    const name = stem(data) + (data.file ? '-reviewed.docx' : '-reviewed.txt');
    if (!data.file) {
      text = data.references.map(ref => transformed(ref).map(p => p.text).join('')).join('\r\n');
    } else {
      const choices = data.references.filter(ref => selectedOps(ref).length).map(ref => ({
        index: ref.paragraph_index, text: ref.text,
        items: selectedOps(ref).map(({rule, start, end, change, receipt}) =>
          ({rule, start, end, change, receipt}))
      }));
      const selection = new Blob([JSON.stringify(choices)]);
      const response = await fetch('/export', {method: 'POST', signal: AbortSignal.timeout(60000), body: new Blob([selection, data.file]),
        headers: {'Selection-Bytes': String(selection.size), 'Content-Type': 'application/octet-stream'}});
      if (!response.ok) await readReply(response);
      if (!response.headers.get('Content-Type')?.startsWith('application/vnd.openxmlformats-officedocument.wordprocessingml.document')) {
        throw new Error('The server did not return a Word file. Retry the download.');
      }
      file = new File([await response.blob()], name, {type: data.file.type});
    }
    statusLine.textContent = 'Checking the copy against your selections…';
    await verifyCopy(data, file, name, text, () => {
      save(file || new Blob([text], {type: 'text/plain;charset=utf-8'}), name);
      prepared = true;
      data.rescan = data.exportReport = null;
      byId('inspect-copy').hidden = true;
      statusLine.textContent = 'Rescanning the copy with the selected settings…';
    });
  } catch (error) {
    exportStatus.textContent = (prepared ? 'Copy prepared. Rescan failed. ' : 'Download failed. ') + error.message;
  }
  finally {
    controls.forEach(node => { node.inert = false; });
    byId('download').focus();
    statusLine.textContent = previousStatus;
    document.dispatchEvent(new Event('reflint-export-end'));
  }
};
