const assert = require('node:assert/strict');
const test = require('node:test');
const vm = require('node:vm');
const {readFileSync} = require('node:fs');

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
    assert.equal(elements.get('mode').textContent, 'Offline');
    if (model === 'deep') {
      elements.get('online').checked = true;
      elements.get('online').change();
      assert.equal(elements.get('mode').textContent, 'Crossref');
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

test('markup anchors missing punctuation and explains findings that cannot be located', () => {
  const scope = vm.createContext({});
  vm.runInContext(readFileSync('addin/word/review.js', 'utf8'), scope);
  const text = 'Alpha Beta Beta';
  const missing = {start: 5, end: 5, severity: 'error'};
  const ambiguous = {start: 6, end: 10, severity: 'error'};
  const noLocation = {start: null, end: null, severity: 'warning'};
  const planned = scope.planHighlights({text, findings: [missing, ambiguous, noLocation]});
  assert.equal(planned.length, 1);
  assert.equal(planned[0].text, 'Alpha');
  assert.match(ambiguous.markupStatus, /more than once/);
  assert.match(noLocation.markupStatus, /No precise text/);
});
