// Tests of the private backend pilots without a browser or a server. Needs Node 22.18 or newer.
// Run: npm run test:pilot
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { cloudTools, hasPilot, pilotApi, transferMode } from '../lib/pilot-config.ts';
import { MAX_UPLOAD_BYTES, PilotSession } from '../lib/pdf-pilot.ts';

const API = 'http://localhost:8000';
const FILE_ID = '11111111-1111-4111-8111-111111111111';
const JOB_ID = '22222222-2222-4222-8222-222222222222';
const TOKEN = 'token-only-for-tests';
const LINK = 'https://storage.example/result?signature=LINK-SECRET';
const PDF = new Blob(['%PDF-1.7 rotated']);

const ok = (status, data) => Response.json({ success: true, data }, { status });
const no = (status) => Response.json({ success: false, error: { code: 'x', message: 'SERVER-DETAIL' } }, { status });
const job = (status, code) => ok(200, { job_id: JOB_ID, status, progress: 0, error: code ? { code, message: 'SERVER-DETAIL' } : null });

/** A session against a scripted server. Each step answers one or, as a list, several requests in turn. */
function setup(steps = {}, size = 100, tool = 'rotate-pdf', options = {}) {
  const script = {
    upload: () => ok(201, { file_id: FILE_ID, access_token: TOKEN }),
    create: () => ok(202, { job_id: JOB_ID }),
    status: [() => job('queued'), () => job('processing'), () => job('completed')],
    download: () => new Response(PDF),
    delete: () => new Response(null, { status: 204 }),
    ...steps,
  };
  const calls = [];
  const states = [];
  let clock = 0;
  const fetch = async (url, init) => {
    const path = url.replace(`${API}/api/v1`, '');
    const name = path === '/files/upload' ? 'upload' : path === '/files/uploads' ? 'begin' : path.endsWith('/download-link') ? 'link' : url === LINK ? 'get' : path === '/jobs' ? 'create' : path.endsWith('/download') ? 'download' : init.method === 'DELETE' ? 'delete' : 'status';
    calls.push({ name, url, init });
    const step = script[name];
    return (Array.isArray(step) ? (step.length > 1 ? step.shift() : step[0]) : step)(init);
  };
  const wait = async (ms) => { clock += ms; };
  const session = new PilotSession(API, tool, new Blob([new Uint8Array(size)]), { fetch, wait, now: () => clock, ...options });
  return { session, calls, states, names: () => calls.map((c) => c.name), run: (parameters = { angle: 90, pages: '1-3' }) => session.run(parameters, (s, percent) => states.push(percent === undefined ? s : `${s} ${percent}`)) };
}
const offline = () => { throw new TypeError('network SERVER-DETAIL'); };

test('the pilot is off unless every condition is met', () => {
  const on = { NODE_ENV: 'development', NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT: 'true', NEXT_PUBLIC_API_BASE_URL: API };
  const api = (change) => pilotApi('rotate-pdf', { ...on, ...change }, () => {});
  assert.equal(api({}), API);
  assert.equal(api({ NEXT_PUBLIC_API_BASE_URL: 'http://127.0.0.1:9000/' }), 'http://127.0.0.1:9000');
  for (const NODE_ENV of ['production', 'test', undefined]) assert.equal(api({ NODE_ENV }), null);
  for (const flag of [undefined, '', 'false', 'TRUE', '1', 'yes']) assert.equal(api({ NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT: flag }), null);
  for (const url of [undefined, '', 'localhost:8000', 'https://api.example.com', 'http://localhost.example.com', 'http://localhost:8000/api', 'http://u:p@localhost:8000', 'javascript:alert(1)']) {
    assert.equal(api({ NEXT_PUBLIC_API_BASE_URL: url }), null, String(url));
  }
});

test('only tools that really upload are described as cloud tools', () => {
  const all = { NODE_ENV: 'development', NEXT_PUBLIC_API_BASE_URL: API };
  assert.deepEqual(cloudTools(all), []);
  for (const name of ['ROTATE_PDF', 'COMPRESS_PDF', 'EXTRACT_PDF_PAGES', 'DELETE_PDF_PAGES']) all[`NEXT_PUBLIC_${name}_BACKEND_PILOT`] = 'true';
  assert.deepEqual(cloudTools(all), ['rotate-pdf', 'compress-pdf', 'extract-pdf-pages', 'delete-pdf-pages']);
  assert.deepEqual(cloudTools({ ...all, NEXT_PUBLIC_COMPRESS_PDF_BACKEND_PILOT: 'false' }), ['rotate-pdf', 'extract-pdf-pages', 'delete-pdf-pages']);
  assert.deepEqual(cloudTools({ ...all, NODE_ENV: 'production' }), [], 'a published build works in the browser');
});

