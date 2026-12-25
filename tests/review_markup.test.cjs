const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {readFileSync} = require('node:fs');

test('Word reversal checks the entire batch before restoring original formatting and links', async () => {
  const office = {onReady: () => Promise.resolve()};
  const scope = vm.createContext({window: {Office: office}, Office: office, setTimeout() {},
    document: {getElementById: () => ({addEventListener() {}})}});
  for (const path of ['shared/client', 'shared/citations', 'word/review', 'word/taskpane']) {
    vm.runInContext(readFileSync('addin/' + path + '.js', 'utf8'), scope);
  }
  const refs = ['First', 'Second'].map((text, index) => ({
    text, reference_number: index + 1, paragraph_index: index
  }));
  const restored = [];
  const xml = ['italic + DOI 1', 'italic + DOI 2'];
  const items = refs.map((ref, index) => ({
    text: ref.text,
    getRange: () => ({
      getOoxml: () => ({value: xml[index]}),
      insertOoxml: (value, location) => restored.push([value, location])
    })
  }));
  const context = {document: {body: {paragraphs: {items, load() {}}}}, async sync() {}};
  scope.Word = {run: callback => callback(context), InsertLocation: {replace: 'Replace'}};
  scope.paragraphSignature = value => value;
  scope.refs = refs;
  vm.runInContext('lastScan = {references: refs}', scope);
  const plans = refs.map(ref => ({ref, original: 'original ' + ref.text}));
  await scope.readEditSnapshots(plans);
  xml[1] = 'changed DOI';
  await assert.rejects(scope.readEditSnapshots(plans, true), /changed/);
  assert.deepEqual(restored, []);
  xml[1] = 'italic + DOI 2';
  await scope.readEditSnapshots(plans, true);
  assert.deepEqual(restored, [['original Second', 'Replace'], ['original First', 'Replace']]);
  const original = {text: 'Chemical Engg. J.,  530,\u00a0doi', links: ['doi']};
  original.italics = Array.from(original.text, () => false);
  const changed = {...original, text: 'Chemical  Engg. J., 530, doi'};
  changed.italics = Array.from(changed.text, () => false);
  assert.equal(scope.sameRestoredReference(original, changed), true);
  changed.italics[0] = true;
  assert.equal(scope.sameRestoredReference(original, changed), false);
  changed.italics[0] = null;
  assert.equal(scope.sameRestoredReference(original, changed), false);
  assert.equal(scope.sameRestoredReference(original, changed, true), true);
  changed.italics[0] = true;
  assert.equal(scope.sameRestoredReference(original, changed, true), false);
  changed.italics[0] = false;
  changed.links = ['different'];
  assert.equal(scope.sameRestoredReference(original, changed), false);
  scope.safeWordContent = () => true;
  const fragments = [{proposal: {before: '530', after: '530, 173558'}, fragment: 'original'}];
  const range = {search: text => ({text, load() {}})};
  const targets = scope.reverseRanges({fragments}, {text: 'Journal, 530,  173558, doi'}, range);
  assert.equal(targets[0].matches.text, '530,  173558');
  assert.equal(scope.reverseRanges({fragments}, {text: '530, 173558, 530, 173558'}, range), null);
});

test('Word readback tolerates extra run spacing but rejects wrong text, links or italics', () => {
  const office = {onReady: () => Promise.resolve()};
  const scope = vm.createContext({window: {Office: office}, Office: office, setTimeout() {},
    document: {getElementById: () => ({addEventListener() {}})}});
  for (const path of ['shared/client', 'shared/citations', 'word/taskpane']) {
    vm.runInContext(readFileSync('addin/' + path + '.js', 'utf8'), scope);
  }
  const ref = {reference_number: 1, paragraph_index: 9, links: ['https://doi.org/10.1007/example']};
  const parts = [{text: 'Nano-Micro Lett.', italic: true}, {text: ', 17, 279', italic: false}];
  const text = 'Nano-Micro Lett.,  17,\u00a0279';
  const actual = {...ref, text, italics: Array.from(text, (_, i) => i < 16)};
  scope.current = actual;
  vm.runInContext('lastScan = {references: [current]}', scope);
  const verify = () => scope.checkWordResult({ref, parts, proposals: []});
  assert.equal(verify(), true);
  actual.text = text.replace('279', '278');
  assert.equal(verify(), false);
  actual.text = text;
  actual.links = ['https://doi.org/10.1007/other'];
  assert.equal(verify(), false);
  actual.links = ref.links;
  actual.italics[2] = null;
  assert.equal(verify(), false);
  actual.italics[2] = false;
  assert.equal(verify(), false);
});

