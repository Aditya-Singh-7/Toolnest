// PDF tools through the backend, where pilot-config.ts allows it. Each page's own browser code is untouched.
// Everything here is shared: a new tool needs an entry in TOOL_WORDS, a flag in pilot-config.ts and a hand-over in
// public/toolnest.js.
// The access token lives in a private field: never put it in a URL, storage, a log or an error message. The same goes for
// the links to storage: whoever has one can use it.

export const MAX_UPLOAD_BYTES = 25 * 1024 * 1024; // The backend's MAX_UPLOAD_BYTES.
// Longer than the server needs to restart a job whose worker died, which takes up to 4 minutes 20 seconds.
const WAIT_LIMIT_MS = 6 * 60_000;
const SLOW_AFTER_MS = 60_000;
const SLOW = 'The server is taking longer than expected. You can try again; your file will not be uploaded twice.';
const DAMAGED = 'The server could not read this PDF. It may be damaged.';
const UNREACHABLE = 'The processing server could not be reached.';
const UNEXPECTED = 'The server gave an unexpected answer.';

export type State = 'uploading' | 'queued' | 'processing' | 'slow' | 'downloading' | 'completed' | 'failed' | 'expired' | 'cancelled';

/** What each tool says in its own words. The keys are the tools' names in the API. */
const TOOL_WORDS = {
  'rotate-pdf': {
    note: 'When you click Rotate PDF, this file is uploaded to our server.',
    processing: 'Rotating pages…',
    downloading: 'Getting the rotated PDF…',
    browser: 'Rotate in my browser instead',
  },
  'compress-pdf': {
    note: 'When you click Compress PDF, this file is uploaded to our server. The Scanned PDF method always runs in your browser.',
    processing: 'Compressing…',
    downloading: 'Getting the compressed PDF…',
    browser: 'Compress in my browser instead',
  },
  'extract-pdf-pages': {
    note: 'When you click Extract pages, this file is uploaded to our server.',
    processing: 'Extracting pages…',
    downloading: 'Getting the new PDF…',
    browser: 'Extract in my browser instead',
  },
  'delete-pdf-pages': {
    note: 'When you click Delete pages, this file is uploaded to our server.',
    processing: 'Deleting pages…',
    downloading: 'Getting the new PDF…',
    browser: 'Delete in my browser instead',
  },
};
export type PilotTool = keyof typeof TOOL_WORDS;

/** A failure with a message that is safe to show. */
export class PilotError extends Error {
  readonly state: 'failed' | 'expired' | 'cancelled';
  readonly retry: boolean;
  constructor(message: string, retry = false, state: 'failed' | 'expired' | 'cancelled' = 'failed') {
    super(message);
    this.state = state;
    this.retry = retry;
  }
}
const expired = () => new PilotError('The uploaded copy has expired or was removed. Trying again will upload your file again.', true, 'expired');

// Job error codes from backend/app/services/failures.py, in the words used on this page.
const JOB_ERRORS: Record<string, [message: string, retry: boolean]> = {
  invalid_file: [DAMAGED, false],
  password_protected: ['This PDF is password-protected.', false],
  too_many_pages: ['This PDF has too many pages for the server.', false],
  invalid_pages: ['The selected pages do not exist in this PDF.', false],
  no_pages_left: ['You cannot delete every page.', true],
  output_too_large: ['The finished PDF is too large for the server.', false],
  signed_document: ['This PDF is digitally signed. Changing it would break the signature.', false],
  // Another level may still work, so trying again makes sense.
  not_smaller: ['No reduction: the server could not make this PDF smaller, so there is nothing to download. It is probably already optimized. You can try another level.', true],
  processing_timeout: ['Processing took too long.', true],
  temporary_failure: ['A temporary problem stopped the processing.', true],
  worker_lost: ['The processing was interrupted.', true],
};

/** How files travel: through the API, or straight to and from storage with links from the API. */
export type Transfer = 'direct' | 'presigned';
type Put = (url: string, headers: Record<string, string>, body: Blob, onSent: (bytes: number) => void, signal: AbortSignal) => Promise<number>;
type Options = { transfer?: Transfer; put?: Put; fetch?: typeof fetch; wait?: (ms: number, signal: AbortSignal) => Promise<void>; now?: () => number };
type Json = Record<string, unknown>;

