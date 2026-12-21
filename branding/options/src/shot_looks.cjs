// Screenshots and palette-pick check (MPL-2.0). PWC=<playwright-core dir> node shot_looks.cjs file://<abs>/index.html
// Writes /tmp/reliabios-fonts-{1,2}x.png, /tmp/reliabios-boot-<font>.png, /tmp/reliabios-looks-{1,2}x.png (Looks, P4) and /tmp/reliabios-{P2-retro,P10-modern}.png; exits 1 if picking fails.
const { chromium } = require(process.env.PWC);
(async () => {
  const b = await chromium.launch(); const url = process.argv[2]; let ok = true;
  for (const dpr of [1, 2]) {
    const p = await b.newPage({ viewport: { width: 1160, height: 640 }, deviceScaleFactor: dpr });
    await p.goto(url); await p.waitForTimeout(1700);
    await p.locator('#looks').screenshot({ path: `/tmp/reliabios-looks-${dpr}x.png` });
    await p.close();
  }
  const p = await b.newPage({ viewport: { width: 1160, height: 900 } });
  await p.goto(url);
  await p.click('.sw[data-p=P2]');  // mouse
  const v = () => p.evaluate(() => [getComputedStyle(document.documentElement).getPropertyValue('--pri').trim(),
    document.querySelector('#mask feColorMatrix').getAttribute('values').slice(0, 20),
    document.querySelector('.sw[aria-pressed=true]').dataset.p]);
  let r = await v(); console.log('click P2 ->', r); ok &&= r[0] === '#23913F' && r[2] === 'P2';
  await p.focus('.sw[data-p=P10]'); await p.keyboard.press('Enter');  // keyboard
  r = await v(); console.log('Enter P10 ->', r); ok &&= r[0] === '#8E5BB5' && r[2] === 'P10';
  await p.click('.sw[data-p=P2]'); await p.waitForTimeout(900);
  await p.screenshot({ path: '/tmp/reliabios-P2-retro.png', fullPage: true });
  await p.click('.sw[data-p=P10]'); await p.waitForTimeout(1600);
  await p.locator('#looks').screenshot({ path: '/tmp/reliabios-P10-modern.png' });
  // font: RB Sans loads from branding/fonts and every modern wordmark uses it
  await p.goto(url + '?p=P10');
  const s = await p.evaluate(async () => {
    await document.fonts.ready; const fam = "'WM rbsans'";
    const face = (await document.fonts.load(`600 40px ${fam}`, 'reliaBIOS'))[0];
    const used = [...document.querySelectorAll('.lk.big, #looks text')].map(e => getComputedStyle(e).fontFamily);
    return { status: face?.status, all: used.length >= 3 && used.every(u => u.replace(/["']/g, '') === 'WM rbsans') };
  });
  console.log('font rbsans', JSON.stringify(s)); ok &&= s.status === 'loaded' && s.all;
  for (const dpr of [1, 2]) {
    const q = await b.newPage({ viewport: { width: 1600, height: 900 }, deviceScaleFactor: dpr });
    await q.goto(url); await q.evaluate(() => document.fonts.ready); await q.waitForTimeout(1700);
    await q.locator('#looks').screenshot({ path: `/tmp/reliabios-looks-${dpr}x.png` }); await q.close();
  }
  await b.close(); console.log(ok ? 'ok' : 'FAIL'); process.exit(ok ? 0 : 1);
})();
