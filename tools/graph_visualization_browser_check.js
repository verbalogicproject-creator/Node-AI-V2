#!/usr/bin/env node
'use strict';

const fs = require('fs');
const path = require('path');

const playwrightRoot = process.env.NODE_AI_PLAYWRIGHT_CORE;
const chromiumPath = process.env.NODE_AI_CHROMIUM;
const url = process.argv[2];
const outputDirectory = path.resolve(process.argv[3] || '/tmp/node-ai-graph-browser-check');
if (!playwrightRoot || !chromiumPath || !url) {
  console.error('usage: NODE_AI_PLAYWRIGHT_CORE=/path/to/playwright-core NODE_AI_CHROMIUM=/path/to/chromium node tools/graph_visualization_browser_check.js URL [OUTPUT_DIR]');
  process.exit(2);
}
const { chromium } = require(playwrightRoot);
fs.mkdirSync(outputDirectory, { recursive: true });

const assert = (condition, message) => {
  if (!condition) throw new Error(message);
};

(async () => {
  const browser = await chromium.launch({
    headless: true,
    executablePath: chromiumPath,
    args: ['--no-sandbox', '--use-gl=swiftshader', '--disable-dev-shm-usage'],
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
    await page.waitForFunction(() => !document.querySelector('#match-count')?.textContent.includes('Preparing'), null, { timeout: 15000 });
    const initial = await page.locator('#match-count').textContent();
    await page.screenshot({ path: path.join(outputDirectory, `${profile.name}-overview.png`), fullPage: true });
    const first = await page.evaluate(() => JSON.parse(document.querySelector('#node-ai-graph-data').textContent).nodes[0]);
    await page.locator('#search').fill(first.id);
    await page.locator('#search').press('Enter');
    await page.waitForTimeout(350);
    const filtered = await page.locator('#match-count').textContent();
    const sheetOpen = await page.locator('#sheet').evaluate((element) => element.classList.contains('open') && element.getAttribute('aria-hidden') === 'false');
    const detailTitle = await page.locator('#detail-title').textContent();
    await page.screenshot({ path: path.join(outputDirectory, `${profile.name}-detail.png`), fullPage: true });
    await page.locator('#close').click();
    await page.locator('#search').fill('zzzz-no-match');
    await page.waitForTimeout(200);
    const emptyVisible = await page.locator('#empty').evaluate((element) => getComputedStyle(element).display !== 'none');
    await page.locator('#zoom-in').click();
    await page.locator('#zoom-out').click();
    await page.locator('#fit').click();
    const metrics = await page.evaluate(() => ({
      bodyWidth: document.body.scrollWidth,
      bodyHeight: document.body.scrollHeight,
      viewportWidth: window.innerWidth,
      viewportHeight: window.innerHeight,
      canvas: Boolean(document.querySelector('#graph canvas')),
      controls: [...document.querySelectorAll('button')].map((button) => ({
        width: button.getBoundingClientRect().width,
        height: button.getBoundingClientRect().height,
        ariaLabel: button.getAttribute('aria-label'),
      })),
    }));
    assert(errors.length === 0, `${profile.name}: browser errors: ${errors.join('; ')}`);
    assert(metrics.canvas, `${profile.name}: graph canvas missing`);
    assert(metrics.bodyWidth === metrics.viewportWidth && metrics.bodyHeight === metrics.viewportHeight, `${profile.name}: document overflow`);
    assert(metrics.controls.every((control) => control.width >= 44 && control.height >= 44), `${profile.name}: control smaller than 44 CSS pixels`);
    assert(sheetOpen && detailTitle === first.name, `${profile.name}: exact search did not open the expected details`);
    assert(filtered.startsWith('1 of '), `${profile.name}: exact search did not reduce to one node`);
    assert(emptyVisible, `${profile.name}: explicit empty state missing`);
    results.push({ profile: profile.name, initial, filtered, detailTitle, errors, metrics });
    await context.close();
  }
  const noJs = await browser.newContext({ viewport: { width: 390, height: 844 }, javaScriptEnabled: false });
  const noJsPage = await noJs.newPage();
  await noJsPage.goto(url);
  const fallbackVisible = (await noJsPage.locator('noscript').textContent()).includes('bounded projection remains inspectable');
  assert(fallbackVisible, 'no-JavaScript fallback missing');
  results.push({ profile: 'no-js', fallbackVisible });
  await noJs.close();
  await browser.close();
  const receipt = { schema_version: 'node-ai-graph-browser-check-v1', url, results };
  fs.writeFileSync(path.join(outputDirectory, 'receipt.json'), `${JSON.stringify(receipt, null, 2)}\n`);
  process.stdout.write(`${JSON.stringify(receipt)}\n`);
})().catch((error) => {
  console.error(error instanceof Error ? error.stack : String(error));
  process.exit(1);
});