test('Word title separator edits use the preceding word and preserve journal formatting', () => {
  const office = {onReady: () => Promise.resolve()};
  const scope = vm.createContext({window: {Office: office}, Office: office, setTimeout() {},
    document: {getElementById: () => ({addEventListener() {}})}});
  vm.runInContext(readFileSync('addin/shared/client.js', 'utf8'), scope);
  vm.runInContext(readFileSync('addin/shared/citations.js', 'utf8'), scope);
  vm.runInContext(readFileSync('addin/word/taskpane.js', 'utf8'), scope);
  const text = 'R. Robin. 2016. Fatigue life prediction under internal pressure cycling loading. Indian J. Sci. &Tech., 9(33).';
  const start = text.indexOf('loading.') + 'loading'.length;
  const proposal = scope.wordProposal({text, paragraph_index: 5}, {
    rule: 'TITLE_SEPARATOR', original: '. ', change: {start, end: start + 2, replacement: ', '}});
  assert.equal(proposal.before, 'loading.');
  assert.equal(proposal.after, 'loading,');
  assert.equal(proposal.anchor_start, text.indexOf('loading.'));
  const matches = [{text: 'loading.', getOoxml: () => ({value: '<word/>'})}];
  scope.wordBarriers = () => [];
  scope.wordLinks = () => [];
  const entry = {proposal, whole: {value: '<word/>'}, matches: {items: matches}};
  scope.locateWordEdit(entry);
  assert.equal(entry.target, matches[0]);
  const repeated = {...proposal, reference_text: 'loading. ' + text,
    anchor_start: 'loading. '.length + proposal.anchor_start};
  const copies = [{text: 'loading.', getOoxml: () => ({value: '<word/>'})},
    {text: 'loading.', getOoxml: () => ({value: '<word/>'})}];
  const repeatedEntry = {proposal: repeated, whole: {value: '<word/>'}, matches: {items: copies}};
  scope.locateWordEdit(repeatedEntry);
  assert.equal(repeatedEntry.target, copies[1]);
  assert.throws(() => scope.locateWordEdit({proposal: repeated, whole: {value: '<word/>'},
    matches: {items: [copies[0]]}}), /found several possible locations|could not find/);
  assert.deepEqual(Array.from(scope.referencePositions(
    ['Title', 'References', 'First reference', '', {text: 'Second reference'}], 2)), [2, 4]);
});

test('verification gaps remain pending and document risks take priority', () => {
  const ui = vm.createContext({document: {getElementById: () => ({dataset: {}, addEventListener() {}})}});
  vm.runInContext(readFileSync('addin/shared/client.js', 'utf8'), ui);
  const box = {review_route: 'verify-only', operations: [], needs_review: true, needs_action: true};
  const ref = {extraction: {glassbox: box}, findings: []};
  assert.equal(ui.matchesFilter(ref, 'manual'), true);
  assert.equal(ui.matchesFilter(ref, 'verify-only'), true);
  assert.equal(ui.matchesFilter(ref, 'editorial'), false);
  assert.equal(ui.matchesFilter(ref, 'clear'), false);
  for (const key of ['repeat', 'similar', 'citationIssue', 'protected', 'extractionFailed']) {
    assert.equal(ui.reviewRoute({...ref, [key]: true}), 'editorial');
  }
  box.operations.push({manual_only: true});
  assert.equal(ui.reviewRoute(ref), 'editorial');
  box.operations = [];
  delete box.review_route;
  assert.equal(ui.reviewRoute(ref), 'editorial');
  box.needs_review = false;
  assert.equal(ui.reviewRoute(ref), null);
});

