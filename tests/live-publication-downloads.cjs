// Exercise the actual Pages links for the six manually submitted calculations.
// Only the manifest is read with a request client. Every result comes from a click.
'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');

const site = 'https://trashchenkov.github.io/ipb-studio/';
const fixtures = path.resolve(__dirname, '../docs/experiments/manual-six-modes-2026-12-09');
const modes = ['harmonic', 'fault', 'coupled', 'distributed', 'network', 'return-network'];
const out = path.resolve(process.argv[2] || 'browser/live-downloads');
const sha = data => crypto.createHash('sha256').update(data).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));

async function getManifest(context) {
  const response = await context.request.get(site + 'reports/index.json', {
    headers: {'Cache-Control':'no-cache'}, maxRedirects:0
  });
  assert.equal(response.status(), 200);
  const bytes = await response.body();
  const index = JSON.parse(bytes);
  assert.equal(index.schema, 'ipb-report-index-v1');
  assert.match(index.generator_sha, /^[0-9a-f]{40}$/);
  return {index, bytes};
}

async function saveClick(page, selector, relative, dest, expectedHash) {
  const link = page.locator(selector);
  const url = new URL(relative, site).href;
  await link.waitFor({state:'visible'});
  assert.equal(await link.evaluate(a => a.href), url);
  const suggested = await link.getAttribute('download');
  assert(suggested && suggested.endsWith(path.extname(dest)));
  const [download] = await Promise.all([page.waitForEvent('download'), link.click()]);
  assert.equal(download.url(), url);
  assert.equal(download.suggestedFilename(), suggested);
  assert.equal(await download.failure(), null);
  await download.saveAs(dest);
  const bytes = fs.readFileSync(dest);
  assert.equal(sha(bytes), expectedHash, 'Saved file does not match manifest: ' + url);
  if (dest.endsWith('.pdf')) assert.equal(bytes.subarray(0,5).toString(), '%PDF-');
  else JSON.parse(bytes);
  return {url, suggested_filename:suggested, file:path.basename(dest),
    bytes:bytes.length, sha256:sha(bytes), native_download_event:true};
}

async function capture(browser, manifest, mode) {
  const fixture = path.join(fixtures, mode);
  const old = read(path.join(fixture, 'acceptance.json'));
  const run = old.source_run;
  const id = old.archive.id;
  const distributed = mode === 'distributed';
  const network = mode === 'network' || mode === 'return-network';
  const femm = !network && !distributed;
  const expectedId = 'run-' + run.id + (femm ? '' : '/attempt-' + run.run_attempt + '/user');
  assert.equal(id, expectedId);
  const matches = manifest.entries.filter(item => item.run_id === run.id &&
    item.source === old.archive.path && item.path === old.public_pdf.path);
  assert.equal(matches.length, 1, 'Missing or duplicate report for ' + id);
  const entry = matches[0];
  assert.equal(entry.source_sha256, old.archive.public_json.sha256);
  if (manifest.generator_sha === old.public_pdf.generator_sha)
    assert.equal(entry.pdf_sha256, old.public_pdf.sha256);
  const url = site + (femm ? 'index.html?run=' + run.id + '#results' :
    (distributed ? 'distributed-thermal' : 'network-results') + '.html?id=' + encodeURIComponent(id));
  assert.equal(url, read(path.join(fixture, 'browser.json')).url);
  const dir = path.join(out, mode);
  fs.mkdirSync(dir);
  const page = await browser.newPage({acceptDownloads:true});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  try {
    const response = await page.goto(url, {waitUntil:'domcontentloaded'});
    assert.equal(response.status(), 200);
    const scope = distributed ? '#distViewA' : '#netLinks';
    const selected = femm ? '#resultSelect' : distributed ? '#distA' : '#netSelect';
    const expected = femm ? 'github-' + run.id : id;
    const jsonSelector = femm ? '#downloadResultJson' : scope + ' a[download][href$="/result.json"]';
    const pdfSelector = femm ? '#downloadResultPdf' : scope + ' a[download][href$=".pdf"]';
    await page.waitForFunction(({selected,expected,jsonSelector,href}) =>
      document.querySelector(selected)?.value === expected &&
      document.querySelector(jsonSelector)?.href === href,
      {selected,expected,jsonSelector,href:new URL(entry.source,site).href});
    assert.equal(page.url(), url);
    const json = await saveClick(page, jsonSelector, entry.source,
      path.join(dir,'result.json'), entry.source_sha256);
    assert.equal(json.bytes, old.archive.public_json.bytes);
    const pdf = await saveClick(page, pdfSelector, 'reports/' + entry.path,
      path.join(dir,'report.pdf'), entry.pdf_sha256);
    assert.equal(await page.locator(selected).inputValue(), expected);
    assert.deepEqual(errors, []);
    console.log(mode, id, json.bytes, pdf.bytes, 'bytes verified after two browser downloads');
    return {mode, url, selected:expected, run_id:run.id, run_attempt:run.run_attempt,
      original_pdf_identical:pdf.sha256 === old.public_pdf.sha256, json, pdf};
  } finally { await page.close(); }
}

(async () => {
  fs.mkdirSync(path.dirname(out), {recursive:true});
  fs.mkdirSync(out);
  const browser = await chromium.launch({headless:true});
  try {
    const context = await browser.newContext();
    const {index,bytes} = await getManifest(context);
    const expected = process.env.EXPECTED_GENERATOR_SHA;
    if (expected) assert.equal(index.generator_sha,expected,'Unexpected Pages deployment');
    const records = [];
    for (const mode of modes) records.push(await capture(browser,index,mode));
    const after = await getManifest(context);
    assert(bytes.equals(after.bytes), 'Deployment changed during downloads');
    const evidence = {schema:'ipb-live-downloads-v1', site, generator_sha:index.generator_sha,
      reports_index_sha256:sha(bytes), verified_at:new Date().toISOString(),
      chromium:browser.version(), playwright:require('playwright/package.json').version,
      test_commit:process.env.GITHUB_SHA, workflow_run_id:process.env.GITHUB_RUN_ID,
      workflow_run_attempt:process.env.GITHUB_RUN_ATTEMPT, records};
    fs.writeFileSync(path.join(out,'reports-index.json'),bytes);
    fs.writeFileSync(path.join(out,'downloads.json'),JSON.stringify(evidence,null,2)+'\n');
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode=1;});
