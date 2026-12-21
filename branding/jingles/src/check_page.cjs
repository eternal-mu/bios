// SPDX-License-Identifier: MPL-2.0
// Headless check of the jingles page (MPL-2.0). PWC=<playwright-core dir> node check_page.cjs <http url of index.html>
// Chromium runs with --mute-audio and every <audio> is muted before the one click test: nothing is ever audible.
// Fails (exit 1) on a page error, a failed or 4xx request, an autoplaying or unresolved audio file, a broken image.
const { chromium } = require(process.env.PWC);
(async () => {
  const b = await chromium.launch({ args: ['--mute-audio', '--autoplay-policy=user-gesture-required'] });
  const p = await b.newPage({ viewport: { width: 1280, height: 900 } }); const bad = [];
  p.on('pageerror', e => bad.push('pageerror ' + e.message));
  p.on('console', m => m.type() === 'error' && bad.push('console ' + m.text()));
  p.on('requestfailed', r => bad.push('failed ' + r.url()));
  p.on('response', r => r.status() >= 400 && bad.push(r.status() + ' ' + r.url()));
  await p.goto(process.argv[2]); await p.waitForTimeout(1500);
  const r = await p.evaluate(async () => {
    const out = { audio: [], autoplay: [], img: [], svg: !!document.querySelector('#modern rect') };
    const ac = new OfflineAudioContext(1, 48000, 48000);  // decodes only, renders nothing
    for (const a of document.querySelectorAll('audio')) {
      if (!a.paused || a.autoplay) out.autoplay.push(a.id);
      try { const buf = await (await fetch(a.src)).arrayBuffer(); const d = await ac.decodeAudioData(buf);
        out.audio.push([a.id, +d.duration.toFixed(2), d.sampleRate]); }
      catch (e) { out.audio.push([a.id, 'ERROR ' + e]); }
    }
    for (const i of document.querySelectorAll('img')) if (!i.complete || !i.naturalWidth) out.img.push(i.src);
    return out;
  });
  for (const [id, dur] of r.audio) if (typeof dur !== 'number' || dur < 1.5 || dur > 3.05) bad.push('audio ' + id + ' ' + dur);
  if (r.audio.length !== 3) bad.push('expected 3 audio elements, found ' + r.audio.length);
  if (r.autoplay.length) bad.push('autoplay ' + r.autoplay); if (r.img.length) bad.push('broken img ' + r.img);
  if (!r.svg) bad.push('modern Grow svg missing');
  // wiring, muted: a modern button restarts the SVG and starts its audio; a retro one swaps in the animation
  await p.evaluate(() => document.querySelectorAll('audio').forEach(a => { a.muted = true; a.volume = 0; }));
  await p.click('.play[data-a="converge-modern"]'); await p.waitForTimeout(400);
  const w1 = await p.evaluate(() => [document.getElementById('modern').getCurrentTime(), document.getElementById('converge-modern').paused,
    document.querySelector('.play[data-a="converge-modern"]').getAttribute('aria-pressed')]);
  await p.focus('.play[data-a="converge-sn76489"]'); await p.keyboard.press('Enter'); await p.waitForTimeout(200);
  const w2 = await p.evaluate(() => [document.getElementById('retro').src.includes('B4-mask.webp'), document.getElementById('converge-modern').paused,
    document.getElementById('converge-sn76489').paused]);
  await p.evaluate(() => document.querySelectorAll('audio').forEach(a => a.pause()));
  console.log('audio', r.audio.map(a => a.join(':')).join(' '));
  console.log('click modern ->', w1, ' Enter retro ->', w2);
  if (!(w1[0] > 0.2 && w1[0] < 1.2 && !w1[1] && w1[2] === 'true')) bad.push('modern play wiring ' + w1);
  if (!(w2[0] && w2[1] && !w2[2])) bad.push('retro play wiring ' + w2);
  await b.close();
  if (bad.length) { console.log('FAIL\n' + bad.join('\n')); process.exit(1); } console.log('page: ok');
})();