test('each tool has a switch of its own', () => {
  const base = { NODE_ENV: 'development', NEXT_PUBLIC_API_BASE_URL: API };
  const compressOnly = { ...base, NEXT_PUBLIC_COMPRESS_PDF_BACKEND_PILOT: 'true' };
  assert.equal(pilotApi('compress-pdf', compressOnly), API);
  assert.equal(pilotApi('rotate-pdf', compressOnly), null);
  assert.equal(pilotApi('compress-pdf', { ...base, NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT: 'true' }), null);
  assert.equal(pilotApi('compress-pdf', { ...compressOnly, NODE_ENV: 'production' }), null);
  assert.deepEqual(['rotate-pdf', 'compress-pdf', 'merge-pdf', 'constructor'].map(hasPilot), [true, true, false, false]);
  const flags = { 'rotate-pdf': 'ROTATE_PDF', 'compress-pdf': 'COMPRESS_PDF', 'extract-pdf-pages': 'EXTRACT_PDF_PAGES', 'delete-pdf-pages': 'DELETE_PDF_PAGES' };
  for (const [name, flag] of Object.entries(flags)) {
    const env = { ...base, [`NEXT_PUBLIC_${flag}_BACKEND_PILOT`]: 'true' };
    assert.deepEqual(Object.keys(flags).filter((tool) => pilotApi(tool, env)), [name]);
  }
});

test('the compressor uses the same steps with its own settings', async () => {
  const t = setup({}, 100, 'compress-pdf');
  await t.run({ level: 'small' });
  assert.deepEqual(t.names(), ['upload', 'create', 'status', 'status', 'status', 'download', 'delete']);
  assert.deepEqual(JSON.parse(t.calls[1].init.body), { file_id: FILE_ID, tool: 'compress-pdf', parameters: { level: 'small' } });
});

test('the page tools use the same steps with their own settings', async () => {
  for (const tool of ['extract-pdf-pages', 'delete-pdf-pages']) {
    const t = setup({}, 100, tool);
    await t.run({ pages: '1-2, 5' });
    assert.deepEqual(t.names(), ['upload', 'create', 'status', 'status', 'status', 'download', 'delete']);
    assert.deepEqual(JSON.parse(t.calls[1].init.body), { file_id: FILE_ID, tool, parameters: { pages: '1-2, 5' } });
  }
});

test('a file that cannot be made smaller keeps its upload for another level', async () => {
  const t = setup({ status: [() => job('failed', 'not_smaller'), () => job('completed')] }, 100, 'compress-pdf');
  await assert.rejects(t.run({ level: 'quality' }), { state: 'failed', retry: true, message: /^No reduction/ });
  assert.ok(!t.names().includes('download'));
  await t.run({ level: 'small' });
  assert.equal(t.names().filter((n) => n === 'upload').length, 1);
});

test('uploads, polls, downloads and removes the server copies', async () => {
  const t = setup();
  assert.equal(await (await t.run({ angle: 270, pages: '1-2, 5' })).text(), '%PDF-1.7 rotated');
  assert.deepEqual(t.states, ['uploading', 'queued', 'processing', 'downloading']);
  assert.deepEqual(t.names(), ['upload', 'create', 'status', 'status', 'status', 'download', 'delete']);
  assert.deepEqual(JSON.parse(t.calls[1].init.body), { file_id: FILE_ID, tool: 'rotate-pdf', parameters: { angle: 270, pages: '1-2, 5' } });
  assert.equal(t.calls[0].init.body.get('file').name, 'document.pdf');
});

test('the token travels only in its header', async () => {
  const t = setup();
  await t.run();
  assert.equal(t.calls[0].init.headers.get('X-Access-Token'), null);
  for (const { url, init } of t.calls.slice(1)) {
    assert.equal(init.headers.get('X-Access-Token'), TOKEN);
    assert.ok(!url.includes(TOKEN) && !String(init.body).includes(TOKEN));
    assert.equal(init.credentials, 'omit');
  }
  assert.ok(!JSON.stringify(t.session).includes(TOKEN));
});

