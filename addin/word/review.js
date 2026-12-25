const markupKey = 'reflint.reviewMarkup.v1';
const findingColors = {
  mismatch: {word: '#FF0000', priority: 3},
  formatting: {word: '#FFFF00', priority: 2},
  review: {word: '#00FFFF', priority: 1}
};

function findingStyle(finding) {
  if (finding.rule_id === 'DOI_TITLE_MISMATCH') return 'mismatch';
  if (finding.color === 'blue') return 'review';
  if (finding.severity === 'error' || finding.start != null) return 'formatting';
  return 'review';
}

function markupSettings() {
  return Office.context.document.settings;
}

function readMarkup() {
  return markupSettings().get(markupKey) || {highlights: []};
}

function hasMarkup() {
  return (readMarkup().highlights || []).length > 0;
}

function saveMarkup(markup) {
  const settings = markupSettings();
  return new Promise((resolve, reject) => {
    const previous = settings.get(markupKey);
    settings.set(markupKey, markup);
    settings.saveAsync({overwriteIfStale: false}, result => {
      if (result.status === Office.AsyncResultStatus.Succeeded) resolve();
      else {
        settings.set(markupKey, previous);
        reject(new Error('Word could not save RefLint’s markup history.'));
      }
    });
  });
}

function verifiedParagraph(items, ref) {
  const paragraph = items[ref.paragraph_index];
  return paragraph && paragraph.text.trim() === ref.text ? paragraph : null;
}

function findingExcerpt(ref, finding) {
  if (!Number.isInteger(finding.start) || !Number.isInteger(finding.end) ||
      finding.start < 0 || finding.end <= finding.start) return '';
  const chars = Array.from(ref.text);
  return finding.end <= chars.length ? chars.slice(finding.start, finding.end).join('') : '';
}

function planHighlights(ref) {
  const chars = Array.from(ref.text);
  const plans = [];
  for (const finding of ref.findings) {
    let text = findingExcerpt(ref, finding);
    let {start, end} = finding;
    if (!text && Number.isInteger(start) && start >= 0 && start <= chars.length && end === start) {
      // A missing character has no range: use its neighboring word as an anchor.
      end = start;
      while (start > 0 && /[\p{L}\p{N}]/u.test(chars[start - 1])) start--;
      if (start === end) while (end < chars.length && /[\p{L}\p{N}]/u.test(chars[end])) end++;
      text = chars.slice(start, end).join('');
    }
    if (!text) { finding.markupStatus = 'Shown in the sidebar: no precise text location is available.'; continue; }
    const position = chars.slice(0, start).join('').length;
    if (ref.text.indexOf(text, position) !== position) {
      finding.markupStatus = 'The finding no longer matches the scanned reference.';
      continue;
    }
    if (/^[\p{P}\s]+$/u.test(text)) {
      // Word cannot reliably search for punctuation alone. Include a title word.
      while (start > 0 && /[\p{L}\p{N}]/u.test(chars[start - 1])) start--;
      if (start === finding.start) {
        while (end < chars.length && /[\p{L}\p{N}]/u.test(chars[end])) end++;
      }
      text = chars.slice(start, end).join('');
      const anchor = chars.slice(0, start).join('').length;
      if (!text || ref.text.indexOf(text, anchor) !== anchor) {
        finding.markupStatus = 'The location could not be identified.';
        continue;
      }
    }
    if (text.length > 230) { finding.markupStatus = 'The text is too long to locate safely in Word.'; continue; } // Word search has a 255-character limit.
    plans.push({text, start, end, style: findingStyle(finding), finding});
  }
  plans.sort((a, b) => findingColors[b.style].priority - findingColors[a.style].priority);
  const disjoint = [];
  for (const plan of plans) {
    const overlap = disjoint.find(other => plan.start < other.end && other.start < plan.end);
    if (!overlap) disjoint.push(plan);
    else if (overlap.start > plan.start || overlap.end < plan.end) {
      plan.finding.markupStatus = 'This finding overlaps another highlight; review it here.';
    }
  }
  return disjoint;
}