const sleep = (ms: number, signal: AbortSignal) => new Promise<void>((resolve) => {
  const timer = setTimeout(resolve, ms);
  signal.addEventListener('abort', () => { clearTimeout(timer); resolve(); }, { once: true });
});
/** Send a file and report how much has left. fetch() cannot do that. Resolves with the status, or 0 without an answer. */
const putFile: Put = (url, headers, body, onSent, signal) => new Promise((resolve) => {
  const request = new XMLHttpRequest();
  const stop = () => request.abort();
  request.open('PUT', url);
  request.timeout = 290_000;
  for (const [name, value] of Object.entries(headers)) request.setRequestHeader(name, value);
  request.upload.onprogress = (event) => onSent(event.loaded);
  request.onloadend = () => { signal.removeEventListener('abort', stop); resolve(request.status); };
  signal.addEventListener('abort', stop, { once: true });
  request.send(body);
});
const isId = (value: unknown): value is string => typeof value === 'string' && /^[0-9a-f-]{36}$/i.test(value);

/** One selected file and its temporary copy on the server. */
export class PilotSession {
  #api: string;
  #tool: PilotTool;
  #file: Blob;
  #fetch: typeof fetch;
  #wait: NonNullable<Options['wait']>;
  #now: () => number;
  #transfer: Transfer;
  #put: Put;
  #upload: { id: string; token: string } | null = null;
  #job: string | null = null;
  #abort: AbortController | null = null;

  constructor(api: string, tool: PilotTool, file: Blob, options: Options = {}) {
    this.#api = api;
    this.#tool = tool;
    this.#file = file;
    this.#fetch = options.fetch ?? ((input, init) => fetch(input, init));
    this.#wait = options.wait ?? sleep;
    this.#now = options.now ?? Date.now;
    this.#transfer = options.transfer ?? 'direct';
    this.#put = options.put ?? putFile;
  }

