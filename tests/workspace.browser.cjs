// Run against a loopback --web server with playwright-core, axe-core and Chrome.
const test = require('node:test');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {chromium} = require('playwright-core');
const url = 'http://localhost:' + Number(process.env.REFLINT_TEST_PORT || 8767);

async function open(t, width, firstRun = false) {
  const browser = await chromium.launch({channel: 'chrome', headless: true});
  t.after(() => browser.close());
  const context = await browser.newContext({viewport: {width, height: 800}});
  const page = await context.newPage();
  page.setDefaultTimeout(6000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.addInitScript({path: require.resolve('axe-core/axe.min.js')});
  if (!firstRun) await page.addInitScript(() => {
    for (const mode of ['web', 'word']) localStorage.setItem('reflint.setup.v1.' + mode, 'done');
  });
  return page;
}

const testPassword = 'synthetic-only-test-phrase';

async function createLocal(page, name = 'Reviewer') {
  await page.fill('#local-name', name);
  await page.fill('#local-password', testPassword);
  await page.fill('#repeat-password', testPassword);
  await page.click('#local-account .primary');
  const code = await page.innerText('#recovery-code');
  await page.check('#stored-code');
  await page.click('#local-account .primary');
  return code;
}

async function signIn(page, password = testPassword) {
  await page.fill('#local-password', password);
  await page.click('#local-account .primary');
  await page.waitForSelector('#local-account', {state: 'hidden'});
}

async function check(page) {
  assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  await page.evaluate(() => Promise.all(document.getAnimations().map(a => a.finished.catch(() => {}))));
  const violations = await page.evaluate(async () => (await axe.run()).violations.map(v =>
    [v.id, v.nodes.slice(0, 2).map(n => [n.target, n.failureSummary])]));
  assert.deepEqual(violations, []);
}

test('local sign-in recovers encrypted saves after tab loss and a password reset', async t => {
  const page = await open(t, 1000);
  const posted = [];
  page.context().on('request', req => { if (req.postData()) posted.push(req.postData()); });
  await page.goto(url);
  const code = await createLocal(page);
  await page.click('#example');
  await page.click('#scan');
  await page.click('#select-minor');
  await page.getByText('Mark reviewed').click();
  await page.locator('.checkpoint').getByText(/Saved locally/).waitFor();
  await page.click('#quick-save');
  await page.locator('.checkpoint').getByText(/Saved locally/).waitFor();
  const stored = await page.evaluate(async () => {
    const db = await new Promise(resolve => {
      const req = indexedDB.open('reflint-local-v1');
      req.onsuccess = () => resolve(req.result);
    });
    return Promise.all(['accounts', 'reviews'].map(table => new Promise(resolve => {
      const req = db.transaction(table).objectStore(table).getAll();
      req.onsuccess = () => resolve(req.result);
    })));
  });
  assert.equal(stored[1].length, 1);
  assert.deepEqual(Object.keys(stored[1][0]).sort(), ['ciphertext', 'iv', 'revision']);
  assert.ok(stored[1][0].revision >= 3);
  const tab = await page.context().newPage();
  tab.setDefaultTimeout(6000);
  await page.close();
  await tab.goto(url);
  await tab.fill('#local-password', 'wrong');
  await tab.click('#local-account .primary');
  await tab.getByText(/Could not unlock/).waitFor();
  await tab.getByText('Forgot password?').click();
  await tab.fill('#local-code', code);
  await tab.click('#local-account .primary');
  const changed = 'second synthetic passphrase';
  await tab.fill('#local-password', changed);
  await tab.fill('#repeat-password', changed);
  await tab.click('#local-account .primary');
  assert.notEqual(await tab.innerText('#recovery-code'), code);
  await tab.check('#stored-code');
  await tab.click('#local-account .primary');
  await tab.click('#account-menu');
  tab.once('dialog', d => d.accept());
  await tab.getByText('Sign out of this tab').click();
  await signIn(tab, changed);
  await tab.getByText(/Last saved .*1 of 5 reviewed/).waitFor();
  await tab.click('#example');
  await tab.click('#scan');
  await tab.click('#resume-local');
  assert.equal(await tab.innerText('#reviewed-count'), '1 of 5 reviewed');
  assert.match(await tab.innerText('#selected'), /^0 changes/);
  await tab.click('#table-view');
  assert.match(await tab.innerText('#picked'), /2 edits/);
  await tab.locator('.checkpoint').getByText(/Saved locally/).waitFor();
  await tab.reload();
  await tab.getByText('Create another local account').click();
  await createLocal(tab, 'Second editor');
  await tab.click('#example');
  await tab.click('#scan');
  await tab.getByText('Autosave on').waitFor();
  assert.ok(await tab.isHidden('#resume-local'));
  for (const secret of [changed, code, testPassword]) {
    assert.ok(!JSON.stringify([stored, posted]).includes(secret));
  }
});

test('completed autosaves survive renderer loss and a stale tab cannot overwrite them', async t => {
  const page = await open(t, 1100);
  const context = page.context();
  await page.goto(url);
  await createLocal(page);
  const stale = await context.newPage();
  stale.setDefaultTimeout(6000);
  await stale.goto(url);
  await signIn(stale);
  for (const tab of [page, stale]) {
    await tab.click('#example');
    await tab.click('#scan');
    await tab.getByText('Autosave on').waitFor();
  }
  await page.getByText('Mark reviewed').click();
  await page.locator('.checkpoint').getByText(/Saved locally/).waitFor();
  const client = await context.newCDPSession(page);
  const crashed = page.waitForEvent('crash');
  client.send('Page.crash').catch(() => {});
  await crashed;
  await stale.click('#select-minor');
  await stale.locator('.checkpoint').getByText(/Changed in another window/).waitFor();
  const restored = await context.newPage();
  restored.setDefaultTimeout(6000);
  await restored.goto(url);
  await signIn(restored);
  await restored.click('#example');
  await restored.click('#scan');
  await restored.click('#resume-local');
  assert.equal(await restored.innerText('#reviewed-count'), '1 of 5 reviewed');
  await restored.click('#table-view');
  assert.match(await restored.innerText('#picked'), /0 edits/);
});

for (const [platform, label] of [['macOS', 'Touch ID'], ['Windows', 'Windows Hello'], ['Linux', 'screen lock']]) {
  test(label + ' quick sign-in and recovery with a virtual platform authenticator', async t => {
    const page = await open(t, 900);
    const client = await page.context().newCDPSession(page);
    await client.send('WebAuthn.enable');
    await client.send('WebAuthn.addVirtualAuthenticator', {options: {
      protocol: 'ctap2', ctap2Version: 'ctap2_1', transport: 'internal', hasPrf: true,
      hasResidentKey: true, hasUserVerification: true, isUserVerified: true
    }});
    await page.addInitScript(platform => {
      Object.defineProperty(navigator, 'userAgentData', {value: {platform}});
      // Registration can omit the extension or report false even when a
      // subsequent verification can evaluate the credential's PRF.
      const results = PublicKeyCredential.prototype.getClientExtensionResults;
      PublicKeyCredential.prototype.getClientExtensionResults = function () {
        if (this.response instanceof AuthenticatorAttestationResponse) {
          if (platform === 'macOS') return {};
          if (platform === 'Windows') return {prf: {enabled: false}};
        }
        return results.call(this);
      };
    }, platform);
    await page.goto(url);
    await createLocal(page);
    await page.click('#account-menu');
    await page.getByText('Set up ' + label).click();
    await page.getByText('Quick sign-in and password recovery enabled.').waitFor();
    await page.reload();
    await page.getByText('Sign in with ' + label).click();
    await page.click('#example');
    await page.reload();
    await page.getByText('Forgot password?').click();
    await page.getByText('Recover with ' + label).click();
    await page.getByText('Choose a new local password').waitFor();
  });

  test(label + ' leaves password and recovery usable when the device provides no encryption key', async t => {
    const page = await open(t, 380);
    const client = await page.context().newCDPSession(page);
    await client.send('WebAuthn.enable');
    await client.send('WebAuthn.addVirtualAuthenticator', {options: {
      protocol: 'ctap2', ctap2Version: 'ctap2_1', transport: 'internal', hasPrf: false,
      hasResidentKey: true, hasUserVerification: true, isUserVerified: true
    }});
    await page.addInitScript(platform => Object.defineProperty(navigator, 'userAgentData', {value: {platform}}), platform);
    await page.goto(url);
    const code = await createLocal(page);
    await page.click('#account-menu');
    await page.getByText('Set up ' + label).click();
    await page.getByText(/Quick sign-in was not enabled/).waitFor();
    await page.reload();
    await signIn(page);
    await page.reload();
    await page.getByText('Forgot password?').click();
    assert.equal(await page.getByText('Recover with ' + label).isVisible(), false);
    await page.fill('#local-code', code);
    await page.click('#local-account .primary');
    await page.getByText('Choose a new local password').waitFor();
  });
}

async function checkSpotlight(page, id) {
  await page.waitForFunction(id => {
    const target = document.getElementById(id);
    const r = (target.closest('label') || target).getBoundingClientRect();
    const frame = document.querySelector('.tour-frame').getBoundingClientRect();
    const card = document.getElementById('walkthrough').getBoundingClientRect();
    const style = getComputedStyle(document.querySelector('.tour-veil'));
    return style.clipPath !== 'none' && style.backdropFilter.includes('blur') &&
      Math.abs(frame.left - r.left + 8) <= 1 && Math.abs(frame.top - r.top + 8) <= 1 &&
      Math.abs(frame.right - r.right - 8) <= 1 && Math.abs(frame.bottom - r.bottom - 8) <= 1 &&
      card.left >= 0 && card.right <= innerWidth && card.bottom <= innerHeight &&
      (card.top >= r.bottom || card.bottom <= r.top || card.left >= r.right || card.right <= r.left);
  }, id);
}

test('quick launch shows the installed shortcut and handles native pin results', async t => {
  const page = await open(t, 360, true);
  const requests = [];
  let shortcut;
  await page.route('**/health', route => route.fulfill({json: {shortcut, instance: 'test'}}));
  await page.route('**/quick-launch', route => {
    const req = route.request();
    requests.push([req.postDataJSON().action, req.headers()['x-reflint-instance']]);
    const result = req.postDataJSON().action === 'desktop' ? 'desktop' :
      {start: 'explorer', desktop: 'finder', applications: 'pinned'}[shortcut];
    return route.fulfill({json: {result}});
  });
  for (const [where, label, message] of [['start', 'Pin to Start', /right-click RefLint/],
    ['desktop', 'Pin to Dock', /In Finder/], ['applications', 'Pin to favorites', /RefLint is pinned/]]) {
    shortcut = where;
    await page.goto(url);
    const tip = page.locator('.quick-launch');
    await tip.getByRole('button', {name: label}).click();
    await tip.getByText(message).waitFor();
    if (where === 'start') {
      await tip.getByRole('button', {name: 'Add to desktop'}).click();
      await tip.getByText('Added to desktop').waitFor();
      await check(page);
    }
  }
  assert.deepEqual(requests, ['pin', 'desktop', 'pin', 'pin'].map(action => [action, 'test']));
});

test('first launch guides the real scan, batch approval, download and rescan', async t => {
  const page = await open(t, 360, true);
  const requests = [];
  page.on('request', req => { if (req.method() === 'POST') requests.push([req.url(), req.postDataJSON()]); });
  await page.goto(url);
  const wizard = page.locator('#welcome');
  const next = wizard.locator('.primary');
  assert.match(await wizard.innerText(), /Welcome to RefLint/);
  await check(page);
  await page.keyboard.press('Escape');
  await next.click();
  await page.keyboard.press('Escape');
  await page.waitForSelector('#local-name');
  await check(page);
  await createLocal(page);
  await wizard.locator('[value=web]').check();
  await next.click();
  await check(page);
  await wizard.locator('[value=local]').check();
  await next.click();
  await next.click();
  assert.equal(await page.isVisible('#welcome'), false);
  assert.equal(requests.length, 0);
  assert.equal(await page.inputValue('#text'), '');
  for (const id of ['example', 'scan', 'table-view', 'pick-filtered', 'confirm-picks',
                    'approve-picks', 'focus-view']) {
    await page.waitForSelector('#' + id + '.tutorial-target');
    if (id !== 'approve-picks') await checkSpotlight(page, id);
    else assert.ok(await page.isHidden('.tour-veil'));
    await page.click('#' + id + '.tutorial-target');
  }
  await page.waitForSelector('#preview.tutorial-target');
  await checkSpotlight(page, 'preview');
  assert.match(await page.innerText('#preview'), /2024\. Road.*23\./);
  await page.click('#walkthrough .primary');
  const [download] = await Promise.all([page.waitForEvent('download'), page.click('#download.tutorial-target')]);
  assert.match(download.suggestedFilename(), /reviewed\.txt/);
  await page.click('#inspect-copy.tutorial-target');
  await page.click('#walkthrough .primary');
  assert.equal(await page.isVisible('#walkthrough'), false);
  assert.ok(await page.isHidden('.tour-frame'));
  assert.deepEqual(requests.map(([link]) => link.slice(url.length)), ['/scan', '/extract', '/scan', '/extract']);
  for (const [, body] of requests.filter(([link]) => link.endsWith('/extract'))) {
    assert.equal(body.online, false);
    assert.equal(body.engine, 'local');
    assert.equal(body.texts.length, 5);
  }
  await page.reload();
  await signIn(page);
  assert.equal(await page.isVisible('#welcome'), false);
  await page.click('#open-setup');
  await page.keyboard.press('Escape');
  assert.equal(await page.isVisible('#welcome'), false);
});

test('guided setup checks both services and lets the user choose which to scan with', async t => {
  const page = await open(t, 1200, true);
  let ready = false;
  const calls = [];
  await page.route('**/setup-check', route => {
    const name = route.request().postDataJSON().engine;
    calls.push(name);
    return route.fulfill({json: {ready: name === 'crf' || ready}});
  });
  await page.goto(url);
  const wizard = page.locator('#welcome');
  const next = wizard.locator('.primary');
  await wizard.locator('select').selectOption('Linux');
  await next.click();
  await createLocal(page);
  assert.ok(await wizard.locator('[value=word]').isDisabled());
  assert.ok(await wizard.locator('[value=web]').isChecked());
  assert.match(await wizard.locator('label:has(:checked)').innerText(), /Recommended/);
  await next.click();
  assert.ok(await wizard.locator('[value=both]').isChecked());
  await next.click();
  assert.match(await wizard.innerText(), /docker compose up -d crf deep/);
  await wizard.getByRole('button', {name: 'Check connection'}).click();
  await wizard.getByText(/not ready/).waitFor();
  assert.ok(await next.isDisabled());
  ready = true;
  await wizard.getByRole('button', {name: 'Check connection'}).click();
  await wizard.locator('[value=deep]').check();
  await next.click();
  await wizard.getByText('Skip tutorial').click();
  assert.equal(await page.inputValue('#engine'), 'deep');
  assert.deepEqual(calls.sort(), ['crf','crf','deep','deep']);
  await page.click('#setup-engine');
  await next.click();
  await wizard.getByText('Use Local instead').click();
  await next.click();
  assert.equal(await page.inputValue('#engine'), 'local');
});

test('Word setup offers platform-specific steps and can be postponed safely', async t => {
  const page = await open(t, 900, true);
  await page.goto(url);
  const wizard = page.locator('#welcome');
  const next = wizard.locator('.primary');
  for (const platform of ['macOS', 'Windows']) {
    await wizard.locator('select').selectOption(platform);
    await next.click();
    if (platform === 'macOS') await createLocal(page);
    assert.equal(await wizard.locator('input:checked').inputValue(), platform === 'Windows' ? 'both' : 'web');
    assert.match(await wizard.locator('label:has(:checked)').innerText(), /Recommended/);
    await wizard.locator(platform === 'macOS' ? '[value=both]' : '[value=word]').check();
    await next.click();
    assert.ok(await wizard.locator('[value=both]').isChecked());
    assert.match(await wizard.locator('label:has(:checked)').innerText(), /Recommended/);
    await wizard.locator('[value=local]').check();
    await next.click();
    assert.match(await wizard.innerText(), /mkcert -install/);
    await next.click();
    assert.match(await wizard.innerText(), platform === 'macOS' ? /com.microsoft.Word/ : /Trusted Add-in Catalogs/);
    await wizard.getByRole('button', {name: 'Set up Word later'}).click();
    assert.match(await wizard.innerText(), /finish the Word connection/);
    await wizard.getByText('Skip tutorial').click();
    await page.click('#open-setup');
  }
});

test('tour supports keyboard navigation, preserves input and never scans automatically', async t => {
  const page = await open(t, 320);
  await page.goto(url);
  await createLocal(page);
  await page.locator('#start-tour').press('Enter');
  await checkSpotlight(page, 'example');
  await page.emulateMedia({reducedMotion: 'reduce'});
  await page.setViewportSize({width: 1100, height: 720});
  await checkSpotlight(page, 'example');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement.innerText), 'End tutorial');
  await check(page);
  await page.keyboard.press('Escape');
  assert.ok(await page.isHidden('.tour-veil'));
  assert.equal(await page.evaluate(() => document.activeElement.id), 'start-tour');
  await page.click('#paste-tab');
  await page.fill('#text', 'Keep this draft.');
  await page.check('#online');
  const [practice] = await Promise.all([page.context().waitForEvent('page'), page.click('#start-tour')]);
  await signIn(practice);
  await practice.waitForSelector('#example.tutorial-target', {timeout: 5000});
  assert.equal(await practice.inputValue('#text'), '');
  assert.equal(await practice.isChecked('#online'), false);
  assert.equal(await page.inputValue('#text'), 'Keep this draft.');
  assert.ok(await page.isChecked('#online'));
});

