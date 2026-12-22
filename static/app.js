const $ = s => document.querySelector(s), app = $('#app');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
let S = {docs: [], samples: [], names: {}, required: [], ai: false}, cur = null, busy = null, rejecting = false;
const doc = () => S.docs.find(d => d.id === cur);

async function api(path, opt) {
  let r;
  try { r = await fetch('/api' + path, opt); } catch { throw Error('No connection to the server. Try again.'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw Error(typeof j.detail === 'string' ? j.detail : 'Something went wrong. Try again.');
  return j;
}
const post = (p, b) => api(p, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(b ?? {})});
let tt;
function toast(m) { const t = $('#toast'); t.textContent = m; t.classList.add('on'); clearTimeout(tt); tt = setTimeout(() => t.classList.remove('on'), 4500); }
async function refresh() { S = await api('/state'); }

async function readAll(jobs) {   // jobs: [label, run]
  let first = null, failed = null;
  for (const [i, [name, run]] of jobs.entries()) {
    busy = {name, i: i + 1, n: jobs.length}; draw();
    try { const d = await run(); first ??= d.id; await refresh(); if (!doc()) cur = d.id; }
    catch (e) { failed = `${name}: ${e.message}`; }
  }
  busy = null;
  if (first) cur = first;
  draw();
  if (failed) toast(failed);
}
const sample = i => [S.samples[i].name, () => post('/samples/' + i)];
const used = () => new Set(S.docs.map(d => d.name));
function upload(files) {
  readAll([...files].slice(0, 10).map(f => [f.name, () => { const b = new FormData(); b.append('file', f); return api('/upload', {method: 'POST', body: b}); }]));
}

function draw() {
  $('#clear').hidden = !S.docs.length;
  app.classList.toggle('empty', !S.docs.length);
  if (!S.docs.length) { $('#queue').innerHTML = $('#panel').innerHTML = ''; $('#paper').innerHTML = busy ? waiting() : start(); $('#paper').style.padding = 0; return; }
  $('#paper').style.padding = '';
  queue(); paper(); panel();
}
const waiting = () => `<div class="wait"><b>Reading ${esc(busy.name)}</b><span>${busy.i} of ${busy.n}. About 5 seconds each.</span><div class="bar"><i></i></div></div>`;

function start() {
  return `<div class="start"><div>
    <h1>Stop typing in scanned invoices.</h1>
    <p>Upload a scan. ScanProof reads the ten values, checks the maths, and <mark>marks where each one is printed</mark>.</p>
    <p>Each value is confirmed by a second read or by a rule. If they don't agree, it asks you instead of guessing.</p>
    <button class="main go" data-all>Read the ${S.samples.length} sample scans</button>
    <p class="small" style="margin-top:22px">Sample companies and numbers are invented. Your uploads are visible only in this browser and deleted after a day.${S.ai ? ' Scans are sent to Google Gemini for reading, so use sample data only.' : ''}</p>
  </div><div class="samples"><ol>${S.samples.map((s, i) => `<li><div><b>${esc(s.name)}</b><span>${esc(s.about)}</span></div><button data-sample="${i}">Read</button></li>`).join('')}</ol>
    <button class="drop" data-upload>Drop your own scan here, or choose a file<br><span class="small">PDF, JPG or PNG, up to 10 MB</span></button></div></div>`;
}

function status(d) {
  if (d.queue === 'approved') return '<span class="ok">Approved</span>';
  if (d.queue === 'rejected') return '<span>Rejected</span>';
  if (d.queue === 'ready') return '<span class="ok">Ready to approve</span>';
  const n = d.to_check.length, p = d.problems.length;
  return `<span class="bad">${[p && `${p} problem${p > 1 ? 's' : ''}`, n && `${n} to check`].filter(Boolean).join(', ')}</span>`;
}
function queue() {
  const g = [['Needs you', 'review'], ['Ready to approve', 'ready'], ['Done', 'done']];
  const at = d => d.status === 'open' ? d.queue : 'done', left = S.samples.map((s, i) => i).filter(i => !used().has(S.samples[i].name));
  $('#queue').innerHTML = g.map(([t, k]) => { const l = S.docs.filter(d => at(d) === k); return l.length ? `<h2>${t} (${l.length})</h2>` + l.map(d =>
    `<button class="item" data-doc="${d.id}" aria-current="${d.id === cur}"><b>${esc(d.fields.company_name.value || d.name)}</b>${status(d)}</button>`).join('') : ''; }).join('') +
    (busy ? `<h2>Reading ${busy.i} of ${busy.n}</h2><p style="margin:0 8px">${esc(busy.name)}</p><div class="bar" style="margin:10px 8px;width:auto"><i></i></div>` :
    `<div class="adds"><button data-upload>Upload a scan</button>${left.length ? '<button class="quiet" data-all>Read the other samples</button>' : ''}</div>`);
}
function paper() {
  const d = doc(), {width: W, height: H} = d.meta, el = $('#paper');
  if (el.dataset.id === d.id + JSON.stringify(Object.values(d.fields).map(f => f.state))) return;
  const keep = el.dataset.id?.startsWith(d.id) ? el.scrollTop : 0;
  el.dataset.id = d.id + JSON.stringify(Object.values(d.fields).map(f => f.state));
  el.innerHTML = `<div class="sheet"><img src="/api/docs/${d.id}/page" width="${W}" height="${H}" alt="Scan of ${esc(d.name)}">` + Object.entries(d.fields).filter(([, f]) => f.box).map(([k, f]) => {
    const [x, y, w, h] = f.box, p = 7;
    return `<button class="spot ${f.state === 'check' ? 'check' : ''}" data-spot="${k}" aria-label="${esc(S.names[k])}" title="${esc(S.names[k])}: ${esc(f.value || 'not readable')}" style="left:${(x - p) / W * 100}%;top:${(y - p) / H * 100}%;width:${(w + 2 * p) / W * 100}%;height:${(h + 2 * p) / H * 100}%"></button>`;
  }).join('') + '</div>';
  el.scrollTop = keep;
}
function clip(d, f, k) {
  if (!f.box) return '<button class="clip" disabled>Not found</button>';
  let [x, y, w, h] = f.box; if (!f.value) { y += h * .9; h *= 1.9; w = Math.max(w * 1.6, h * 5); }  // unreadable: show the spot next to the label
  const hh = 38, s = Math.min(24 / h, 178 / (w + 8)), W = d.meta.width;
  return `<button class="clip" data-spot="${k}" aria-label="Show on the scan" style="background-image:url(/api/docs/${d.id}/page);background-size:${W * s}px auto;background-position:${-(x - 4) * s}px ${-(y * s) + (hh - h * s) / 2}px"></button>`;
}
const show = (k, v) => v && k.endsWith('date') ? v.split('-').reverse().join('/') : v ?? '';
function row(d, k) {
  const f = d.fields[k], off = d.status !== 'open', c = f.state === 'check';
  const tag = {sure: 'Confirmed', check: 'Please check', person: 'Checked by you', empty: ''}[f.state];
  return `<div class="field ${c ? 'check' : ''}"><label for="f-${k}"><span>${esc(S.names[k])}</span><i>${tag}</i></label>
    <div class="pair">${clip(d, f, k)}<input id="f-${k}" data-field="${k}" value="${esc(show(k, f.value))}" ${off ? 'disabled' : ''} autocomplete="off" placeholder="${c ? 'Type what you see' : ''}"></div>
    ${c ? `<p class="why">${esc(f.why)}</p>${f.value && !off ? `<button class="confirm" data-confirm="${k}">It's correct</button>` : ''}` : ''}</div>`;
}
function panel() {
  const d = doc(), ks = Object.keys(S.names), need = ks.filter(k => d.fields[k].state === 'check' || (d.problems.some(p => p.fields.includes(k)) && d.status === 'open')), rest = ks.filter(k => !need.includes(k));
  const ok = !d.problems.length && !d.to_check.length, sc = $('.scroll')?.dataset.id === d.id ? $('.scroll').scrollTop : 0;
  $('#panel').innerHTML = `<div class="scroll" data-id="${d.id}"><h1>${esc(d.fields.company_name.value || 'Unknown supplier')}</h1>
    <p class="meta">${esc(d.name)}. Read in ${d.meta.seconds} s${Math.abs(d.meta.tilt) >= .3 ? `, straightened by ${Math.abs(d.meta.tilt)}°` : ''}.</p>
    ${d.meta.note ? `<p class="note">${esc(d.meta.note)}</p>` : ''}
    ${d.status === 'open' ? d.problems.map(p => `<p class="note">${esc(p.message)}</p>`).join('') : ''}
    ${d.status === 'open' && ok ? '<p class="note good">Every value is confirmed and all checks pass.</p>' : ''}
    ${need.length ? `<h2>Look at ${need.length === 1 ? 'this one' : `these ${need.length}`}</h2>` + need.map(k => row(d, k)).join('') : ''}
    <h2>${need.length ? 'Already read' : 'All values'}</h2>${rest.map(k => row(d, k)).join('')}
    <details><summary>History</summary><ol>${d.history.map(h => `<li>${esc(h.what)} <time>${new Date(h.at).toLocaleTimeString([], {hour: '2-digit', minute: '2-digit'})}</time></li>`).join('')}</ol></details></div>
    <div class="foot">${foot(d, ok)}</div>`;
  $('.scroll').scrollTop = sc;
}
function foot(d, ok) {
  if (d.status !== 'open') return `<p>${esc(d.history.at(-1).what)}</p><div class="acts"><button data-act="reopen">Reopen</button></div>`;
  if (rejecting) return `<label for="reason">Why are you rejecting it?</label><div class="acts"><input id="reason" maxlength="300"><button data-act="reject">Reject</button><button class="quiet" data-cancel>Cancel</button></div>`;
  return `${ok ? '' : `<p>You can approve once the open points above are solved.</p>`}<div class="acts"><button data-reject>Reject</button><button class="main" data-act="approve" ${ok ? '' : 'disabled'}>Approve</button></div>`;
}

function focusSpot(k, scroll = true) {
  document.querySelectorAll('.spot.on').forEach(e => e.classList.remove('on'));
  const s = $(`.spot[data-spot="${k}"]`);
  if (s) { s.classList.add('on'); if (scroll) s.scrollIntoView({block: 'center', behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth'}); }
}
function put(d) { return refresh().then(() => { cur = d.id; draw(); }); }
async function saveField(k, v, next) {
  try { await put(await post(`/docs/${cur}/field`, {field: k, value: v || null})); }
  catch (e) { toast(e.message); return; }
  if (next) { const n = $('.field.check input'); if (n) n.focus(); else $('[data-act=approve]')?.focus(); }
}
document.addEventListener('click', async e => {
  const t = e.target.closest('button'); if (!t) return;
  const D = t.dataset;
  if (busy && ('all' in D || 'sample' in D || 'upload' in D)) return;
  if ('all' in D) return readAll(S.samples.map((s, i) => i).filter(i => !used().has(S.samples[i].name)).map(sample));
  if (D.sample) return readAll([sample(+D.sample)]);
  if ('upload' in D) return $('#file').click();
  if (D.doc) { cur = D.doc; rejecting = false; return draw(); }
  if (D.spot) { const i = $('#f-' + D.spot); focusSpot(D.spot, t.classList.contains('clip')); if (t.classList.contains('spot')) { i.scrollIntoView({block: 'center'}); i.focus({preventScroll: true}); } return; }
  if (D.confirm) return saveField(D.confirm, $('#f-' + D.confirm).value, true);
  if ('reject' in D) { rejecting = true; panel(); return $('#reason').focus(); }
  if ('cancel' in D) { rejecting = false; return panel(); }
  if (D.act) {
    const id = cur;
    try {
      await post(`/docs/${id}/decide`, {action: D.act, reason: $('#reason')?.value ?? ''});
      rejecting = false; await refresh();
      if (D.act !== 'reopen') { const n = S.docs.find(d => d.status === 'open'); if (n) cur = n.id; toast({approve: 'Approved.', reject: 'Rejected.'}[D.act]); }
      draw();
    } catch (x) { toast(x.message); }
  }
});
document.addEventListener('focusin', e => { if (e.target.dataset?.field) focusSpot(e.target.dataset.field); });
document.addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  if (e.target.id === 'reason') return $('[data-act=reject]').click();
  const k = e.target.dataset?.field; if (k) { e.preventDefault(); e.target.dataset.saved = 1; saveField(k, e.target.value, true); }
});
document.addEventListener('change', e => { const k = e.target.dataset?.field; if (k && !e.target.dataset.saved) saveField(k, e.target.value); });
$('#file').onchange = e => { if (e.target.files.length) upload(e.target.files); e.target.value = ''; };
addEventListener('dragover', e => { e.preventDefault(); document.body.classList.add('drag'); });
addEventListener('dragleave', e => { if (!e.relatedTarget) document.body.classList.remove('drag'); });
addEventListener('drop', e => { e.preventDefault(); document.body.classList.remove('drag'); if (!busy && e.dataTransfer.files.length) upload(e.dataTransfer.files); });
$('#clear').onclick = async () => { if (busy) return; try { await post('/clear'); cur = null; await refresh(); $('#paper').dataset.id = ''; draw(); } catch (e) { toast(e.message); } };
$('#openResults').onclick = async () => {
  try {
    const all = await api('/results'), r = all.gemini && S.ai ? all.gemini : all.rules;
    $('#resultsBody').innerHTML = r ? results(r) : '<p>No results yet.</p>'; $('#results').showModal();
  } catch (e) { toast(e.message); }
};
$('#results').onclick = e => { if (e.target.id === 'results' || e.target.closest('[data-close]')) $('#results').close(); };
function results(r) {
  const g = (k, n) => { const x = r.by_group[k]; return `<tr><td>${n}</td><td>${x.ok} of ${x.n}</td><td>${(100 * x.ok / x.n).toFixed(1)}%</td></tr>`; };
  const slip = r.errors.filter(e => !e.caught);
  return `<h1 tabindex="-1" autofocus>${r.right} of ${r.fields} values right</h1><p class="meta">On ${r.invoices} scans it was not tuned on. The scans are computer-made, with invented suppliers, then tilted, blurred and stamped.</p>
  <div class="nums"><div><b>${r.accuracy}%</b>read correctly</div><div><b>${r.slipped}</b>mistake${r.slipped === 1 ? '' : 's'} not flagged to a person</div><div><b>${r.ready_and_fully_right} of ${r.ready_without_edits}</b>invoices marked ready were fully right</div></div>
  <h2>Where it does better and worse</h2><div class="tab"><table><tr><th>Scans</th><th>Right</th><th></th></tr>${g('tidy', 'Tidy scan')}${g('ordinary', 'Ordinary scan')}${g('rough', 'Rough photocopy')}${g('F', 'New design 1, never seen before')}${g('G', 'New design 2, never seen before')}</table></div>
  <h2>${slip.length ? 'Mistakes it did not flag' : 'It flagged every mistake'}</h2>${slip.length ? `<div class="tab"><table><tr><th>File</th><th>Value</th><th>Printed</th><th>Read</th></tr>${slip.map(e => `<tr><td>${esc(e.file)}</td><td>${esc(S.names[e.field])}</td><td class="v">${esc(e.printed ?? 'nothing')}</td><td class="v">${esc(e.read ?? 'nothing')}</td></tr>`).join('')}</table></div>` : ''}
  <p style="margin:24px 0 0"><button data-close>Close</button></p>`;
}
refresh().then(() => { cur = S.docs.find(d => d.queue === 'review')?.id ?? S.docs[0]?.id; draw(); }).catch(e => { $('#paper').innerHTML = `<div class="wait"><b>${esc(e.message)}</b></div>`; });
