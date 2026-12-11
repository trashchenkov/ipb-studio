// Exercise the actual Pages links for eight manually submitted calculations.
// Only the indexes use a request client. Every result comes from a click.
'use strict';
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('playwright');
const releaseCheck = require('./live-site-release.cjs');

const site = 'https://trashchenkov.github.io/ipb-studio/';
const fixtures = path.resolve(__dirname, '../docs/experiments/manual-six-modes-2026-12-09');
const modes = ['harmonic', 'fault', 'coupled', 'distributed', 'network', 'return-network'];
const out = path.resolve(process.argv[2] || 'browser/live-downloads');
const sha = data => crypto.createHash('sha256').update(data).digest('hex');
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));

const thermalArchive = 'studies/shell-network-thermal/';

async function getManifest(context, thermal = false) {
  const response = await context.request.get(site + (thermal ? thermalArchive : 'reports/') + 'index.json', {
    headers: {'Cache-Control':'no-cache'}, maxRedirects:0
  });
  assert.equal(response.status(), 200);
  const bytes = await response.body();
  const index = JSON.parse(bytes);
  assert.equal(index.schema, thermal ? 'ipb-shell-network-thermal-index-v1' : 'ipb-report-index-v1');
  if (!thermal) assert.match(index.generator_sha, /^[0-9a-f]{40}$/);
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
  return saveFile(download, url, suggested, dest, expectedHash);
}