test('keyboard review, safe selection, filtering and download', async t => {
  const page = await open(t, 1280);
  await page.goto(url);
  await createLocal(page);
  await check(page);
  await page.click('#help');
  assert.match(await page.innerText('#guide'), /Editorial.*Verify only/);
  await page.getByText('Close help').press('Enter');
  assert.equal(await page.isVisible('dialog'), false);
  await page.locator('#example').press('Enter');
  await page.locator('#scan').press('Enter');
  await page.waitForSelector('#current');
  const count = name => page.locator('#summary button').filter({hasText: name}).locator('span').innerText().then(Number);
  assert.equal(await count('Needs review'), await count('Editorial') + await count('Verify only'));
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
  assert.equal(await page.innerText('#reviewed-count'), '1 of 5 reviewed');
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
  await createLocal(page);
  await page.setInputFiles('#files', {name: 'Synthetic.docx', mimeType: 'application/octet-stream', buffer});
  await page.click('#scan');
  await page.getByRole('button', {name: 'Select all proposed edits for this reference'}).click();
  assert.match(await page.innerText('#preview'), /2024\. Road safety, IEEE Access, 12\(2\)/);
  await page.getByRole('button', {name: /^Deselect all/}).click();
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await page.getByRole('button', {name: /^Select all proposed/}).click();
  let invalidDownloads = 0;
  const recordDownload = () => invalidDownloads++;
  page.on('download', recordDownload);
  await page.route('**/export', route => route.fulfill({status: 200, contentType: 'text/html', body: 'Not a document'}), {times: 1});
  await page.click('#download');
  await page.getByText(/server did not return a Word file/).waitFor();
  await page.route('**/export', route => route.fulfill({body: buffer,
    contentType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}), {times: 1});
  await page.click('#download');
  await page.getByText(/does not match the selected changes/).waitFor();
  assert.equal(invalidDownloads, 0);
  page.off('download', recordDownload);
  const protectedCopy = await page.evaluate(() => {
    const original = {paragraph_index: 1, text: 'A😀', italics: [false, true],
      links: ['https://doi.org/10.1234/test'], extraction: {glassbox: {operations: []}}};
    return [matchesSelection(original, original), matchesSelection(original, {...original, links: []}),
      matchesSelection(original, {...original, italics: [false, false]})];
  });
  assert.deepEqual(protectedCopy, [true, false, false]);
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
    ref.select = () => { window.jumped = 1; };
    ref.getRange = () => range;
    const paragraphs = {load() {}, items: [{text: 'References'}, ref,
      {text: 'Editorial statement', styleBuiltIn: 'Heading2'}, {text: 'Leave this paragraph untouched'}]};
    window.Word = {InsertLocation: {replace: 'replace', end: 'end'},
      run: callback => callback({document: {body: {paragraphs}}, sync: async () => {}})};
  });
  await page.goto(url + '/taskpane.html');
  await createLocal(page);
  await page.click('#start-tour');
  const tourNext = page.locator('#walkthrough .primary');
  await checkSpotlight(page, 'engine');
  await tourNext.click();
  await checkSpotlight(page, 'online');
  await tourNext.click();
  await checkSpotlight(page, 'auto-minor');
  assert.match(await page.innerText('#walkthrough'), /Leave Apply safe punctuation off/);
  await tourNext.click();
  await tourNext.click();
  assert.ok(await page.isVisible('#engine'));
  assert.equal(await page.isVisible('#review-tools'), false);
  await page.locator('#settings > summary').click();
  await page.click('#scan');
  await page.waitForSelector('#current');
  assert.match(await page.innerText('.citation'), /2024,/);
  assert.equal(await page.locator('#results li').count(), 1);
  assert.ok(await page.locator('#open-session').evaluate(el => el.offsetHeight < 32 && el.scrollWidth <= el.clientWidth));
  assert.ok(await page.locator('.operation button').first().evaluate(node => node.getBoundingClientRect().bottom <= innerHeight));
  await page.click('#quick-save');
  await page.locator('.checkpoint').getByText(/Saved locally/).waitFor();
  await page.click('.entry-nav .more-actions');
  await page.getByRole('menuitem', {name: 'Locate next edit'}).click();
  assert.equal(await page.innerText('.citation mark'), '2024,');
  await page.click('#browse');
  assert.ok(await page.isVisible('#queue'));
  await page.fill('#query', 'no match');
  await page.getByText('Clear filters').click();
  await check(page);
  await page.locator('#ref-1').press('Enter');
  assert.ok(await page.isHidden('#queue'));
  assert.equal(await page.evaluate(() => document.activeElement.id), 'current');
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

