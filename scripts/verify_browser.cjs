/* 使用隔离浏览器上下文验证原页面；不访问真实模型或外部业务服务。 */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const root = path.resolve(__dirname, '..');
  const directory = path.join(root, 'log', 'verification');
  fs.mkdirSync(directory, { recursive: true });
  const report = { pages: [], errors: [], ok: false };
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1365, height: 1000 } });
    const page = await context.newPage();
    page.on('pageerror', error => report.errors.push(error.message));
    page.on('console', message => {
      if (message.type() === 'error') report.errors.push(message.text());
    });
    await page.goto('http://127.0.0.1:8000/');
    await page.locator('#local-mode-notice').waitFor();
    await page.locator('#input').fill('订单 1001 的物流到哪了');
    await page.locator('#send').click();
    await page.waitForFunction(() => document.querySelector('#messages').textContent.includes('query_logistics') && !document.querySelector('#send').disabled);
    assert((await page.locator('#messages').innerText()).includes('本地演示'));
    await page.screenshot({ path: path.join(directory, 'browser-logistics.png'), fullPage: true });
    await page.locator('#new-chat').click();
    await page.locator('#input').fill('退货运费由谁承担');
    await page.locator('#send').click();
    await page.waitForFunction(() => document.querySelector('#messages').textContent.includes('买家承担') && !document.querySelector('#send').disabled);
    await page.screenshot({ path: path.join(directory, 'browser-rag.png'), fullPage: true });
    await page.locator('#new-chat').click();
    await page.locator('#input').fill('猫砂盆漏电了，帮我建个工单跟进');
    await page.locator('#send').click();
    await page.getByRole('button', { name: '确认提交', exact: true }).waitFor();
    await page.screenshot({ path: path.join(directory, 'browser-ticket-preview.png'), fullPage: true });
    await page.getByRole('button', { name: '取消', exact: true }).click();
    await page.waitForFunction(() => document.querySelector('#messages').textContent.includes('本次不建单') && !document.querySelector('#send').disabled);
    for (const route of ['/admin', '/kb', '/rag-eval', '/review', '/observability', '/topics', '/topics/questions', '/acceptance', '/acceptance/eval', '/acceptance/data', '/acceptance/errors']) {
      await page.goto('http://127.0.0.1:8000' + route, { waitUntil: 'networkidle' });
      await page.locator('#local-mode-notice').waitFor();
      assert((await page.locator('body').innerText()).length > 150);
      report.pages.push({ route, title: await page.title() });
    }
    await page.goto('http://127.0.0.1:8000/acceptance', { waitUntil: 'networkidle' });
    await page.screenshot({ path: path.join(directory, 'browser-acceptance.png'), fullPage: true });
    assert.equal(report.errors.length, 0, report.errors.join('\n'));
    report.ok = true;
    console.log('浏览器验证通过：聊天物流、RAG、工单取消、11 个后台页面，无 JavaScript 错误');
  } catch (error) {
    report.error = error.stack;
    throw error;
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(directory, 'browser-verification.json'), JSON.stringify(report, null, 2) + '\n');
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
