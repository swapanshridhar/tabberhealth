// The checks themselves: a guard or a measurement that never fires would make everything after it look fine.
import { expect, test, Guard } from '../lib/test.js';
import { measure } from '../lib/layout.js';

test('the guard catches an uncaught error, a console error and a 5xx', async ({ browser }) => {
  const context = await browser.newContext();
  const g = new Guard();
  g.watch(context);
  const page = await context.newPage();
  await page.route('**/broken', (r) => r.fulfill({ status: 500, body: 'no' }));
  await page.route('**/page', (r) => r.fulfill({ contentType: 'text/html', body: '<!doctype html><p>a page</p>' }));
  await page.goto('http://harness.test/page');
  expect(g.all()).toEqual([]);

  await page.evaluate(() => console.error('something went wrong'));
  await expect.poll(() => g.all().join()).toContain('something went wrong');
  await page.evaluate(() => setTimeout(() => { throw new Error('thrown on purpose'); }, 0));
  await expect.poll(() => g.all().join()).toContain('thrown on purpose');
  await page.evaluate(() => fetch('/broken').catch(() => undefined));
  await expect.poll(() => g.all().join()).toContain('500 from GET http://harness.test/broken');
  await context.close();
});

test('the measurements catch sideways scroll, a part past the edge, a small field and a small button', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 700 });
  await page.setContent(`<!doctype html><meta name="viewport" content="width=device-width">
    <style>body{margin:0}</style>
    <div style="width:1000px" id="wide">too wide</div>
    <input id="small" style="font-size:12px">
    <button class="btn-primary" style="width:20px;height:20px;padding:0">x</button>`);
  const bad = await measure(page);
  expect(bad.sideways).toBeGreaterThan(100);
  expect(bad.pastEdge.join()).toContain('#wide');
  expect(bad.smallFields.join()).toContain('#small');
  expect(bad.smallTargets.join()).toContain('20x20');

  await page.setContent(`<!doctype html><meta name="viewport" content="width=device-width">
    <style>body{margin:0}</style>
    <div style="overflow-x:auto"><div style="width:1000px">wide, in a scroller</div></div>
    <input style="font-size:16px;width:100px">
    <button class="btn-primary" style="width:44px;height:44px;padding:0">x</button>`);
  const good = await measure(page);
  expect(good).toMatchObject({ sideways: 0, pastEdge: [], smallFields: [], smallTargets: [] });
});