test('failed services and cancellation preserve the input for retry', async t => {
  const page = await open(t, 375);
  await page.goto(url);
  await createLocal(page);
  await page.click('#example');
  const original = await page.inputValue('#text');
  await page.route('**/extract', route => route.fulfill({status: 503, contentType: 'text/html', body: 'Service error'}), {times: 1});
  await page.click('#scan');
  await page.getByText(/HTTP 503/).waitFor();
  assert.equal(await page.inputValue('#text'), original);
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  await page.route('**/extract', async route => { await pending; await route.abort(); }, {times: 1});
  await Promise.all([page.waitForRequest('**/extract'), page.click('#scan')]);
  await page.click('#cancel');
  release();
  await page.getByText(/Scan cancelled/).waitFor();
  assert.equal(await page.inputValue('#text'), original);
  await page.click('#scan');
  await page.waitForSelector('#current');
  await check(page);
});

test('large Word scan keeps paragraph locations across requests and blank lines', async t => {
  const page = await open(t, 340);
  await page.addInitScript(() => {
    window.Office = {HostType: {Word: 'Word'}, context: {document: {}},
      onReady: async callback => callback({host: 'Word'})};
    const items = [{text: 'Private body'}, {text: 'References'}];
    for (let i = 1; i <= 1000; i++) {
      const text = 'A. Rao. 2024. ' + 'Road safety in cities '.repeat(17) + i + ', IEEE Access, 15, 12-23.';
      const position = items.length;
      items.push({text, select() { window.jumped = position; },
        getRange() { return {getTextRanges: () => ({load() {}, items: [{text, font: {italic: false}}]})}; }});
      if (i % 10 === 0) items.push({text: ''});
    }
    const paragraphs = {load() {}, items};
    window.Word = {run: callback => callback({document: {body: {paragraphs}}, sync: async () => {}})};
  });
  const sizes = [];
  let sentBody = false;
  page.on('request', req => {
    if (!req.url().endsWith('/scan')) return;
    sizes.push(req.postDataBuffer().length);
    if (req.postData().includes('Private body')) sentBody = true;
  });
  await page.goto(url + '/taskpane.html');
  await createLocal(page);
  await page.click('#scan');
  await page.waitForSelector('#current', {timeout: 60000});
  assert.ok(sizes.length > 1 && Math.max(...sizes) < 2000000);
  assert.equal(sentBody, false);
  assert.equal(await page.innerText('#reviewed-count'), '0 of 1000 reviewed');
  await page.click('#browse');
  await page.fill('#query', '1000, IEEE');
  await page.click('#ref-1000');
  assert.equal(await page.innerText('#current'), 'Reference 1000');
  await page.getByText('Go to reference in Word').click();
  await page.waitForFunction(() => window.jumped === 1100);
});

