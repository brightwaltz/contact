// C6 PC・スマホ・暗い表示で崩れないかを、ヘッドレス Chrome（DevTools Protocol）で確かめて撮る。
// C7 OS の暗い設定でも地と文字が明るい表示のまま（2026-12-15 先生の承認「推奨通り」。先生の Mac は暗い設定）。
//   node tests/render.mjs [出力フォルダ]
// 確かめること：横にはみ出す要素がない／見える文字が 13px 以上／本文（p・li）が 16px 以上／
// ボタンの高さが 44px 以上／main のボタンが 7 個（種別 6＋英語 1）。依存するパッケージはない。
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, existsSync, writeFileSync, mkdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, resolve, dirname } from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const OUT = resolve(process.argv[2] || mkdtempSync(join(tmpdir(), "shots-")));
mkdirSync(OUT, { recursive: true });
const CHROME = process.env.CHROME || ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  "/usr/bin/google-chrome", "/usr/bin/chromium"].find((p) => existsSync(p));

const CASES = [
  { name: "pc-light", w: 1440, h: 900, mobile: false, scheme: "light" },
  { name: "pane-700", w: 700, h: 900, mobile: false, scheme: "light" },
  { name: "phone-light", w: 390, h: 844, mobile: true, scheme: "light" },
  { name: "pc-dark", w: 1440, h: 900, mobile: false, scheme: "dark" },
  { name: "phone-dark", w: 390, h: 844, mobile: true, scheme: "dark" },
  { name: "phone-360", w: 360, h: 740, mobile: true, scheme: "light" },
];

const PROBE = `(async () => {
  await document.fonts.ready;
  const iw = document.documentElement.clientWidth;
  const vis = (e) => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const over = [], small = [], body = [], btn = [];
  for (const e of document.querySelectorAll('body *:not(script):not(style)')) {
    if (!vis(e) || e.closest('.vh')) continue;
    const r = e.getBoundingClientRect();
    if (r.right > iw + 0.5 && !e.closest('.desk:target')) over.push(e.tagName + '.' + e.className + ' ' + Math.round(r.right));
    const own = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    const fs = parseFloat(getComputedStyle(e).fontSize);
    if (fs < 13) small.push(e.tagName + ' ' + fs + ' ' + e.textContent.trim().slice(0, 12));
    if (/^(P|LI)$/.test(e.tagName) && fs < 16) body.push(e.tagName + ' ' + fs + ' ' + e.textContent.trim().slice(0, 12));
  }
  for (const b of document.querySelectorAll('a.btn')) {
    const h = b.getBoundingClientRect().height;
    if (h < 44) btn.push(h + ' ' + b.textContent.trim().slice(0, 12));
  }
  return JSON.stringify({ iw, over: over.slice(0, 8), small, body, btn,
    buttons: document.querySelectorAll('main a.btn').length,
    bg: getComputedStyle(document.body).backgroundColor, ink: getComputedStyle(document.body).color,
    height: document.documentElement.scrollHeight });
})()`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  if (!CHROME) { console.log("NG C6: Chrome が見つからない"); return 1; }
  const prof = mkdtempSync(join(tmpdir(), "cdp-"));
  const chrome = spawn(CHROME, ["--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
    "--no-default-browser-check", `--user-data-dir=${prof}`, "--remote-debugging-port=0",
    "--remote-debugging-address=127.0.0.1", "about:blank"], { stdio: "ignore" });
  let port;
  for (let i = 0; i < 100 && !port; i++) {
    await sleep(200);
    const f = join(prof, "DevToolsActivePort");
    if (existsSync(f)) port = readFileSync(f, "utf8").split("\n")[0].trim();
  }
  if (!port) { chrome.kill(); console.log("NG C6: Chrome が起動しない"); return 1; }
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const ws = new WebSocket(targets.find((t) => t.type === "page").webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener("open", r, { once: true }));
  let id = 0; const waiting = new Map(); const events = [];
  ws.addEventListener("message", (m) => {
    const d = JSON.parse(m.data);
    if (d.id && waiting.has(d.id)) { waiting.get(d.id)(d); waiting.delete(d.id); } else events.push(d);
  });
  const send = (method, params = {}) => new Promise((r) => { const n = ++id; waiting.set(n, r); ws.send(JSON.stringify({ id: n, method, params })); });
  const until = async (method) => { for (let i = 0; i < 300; i++) { const k = events.findIndex((e) => e.method === method); if (k >= 0) return events.splice(k, 1)[0]; await sleep(50); } };

  await send("Page.enable");
  const url = pathToFileURL(join(ROOT, "index.html")).href;
  let failed = 0;
  for (const c of CASES) {
    await send("Emulation.setDeviceMetricsOverride", { width: c.w, height: c.h, deviceScaleFactor: c.mobile ? 2 : 1, mobile: c.mobile });
    await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: c.scheme }] });
    events.length = 0;
    await send("Page.navigate", { url });
    await until("Page.loadEventFired");
    if (process.env.C6_MUTATE) { // 検査が落ちるかを確かめるため、わざと壊す（幅 600px・12px の段落）
      await send("Runtime.evaluate", { expression: `document.querySelector('main').insertAdjacentHTML('afterbegin','<p style="width:600px;font-size:12px">mutant</p>')` });
    }
    const res = await send("Runtime.evaluate", { expression: PROBE, awaitPromise: true, returnByValue: true });
    const r = JSON.parse(res.result.result.value);
    const shot = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(OUT, `${c.name}.png`), Buffer.from(shot.result.data, "base64"));
    await send("Emulation.setDeviceMetricsOverride", { width: c.w, height: Math.min(r.height, 6000), deviceScaleFactor: 1, mobile: c.mobile });
    await sleep(300);
    const full = await send("Page.captureScreenshot", { format: "png" });
    writeFileSync(join(OUT, `${c.name}-full.png`), Buffer.from(full.result.data, "base64"));
    const bad = [
      ...r.over.map((x) => `はみ出し: ${x}（幅 ${r.iw}）`),
      ...r.small.map((x) => `13px 未満: ${x}`),
      ...r.body.map((x) => `本文 16px 未満: ${x}`),
      ...r.btn.map((x) => `ボタン 44px 未満: ${x}`),
      ...(r.buttons === 7 ? [] : [`main のボタンが ${r.buttons} 個（7 個のはず）`]),
      ...(r.bg === "rgb(243, 245, 248)" && r.ink === "rgb(21, 33, 58)" ? [] : [`C7 明るい表示でない: 地 ${r.bg}・文字 ${r.ink}`]),
    ];
    console.log(`${bad.length ? "NG" : "ok"} C6 ${c.name}  ${join(OUT, c.name + ".png")}`);
    for (const b of bad) console.log("    " + b);
    failed += bad.length ? 1 : 0;
  }
  ws.close(); chrome.kill();
  await sleep(300);
  rmSync(prof, { recursive: true, force: true });
  return failed ? 1 : 0;
}

process.exitCode = await main();
