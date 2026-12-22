// The Word host keeps body paragraphs here. Only reference entries go to /extract.
function normalizeName(value) {
  return String(value || '').normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase().replace(/[^\p{L}\p{N}]/gu, '');
}

function referenceIdentity(ref) {
  const fields = ref.extraction?.fields || {};
  const token = ref.text.match(/\b((?:19|20)\d{2})([a-z]?)\b/i);
  const year = String(fields.year || token?.[1] || '').slice(0, 4);
  const suffix = token?.[1] === year ? token[2].toLowerCase() : '';
  const names = fields.authors || [];
  const first = ref.text.split(year)[0].replace(/^\s*(?:\[\d+\]|\d+[.)])\s*/, '')
    .replace(/^(?:\p{Lu}\.\s*)+/u, '').match(/[\p{L}'’-]+/u)?.[0];
  return {author: normalizeName(names[0] || first), year, suffix};
}

function nearDuplicates(refs) {
  const groups = new Map();
  for (const ref of refs) {
    delete ref.similar;
    const {author, year} = referenceIdentity(ref);
    const title = normalizeName(ref.extraction?.fields?.title);
    if (!author || !year || title.length < 12 || title.length > 500) continue;
    const key = author + '/' + year;
    if (!groups.has(key)) groups.set(key, []);
    const items = groups.get(key);
    const numbers = (title.match(/\d+/g) || []).join('/');
    const grams = new Set();
    for (let i = 0; i < title.length - 2; i++) grams.add(title.slice(i, i + 3));
    for (const other of items) {
      if (numbers !== other.numbers || (ref.repeat && other.ref.repeat)) continue;
      if (Math.min(grams.size, other.grams.size) < .65 * Math.max(grams.size, other.grams.size)) continue;
      let shared = 0;
      for (const g of grams) if (other.grams.has(g)) shared++;
      const score = 2 * shared / (grams.size + other.grams.size);
      if (score < .82) continue;
      for (const [a, b] of [[ref, other.ref], [other.ref, ref]]) {
        if (!a.repeat && (!a.similar || a.similar.score < score)) {
          a.similar = {next: b.reference_number, score, title: b.text};
        }
      }
    }
    items.push({ref, grams, numbers});
  }
}

function checkCitations(data, paragraphs) {
  const refs = data.references;
  const identities = refs.map(referenceIdentity);
  const explicit = new Map(), byName = new Map();
  const add = (map, key, index) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(index);
  };
  refs.forEach((ref, i) => {
    const label = ref.text.match(/^\s*(?:\[(\d+)\]|(\d+)[.)]\s)/);
    if (label) add(explicit, Number(label[1] || label[2]), i);
    const {author, year} = identities[i];
    if (author && year) add(byName, author + year, i);
    ref.citations = [];
  });
  const issues = [];
  let matched = 0, total = 0, limited = false;
  const uncertain = new Set();
  function cite(label, paragraph, indices) {
    if (++total > 10000) { limited = true; return; }
    if (indices.length === 1) {
      refs[indices[0]].citations.push({label, paragraph});
      matched++;
    } else {
      const reason = indices.length ? 'Ambiguous citation' : 'No matching reference';
      for (const i of indices) uncertain.add(i);
      issues.push({reason, label, paragraph, candidates: indices.map(i => i + 1)});
    }
  }
  // Author-year groups, including "Rao (2024)" and "(Rao, 2024a; Lee et al., 2023)".
  const name = /(\p{Lu}[\p{L}’'-]{1,60})(?:\s+(?:and|&)\s+(\p{Lu}[\p{L}’'-]{1,60})|\s+et\s+al\.?)?\s*,?\s*\(?\s*((?:19|20)\d{2})([a-z]?)\b/gu;
  const skip = /^(?:in|from|since|during|until|between|by|before|after|figure|table|copyright|january|february|march|april|may|june|july|august|september|october|november|december)$/i;
  paragraphs.some((text, paragraph) => {
    for (const m of text.matchAll(name)) {
      if (limited) return true;
      if (skip.test(m[1]) || !(m[0].includes('(') || m[0].includes(',') ||
          text.slice(Math.max(0, m.index - 3), m.index).match(/[(;]\s*$/))) continue;
      const indices = (byName.get(normalizeName(m[1]) + m[3]) || []).filter(i =>
        (!m[4] || identities[i].suffix === m[4]) && (!m[2] ||
          normalizeName(refs[i].extraction?.fields?.authors?.[1]) === normalizeName(m[2])));
      cite(m[0].replace('(', '').trim(), paragraph, indices);
    }
    for (const m of text.matchAll(/\[(\d{1,4}(?:\s*[,;\u2013-]\s*\d{1,4})*)\]/g)) {
      for (const entry of m[1].split(/[,;]/)) {
        const [start, end = start] = entry.trim().split(/[-\u2013]/).map(Number);
        if (!start || end < start || end - start > 100) {
          issues.push({reason: 'Check citation range', label: entry.slice(0, 60), paragraph, candidates: []});
          continue;
        }
        for (let n = start; n <= end; n++) {
          if (limited) return true;
          cite('[' + n + ']', paragraph, explicit.size ? explicit.get(n) || [] : n <= refs.length ? [n - 1] : []);
        }
      }
    }
    return limited;
  });
  const active = total > 0 && !limited;
  refs.forEach((ref, i) => {
    ref.citationIssue = uncertain.has(i) ? 'Ambiguous in-text citation' :
      active && !ref.citations.length ? 'No citation found in the checked body text' : '';
  });
  data.citationReport = {matched, issues, limited, total: Math.min(total, 10000),
    uncited: refs.filter(r => r.citationIssue && !r.citations.length && !uncertain.has(r.reference_number - 1)).length};
}

function documentChecks(data, body) {
  nearDuplicates(data.references);
  if (body) checkCitations(data, body);
}

function showCitationReport() {
  const panel = byId('citation-report');
  panel.replaceChildren();
  const report = lastScan.citationReport;
  panel.hidden = !report;
  if (!report) return;
  const {issues, matched, total, limited, uncited} = report;
  panel.append(element('summary', limited ? 'Citation scan incomplete' : total ?
    'Citations · ' + matched + ' of ' + total + ' matched · ' + uncited + ' possibly uncited' :
    'No supported in-text citations found'));
  panel.append(element('p', 'Checks author–year and bracketed numbers before References. Unnumbered lists use document order. Check tables, notes and unusual styles separately.', 'hint'));
  if (limited) panel.append(element('p', 'Stopped at 10,000 citations. Uncited checks are disabled.', 'attention'));
  if (lastScan.references.some(r => r.citationIssue)) {
    panel.append(control('Show references to check', () => {
      resetView();
      byId('narrow').value = 'citations';
      renderSummary();
      changeView(true);
      byId('narrow').focus();
    }, 'link'));
  }
  let cursor = 0;
  const more = control('Show more issues', draw, 'link');
  function draw() {
    more.remove();
    for (const issue of issues.slice(cursor, cursor + 50)) {
      const info = issue.reason + ' · ' + issue.label + ' · Paragraph ' + (issue.paragraph + 1) +
        (issue.candidates.length ? ' · References ' + issue.candidates.slice(0, 10).join(', ') : '');
      const line = element('p', info, 'finding');
      if (!isBrowser) line.append(control('Locate citation', () => locateCitation(issue), 'link'));
      panel.append(line);
    }
    cursor += 50;
    if (cursor < issues.length) panel.append(more);
  }
  draw();
}