test('DOI filters separate retry, missing records and conflicts in both editors', () => {
  const ui = vm.createContext({document: {getElementById: () => ({dataset: {}, addEventListener() {}})}});
  vm.runInContext(readFileSync('addin/shared/client.js', 'utf8'), ui);
  for (const state of ['retry', 'not_found', 'conflict', 'uncertain']) {
    const ref = {extraction: {glassbox: {doi_check: state, needs_review: true}}};
    assert.equal(ui.matchesFilter(ref, 'doi-' + state), true);
    assert.equal(ui.matchesFilter(ref, 'doi-conflict'), state === 'conflict');
    assert.equal(ui.matchesFilter(ref, 'manual'), true);
  }
});

test('scan reads italics only within References and preserves Word paragraph indexes', async () => {
  const texts = ['Manuscript title', 'Main text', 'IV. References (2)', 'A. Rao.', '', 'B. Das.', 'Appendix', 'Supplement text'];
  const formattingReads = [];
  let syncs = 0;
  const items = texts.map((text, index) => ({
    text,
    getRange() {
      formattingReads.push(index);
      return {getTextRanges: () => ({
        load(options) { assert.equal(options.font.italic, true); },
        items: [{text, font: {italic: index === 3}}]
      })};
    }
  }));
  const context = {
    document: {body: {paragraphs: {items, load() {}}}},
    async sync() { syncs++; }
  };
  const elements = new Map();
  const office = {onReady: () => Promise.resolve()};
  const scope = vm.createContext({
    window: {Office: office},
    Office: office,
    setTimeout() {},
    document: {getElementById(id) {
      if (!elements.has(id)) elements.set(id, {addEventListener() {}});
      return elements.get(id);
    }}
  });
  vm.runInContext(readFileSync('addin/shared/client.js', 'utf8'), scope);
  vm.runInContext(readFileSync('addin/shared/citations.js', 'utf8'), scope);
  vm.runInContext(readFileSync('addin/word/taskpane.js', 'utf8'), scope);
  const payload = await scope.readReferences(context);
  assert.deepEqual(formattingReads, [3, 5]);
  assert.equal(syncs, 2);
  assert.deepEqual(Array.from(payload, item => item.text ?? item),
                   ['', '', texts[2], texts[3], '', texts[5]]);
  assert(payload[3].italics.every(Boolean));
  assert(payload[5].italics.every(value => value === false));
  const targeted = await scope.readReferences(context, new Set([5]));
  assert.deepEqual(formattingReads, [3, 5, 5]);
  assert.equal(targeted[3], 'A. Rao.');
  const makeRun = (textContent, italic) => ({
    getElementsByTagNameNS(ns, name) {
      if (name === 't') return [{textContent}];
      if (name === 'i' && italic) return [{getAttributeNS: () => '1'}];
      return [];
    }
  });
  const runs = [makeRun('Road safety, ', false), makeRun('IEEE Access', true)];
  const paragraph = {getElementsByTagNameNS: (ns, name) => name === 'r' ? runs : []};
  scope.DOMParser = class {
    parseFromString() {
      return {
        getElementsByTagName: () => [],
        getElementsByTagNameNS: (ns, name) => name === 'body' ?
          [{getElementsByTagNameNS: () => [paragraph]}] : []
      };
    }
  };
  const fast = scope.directItalics('<xml/>', 'Road safety, IEEE Access');
  assert.deepEqual(Array.from(fast), [...Array(13).fill(false), ...Array(11).fill(true)]);
  assert.equal(scope.directItalics('<xml/>', 'Changed text'), null);
  assert.equal(targeted[5].text, 'B. Das.');
  assert.equal(scope.matchesFilter({findings: [{severity: 'warning'}]}, 'extraction'), false);
  assert.equal(scope.matchesFilter({extraction: {review: ['Check title']}}, 'extraction'), true);
  assert.equal(scope.matchesFilter({extraction: {review: []}}, 'extraction'), false);
  const glassbox = {needs_review: true, formatting_review: false, verification: ['Check pages'],
    operations: [{rule: 'DOI_LOOKUP', action: 'skip', start: null, end: null},
      {rule: 'YEAR_PUNCTUATION', action: 'auto', edit: {before: '2024,', after: '2024.'}}]};
  const planned = {text: 'A. Rao. 2024, Title', paragraph_index: 5, reference_number: 2,
    extraction: {glassbox}, findings: [{rule_id: 'DOI_LOOKUP', severity: 'warning', start: null, end: null}]};
  const report = {summary: {warnings: 1}};
  scope.applyDecisions(planned, report);
  assert.equal(report.summary.warnings, 0);
  assert.equal(planned.findings.length, 0);
  assert.equal(planned.minor_corrections[0].reference_text, planned.text);
  assert.equal(planned.minor_corrections[0].after, '2024.');
  assert.equal(scope.matchesFilter(planned, 'manual'), true);
  assert.equal(scope.matchesFilter(planned, 'formatting'), false);
  const previewOnly = {extraction: {glassbox: {needs_action: true, needs_review: false}}};
  assert.equal(scope.matchesFilter(previewOnly, 'action'), true);
  assert.equal(scope.matchesFilter(previewOnly, 'manual'), false);
  assert.equal(scope.matchesFilter(planned, 'verification'), true);
  glassbox.operations[1].action = 'review';
  scope.applyDecisions(planned, report);
  assert.equal(planned.minor_corrections.length, 0);
  planned.findings = [{rule_id: 'REFERENCE_REVIEW', severity: 'warning', start: null, end: null}];
  report.summary.warnings = 1;
  glassbox.operations = [{rule: 'REFERENCE_REVIEW', action: 'linked', start: null, end: null}];
  scope.applyDecisions(planned, report);
  assert.equal(planned.findings.length, 0);
  assert.equal(scope.matchesFilter(planned, 'manual'), true);
  assert.equal(scope.matchesFilter(planned, 'verification'), true);
  const checks = [{field: 'authors', value: ['Lee', 'Rao']},
                  {field: 'issue', value: null, crossref: '3'}];
  const ref = {extraction: {review_fields: checks}};
  assert.equal(scope.matchesFilter(ref, 'field-authors'), true);
  assert.equal(scope.matchesFilter(ref, 'field-pages'), false);
  assert.equal(scope.matchesFilter({}, 'field-issue'), false);
  const create = () => ({children: [], append(item) { this.children.push(item); }});
  scope.document.createElement = create;
  const details = create();
  scope.renderFieldChecks(details, checks, 'field-issue');
  assert.equal(details.children.length, 1);
  assert.equal(details.children[0].children[0].textContent, 'Issue');
  assert.match(details.children[0].children[1], /Not extracted/);
  assert.match(details.children[0].children[2], /Crossref.*3/);
  assert.match(scope.searchLabel({search_status: 'candidate', unverified_doi: '10.1234/x'}),
               /Unverified DOI suggestion.*10\.1234\/x/);
  assert.doesNotMatch(scope.searchLabel({search_status: 'ambiguous'}), /suggestion/);
  for (const search_status of ['unconfirmed', 'unavailable', 'insufficient_fields']) {
    assert.match(scope.searchLabel({search_status}), /No DOI will be added/);
  }
  const selected = [];
  const live = ['A citation (Rao, 2024)', 'References', 'A. Rao. 2024. Road safety.']
    .map((text, index) => ({text, select() { selected.push(index); }}));
  scope.Word = {run: async callback => callback({
    document: {body: {paragraphs: {items: live, load() {}}}}, async sync() {}
  })};
  scope.verifiedParagraph = (items, ref) => items[ref.paragraph_index];
  vm.runInContext(`lastScan = {body: ["A citation (Rao, 2024)"], references: [
    {text: "A. Rao. 2024. Road safety.", paragraph_index: 2}]};`, scope);
  const currentRef = vm.runInContext('lastScan.references[0]', scope);
  await scope.locateCitation({paragraph: 0});
  await scope.returnToReference(currentRef);
  await scope.locateCitation({paragraph: 0});
  await scope.returnToReference(currentRef);
  assert.deepEqual(selected, [0, 2, 0, 2]);
});