test('batch approvals isolate filtered picks, support undo and advance through references', async t => {
  const page = await open(t, 1280);
  await page.goto(url);
  await createLocal(page);
  await page.click('#paste-tab');
  await page.fill('#text', Array.from({length: 28}, (_, i) =>
    'A. Rao. 2024, Road safety in town ' + (i + 1) + ', IEEE Access, 15, 12–23.').join('\n'));
  await page.click('#scan');
  await page.click('#table-view');
  await page.check('#pick-page');
  assert.match(await page.innerText('#picked'), /in 25 references/);
  await check(page);
  await page.click('#page-next');
  await page.click('#pick-filtered');
  assert.match(await page.innerText('#picked'), /in 28 references/);
  await page.fill('#query', 'town 28,');
  assert.match(await page.innerText('#picked'), /in 1 reference · 27 hidden, excluded/);
  await page.setViewportSize({width: 320, height: 670});
  await page.click('#confirm-picks');
  await check(page);
  await page.click('#cancel-picks');
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await page.click('#confirm-picks');
  assert.equal(await page.locator('#approval-rows details').count(), 1);
  await page.click('#approve-picks');
  assert.match(await page.innerText('#selected'), /^1 change selected/);
  await page.getByText('Undo approval').click();
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await page.fill('#query', '');
  await page.click('#unpick');
  await check(page);
  await page.emulateMedia({reducedMotion: 'reduce'});
  await page.click('#focus-view');
  await page.click('.flow-actions .primary');
  assert.equal(await page.innerText('#current'), 'Reference 2');
  assert.equal(await page.evaluate(() => document.activeElement.id), 'current');
  await page.keyboard.press('Alt+ArrowLeft');
  assert.equal(await page.innerText('#current'), 'Reference 1');
  assert.match(await page.innerText('#preview'), /2024\. Road/);
});