  get running(): boolean { return this.#abort !== null; }

  /** Upload, process and download. A repeated call reuses an upload that is still on the server. */
  async run(parameters: Json, onState: (state: State, percent?: number) => void): Promise<Blob> {
    if (this.#abort) throw new PilotError('This file is already being processed.');
    if (this.#file.size > MAX_UPLOAD_BYTES) throw new PilotError('This PDF is larger than the 25 MB the server accepts.');
    const abort = (this.#abort = new AbortController());
    try {
      if (!this.#upload) {
        onState('uploading');
        if (this.#transfer === 'presigned') await this.#sendToStorage(abort.signal, (percent) => onState('uploading', percent));
        else await this.#send(abort.signal);
      }
      onState('queued');
      const job = await this.#create(parameters, abort.signal);
      await this.#finish(job, abort.signal, onState);
      onState('downloading');
      const result = await this.#download(job, abort.signal);
      abort.signal.throwIfAborted();
      this.discard(); // The server's copies are no longer needed.
      return result;
    } catch (error) {
      if (abort.signal.aborted) throw new PilotError('Cancelled.', true, 'cancelled');
      if (error instanceof PilotError) {
        if (error.state === 'expired') this.#forget();
        else if (!error.retry) this.discard();
        throw error;
      }
      throw new PilotError(UNEXPECTED, true);
    } finally {
      if (this.#abort === abort) this.#abort = null;
    }
  }

  /** Stop, and ask the server to delete its copies. Without a job there is nothing to ask for: they expire. */
  discard(): void {
    this.#abort?.abort();
    if (this.#job && this.#upload) {
      this.#request(`/jobs/${this.#job}`, { method: 'DELETE', keepalive: true }, 15_000).catch(() => {});
      this.#forget();
    }
  }

  #forget() { this.#upload = this.#job = null; }

  async #request(path: string, init: RequestInit, timeout: number, signal?: AbortSignal): Promise<Response> {
    signal?.throwIfAborted();
    const headers = new Headers(init.headers);
    if (this.#upload) headers.set('X-Access-Token', this.#upload.token);
    const limit = AbortSignal.timeout(timeout);
    try {
      return await this.#fetch(`${this.#api}/api/v1${path}`, {
        ...init, headers, credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
        signal: signal ? AbortSignal.any([signal, limit]) : limit,
      });
    } catch {
      throw new PilotError(UNREACHABLE, true);
    }
  }

  async #data(response: Response): Promise<Json> {
    const body = await response.json().catch(() => null);
    if (!body?.success || typeof body.data !== 'object' || !body.data) throw new PilotError(UNEXPECTED, true);
    return body.data;
  }

  /** Server text is never shown: only the status and the time to wait decide the message. */
  #refusal({ status, headers }: Response): PilotError {
    const wait = Number(headers.get('Retry-After'));
    if (this.#upload && (status === 401 || status === 404 || status === 410)) return expired();
    if (status === 413) return new PilotError('This PDF is larger than the server accepts.');
    if (status === 415) return new PilotError('The server did not recognise this file as a PDF.');
    if (status === 422 && !this.#upload) return new PilotError(DAMAGED);
    if (status === 422) return new PilotError('The server did not accept these settings.', true);
    if (status === 429 && !this.#upload && wait > 120) return new PilotError(`You have uploaded a lot in a short time. Try again in about ${Math.ceil(wait / 60)} minutes.`, true);
    if (status === 429) return new PilotError(this.#upload
      ? 'There were too many requests, or this file still has unfinished jobs. Wait a minute, then try again.'
      : 'You have uploaded too many files in a short time. Wait a few minutes, then try again.', true);
    if (status >= 500) return new PilotError('The processing server is busy or unavailable.', true);
    return new PilotError(UNEXPECTED, true);
  }

  async #send(signal: AbortSignal) {
    const form = new FormData();
    // The real name is not needed on the server, so it is not sent.
    form.append('file', new Blob([this.#file], { type: 'application/pdf' }), 'document.pdf');
    const response = await this.#request('/files/upload', { method: 'POST', body: form }, 120_000, signal);
    if (response.status !== 201) throw this.#refusal(response);
    const { file_id: id, access_token: token } = await this.#data(response);
    if (!isId(id) || typeof token !== 'string' || !token) throw new PilotError(UNEXPECTED, true);
    this.#upload = { id, token };
  }

  async #sendToStorage(signal: AbortSignal, onPercent: (percent: number) => void) {
    const body = new Blob([this.#file], { type: 'application/pdf' });
    const response = await this.#request('/files/uploads', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      // The real name is not needed on the server, so it is not sent.
      body: JSON.stringify({ filename: 'document.pdf', content_type: 'application/pdf', size_bytes: body.size }),
    }, 15_000, signal);
    if (response.status !== 201) throw this.#refusal(response);
    const { file_id: id, access_token: token, upload_url: url, upload_headers: headers } = await this.#data(response);
    if (!isId(id) || typeof token !== 'string' || !token || typeof url !== 'string' || !headers) throw new PilotError(UNEXPECTED, true);
    let shown = -1;
    const status = await this.#put(url, headers as Record<string, string>, body, (bytes) => {
      const percent = Math.min(100, Math.floor((bytes / body.size) * 100));
      if (percent > shown) onPercent((shown = percent));
    }, signal);
    signal.throwIfAborted();
    // 412: the file is already there, because only the answer to an earlier attempt was lost.
    if (status !== 200 && status !== 412) throw new PilotError('The upload was interrupted.', true);
    this.#upload = { id, token };
  }

  async #create(parameters: Json, signal: AbortSignal): Promise<string> {
    const response = await this.#request('/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ file_id: this.#upload!.id, tool: this.#tool, parameters }),
    }, 15_000, signal);
    // 200 means that the same job already exists, so trying again never creates a second one.
    if (response.status !== 202 && response.status !== 200) throw this.#refusal(response);
    const { job_id: id } = await this.#data(response);
    if (!isId(id)) throw new PilotError(UNEXPECTED, true);
    return (this.#job = id);
  }

  async #finish(job: string, signal: AbortSignal, onState: (state: State) => void) {
    const start = this.#now();
    let shown = 'queued', slow = false;
    for (let misses = 0; ;) {
      // Most jobs take about a second, so ask often at first.
      const passed = this.#now() - start;
      await this.#wait(passed < 3000 ? 400 : passed < 10_000 ? 1000 : 3000, signal);
      if (this.#now() - start > WAIT_LIMIT_MS) throw new PilotError(SLOW, true);
      let status: unknown, error: Json | null;
      try {
        const response = await this.#request(`/jobs/${job}`, {}, 15_000, signal);
        if (response.status !== 200) throw this.#refusal(response);
        const data = await this.#data(response);
        status = data.status;
        error = data.error as Json | null;
        misses = 0;
      } catch (reason) {
        // A short interruption does not end a job that is running on the server.
        if (signal.aborted || !(reason instanceof PilotError) || reason.state === 'expired' || ++misses >= 4) throw reason;
        continue;
      }
      if (status === 'completed') return;
      if (status === 'failed') {
        if (error?.code === 'expired' || error?.code === 'deleted' || error?.code === 'input_missing' || error?.code === 'too_many_results') throw expired();
        const code = String(error?.code);
        const [message, retry] = Object.hasOwn(JOB_ERRORS, code) ? JOB_ERRORS[code] : ['The server could not process this PDF.', false];
        throw new PilotError(message, retry);
      }
      if (status !== 'queued' && status !== 'processing') throw new PilotError(UNEXPECTED, true);
      if (status !== shown) onState((shown = status) as State);
      if (!slow && this.#now() - start > SLOW_AFTER_MS) { slow = true; onState('slow'); }
    }
  }

  async #download(job: string, signal: AbortSignal): Promise<Blob> {
    let response: Response;
    if (this.#transfer === 'presigned') {
      const answer = await this.#request(`/jobs/${job}/download-link`, {}, 15_000, signal);
      if (answer.status !== 200) throw this.#refusal(answer);
      const { url } = await this.#data(answer);
      if (typeof url !== 'string') throw new PilotError(UNEXPECTED, true);
      try {
        // Without the access token: storage does not need it.
        response = await this.#fetch(url, { credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer', signal: AbortSignal.any([signal, AbortSignal.timeout(300_000)]) });
      } catch {
        throw new PilotError('The download was interrupted.', true);
      }
      if (response.status !== 200) throw new PilotError('The download was interrupted.', true);
    } else {
      response = await this.#request(`/jobs/${job}/download`, {}, 300_000, signal);
      if (response.status !== 200) throw this.#refusal(response);
    }
    const result = await response.blob().catch(() => { throw new PilotError('The download was interrupted.', true); });
    if ((await result.slice(0, 5).text()) !== '%PDF-') throw new PilotError(UNEXPECTED, true);
    return result;
  }
}

/** What public/toolnest.js hands over once a PDF has been chosen. */
export type PilotPage = {
  file: File;
  button: HTMLButtonElement;
  change: HTMLButtonElement;
  out: HTMLElement;
  /** The chosen settings, as the API expects them. Throws a readable error if they are not valid. */
  parameters: () => Json;
  /** Whether the chosen settings only work in the browser. */
  browserOnly?: () => boolean;
  /** Checks a finished PDF and returns the page's usual result, with its download link. */
  finish: (result: Blob) => Promise<string>;
  /** The page's existing browser-side processing. */
  local: () => Promise<void>;
};

const WORDS: Partial<Record<State, string>> = {
  uploading: 'Uploading your PDF…',
  queued: 'Uploaded. Waiting to start…',
  slow: 'Still working. This takes longer than usual. You can keep waiting or cancel.',
};

const element = (tag: string, className: string, text: string) => Object.assign(document.createElement(tag), { className, textContent: text });

/** Make the page's main button use the backend for this file. Returns a function that ends the session. */
export function attach(api: string, tool: PilotTool, page: PilotPage, transfer: Transfer = 'direct'): () => void {
  const session = new PilotSession(api, tool, page.file, { transfer });
  const { note, browser: browserLabel, ...toolWords } = TOOL_WORDS[tool];
  const words: Partial<Record<State, string>> = { ...WORDS, ...toolWords };
  const { button, out } = page;
  const label = button.textContent;
  const cancel = element('button', '', 'Cancel') as HTMLButtonElement;
  const browser = element('button', '', browserLabel) as HTMLButtonElement;
  cancel.type = browser.type = 'button';
  cancel.hidden = browser.hidden = true;
  const tooLarge = page.file.size > MAX_UPLOAD_BYTES;
  const row = button.parentElement!;
  row.append(cancel, browser);
  row.before(element('p', 'note', note));

  const show = (state: string, className: string, text: string) => {
    out.dataset.state = state;
    out.replaceChildren(element('p', className, text));
    out.firstElementChild!.setAttribute('role', 'status');
  };
  const setBusy = (on: boolean) => {
    button.disabled = on || tooLarge;
    button.textContent = on ? 'Working…' : label;
    cancel.hidden = !on;
    if (on) browser.hidden = true;
  };

  const runInBrowser = async () => {
    session.discard();
    browser.disabled = true;
    delete out.dataset.state;
    await page.local();
    browser.disabled = false;
    if (tooLarge) button.disabled = true;
  };

  button.onclick = async () => {
    if (session.running) return;
    if (page.browserOnly?.()) return runInBrowser();
    let parameters: Json;
    try { parameters = page.parameters(); } catch (error) { show('failed', 'er', (error as Error).message); return; }
    setBusy(true);
    try {
      const result = await session.run(parameters, (state, percent) => show(state, 'note', `${words[state] ?? ''}${percent === undefined ? '' : ` ${percent}%`}`));
      out.innerHTML = await page.finish(result);
      out.dataset.state = 'completed';
    } catch (error) {
      const known = error instanceof PilotError ? error : null;
      show(known?.state ?? 'failed', known?.state === 'cancelled' ? 'note' : 'er', (error as Error).message);
      browser.hidden = false;
      setBusy(false);
      if (known && !known.retry) button.disabled = true;
      return;
    }
    setBusy(false);
  };
  cancel.onclick = () => session.discard();
  browser.onclick = runInBrowser;
  page.change.addEventListener('click', () => session.discard());

  if (tooLarge) {
    show('failed', 'er', 'This PDF is larger than the 25 MB the server accepts. It has not been uploaded.');
    button.disabled = true;
    browser.hidden = false;
  }
  return () => session.discard();
}
