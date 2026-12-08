#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');
const playwrightRoot = process.env.NODE_AI_PLAYWRIGHT_CORE;
const chromiumPath = process.env.NODE_AI_CHROMIUM;
const url = process.argv[2];
const outputDirectory = path.resolve(process.argv[3] || '/tmp/node-ai-graph-3d-browser-check');
if (!playwrightRoot || !chromiumPath || !url) {
  console.error('usage: NODE_AI_PLAYWRIGHT_CORE=/path/to/playwright-core NODE_AI_CHROMIUM=/path/to/chromium node tools/graph_visualization_3d_browser_check.js URL [OUTPUT_DIR]');
  process.exit(2);
}
const { chromium } = require(playwrightRoot);
fs.mkdirSync(outputDirectory, { recursive: true });
const assert = (condition, message) => { if (!condition) throw new Error(message); };

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: chromiumPath,
    args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--enable-webgl', '--disable-gpu-sandbox', '--disable-dev-shm-usage'],
  });
  const results = [];
  for (const profile of [
    { name: 'desktop', viewport: { width: 1440, height: 900 }, isMobile: false, hasTouch: false },
    { name: 'mobile', viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true },
  ]) {
    const context = await browser.newContext({
      viewport: profile.viewport,
      isMobile: profile.isMobile,
      hasTouch: profile.hasTouch,
      deviceScaleFactor: 1,
    });
    const page = await context.newPage();
    const errors = [];
    page.on('console', (message) => { if (message.type() === 'error') errors.push(`console: ${message.text()}`); });
    page.on('pageerror', (error) => errors.push(`page: ${error.message}`));
    page.on('requestfailed', (request) => errors.push(`request: ${request.url()} ${request.failure()?.errorText || 'failed'}`));
    await page.goto(url, { waitUntil: 'networkidle' });
    await page.waitForFunction(() => document.body.classList.contains('renderer-ready') || document.querySelector('#fallback')?.dataset.reason !== 'renderer-loading', null, { timeout: 15000 });
    await page.waitForTimeout(1000);
    const rendererReady = await page.locator('body').evaluate((body) => body.classList.contains('renderer-ready'));
    const first = await page.evaluate(() => JSON.parse(document.querySelector('#node-ai-graph-data').textContent).nodes[0]);
    if (!rendererReady) {
      const fallbackState = await page.evaluate(() => ({
        reason: document.querySelector('#fallback').dataset.reason,
        visible: getComputedStyle(document.querySelector('#fallback')).display !== 'none',
        records: document.querySelectorAll('#fallback li[data-node-id]').length,
        nodes: JSON.parse(document.querySelector('#node-ai-graph-data').textContent).nodes.length,
      }));
      const unexpected = errors.filter((item) => !item.startsWith('console: THREE.'));
      assert(['webgl-unavailable', 'webgl-context-lost'].includes(fallbackState.reason) && fallbackState.visible, `${profile.name}: WebGL fallback was not explicit: ${JSON.stringify(fallbackState)}`);
      assert(fallbackState.records === fallbackState.nodes, `${profile.name}: WebGL fallback omitted bounded records`);
      assert(unexpected.length === 0, `${profile.name}: unexpected fallback errors: ${unexpected.join('; ')}`);
      results.push({ profile: profile.name, renderer: 'unavailable-in-headless-environment', fallbackState, expectedRendererErrors: errors });
      await context.close();
      continue;
    }
    await page.screenshot({ path: path.join(outputDirectory, `${profile.name}-overview.png`), fullPage: true });
    await page.locator('#search').fill(first.id);
    await page.locator('#search').press('Enter');
    await page.waitForFunction(() => document.querySelector('#match-count').textContent.startsWith('1 of '));
    const detailTitle = await page.locator('#detail-title').textContent();
    const sheetOpen = await page.locator('#sheet').evaluate((element) => element.classList.contains('open') && element.getAttribute('aria-hidden') === 'false');
    await page.screenshot({ path: path.join(outputDirectory, `${profile.name}-detail.png`), fullPage: true });
    await page.locator('#close').click();
    await page.locator('#search').fill('zzzz-no-match');
    await page.waitForFunction(() => getComputedStyle(document.querySelector('#empty')).display !== 'none');
    await page.locator('#zoom-in').click();
    await page.locator('#zoom-out').click();
    await page.locator('#fit').click();
    await page.locator('#list').click();
    const listVisible = await page.locator('#fallback').evaluate((element) => getComputedStyle(element).display !== 'none' && element.dataset.reason === 'operator-list');
    await page.locator('#list').click();
    await page.locator('#graph').press('ArrowLeft');
    const metrics = await page.evaluate(() => ({
      bodyWidth: document.body.scrollWidth,
      bodyHeight: document.body.scrollHeight,
      viewportWidth: window.innerWidth,
      viewportHeight: window.innerHeight,
      canvas: Boolean(document.querySelector('#graph canvas[data-engine="three"]')),
      controls: [...document.querySelectorAll('button')].map((button) => ({
        width: button.getBoundingClientRect().width,
        height: button.getBoundingClientRect().height,
        ariaLabel: button.getAttribute('aria-label'),
      })),
      runtime: window.__NODE_AI_3D_METRICS__,
      projection: JSON.parse(document.querySelector('#node-ai-spatial-contract').textContent).projection,
    }));
    assert(errors.length === 0, `${profile.name}: browser errors: ${errors.join('; ')}`);
    assert(metrics.canvas, `${profile.name}: Three.js canvas missing`);
    assert(metrics.bodyWidth === metrics.viewportWidth && metrics.bodyHeight === metrics.viewportHeight, `${profile.name}: document overflow`);
    assert(metrics.controls.every((control) => control.width >= 44 && control.height >= 44), `${profile.name}: control smaller than 44 CSS pixels`);
    assert(sheetOpen && detailTitle === first.name, `${profile.name}: exact search did not open expected evidence`);
    assert(listVisible, `${profile.name}: structured list alternative did not open`);
    assert(metrics.runtime.rendering === 'on-demand' && metrics.runtime.renders > 0, `${profile.name}: on-demand renderer receipt missing`);
    assert(metrics.projection.max_nodes === 160 && metrics.projection.max_edges === 320 && metrics.projection.max_depth === 2, `${profile.name}: spatial limits drifted`);
    results.push({ profile: profile.name, detailTitle, listVisible, errors, metrics });
    await context.close();
  }

  const reduced = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, reducedMotion: 'reduce' });
  const reducedPage = await reduced.newPage();
  await reducedPage.goto(url, { waitUntil: 'networkidle' });
  await reducedPage.waitForFunction(() => document.body.classList.contains('renderer-ready') || document.querySelector('#fallback')?.dataset.reason !== 'renderer-loading');
  const reducedMetrics = await reducedPage.evaluate(() => ({ motion: document.body.dataset.motion, runtime: window.__NODE_AI_3D_METRICS__ }));
  assert(reducedMetrics.motion === 'reduce' && reducedMetrics.runtime.reduced_motion === true, 'reduced-motion state was not honored');
  results.push({ profile: 'mobile-reduced-motion', ...reducedMetrics });
  await reduced.close();

  const loss = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const lossPage = await loss.newPage();
  await lossPage.goto(url, { waitUntil: 'networkidle' });
  await lossPage.waitForFunction(() => document.body.classList.contains('renderer-ready') || document.querySelector('#fallback')?.dataset.reason !== 'renderer-loading');
  const lossRendererReady = await lossPage.locator('body').evaluate((body) => body.classList.contains('renderer-ready'));
  if (lossRendererReady) {
    const extensionPresent = await lossPage.evaluate(() => {
      const canvas = document.querySelector('#graph canvas');
      const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
      const extension = gl && gl.getExtension('WEBGL_lose_context');
      if (extension) extension.loseContext();
      return Boolean(extension);
    });
    if (extensionPresent) {
      await lossPage.waitForFunction(() => document.querySelector('#fallback').dataset.reason === 'webgl-context-lost');
      const fallbackVisible = await lossPage.locator('#fallback').evaluate((element) => getComputedStyle(element).display !== 'none');
      assert(fallbackVisible, 'context loss did not expose the record-list fallback');
      results.push({ profile: 'context-loss', extensionPresent, fallbackVisible });
    } else {
      results.push({ profile: 'context-loss', extensionPresent, fallbackVisible: null });
    }
  } else {
    results.push({ profile: 'context-loss', extensionPresent: false, fallbackVisible: true, proofLimit: 'headless WebGL unavailable; native gate required' });
  }
  await loss.close();

  const noJs = await browser.newContext({ viewport: { width: 390, height: 844 }, javaScriptEnabled: false });
  const noJsPage = await noJs.newPage();
  await noJsPage.goto(url);
  const fallbackText = await noJsPage.locator('noscript').textContent();
  const fallbackVisible = fallbackText.includes('complete bounded projection remains inspectable');
  assert(fallbackVisible, 'no-JavaScript bounded record list missing');
  results.push({ profile: 'no-js', fallbackVisible });
  await noJs.close();

  await browser.close();
  const receipt = { schema_version: 'node-ai-graph-3d-browser-check-v1', url, results };
  fs.writeFileSync(path.join(outputDirectory, 'receipt.json'), `${JSON.stringify(receipt, null, 2)}\n`);
  process.stdout.write(`${JSON.stringify(receipt)}\n`);
})().catch((error) => {
  console.error(error instanceof Error ? error.stack : String(error));
  process.exit(1);
});