test('Word checks every selected target before writing and rescans once per batch', async t => {
  const page = await open(t, 340);
  await page.addInitScript(() => {
    window.Office = {HostType: {Word: 'Word'}, context: {document: {}},
      onReady: async callback => callback({host: 'Word'})};
    const xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      '<w:body><w:p><w:r><w:t>word</w:t></w:r></w:p></w:body></w:document>';
    const items = window.items = [{text: 'References'}];
    window.writes = 0;
    for (let i = 1; i <= 3; i++) {
      const ref = {text: 'A. Rao. 2024, Road safety in town ' + i + ', IEEE Access, 15, 12–23.',
        select() { window.jumped = i; }};
      ref.getRange = () => ({
        getOoxml: () => ({value: xml}),
        getTextRanges: () => ({load() {}, items: [{text: ref.text, font: {italic: false}}]}),
        search: text => ({load() {}, items: [{
          text, getOoxml: () => ({value: xml}), select() { window.jumped = i; },
          insertText(value) { window.writes++; ref.text = ref.text.replace(text, value); return this; }
        }]})
      });
      items.push(ref);
    }
    window.Word = {InsertLocation: {replace: 'replace'},
      run: callback => callback({document: {body: {paragraphs: {items, load() {}}}}, sync: async () => {}})};
  });
  let scans = 0;
  page.on('request', r => { if (r.url().endsWith('/scan')) scans++; });
  await page.goto(url + '/taskpane.html');
  await createLocal(page);
  await page.click('#scan');
  await page.click('#table-view');
  await check(page);
  for (const row of await page.locator('#edit-rows tr').all()) {
    await row.locator('summary').click();
    await row.locator('label').filter({hasText: '2024,'}).locator('input').check();
    assert.ok(await row.locator('.row-pick').evaluate(el => el.indeterminate));
  }
  await page.click('#confirm-picks');
  await page.evaluate(() => { window.items[3].text += 'X'; });
  await page.click('#approve-picks');
  await page.getByText(/No edits applied/).waitFor();
  assert.equal(await page.evaluate(() => window.writes), 0);
  await page.evaluate(() => { window.items[3].text = window.items[3].text.slice(0, -1); });
  await page.click('#confirm-picks');
  await page.click('#approve-picks');
  await page.getByText(/Applied and checked 3 edits/).waitFor();
  assert.equal(scans, 2);
  assert.equal(await page.evaluate(() => window.writes), 3);
  assert.ok(await page.evaluate(() => window.items.slice(1).every(r => r.text.includes('2024. Road'))));
  await page.click('#focus-view');
  await page.click('[aria-label="Next reference"]');
  await page.waitForFunction(() => window.jumped === 2);
});