async function saveFile(download, url, suggested, dest, expectedHash) {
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

// Thermal archive buttons verify the response with Web Crypto before creating a blob.
async function captureThermal(browser, release, index, mode, runId) {
  const old = read(path.join(fixtures, '..', 'manual-publication-' + runId, 'acceptance.json'));
  const id = old.archive.id;
  const matches = index.entries.filter(item => item.id === id);
  assert.equal(matches.length, 1);
  const entry = matches[0];
  assert.equal(entry.run_id, runId);
  assert.equal(entry.run_attempt, old.source_run.run_attempt);
  assert.equal(entry.source_commit_sha, old.source_run.head_sha);
  const url = site + 'shell-network-thermal.html?id=' + encodeURIComponent(id);
  const dir = path.join(out, mode);
  fs.mkdirSync(dir);
  const {page,guard,errors}=await releaseCheck.openCoherentPage(browser,site,release,url,async page=>{
    await page.locator('#ntLinks button').first().waitFor({state:'visible'});
    assert.equal(await page.locator('#ntSelect').inputValue(),id);
  });
  try {
    assert.equal(page.url(), url);
    assert.equal(await page.locator('#ntSelect').inputValue(), id);
    const record = {mode, url, selected:id, run_id:runId, run_attempt:entry.run_attempt};
    for (const [key, file, name] of [['json','result.json','Полный результат JSON'],
      ['pdf','report.pdf','Скачать PDF'], ['request','request.json','Исходное задание JSON']]) {
      const expected = old.archive.files[file];
      assert.equal(entry.files_sha256[file], expected.sha256);
      const src = site + thermalArchive + id + '/' + file;
      const button = page.locator('#ntLinks').getByRole('button', {name, exact:true});
      const [response,download] = await Promise.all([
        page.waitForResponse(src), page.waitForEvent('download'), button.click()
      ]);
      assert.equal(response.status(), 200);
      assert.equal(sha(await response.body()), expected.sha256);
      assert(download.url().startsWith('blob:' + new URL(site).origin + '/'));
      record[key] = await saveFile(download, src, file, path.join(dir,file), expected.sha256);
      assert.equal(record[key].bytes, expected.bytes);
      assert.equal(await page.locator('#ntDownloadStatus').textContent(), 'SHA-256 файла подтверждён.');
    }
    assert.equal(await page.locator('#ntSelect').inputValue(), id);
    await guard.assertCoherent();
    assert.deepEqual(errors, []);
    console.log(mode, id, 'result, report and request saved and verified');
    return record;
  } finally { await page.close(); }
}

async function capture(browser, release, manifest, mode) {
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
  const scope = distributed ? '#distViewA' : '#netLinks';
  const selected = femm ? '#resultSelect' : distributed ? '#distA' : '#netSelect';
  const expected = femm ? 'github-' + run.id : id;
  const jsonSelector = femm ? '#downloadResultJson' : scope + ' a[download][href$="/result.json"]';
  const pdfSelector = femm ? '#downloadResultPdf' : scope + ' a[download][href$=".pdf"]';
  const {page,guard,errors}=await releaseCheck.openCoherentPage(browser,site,release,url,async page=>{
    try {
      await page.waitForFunction(({selected,expected,jsonSelector,href}) =>
        document.querySelector(selected)?.value === expected &&
        document.querySelector(jsonSelector)?.href === href,
        {selected,expected,jsonSelector,href:new URL(entry.source,site).href});
    } catch(error) {
      // Capture the real page state without replacing a failure by a pass.
      console.error('Page not ready:',mode,await page.evaluate(({selected,jsonSelector})=>({
        selected:document.querySelector(selected)?.value,
        href:document.querySelector(jsonSelector)?.href,
        status:document.querySelector('#distArchiveStatus,#netStatus,#githubRunState')?.textContent
      }),{selected,jsonSelector}));
      await page.screenshot({path:path.join(dir,'readiness-failure.png')}).catch(()=>{});
      throw error;
    }
  });
  try {
    assert.equal(page.url(), url);
    const json = await saveClick(page, jsonSelector, entry.source,
      path.join(dir,'result.json'), entry.source_sha256);
    assert.equal(json.bytes, old.archive.public_json.bytes);
    const pdf = await saveClick(page, pdfSelector, 'reports/' + entry.path,
      path.join(dir,'report.pdf'), entry.pdf_sha256);
    assert.equal(await page.locator(selected).inputValue(), expected);
    await guard.assertCoherent();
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
    const release=await releaseCheck.waitForRelease(context,site,process.env.EXPECTED_GENERATOR_SHA||'');
    const {index,bytes} = await getManifest(context);
    const thermal = await getManifest(context,true);
    releaseCheck.verifyBytes(release.manifest,'reports/index.json',bytes);
    releaseCheck.verifyBytes(release.manifest,thermalArchive+'index.json',thermal.bytes);
    assert.equal(index.generator_sha,release.manifest.generator_sha);
    const records = [];
    for (const mode of modes) records.push(await capture(browser,release,index,mode));
    const thermalRecords = [
      await captureThermal(browser,release,thermal.index,'shell-network-thermal',48257782604),
      await captureThermal(browser,release,thermal.index,'return-network-thermal',48217775495)
    ];
    await releaseCheck.assertSameRelease(context,site,release);
    const [after, thermalAfter] = await Promise.all([getManifest(context), getManifest(context,true)]);
    assert(bytes.equals(after.bytes), 'Deployment changed during downloads');
    assert(thermal.bytes.equals(thermalAfter.bytes), 'Thermal archive changed during downloads');
    const evidence = {schema:'ipb-live-downloads-v1', site, generator_sha:index.generator_sha,
      reports_index_sha256:sha(bytes), site_release_sha256:sha(release.bytes), verified_at:new Date().toISOString(),
      chromium:browser.version(), playwright:require('playwright/package.json').version,
      test_commit:process.env.GITHUB_SHA, workflow_run_id:process.env.GITHUB_RUN_ID,
      workflow_run_attempt:process.env.GITHUB_RUN_ATTEMPT, records,
      thermal_index_sha256:sha(thermal.bytes), thermal_records:thermalRecords};
    fs.writeFileSync(path.join(out,'site-release.json'),release.bytes);
    fs.writeFileSync(path.join(out,'thermal-index.json'),thermal.bytes);
    fs.writeFileSync(path.join(out,'reports-index.json'),bytes);
    fs.writeFileSync(path.join(out,'downloads.json'),JSON.stringify(evidence,null,2)+'\n');
  } finally { await browser.close(); }
})().catch(error => {console.error(error); process.exitCode=1;});
