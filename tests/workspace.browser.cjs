// Run against a loopback --web server with playwright-core, axe-core and Chrome.
const test = require('node:test');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright-core');
const url = 'http://127.0.0.1:' + Number(process.env.REFLINT_TEST_PORT || 8767);

async function open(t, width) {
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  t.after(() => browser.close());
  const page = await browser.newPage({viewport: {width, height: 800}});
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.addInitScript({path: require.resolve('axe-core/axe.min.js')});
  return page;
}

async function check(page) {
  assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  const violations = await page.evaluate(async () => (await axe.run()).violations.map(v => v.id));
  assert.deepEqual(violations, []);
}

test('keyboard review, safe selection, filtering and download', async t => {
  const page = await open(t, 1280);
  await page.goto(url);
  await check(page);
  await page.click('#help');
  await page.getByText('Close help').press('Enter');
  assert.equal(await page.isVisible('dialog'), false);
  await page.locator('#example').press('Enter');
  await page.locator('#scan').press('Enter');
  await page.waitForSelector('#current');
  await check(page);
  await page.locator('.operation input').first().press('Space');
  assert.match(await page.innerText('#preview'), /2024\. Road/);
  await page.click('#select-minor');
  assert.match(await page.innerText('#selected'), /^2 changes/);
  const [download] = await Promise.all([page.waitForEvent('download'), page.click('#download')]);
  const stream = await download.createReadStream();
  const chunks = [];
  for await (const chunk of stream) chunks.push(chunk);
  assert.match(Buffer.concat(chunks).toString(), /12–23\.\r\n/);
  await page.setViewportSize({width: 320, height: 650});
  await page.getByRole('button', {name: /^Verification/}).click();
  await page.click('.evidence summary');
  await check(page);
  await page.getByText('Mark reviewed').click();
  assert.equal(await page.innerText('#current'), 'Reference 5');
  await page.fill('#query', 'nonexistent');
  assert.match(await page.innerText('#detail'), /No matching/);
  await page.getByText('Clear filters').click();
  assert.match(await page.innerText('#selected'), /^2 changes/);
});

test('Word upload, per-reference approval, rescan and original are independent', async t => {
  const page = await open(t, 980);
  const buffer = execFileSync(process.env.PYTHON || 'python', ['-c', [
    'import io, sys, zipfile',
    'buf = io.BytesIO()',
    'with zipfile.ZipFile(buf, "w") as archive:',
    '    archive.writestr("[Content_Types].xml", "<Types/>")',
    '    text = ["References", "A. Rao. 2024, Road safety, IEEE Access, Vol. 12, No. 2, 10-20."]',
    '    doc = "".join("<w:p><w:r><w:t>"+t+"</w:t></w:r></w:p>" for t in text)',
    '    archive.writestr("word/document.xml", \'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>\'+doc+"</w:body></w:document>")',
    'sys.stdout.buffer.write(buf.getvalue())'
  ].join('\n')]);
  await page.goto(url);
  await page.setInputFiles('#files', {name: 'Synthetic.docx', mimeType: 'application/octet-stream', buffer});
  await page.click('#scan');
  await page.getByText('Select all proposed edits for this reference').click();
  assert.match(await page.innerText('#preview'), /2024\. Road safety, IEEE Access, 12\(2\)/);
  const [download] = await Promise.all([page.waitForEvent('download'), page.click('#download')]);
  assert.equal(download.suggestedFilename(), 'Synthetic-reviewed.docx');
  await page.waitForSelector('#inspect-copy');
  assert.match(await page.innerText('#export-status'), /3 edits applied/);
  await page.click('#inspect-copy');
  assert.equal(await page.innerText('.citation em'), 'IEEE Access');
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await check(page);
  await page.selectOption('#document', '0');
  assert.match(await page.locator('.citation').first().innerText(), /Vol\. 12/);
  assert.match(await page.innerText('#selected'), /^3 changes/);
});

test('Word pane uses the same checks and targets one verified run', async t => {
  const page = await open(t, 340);
  await page.addInitScript(() => {
    window.Office = {
      HostType: {Word: 'Word'},
      onReady: async callback => callback({host: 'Word'}),
      context: {document: {}}
    };
    const xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      '<w:body><w:p><w:r><w:t>word</w:t></w:r></w:p></w:body></w:document>';
    const ref = {text: 'A. Rao. 2024, Road safety, IEEE Access, 12, 10–20.'};
    const italic = {italic: false};
    const range = {
      font: italic,
      insertText(text) { ref.text += text; return this; },
      set hyperlink(value) { window.testLink = value; },
      getOoxml: () => ({value: xml}),
      getTextRanges: () => ({load() {}, items: [{text: ref.text, font: italic}]}),
      search: text => ({load() {}, items: [{
        text, font: italic, getOoxml: () => ({value: xml}),
        insertText(value) { ref.text = ref.text.replace(text, value); return this; }
      }]})
    };
    ref.getRange = () => range;
    const paragraphs = {load() {}, items: [{text: 'References'}, ref,
      {text: 'Editorial statement', styleBuiltIn: 'Heading2'}, {text: 'Leave this paragraph untouched'}]};
    window.Word = {InsertLocation: {replace: 'replace', end: 'end'},
      run: callback => callback({document: {body: {paragraphs}}, sync: async () => {}})};
  });
  await page.goto(url + '/taskpane.html');
  await page.click('#scan');
  await page.waitForSelector('#current');
  assert.match(await page.innerText('.citation'), /2024,/);
  assert.equal(await page.locator('#results li').count(), 1);
  await check(page);
  await page.getByText('Apply fix', {exact: true}).click();
  await page.waitForFunction(() => document.querySelector('.citation')?.textContent.includes('2024.'));
  await page.getByText('Apply formatting').click();
  await page.waitForSelector('.citation em');
  assert.equal(await page.evaluate(() => safeWordContent('<bad/>', true)), false);
  const doi = 'https://doi.org/10.1234/road';
  await page.route('**/proposals', async route => {
    const [ref] = route.request().postDataJSON().references;
    await route.fulfill({json: {proposals: [{...ref, status: 'proposed', reference_text: ref.text,
      before: '', after: ' ' + doi, url: doi, reason: 'Synthetic test'}]}});
  });
  await page.getByText('DOI corrections', {exact: true}).click();
  await page.click('#lookup-dois');
  await page.getByText('Apply DOI correction').click();
  await page.waitForFunction(id => document.querySelector('.citation')?.textContent.endsWith(id), doi);
  assert.equal(await page.evaluate(() => window.testLink), doi);
});