test('context actions stay on screen, restore focus and respect motion preferences', async t => {
  const page = await open(t, 1140);
  await page.goto(url);
  await createLocal(page);
  await page.click('#example');
  await page.locator('#scan').hover({position: {x: 15, y: 15}});
  const label = page.locator('#scan .magnetic-label');
  const transform = () => label.evaluate(el => getComputedStyle(el).transform);
  await page.waitForFunction(() => document.querySelector('#scan .magnetic-label') &&
    getComputedStyle(document.querySelector('#scan .magnetic-label')).transform !== 'none');
  await page.emulateMedia({reducedMotion: 'reduce'});
  assert.equal(await transform(), 'none');
  await page.click('#scan');
  await page.click('#table-view');
  const row = page.locator('#edit-rows tr').first();
  const trigger = row.locator('.more-actions');
  await trigger.press('ArrowDown');
  const menu = page.getByRole('menu');
  await menu.waitFor();
  await page.keyboard.press('End');
  await page.keyboard.press('Escape');
  assert.equal(await trigger.evaluate(node => node === document.activeElement), true);
  await row.locator('.table-text').first().click({button: 'right'});
  await page.getByRole('menuitem', {name: 'Pick all row edits'}).click();
  assert.ok(await row.locator('.row-pick').isChecked());
  await page.setViewportSize({width: 320, height: 540});
  await trigger.click();
  await menu.waitFor();
  await check(page);
  const bounds = await menu.boundingBox();
  assert.ok(bounds.x >= 0 && bounds.y >= 0 && bounds.x + bounds.width <= 320 && bounds.y + bounds.height <= 540);
  await page.getByRole('menuitem', {name: 'Show field evidence'}).click();
  assert.ok(await page.isVisible('.evidence dl'));
  assert.equal(await page.evaluate(() => document.activeElement.tagName), 'SUMMARY');
  await page.click('.entry-nav .more-actions');
  await page.getByRole('menuitem', {name: 'Review verification'}).click();
  assert.equal(await page.evaluate(() => document.activeElement.id), 'verification-heading');
});

