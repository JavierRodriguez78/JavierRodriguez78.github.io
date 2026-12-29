const assert = require('node:assert/strict');
const { chromium } = require('playwright');

const origin = 'http://127.0.0.1:8765';
const article = '/post/2020-06-01-devops/';

async function assertLanguage(page, lang) {
  assert.equal(await page.locator('html').getAttribute('lang'), lang);
}

async function assertSwitch(page, expectedPath, label) {
  const selector = page.locator('.lang-menu a');
  assert.equal(await selector.count(), 1);
  assert.equal(await selector.isVisible(), true);
  assert.equal(await selector.getAttribute('aria-label'), label);
  const target = new URL(await selector.getAttribute('href'), page.url());
  assert.equal(target.origin, origin);
  assert.equal(target.pathname, expectedPath);
  const box = await selector.boundingBox();
  assert.ok(box);
  assert.ok(box.x >= 0 && box.x + box.width <= page.viewportSize().width + 1,
    'Language selector overflows horizontal viewport');
  return selector;
}

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const mobile = await browser.newContext({
      viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true,
      deviceScaleFactor: 2,
    });
    const m = await mobile.newPage();
    await m.goto(origin + article);
    await assertLanguage(m, 'es');
    let link = await assertSwitch(m, '/en' + article, 'English');
    await Promise.all([m.waitForURL(origin + '/en' + article), link.tap()]);
    await assertLanguage(m, 'en');
    link = await assertSwitch(m, article, 'Español');
    await Promise.all([m.waitForURL(origin + article), link.tap()]);
    await assertLanguage(m, 'es');
    console.log('PASS: mobile touch and equivalent article round-trip');
    await mobile.close();

    const desktop = await browser.newContext({ viewport: { width: 1280, height: 800 } });
    const d = await desktop.newPage();
    await d.goto(origin + '/en' + article);
    link = await assertSwitch(d, article, 'Español');
    let focused = false;
    for (let i = 0; i < 30; i++) {
      await d.keyboard.press('Tab');
      focused = await link.evaluate(el => document.activeElement === el);
      if (focused) break;
    }
    assert.ok(focused, 'Language selector must be reachable by keyboard tabbing');
    await Promise.all([d.waitForURL(origin + article), d.keyboard.press('Enter')]);
    await assertLanguage(d, 'es');
    console.log('PASS: keyboard Tab and Enter navigate to equivalent Spanish article');
    await desktop.close();
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