test('Word confirms regular, italic and mixed journal runs without guessing missing formatting', async () => {
  const office = {onReady: () => Promise.resolve()};
  const scope = vm.createContext({window: {Office: office}, Office: office, setTimeout() {},
    document: {getElementById: () => ({addEventListener() {}})}});
  for (const path of ['shared/client', 'shared/citations', 'word/review', 'word/taskpane']) {
    vm.runInContext(readFileSync('addin/' + path + '.js', 'utf8'), scope);
  }
  const journal = 'Chemical Engg. J.';
  const text = 'Title, ' + journal + ', 530';
  const start = text.indexOf(journal);
  const row = {layout: {kind: 'journal', spans: {journal: [start, start + journal.length]}},
    glassbox: {verification: ['Check unreadable italics in Word']}};
  const ref = {text, paragraph_index: 0, italics: Array(text.length).fill(null)};
  const match = {text: journal, font: {italic: null}};
  const words = ['Chemical', 'Engg.', 'J.'].map(text => ({text, font: {italic: true}}));
  match.getTextRanges = () => ({items: words, load() {}});
  const matches = {items: [match], load() {}};
  const paragraph = {text, getRange: () => ({search: () => matches})};
  const context = {document: {body: {paragraphs: {items: [paragraph], load() {}}}}, async sync() {}};
  scope.Word = {run: callback => callback(context)};
  const read = async () => Array.from(await scope.confirmWordFormatting([ref], [row]));
  for (const italic of [true, false]) {
    ref.italics.fill(null);
    match.font.italic = italic;
    assert.deepEqual(await read(), [0]);
    assert.equal(ref.italics[start], italic);
    assert.equal(ref.italics[start - 1], null);
  }
  ref.italics.fill(null);
  match.font.italic = null;
  words[1].font.italic = false;
  assert.deepEqual(await read(), [0]);
  assert.equal(ref.italics[start], true);
  assert.equal(ref.italics[start + 9], false);
  ref.italics.fill(null);
  words[1].font.italic = null;
  assert.deepEqual(await read(), []);
  words[1].font.italic = true;
  ref.italics[start] = false;
  assert.deepEqual(await read(), []);
  ref.italics.fill(null);
  matches.items.push(match);
  assert.deepEqual(await read(), []);
  assert.equal(scope.wordItalicEvidence('A A B', [{text: 'A', font: {italic: true}},
    {text: 'B', font: {italic: false}}]), null);
});