function matchingHighlightRange(ref, plan, matches) {
  const positions = [];
  let offset = 0;
  while ((offset = ref.text.indexOf(plan.text, offset)) !== -1) {
    positions.push(offset);
    offset++;
  }
  const expected = Array.from(ref.text).slice(0, plan.start).join('').length;
  const index = positions.indexOf(expected);
  if (index < 0 || positions.length !== matches.length ||
      matches.some(range => range.text !== plan.text)) return null;
  return matches[index];
}

async function applyReviewMarkup(refs) {
  if (hasMarkup()) throw new Error('Clear the existing RefLint markup before applying a new set.');
  const notes = {...readMarkup(), highlights: []};
  const id = globalThis.crypto.randomUUID().replaceAll('-', '').slice(0, 16);
  return Word.run(async context => {
    const doc = context.document;
    const paragraphs = doc.body.paragraphs;
    paragraphs.load('items/text');
    await context.sync();
    let skipped = 0, sidebarOnly = 0;
    const searches = [];
    const targets = refs.map(ref => ({ref, paragraph: verifiedParagraph(paragraphs.items, ref)}));
    if (targets.some(({paragraph}) => !paragraph)) {
      throw new Error('The document changed. Rescan before applying markup.');
    }
    for (const {ref, paragraph} of targets) {
      for (const finding of ref.findings) delete finding.markupStatus;
      const plans = planHighlights(ref);
      for (const finding of ref.findings) {
        if (!finding.markupStatus) continue;
        if (finding.markupStatus.startsWith('Shown in the sidebar:')) sidebarOnly++;
        else skipped++;
      }
      for (const plan of plans) {
        const matches = paragraph.getRange().search(plan.text, {matchCase: true, matchWildcards: false});
        matches.load('items/text');
        searches.push({...plan, ref, matches});
      }
    }
    await context.sync();
    const ranges = [];
    for (const entry of searches) {
      const range = matchingHighlightRange(entry.ref, entry, entry.matches.items);
      if (!range) {
        skipped++;
        entry.finding.markupStatus = 'Word could not locate this text uniquely.';
        continue;
      }
      range.font.load('highlightColor');
      ranges.push({...entry, range});
    }
    await context.sync();
    const highlights = [];
    for (const entry of ranges) {
      // Word reports a mixed range as an empty string. Preserve mixed and styled ranges.
      if (entry.range.font.highlightColor !== null) {
        skipped++;
        entry.finding.markupStatus = 'Existing or mixed highlighting was preserved.';
        continue;
      }
      entry.finding.markupStatus = '';
      const name = `RL_${id}_${highlights.length}`;
      const color = findingColors[entry.style].word;
      notes.highlights.push({name, color, text: entry.text});
      highlights.push({...entry, name, color});
    }
    if (highlights.length) await saveMarkup(notes);
    // Save ownership before editing so a failed batch can still be cleared.
    for (const {range, name} of highlights) range.insertBookmark(name);
    await context.sync();
    for (const {range, color} of highlights) range.font.highlightColor = color;
    await context.sync();
    return {highlights: highlights.length, skipped, sidebarOnly};
  });
}

async function clearReviewMarkup() {
  const markup = readMarkup();
  const preserved = await Word.run(async context => {
    const doc = context.document;
    const highlights = markup.highlights.map(entry => ({
      ...entry, range: doc.getBookmarkRangeOrNullObject(entry.name)
    }));
    await context.sync();
    const found = highlights.filter(h => !h.range.isNullObject);
    for (const {range} of found) {
      range.load('text');
      range.font.load('highlightColor');
    }
    await context.sync();
    let preserved = 0;
    for (const {range, text, color, name} of found) {
      if (range.text === text && range.font.highlightColor?.toUpperCase() === color) {
        range.font.highlightColor = null;
      } else {
        preserved++;
      }
      doc.deleteBookmark(name);
    }
    await context.sync();
    return preserved;
  });
  await saveMarkup({...markup, highlights: []});
  return preserved;
}