test('a file over 25 MiB is never uploaded, and one of exactly 25 MiB is', async () => {
  const large = setup({}, MAX_UPLOAD_BYTES + 1);
  await assert.rejects(large.run(), { state: 'failed', retry: false, message: /25 MB/ });
  assert.deepEqual(large.calls, []);
  await setup({}, MAX_UPLOAD_BYTES).run();
});

test('refused requests give safe messages', async () => {
  for (const [step, status, state, retry, message] of [
    ['upload', 413, 'failed', false, /larger/], ['upload', 415, 'failed', false, /PDF/], ['upload', 503, 'failed', true, /busy/],
    ['upload', 404, 'failed', true, /unexpected/], ['create', 422, 'failed', true, /settings/], ['upload', 422, 'failed', false, /damaged/], ['upload', 429, 'failed', true, /uploaded too many/], ['create', 429, 'failed', true, /unfinished/],
    ['create', 503, 'failed', true, /busy/], ['create', 404, 'expired', true, /expired/], ['create', 401, 'expired', true, /expired/],
    ['status', 404, 'expired', true, /expired/], ['download', 410, 'expired', true, /expired/], ['download', 409, 'failed', true, /unexpected/],
  ]) {
    await assert.rejects(setup({ [step]: () => no(status) }).run(), (error) => {
      assert.deepEqual([error.state, error.retry], [state, retry], `${step} ${status}`);
      assert.match(error.message, message);
      assert.doesNotMatch(error.message, /SERVER-DETAIL/);
      return true;
    });
  }
});

test('failed jobs are explained and only temporary faults can be retried', async () => {
  for (const [code, state, retry] of [['invalid_file', 'failed', false], ['password_protected', 'failed', false], ['signed_document', 'failed', false], ['not_smaller', 'failed', true], ['no_pages_left', 'failed', true], ['processing_failed', 'failed', false], ['constructor', 'failed', false], ['temporary_failure', 'failed', true], ['processing_timeout', 'failed', true], ['expired', 'expired', true]]) {
    const t = setup({ status: () => job('failed', code) });
    await assert.rejects(t.run(), (error) => {
      assert.deepEqual([error.state, error.retry], [state, retry], code);
      assert.doesNotMatch(error.message, /SERVER-DETAIL|undefined/);
      return true;
    });
    assert.equal(t.names().includes('download'), false);
  }
});

test('trying again does not upload again, unless the upload has expired', async () => {
  const t = setup({ create: [() => no(503), () => ok(202, { job_id: JOB_ID })] });
  await assert.rejects(t.run(), { retry: true });
  await t.run();
  assert.equal(t.names().filter((n) => n === 'upload').length, 1);

  const gone = setup({ create: [() => no(404), () => ok(202, { job_id: JOB_ID })] });
  await assert.rejects(gone.run(), { state: 'expired' });
  await gone.run();
  assert.equal(gone.names().filter((n) => n === 'upload').length, 2);
});

test('short interruptions while waiting are tolerated, long ones are reported', async () => {
  await setup({ status: [offline, () => no(503), () => job('processing'), offline, () => job('completed')] }).run();
  const t = setup({ status: offline });
  await assert.rejects(t.run(), { retry: true, message: /could not be reached/ });
  assert.equal(t.names().filter((n) => n === 'status').length, 4);
});

test('a slow job is announced once, and still finishes after five minutes', async () => {
  let polls = 0;
  const t = setup({ status: () => job(++polls < 105 ? 'processing' : 'completed') });
  await t.run();
  assert.deepEqual(t.states, ['uploading', 'queued', 'processing', 'slow', 'downloading']);
});

test('a used-up upload allowance says how long to wait', async () => {
  const refuse = (seconds) => () => new Response('{}', { status: 429, headers: { 'Retry-After': String(seconds) } });
  await assert.rejects(setup({ upload: refuse(1500) }).run(), { retry: true, message: /about 25 minutes/ });
  await assert.rejects(setup({ upload: refuse(40) }).run(), { retry: true, message: /a few minutes/ });
});

test('waiting ends after six minutes', async () => {
  const t = setup({ status: () => job('queued') });
  await assert.rejects(t.run(), { retry: true, message: /longer than expected/ });
  assert.ok(t.calls.length < 135, `${t.calls.length} requests`);
});

test('a second run is refused while one is active', async () => {
  const t = setup();
  const first = t.run();
  await assert.rejects(t.run(), /already being processed/);
  await first;
  assert.equal(t.names().filter((n) => n === 'upload').length, 1);
});

