// Run with node tests/browser-design-selection.cjs and Playwright's Chromium.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');

const root = path.resolve(__dirname, '..');
const server = http.createServer((req, res) => {
  const file = new URL(req.url, 'http://localhost').pathname.slice(1);
  if (file === 'results/index.json') {
    res.setHeader('Content-Type', 'application/json');
    return res.end(JSON.stringify({schema: 'ipb-results-index-v1', runs: []}));
  }
  if (!/^(index\.html|[\w-]+\.js)$/.test(file) || !fs.existsSync(path.join(root, file))) {
    res.writeHead(404);
    return res.end();
  }
  res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript' : 'text/html; charset=utf-8');
  fs.createReadStream(path.join(root, file)).pipe(res);
});

// Use the exposed form, generated JSON and file import, without accessing the app's state.
async function exerciseSelection(reloaded) {
  const get = selector => {
    const node = document.querySelector(selector);
    if (!node) throw Error('Missing ' + selector);
    return node;
  };
  const check = (condition, message) => { if (!condition) throw Error(message); };
  const open = name => get('[data-page="' + name + '"]').click();
  const fill = (selector, value) => {
    const input = get(selector);
    check(!input.disabled, 'Disabled ' + selector);
    input.value = value;
    for (const type of ['input', 'change']) input.dispatchEvent(new Event(type, {bubbles: true}));
  };
  const verdicts = (...expected) => {
    const actual = [...document.querySelectorAll('#selectionRows [data-verdict]')].map(e => e.dataset.verdict);
    check(actual.sort().join() === expected.sort().join(), 'Expected ' + expected + ', got ' + actual);
  };
  const goals = (...expected) => {
    const active = ['Width', 'Gap', 'Metal', 'Loss', 'PhaseLoss'].filter(key => get('#selectionGoal' + key).checked);
    check(active.join() === expected.join(), 'Expected goals ' + expected + ', got ' + active);
  };
  const ranks = (...expected) => {
    const front = get('#selectionFront');
    check(front.getClientRects().length > 0, 'Ranking table is hidden');
    const actual = [...front.querySelectorAll('[data-rank]')].map(e => e.dataset.rank);
    check(actual.join() === expected.join(), 'Expected ranks ' + expected + ', got ' + actual);
  };
  const outcomes = (strategy, ...expected) => {
    const sweep = get('#selectionSweep');
    check(sweep.getClientRects().length > 0, 'Sweep results are hidden');
    const actual = [...sweep.querySelectorAll('tbody tr[data-band]')].map(band =>
      band.querySelector('[data-strategy="' + strategy + '"]')?.dataset.outcome);
    check(actual.join() === expected.join(), strategy + ' expected ' + expected + ', got ' + actual);
  };
  const originalProject = get('#projectSelect').value;
  open('selection');
  if (reloaded) {
    verdicts('conditional', 'fail');
    goals('Width', 'Metal');
    check(get('#selectionSweepAxis').value === 'width+gap', 'Reload lost the joint sweep');
    check(get('#selectionPhaseLoss').value === '40', 'Reload lost the per-phase limit');
    fill('#selectionSweepAxis', 'width');
    open('design');
    get('#newLocalProject').click();
    check(get('#projectSelect').value !== originalProject, 'New project was not activated');
    open('selection');
    check(!get('#selectionLoss').value && !get('#selectionPitches').value, 'Project inherited selection limits');
    check(!get('#selectionPhaseLoss').value, 'New project inherited the per-phase limit');
    goals();
    check(!get('#selectionSweepAxis').value, 'New project inherited the selected sweep');
    open('design');
    fill('#projectSelect', originalProject);
    open('selection');
    verdicts('conditional', 'fail');
    goals('Width', 'Metal');
    check(get('#selectionSweepAxis').value === 'width', 'Switching projects lost the selected sweep');
    check(get('#selectionPhaseLoss').value === '40', 'Switching projects lost the per-phase limit');
    fill('#selectionSweepAxis', '');
    fill('#selectionLoss', '120');
    verdicts('pass', 'fail');
    ranks('pareto', 'excluded');
    fill('#selectionWidth', '5400');
    verdicts('pass', 'unknown');
    // Build a three-design archive with the widest design entering first.
    fill('#selectionGap', '100');
    fill('#selectionPitches', '1600;1616.2');
    fill('#selectionCurrents', '19100');
    fill('#selectionSweepAxis', 'phaseLoss');
    for (const watts of [20,15]) {
      check(!document.querySelector('[data-pair-study]'), 'Incomplete data produced a pair ranking');
      get('#selectionRows [data-action="calculate"]').click();
      await importLoss(watts);
      open('selection');
    }
    const pairs = get('#selectionSweep [data-pair-study]');
    const pattern = [...pairs.querySelectorAll('[data-width-band]')].map(tr =>
      [...tr.querySelectorAll('[data-outcome]')].map(td => td.dataset.outcome).join('/')).join(',');
    check(pattern === 'none/none/none,empty/full/full,full/feasible/full,full/full/feasible', pattern);
    check(pairs.innerText.includes('+222 мм') && pairs.innerText.includes('+32,4 мм'), 'Wrong width loss');
    fill('#selectionPhaseLoss', '20');
    verdicts('pass', 'fail', 'fail');
    check(get('[data-width-band="1"]').innerText.includes('Текущий предел'), 'Threshold equality');
    fill('#selectionCurrents', '19100;20100');
    check(!document.querySelector('[data-pair-study]'), 'Incomplete second current left a stale pair table');
    return;
  }

  const catalog = get('#selectionCatalog');
  catalog.open = true;
  const details = () => get('#selectionCatalog [data-cell-info]').textContent;
  check(details().includes('Решение потеряно') && details().includes('ТЭНЕ-10-4000-180'),
    'Wrong 10 kV sample or nominal Pareto set');
  fill('#selectionCatalog [data-strategy-select]', 'feasible');
  check(details().includes('Весь фронт сохранён'), 'The 180 kA option was not kept');
  fill('#selectionCatalog [data-catalog-limit="dynamic"]','120');
  check(details().includes('Остались только допустимые'), 'The 128 kA option has a better mass bound');
  fill('#selectionCatalog [data-catalog-series]', '1');
  check(details().includes('ТЭНЕ-20-2000-375') && details().includes('Решение потеряно'),
    'The middle 20 kV rating is indispensable');
  fill('#selectionCatalog [data-catalog-series]', '2');
  check(details().includes('ТЭНЕ-20-5000-375'), '5000 A group should admit 375 kA');
  check(get('#selectionPitches').value === '' && get('#projectSelect').value === originalProject,
    'Catalog probes must not change the editor');
  catalog.open = false;

  get('#selectionCapture').click();
  fill('#selectionPitches', '1900');
  verdicts('unrated', 'unrated');
  fill('#selectionWidth', '5000');
  verdicts('pass', 'fail');
  get('#selectionRemember').click();
  fill('#selectionWidth', '5400');
  verdicts('pass', 'pass');
  check(get('#selectionReference').textContent.includes('5000'), 'Reference lost the original limit');
  fill('#selectionWidth', '-1');
  verdicts();
  check(get('#selectionMessage').textContent, 'Invalid limit silently accepted');
  fill('#selectionWidth', '5400');
  fill('#selectionGap', '300');
  verdicts('fail', 'pass');
  fill('#selectionGap', '228.6');
  verdicts('pass', 'pass');
  // Increasing pitch trades width for clearance while keeping metal area fixed.
  goals();
  get('#selectionGoalWidth').click();
  ranks('pareto', 'dominated');
  get('#selectionRemember').click();
  fill('#selectionGap', '300');
  ranks('excluded', 'pareto');
  check(get('#selectionRevision').textContent.includes('Парето · 0 из 1') &&
    get('#selectionRevision').textContent.includes('Весь список · 1 из 2'), 'Wrong survival counts');
  fill('#selectionGap', '228.6');
  const pair = get('#selectionPair');
  pair.open = true;
  const freeze = pair.querySelector('[data-action="freeze"]');
  check(freeze.disabled, 'Empty sets accepted');
  pair.querySelectorAll('[data-set="regular"]')[0].click();
  check(freeze.disabled, 'Unequal sets accepted');
  pair.querySelectorAll('[data-set="reserve"]')[1].click();
  check(!freeze.disabled, 'Distinct equal sets rejected');
  freeze.click();
  fill('#selectionGap', '300');
  check(!pair.querySelector('[data-set]') && get('#selectionRemember').disabled, 'Selection is not frozen');
  check(pair.innerText.includes('Решение потеряно') && pair.innerText.includes('Есть решение'),
    'Expected only the reserve to survive');
  fill('#selectionGap', '228.6');
  pair.querySelector('[data-action="reset-sets"]').click();
  check(!get('#selectionRemember').disabled && !get('#selectionReference').textContent, 'Stale baseline');
  pair.open = false;
  // The second pitch is needed once the smaller clearance no longer suffices.
  fill('#selectionSweepAxis', 'gap');
  outcomes('pareto', 'full', 'empty', 'none');
  outcomes('reserve', 'full', 'full', 'none');
  get('#selectionGoalGap').click();
  ranks('pareto', 'pareto');
  outcomes('pareto', 'full', 'full', 'none');
  get('#selectionGoalGap').click();
  outcomes('pareto', 'full', 'empty', 'none');
  fill('#selectionSweepAxis', 'loss');
  check(get('#selectionSweep [data-incomplete]').getClientRects().length > 0 &&
    !document.querySelector('#selectionSweep tbody tr[data-band]'), 'Missing losses left a stale sweep');
  verdicts('pass', 'pass');
  ranks('pareto', 'dominated');

  // Combining the two thresholds leaves three feasible cells. Only the wider
  // pitch fits the middle clearance band and the most permissive width band.
  fill('#selectionSweepAxis', 'width+gap');
  const matrix = get('#selectionSweep [data-joint]');
  check(matrix.getClientRects().length && matrix.querySelectorAll('[data-cell]').length === 9,
    'Expected the complete 3-by-3 clearance / width matrix');
  const counts = [[0, 1, 2], [0, 0, 1], [0, 0, 0]];
  counts.forEach((row, i) => row.forEach((value, j) => {
    const cell = matrix.querySelector('[data-cell="' + i + ',' + j + '"]');
    check(cell?.dataset.feasible === String(value), 'Wrong feasible count at ' + i + ',' + j);
  }));
  matrix.querySelector('[data-cell="1,2"]').click();
  check(get('#selectionSweep [data-cell-info]').textContent.replace(/\s/g, '').includes('1900'),
    'Selected joint cell did not show the surviving pitch');
  check(get('#selectionGap').value === '228.6' && get('#selectionWidth').value === '5400' &&
    !get('#selectionLoss').value, 'Inspecting a joint cell changed the actual design limits');
  verdicts('pass', 'pass');
  ranks('pareto', 'dominated');
  fill('#selectionSweepAxis', 'width+gap+loss');
  check(get('#selectionSweep [data-incomplete]').getClientRects().length > 0 &&
    !document.querySelector('#selectionSweep [data-cell]'), 'Missing losses left a stale joint matrix');
  fill('#selectionSweepAxis', '');
  check(!get('#selectionSweep').getClientRects().length, 'Sweep remained visible after reset');
  check(get('#selectionGap').value === '228.6' && get('#selectionWidth').value === '5400' &&
    !get('#selectionLoss').value, 'Sweep changed the actual design limits');
  goals('Width');
  verdicts('pass', 'pass');
  ranks('pareto', 'dominated');
  get('#selectionGoalMetal').click();
  ranks('pareto', 'slater');
  get('#selectionGoalMetal').click();
  get('#selectionGoalWidth').click();
  check(!get('#selectionFront').getClientRects().length, 'Ranking still visible after clearing goals');
  fill('#selectionCurrents', '19100');
  get('#selectionGoalLoss').click();
  ranks('pending', 'pending');
  fill('#selectionWidth', '5000');
  ranks('pending', 'excluded');
  get('#selectionGoalLoss').click();
  fill('#selectionWidth', '5400');
  fill('#selectionLoss', '100');
  verdicts('unknown', 'unknown');
  fill('#selectionWidth', '5000');
  verdicts('unknown', 'fail');
  get('#selectionRows [data-verdict="unknown"] [data-action="calculate"]').click();
  check(get('#calculatePage').classList.contains('active'), 'Missing calculation did not open the editor');
  const request = JSON.parse(get('#githubJobJson').value);
  check(request.schema === 'ipb-femm-job-v1' && request.geometry.phase_pitch_mm === 1727.2 &&
    request.electrical.phase_current_rms_A === 19100, 'Incorrect FEMM request');

  async function importLoss(perRegion) {
    const regions = ['main', 'shell'].flatMap(region =>
      ['A', 'B', 'C'].map(phase => ({region, phase, P_W_per_m: perRegion})));
    const job = JSON.parse(get('#githubJobJson').value);
    const data = {schema: 'ipb-femm-result-v2', job, result: {mode: job.electrical.mode, regions}};
    const transfer = new DataTransfer();
    transfer.items.add(new File([JSON.stringify(data)], 'synthetic-' + perRegion + '.json', {type: 'application/json'}));
    const input = get('#importResult');
    input.files = transfer.files;
    input.dispatchEvent(new Event('change', {bubbles: true}));
    for (let i = 0; input.files.length && i < 100; i++) await new Promise(resolve => setTimeout(resolve, 20));
    check(!input.files.length && get('#importStatus').querySelector('.success'), 'Rejected synthetic result');
  }
  await importLoss(10);
  open('selection');
  verdicts('pass', 'fail');
  // The conductor and shell each dissipate 10 W/m, so each phase dissipates 20.
  fill('#selectionPhaseLoss', '19.9');
  verdicts('fail', 'fail');
  fill('#selectionPhaseLoss', '20');
  verdicts('pass', 'fail');
  fill('#selectionPhaseLoss', '');
  fill('#selectionCurrents', '19100;20100');
  verdicts('unknown', 'fail');
  get('#selectionRows [data-verdict="unknown"] [data-action="calculate"]').click();
  check(JSON.parse(get('#githubJobJson').value).electrical.phase_current_rms_A === 20100,
    'Already computed scenario requested again');
  await importLoss(20);
  open('selection');
  verdicts('conditional', 'fail');
  get('#selectionGoalPhaseLoss').click();
  goals('PhaseLoss');
  fill('#selectionSweepAxis', 'phaseLoss');
  check(!get('#selectionSweep').querySelector('[data-band]'), 'Fixed sum violation disappeared');
  fill('#selectionLoss', '120');
  check(get('#selectionSweep').querySelector('[data-band]'), 'Phase sweep not shown');
  fill('#selectionSweepAxis', '');
  get('#selectionGoalPhaseLoss').click();
  fill('#selectionLoss', '100');
  // The second current passes 40 W/m per phase but fails 100 W/m in total.
  fill('#selectionPhaseLoss', '40');
  verdicts('conditional', 'fail');
  fill('#selectionLoss', '');
  verdicts('pass', 'fail');
  fill('#selectionPhaseLoss', '39.9');
  verdicts('conditional', 'fail');
  const scenarios = get('#selectionRows [data-verdict="conditional"]').querySelectorAll('.scenario');
  check(scenarios.length === 2 && /\b20\b/.test(scenarios[0].innerText) &&
    /\b40\b/.test(scenarios[1].innerText), 'Expected per-phase losses at both currents');
  check([...scenarios].every(s => s.querySelector('[data-action="result"]') &&
    !s.querySelector('[data-action="calculate"]')), 'Changing loss limits should reuse both FEMM results');
  fill('#selectionPhaseLoss', '40');
  verdicts('pass', 'fail');
  fill('#selectionLoss', '100');
  verdicts('conditional', 'fail');
  get('#selectionGoalWidth').click();
  get('#selectionGoalMetal').click();
  fill('#selectionSweepAxis', 'width+gap');
}

(async () => {
  let browser;
  try {
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    browser = await chromium.launch({headless: true});
    const page = await browser.newPage(), errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.on('dialog', d => d.type() === 'prompt' ? d.accept('Second project') : d.accept());
    await page.route('https://api.github.com/**', route => route.fulfill({json: {workflow_runs: []}}));
    await page.goto('http://127.0.0.1:' + server.address().port + '/index.html');
    await page.evaluate(exerciseSelection, false);
    await page.reload();
    await page.evaluate(exerciseSelection, true);
    assert.deepEqual(errors, []);
    console.log('Selection, current scenarios, FEMM imports and project isolation passed');
  } finally {
    await browser?.close();
    server.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