test('repeat warnings cross extraction batches and keep both entries and manual checks', async t => {
  const page = await open(t, 1160);
  await page.goto(url);
  await createLocal(page);
  await page.click('#paste-tab');
  const refs = Array.from({length: 29}, (_, i) =>
    'A. Rao. 2024, Road safety in town ' + (i + 1) + ', IEEE Access, 15, 12–23.');
  refs[26] = refs[1].replace('Road', 'ROAD   ');
  refs[0] += ' https://doi.org/10.1234/aBc';
  refs[27] += ' https://doi.org/10.1234/abc';
  refs[28] += ' https://doi.org/10.1234/abcd';
  await page.fill('#text', refs.join('\n'));
  await page.click('#scan');
  await page.getByText(/Same printed DOI in 2 references/).waitFor();
  await page.getByText('Compare with reference 28').click();
  assert.equal(await page.innerText('#current'), 'Reference 28');
  await page.selectOption('#narrow', 'repeats');
  await page.click('#table-view');
  assert.equal(await page.locator('#edit-rows tr').count(), 4);
  assert.equal(await page.getByText(/Same reference text · Ref/).count(), 2);
  await page.click('#pick-filtered');
  await page.click('#confirm-picks');
  await page.click('#approve-picks');
  assert.equal(await page.locator('#edit-rows tr').count(), 4);
  assert.equal(await page.innerText('#reviewed-count'), '0 of 29 reviewed');
  await page.selectOption('#narrow', 'all');
  assert.match(await page.innerText('#queue-count'), /of 29/);
});

test('DOI comparison keeps editor notes separate from corrections', async t => {
  const page = await open(t, 360);
  await page.route('**/extract', async route => {
    const res = await route.fetch();
    const body = await res.json();
    body.results[0].candidates = ['a', 'b'].map(id => ({doi: '10.1234/' + id, authors: ['Rao'],
      year: 2024, title: 'Road safety', publication: {notices: id === 'a' ? [{label: 'Withdrawal'}] : []}}));
    await route.fulfill({response: res, json: body});
  });
  await page.goto(url);
  await createLocal(page);
  await page.click('#example');
  await page.click('#scan');
  await page.click('.candidate-panel summary');
  await page.getByLabel('10.1234/b').check();
  await page.getByLabel('Reason for DOI preference').fill('Checked pages');
  await page.getByText('Withdrawal', {exact: true}).waitFor();
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await check(page);
  await page.click('#table-view');
  await page.click('#focus-view');
  await page.click('.candidate-panel summary');
  assert.ok(await page.getByLabel('10.1234/b').isChecked());
  await page.getByLabel('Leave unresolved').check();
});