test('cancelling stops the run and deletes the job', async () => {
  const t = setup({ status: () => { t.session.discard(); return job('processing'); } });
  await assert.rejects(t.run(), { state: 'cancelled' });
  assert.deepEqual(t.names(), ['upload', 'create', 'status', 'delete']);
  assert.equal(t.calls.at(-1).init.keepalive, true);
  assert.equal(t.session.running, false);
});

test('answers that are not what the API promises are refused', async () => {
  for (const steps of [
    { upload: () => ok(201, { file_id: '../../x', access_token: TOKEN }) }, { upload: () => new Response('<html>', { status: 201 }) },
    { create: () => ok(202, { job_id: 'x/../y' }) }, { status: () => job('paused') }, { download: () => new Response('<html>') },
  ]) await assert.rejects(setup(steps).run(), { state: 'failed', message: /unexpected/ });
});

/** Straight to and from storage. `answers` are the statuses that storage gives to the uploads. */
function direct(steps = {}, answers = [200], size = 100) {
  const sent = [];
  const put = async (url, headers, body, onSent) => {
    sent.push({ url, headers, size: body.size });
    for (const part of [0.5, 0.501, 1]) onSent(body.size * part);
    return answers.length > 1 ? answers.shift() : answers[0];
  };
  const begin = () => ok(201, { file_id: FILE_ID, access_token: TOKEN, upload_url: 'https://storage.example/upload?signature=LINK-SECRET', upload_headers: { 'If-None-Match': '*' } });
  const t = setup({ begin, link: () => ok(200, { url: LINK }), get: () => new Response(PDF), ...steps }, size, 'rotate-pdf', { transfer: 'presigned', put });
  return { ...t, sent };
}

test('files can go straight to and from storage, with real progress', async () => {
  const t = direct({}, [200], 1000);
  assert.equal(await (await t.run()).text(), '%PDF-1.7 rotated');
  assert.deepEqual(t.names(), ['begin', 'create', 'status', 'status', 'status', 'link', 'get', 'delete']);
  assert.deepEqual(t.states, ['uploading', 'uploading 50', 'uploading 100', 'queued', 'processing', 'downloading']);
  assert.deepEqual(JSON.parse(t.calls[0].init.body), { filename: 'document.pdf', content_type: 'application/pdf', size_bytes: 1000 });
  assert.deepEqual(t.sent.map((s) => [s.headers, s.size]), [[{ 'If-None-Match': '*' }, 1000]]);
});

test('storage never gets the access token, and its links are never shown', async () => {
  const t = direct();
  await t.run();
  assert.equal(new Headers(t.calls.find((c) => c.name === 'get').init.headers).get('X-Access-Token'), null);
  for (const broken of [direct({}, [403]), direct({ get: offline }), direct({ get: () => new Response('no', { status: 403 }) })]) {
    await assert.rejects(broken.run(), (error) => error.retry && /interrupted/.test(error.message) && !/LINK-SECRET|token/.test(error.message));
  }
});

test('an interrupted upload starts again, and one that had arrived counts', async () => {
  const t = direct({}, [0, 200]);
  await assert.rejects(t.run(), { retry: true, message: /interrupted/ });
  await t.run();
  assert.equal(t.sent.length, 2);
  await direct({}, [412]).run();
});

test('a published build uses the backend only with its own switch and a public https address', () => {
  const on = { NODE_ENV: 'production', BACKEND_IN_PRODUCTION: 'true', NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT: 'true', NEXT_PUBLIC_API_BASE_URL: 'https://api.example.com' };
  const api = (change) => pilotApi('rotate-pdf', { ...on, ...change }, () => {});
  assert.equal(api({}), 'https://api.example.com');
  for (const value of [undefined, '', 'TRUE', '1', 'false']) assert.equal(api({ BACKEND_IN_PRODUCTION: value }), null);
  for (const url of [undefined, 'http://api.example.com', 'http://localhost:8000', 'https://localhost', 'https://api.example.com/v1']) assert.equal(api({ NEXT_PUBLIC_API_BASE_URL: url }), null, String(url));
  assert.equal(api({ NEXT_PUBLIC_ROTATE_PDF_BACKEND_PILOT: 'false' }), null);
  assert.deepEqual(cloudTools(on), ['rotate-pdf']);
  assert.deepEqual([transferMode({}), transferMode({ NEXT_PUBLIC_API_TRANSFER: 'presigned' })], ['direct', 'presigned']);
});