test('the pane switches engines between scans and keeps Crossref opt-in', async () => {
  const requests = [];
  const office = {onReady: () => Promise.resolve()};
  const elements = new Map();
  const scope = vm.createContext({
    window: {Office: office}, Office: office, setTimeout() {}, AbortSignal,
    document: {getElementById(id) {
      if (!elements.has(id)) elements.set(id, {classList: {toggle() {}},
        addEventListener(event, handler) {this[event] = handler;}});
      return elements.get(id);
    }},
    async fetch(path, options) {
      assert.equal(path, '/extract');
      requests.push(JSON.parse(options.body));
      return {ok: true, headers: {get: () => 'application/json'},
        json: async () => ({results: [{review: ['Check names'],
          glassbox: {operations: [], verification: ['Check names']}}]})};
    }
  });
  vm.runInContext(readFileSync('addin/shared/client.js', 'utf8'), scope);
  vm.runInContext(readFileSync('addin/shared/citations.js', 'utf8'), scope);
  vm.runInContext(readFileSync('addin/word/taskpane.js', 'utf8'), scope);
  const select = elements.get('engine');
  select.options = [{textContent: 'Selected model'}];
  select.selectedIndex = 0;
  for (const model of ['deep', 'crf']) {
    select.value = model;
    select.change();
    assert.equal(elements.get('online').checked, false);
    assert.equal(elements.get('mode').textContent, 'Crossref off');
    if (model === 'deep') {
      elements.get('online').checked = true;
      elements.get('online').change();
      assert.equal(elements.get('mode').textContent, 'Crossref on');
    }
    const data = {references: [{text: 'reference', findings: []}], summary: {warnings: 0}};
    await scope.extractReferences(data);
    assert.equal(data.summary.warnings, 1);
    assert.equal(scope.matchesFilter(data.references[0], 'extraction'), true);
  }
  assert.deepEqual(requests.map(r => [r.engine, r.online]), [['deep', true], ['crf', false]]);
});