test('Word matches body citations locally and compares similar titles', async t => {
  const page = await open(t, 348);
  await page.addInitScript(() => {
    window.Office = {HostType: {Word: 'Word'}, context: {document: {}}, onReady: cb => Promise.resolve(cb({host: 'Word'}))};
    const items = ['Private body. Rao (2024) and (Lee, 2021; Hall, 2020) [2–3, 8].', 'References',
      'A. Rao. 2024. Vehicle stability under winter driving conditions, Traffic, 15, 12–23.',
      'A. Rao. 2024. Vehicle stability under winter driving condition, Traffic, 15, 12–23.',
      'A. Lee. 2021. Urban mobility, Traffic, 4, 11–12.',
      'A. Wu. 2019. Road safety, Traffic, 5, 15–16.'].map((text,i) => ({
      text, select() { window.jump = i; }, getRange: () => ({getTextRanges: () =>
        ({load() {}, items: [{text, font: {italic: false}}]})})
    }));
    window.Word = {run: cb => cb({document: {body: {paragraphs: {items, load() {}}}}, sync: async () => {}})};
  });
  const leaks = [];
  page.on('request', req => { if (req.postData()?.includes('Private body')) leaks.push(req.url()); });
  await page.goto(url + '/taskpane.html');
  await createLocal(page);
  await page.click('#settings summary');
  await page.check('#check-body');
  await page.click('#scan');
  await page.click('#citation-report summary');
  const report = await page.innerText('#citation-report');
  assert.match(report, /3 of 6 matched/);
  assert.match(report, /1 possibly uncited/);
  assert.match(report, /Ambiguous citation/);
  assert.match(report, /Hall/);
  await page.getByText('Locate citation').first().click();
  await page.waitForFunction(() => window.jump === 0);
  await page.click('#table-view');
  await page.selectOption('#narrow', 'repeats');
  assert.equal(await page.locator('#edit-rows tr').count(), 2);
  assert.deepEqual(leaks, []);
});

test('library import supports a fresh review without altering an open document', async t => {
  const page = await open(t, 375);
  await page.goto(url);
  await createLocal(page);
  await page.click('#library summary');
  await page.setInputFiles('#library-file', {name: 'refs.bib', mimeType: 'text/plain',
    buffer: Buffer.from('@article{r, author={Rao, A}, year={2024}, title={Road safety in cities}, journal={Traffic}, pages={1--9}}')});
  await page.click('#review-library');
  assert.match(await page.inputValue('#text'), /A\. Rao\. 2024\. Road safety in cities/);
  await page.click('#scan');
  await page.getByText('Imported evidence (1)').click();
  await check(page);
  assert.match(await page.innerText('#selected'), /^0 changes/);
});

test('review history and resume use fresh operations and reject a different source', async t => {
  const page = await open(t, 1150);
  await page.goto(url);
  await createLocal(page);
  await page.click('#example');
  await page.click('#scan');
  await page.click('#select-minor');
  await page.click('#undo-review');
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await page.click('#redo-review');
  assert.match(await page.innerText('#selected'), /^2 changes/);
  await page.getByText('Mark reviewed').click();
  await page.click('#open-session');
  await page.fill('#file-password', 'portable-test-only');
  const [file] = await Promise.all([page.waitForEvent('download'), page.click('#save-session')]);
  const chunks = [];
  for await (const chunk of await file.createReadStream()) chunks.push(chunk);
  const buffer = Buffer.concat(chunks);
  assert.doesNotMatch(buffer.toString(), /Road safety|receipt|source_id/);
  await check(page);
  await page.reload();
  await signIn(page);
  await page.click('#example');
  await page.click('#scan');
  await page.click('#open-session');
  const load = input => page.setInputFiles('#load-session', {name: 'session.json', mimeType: 'application/json', buffer: input});
  await load(buffer);
  await page.getByText(/Wrong file password/).waitFor();
  await page.fill('#file-password', 'portable-test-only');
  const legacy = await page.evaluate(async box => ({format: 'reflint-review-1',
    ...await localVault.unlock('portable-test-only', box.format, box)}), JSON.parse(buffer));
  await load(Buffer.from(JSON.stringify({...legacy, source: 'other'})));
  await page.getByText(/Different source/).waitFor();
  const bad = legacy;
  bad.state.rows[0].selected = [9000];
  await load(Buffer.from(JSON.stringify(bad)));
  await page.getByText(/Invalid review decisions/).waitFor();
  await load(buffer);
  await page.getByText(/Review restored/).waitFor();
  assert.equal(await page.innerText('#reviewed-count'), '1 of 5 reviewed');
  assert.match(await page.innerText('#selected'), /^0 changes/);
  await page.click('#table-view');
  assert.match(await page.innerText('#picked'), /2 edits/);
  await page.click('#confirm-picks');
  await page.click('#approve-picks');
  assert.match(await page.innerText('#selected'), /^2 changes/);
});

test('Word locks field results and bookmarks while leaving unrelated edits available', async t => {
  const page = await open(t, 340);
  await page.goto(url + '/taskpane.html');
  await createLocal(page);
  const result = await page.evaluate(() => {
    const xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">' +
      '<w:body><w:p><w:r><w:t>2024, Road, </w:t></w:r><w:bookmarkStart w:id="2"/>' +
      '<w:r><w:t>Traffic</w:t></w:r><w:bookmarkEnd w:id="2"/><w:fldSimple w:instr="REF page">' +
      '<w:r><w:t>45</w:t></w:r></w:fldSimple></w:p></w:body></w:document>';
    const reference_text = '2024, Road, Traffic45';
    const spans = wordBarriers(xml, reference_text);
    return ['2024,', 'Traffic', '45'].map(before => intersectsWordSpan(spans, {before, reference_text}))
      .concat([wordBarriers(xml.replace('<w:bookmarkEnd w:id="2"/>', ''), reference_text)]);
  });
  assert.deepEqual(result, [false, true, true, null]);
});
