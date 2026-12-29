// The private Rotate PDF pilot in a real Chrome, against running API, worker and cleanup processes.
// Used by .github/workflows/backend-tests.yml; see "Tests" in backend/FRONTEND_INTEGRATION.md.
// Run: npm run test:pilot:browser. Needs Node 22.18 or newer, Chrome, and these settings:
//   PILOT_WEB      site started with `npm run dev` and the pilot on
//   PILOT_API      the API
//   PILOT_STORAGE  the API's LOCAL_STORAGE_DIR. It must be empty: the test checks that it ends up empty
//   PILOT_LOGS     directory with the *.log files of the API, worker and cleanup
//   PILOT_OUT      site made by `npm run build`, which must work without the pilot
//   CHROME_PATH    optional
import { after, before, test } from 'node:test';
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { mkdtemp, readdir, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';

const setting = (name) => process.env[name] || assert.fail(`${name} is not set`);
const WEB = setting('PILOT_WEB');
const API = setting('PILOT_API');
const STORAGE = setting('PILOT_STORAGE');
const LOGS = setting('PILOT_LOGS');
const OUT = setting('PILOT_OUT');
const CHROME = process.env.CHROME_PATH || (process.platform === 'win32' ? 'C:/Program Files/Google/Chrome/Application/chrome.exe' : 'google-chrome');

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
async function until(what, check, seconds = 30) {
  let last;
  for (const end = Date.now() + seconds * 1000; Date.now() < end; await sleep(100)) {
    try { last = await check(); if (last) return last; } catch (error) { last = error.message; }
  }
  assert.fail(`Timed out: ${what}. Last: ${last}`);
}
const storedFiles = async () => (await readdir(STORAGE, { recursive: true, withFileTypes: true }).catch(() => [])).filter((entry) => entry.isFile()).length;

/** A PDF with four pages of different widths, so that their order can be checked. */
function makePdf() {
  const objects = ['<< /Type /Catalog /Pages 2 0 R >>', '<< /Type /Pages /Count 4 /Kids [3 0 R 4 0 R 5 0 R 6 0 R] >>',
    ...[300, 301, 302, 303].map((width) => `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${width} 400] >>`)];
  let text = '%PDF-1.7\n';
  const offsets = objects.map((object, i) => { const at = text.length; text += `${i + 1} 0 obj\n${object}\nendobj\n`; return at; });
  const xref = text.length;
  text += `xref\n0 7\n0000000000 65535 f \n${offsets.map((at) => `${String(at).padStart(10, '0')} 00000 n \n`).join('')}`;
  return `${text}trailer\n<< /Size 7 /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
}

let dir, chrome, socket, server, published;
let nextId = 0;
const waiting = new Map();
const requests = [];
const consoleLines = [];
const tokens = new Set();
const urls = [];

function send(method, params = {}, sessionId) {
  return new Promise((resolve, reject) => {
    waiting.set(++nextId, { resolve, reject });
    socket.send(JSON.stringify({ id: nextId, method, params, sessionId }));
  });
}
let session;
const page = (method, params) => send(method, params, session);
async function run(expression) {
  const { result, exceptionDetails } = await page('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
  return result.value;
}
function onMessage({ data }) {
  const { id, error, result, method, params } = JSON.parse(data);
  if (id) {
    const { resolve, reject } = waiting.get(id);
    waiting.delete(id);
    if (error) reject(new Error(error.message)); else resolve(result);
  } else if (method === 'Network.requestWillBeSent') {
    const { url, method: verb, headers } = params.request;
    requests.push({ url, verb });
    urls.push(url);
    const token = Object.entries(headers).find(([name]) => name.toLowerCase() === 'x-access-token')?.[1];
    if (token) tokens.add(token);
  } else if (method === 'Fetch.requestPaused') {
    // Only while a test holds the status requests: everything else continues.
    if (params.request.method !== 'GET') page('Fetch.continueRequest', { requestId: params.requestId }).catch(() => {});
  } else if (method === 'Runtime.consoleAPICalled') {
    consoleLines.push(params.args.map((arg) => arg.value ?? arg.description).join(' '));
  } else if (method === 'Runtime.exceptionThrown') {
    consoleLines.push(`EXCEPTION ${params.exceptionDetails.exception?.description}`);
  }
}

/** API calls so far, without ids and without the browser's own CORS checks. */
const calls = () => requests.filter((r) => r.url.startsWith(API) && r.verb !== 'OPTIONS')
  .map((r) => `${r.verb} ${r.url.slice(`${API}/api/v1`.length).replace(/[0-9a-f-]{36}/, 'ID')}`);
const changes = () => calls().filter((call) => call !== 'GET /jobs/ID');
const status = () => run(`document.querySelector('#out').dataset.state`);
const message = () => run(`document.querySelector('#out').innerText`);
const waitFor = (state) => until(`state ${state}`, async () => { const now = await status(); if (now !== state) throw new Error(`${now}: ${await message()}`); return true; });
const press = (text) => run(`(() => { const b = [...document.querySelectorAll('#tool button')].find((b) => b.textContent === ${JSON.stringify(text)} && b.offsetParent && !b.disabled); if (!b) throw new Error('no button'); b.click(); })()`);
const linkReady = () => until('download link', () => run(`!!document.querySelector('#out a[download]')`));
/** Width and rotation of every page of the finished PDF, read by the PDF library of the page. */
const finished = () => run(`(async () => { const link = document.querySelector('#out a[download]'); const pdf = await PDFLib.PDFDocument.load(await (await fetch(link.href)).arrayBuffer()); return pdf.getPages().map((p) => p.getWidth() + ':' + p.getRotation().angle).join(' '); })()`);
const choose = (selector, value) => run(`(() => { const e = document.querySelector('${selector}'); e.value = '${value}'; for (const type of ['input', 'change']) e.dispatchEvent(new Event(type, { bubbles: true })); })()`);

async function open(site, file) {
  await page('Page.navigate', { url: `${site}/rotate-pdf/` });
  await until('page', () => run(`location.href.startsWith('${site}') && document.readyState === 'complete' && !!document.querySelector('#tool .drop')`), 90);
  requests.length = 0;
  const { root } = await page('DOM.getDocument');
  const { nodeId } = await page('DOM.querySelector', { nodeId: root.nodeId, selector: '#tool input[type=file]' });
  await page('DOM.setFileInputFiles', { nodeId, files: [path.join(dir, file)] });
  await until('the file is read', () => run(`!!document.querySelector('#go')`));
}

before(async () => {
  assert.equal(await storedFiles(), 0, 'PILOT_STORAGE must be empty');
  dir = await mkdtemp(path.join(tmpdir(), 'toolnest-pilot-'));
  const pdf = makePdf();
  await writeFile(path.join(dir, 'private-name.pdf'), pdf);
  // The browser's PDF library repairs this file; the server refuses it.
  await writeFile(path.join(dir, 'damaged.pdf'), pdf.replace(/startxref\n\d+/, 'startxref\n7'));

  const types = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css' };
  server = createServer(async (request, response) => {
    const name = path.join(OUT, new URL(request.url, 'http://localhost').pathname.replace(/\/$/, '/index.html'));
    const body = await readFile(name).catch(() => null);
    response.writeHead(body ? 200 : 404, { 'Content-Type': types[path.extname(name)] ?? 'application/octet-stream' }).end(body);
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  published = `http://127.0.0.1:${server.address().port}`;

  chrome = spawn(CHROME, ['--headless=new', '--remote-debugging-port=0', '--no-first-run', '--disable-extensions', `--user-data-dir=${path.join(dir, 'profile')}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
  let output = '';
  chrome.on('error', (error) => { output += error.message; });
  chrome.stderr.on('data', (chunk) => { output += chunk; });
  const address = await until('Chrome starts', () => output.match(/ws:\/\/\S+/)?.[0] ?? Promise.reject(new Error(output)));
  socket = new WebSocket(address);
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  socket.onmessage = onMessage;
  const { targetId } = await send('Target.createTarget', { url: 'about:blank' });
  session = (await send('Target.attachToTarget', { targetId, flatten: true })).sessionId;
  for (const domain of ['Page', 'Network', 'Runtime', 'DOM']) await page(`${domain}.enable`);
  await send('Browser.setDownloadBehavior', { behavior: 'allow', downloadPath: path.join(dir, 'saved') });
  await until('the site', async () => (await fetch(`${WEB}/rotate-pdf/`)).ok, 90);
  await until('the API', async () => (await fetch(`${API}/api/v1/health`)).ok, 60);
});

after(async () => {
  if (socket?.readyState === WebSocket.OPEN) {
    const closed = new Promise((resolve) => chrome.once('exit', resolve));
    send('Browser.close').catch(() => {});
    await Promise.race([closed, sleep(5000)]);
  }
  chrome?.kill();
  server?.close();
  server?.closeAllConnections();
  if (dir) await rm(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }).catch(() => {});
});

test('upload, job, processing, download and cleanup', async () => {
  await open(WEB, 'private-name.pdf');
  assert.match(await run(`document.querySelector('#tool').innerText`), /Private pilot/);
  assert.deepEqual(calls(), [], 'choosing a file must not upload it');

  await run(`(() => { window.states = []; const out = document.querySelector('#out'); new MutationObserver(() => { const s = out.dataset.state; if (states.at(-1) !== s) states.push(s); }).observe(out, { attributes: true }); })()`);
  await choose('#rg', '2-3');
  await choose('#an', '90');
  // Repeated clicks must not start a second job.
  await run(`(() => { const go = document.querySelector('#go'); go.click(); go.click(); go.onclick(); })()`);
  await waitFor('queued');
  await until('the upload is stored', async () => (await storedFiles()) > 0, 5);
  await waitFor('completed');

  assert.equal(await finished(), '300:0 301:90 302:90 303:0');
  const states = (await run('states')).filter((state) => state !== 'processing'); // Can be too short to see.
  assert.deepEqual(states, ['uploading', 'queued', 'downloading', 'completed']);
  await until('the server copies are deleted', () => calls().at(-1) === 'DELETE /jobs/ID', 5);
  assert.deepEqual(changes(), ['POST /files/upload', 'POST /jobs', 'GET /jobs/ID/download', 'DELETE /jobs/ID']);

  await run(`document.querySelector('#out a[download]').click()`);
  const saved = await until('the file is saved', () => readFile(path.join(dir, 'saved', 'rotated.pdf')).then((file) => file.length && file));
  assert.equal(saved.subarray(0, 5).toString(), '%PDF-');
  await until('cleanup removes the upload and the result', async () => (await storedFiles()) === 0);
});

test('cancelling deletes the job and its files', async () => {
  await open(WEB, 'private-name.pdf');
  // Hold the status answers. Otherwise a fast worker finishes before Cancel can be pressed.
  await page('Fetch.enable', { patterns: [{ urlPattern: `${API}/api/v1/jobs/*` }] });
  await press('Rotate PDF');
  await until('the job exists', () => calls().includes('GET /jobs/ID'));
  assert.equal(await status(), 'queued');
  await press('Cancel');
  await waitFor('cancelled');
  await until('the job is deleted', () => calls().at(-1) === 'DELETE /jobs/ID', 5);
  await page('Fetch.disable');
  await until('cleanup removes its files', async () => (await storedFiles()) === 0);
});

test('a file the server refuses can still be rotated in the browser', async () => {
  await open(WEB, 'damaged.pdf');
  await press('Rotate PDF');
  await waitFor('failed');
  assert.match(await message(), /could not read this PDF/);
  const before = changes();
  await press('Rotate in my browser instead');
  await linkReady();
  assert.equal(await finished(), '300:90 301:90 302:90 303:90');
  assert.deepEqual(changes(), before, 'the browser option must not contact the server');
  await until('cleanup removes its files', async () => (await storedFiles()) === 0);
});

test('the published site rotates in the browser and never contains the pilot', async () => {
  await open(published, 'private-name.pdf');
  assert.doesNotMatch(await run(`document.querySelector('#tool').innerText`), /pilot/i);
  assert.equal(await run('typeof window.toolnestRotatePilot'), 'undefined');
  await choose('#rg', '2');
  await choose('#an', '180');
  await press('Rotate PDF');
  await linkReady();
  assert.equal(await finished(), '300:0 301:180 302:0 303:0');
  assert.deepEqual(requests.filter((r) => r.verb !== 'GET').concat(requests.filter((r) => r.url.startsWith(API))), []);
  const files = (await readdir(OUT, { recursive: true, withFileTypes: true })).filter((entry) => entry.isFile() && /\.(js|html|txt)$/.test(entry.name));
  assert.ok(files.length > 50, 'the published site is there');
  for (const { parentPath, name } of files) {
    // Not assert.doesNotMatch, which would print the whole file.
    assert.ok(!/X-Access-Token|files\/upload|Private pilot/.test(await readFile(path.join(parentPath, name), 'utf8')), `${name} contains the pilot`);
  }
});

test('access tokens and file names do not leak', async () => {
  assert.equal(tokens.size, 3, 'one token for each uploaded file');
  const logs = (await readdir(LOGS)).filter((name) => name.endsWith('.log'));
  assert.ok(logs.length >= 3, 'logs of the API, worker and cleanup');
  const text = (await Promise.all(logs.map((name) => readFile(path.join(LOGS, name), 'utf8')))).join('\n') + consoleLines.join('\n') + urls.join('\n');
  // Reported without the value, so that a failure does not print the token.
  for (const token of tokens) assert.ok(!text.includes(token), 'a token is in a log or URL');
  assert.ok(!text.includes('private-name'), 'the file name is in a log or URL');
  assert.deepEqual(consoleLines.filter((line) => line.startsWith('EXCEPTION')), []);
});