test('review markup has one owner, preserves editor annotations and clears tracked highlights', async () => {
  const settings = new Map();
  const bookmarks = new Map();
  const comments = [];
  const editorComment = {content: 'Editor note', replies: {items: []}};
  comments.push(editorComment);
  const range = (text, highlightColor = null) => ({
    text,
    load() {},
    font: {highlightColor, load() {}},
    insertBookmark(name) { bookmarks.set(name, this); }
  });
  const doi = range('https://doi.org/10.1234/example');
  const journal = range('Example Journal', '#00FF00');
  const body = range(`A title, ${journal.text}, ${doi.text}`);
  body.search = text => ({load() {}, items: [doi, journal].filter(r => r.text === text)});
  const context = {
    sync: async () => {},
    document: {
      body: {
        paragraphs: {load() {}, items: [{text: body.text, getRange: () => body}]}
      },
      getBookmarkRangeOrNullObject: name => bookmarks.get(name) ?? {isNullObject: true},
      deleteBookmark: name => bookmarks.delete(name)
    }
  };
  const scope = vm.createContext({
    crypto: require('node:crypto').webcrypto,
    Word: {run: callback => callback(context)},
    Office: {AsyncResultStatus: {Succeeded: 'succeeded'}, context: {document: {settings: {
      get: key => settings.get(key),
      set: (key, value) => settings.set(key, value),
      saveAsync: (_, callback) => callback({status: 'succeeded'})
    }}}}
  });
  vm.runInContext(readFileSync('addin/word/review.js', 'utf8'), scope);
  const finding = (rule, text) => ({
    rule_id: rule, start: body.text.indexOf(text), end: body.text.indexOf(text) + text.length,
    severity: 'error', message: rule
  });
  const refs = [{paragraph_index: 0, reference_number: 1, text: body.text, findings: [
    finding('DOI_MALFORMED', doi.text), finding('DOI_TITLE_MISMATCH', doi.text),
    finding('JOURNAL_ITALICS', journal.text)
  ]}];
  const result = await scope.applyReviewMarkup(refs);
  assert.equal(result.highlights, 1);
  assert.equal(doi.font.highlightColor, '#FF0000');
  assert.equal(journal.font.highlightColor, '#00FF00');
  await assert.rejects(scope.applyReviewMarkup(refs), /existing RefLint markup/);
  assert.equal(comments.length, 1);
  assert.equal(await scope.clearReviewMarkup(), 0);
  assert.equal(doi.font.highlightColor, null);
  assert.equal(journal.font.highlightColor, '#00FF00');
  assert.deepEqual(comments, [editorComment]);
  assert.equal(bookmarks.size, 0);

  await scope.applyReviewMarkup(refs);
  doi.font.highlightColor = '#FF00FF';
  assert.equal(await scope.clearReviewMarkup(), 1);
  assert.equal(doi.font.highlightColor, '#FF00FF');
  assert.equal(comments.length, 1);
  await assert.rejects(scope.applyReviewMarkup([{...refs[0], text: 'old scan'}]), /Rescan/);
});

test('markup anchors punctuation and locates a repeated finding by its scanned offset', () => {
  const scope = vm.createContext({});
  vm.runInContext(readFileSync('addin/word/review.js', 'utf8'), scope);
  const text = 'Alpha Beta Beta';
  const missing = {start: 5, end: 5, severity: 'error'};
  const ambiguous = {start: 6, end: 10, severity: 'error'};
  const noLocation = {start: null, end: null, severity: 'warning'};
  const planned = scope.planHighlights({text, findings: [missing, ambiguous, noLocation]});
  assert.equal(planned.length, 2);
  assert.equal(planned[0].text, 'Alpha');
  assert.equal(planned[1].text, 'Beta');
  const matches = [{text: 'Beta'}, {text: 'Beta'}];
  assert.equal(scope.matchingHighlightRange({text}, planned[1], matches), matches[0]);
  assert.equal(scope.matchingHighlightRange({text}, {...planned[1], start: 11}, matches), matches[1]);
  assert.equal(scope.matchingHighlightRange({text}, planned[1], matches.slice(0, 1)), null);
  assert.match(noLocation.markupStatus, /sidebar/);
});
