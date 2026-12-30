// The request "Try it" sends, and the same one as a cURL command.
import type { Endpoint } from './model';

/** What the reader typed, by parameter name, and the body as text. */
export type Input = { values: Record<string, string>; body: string };

export type Request = { method: string; url: string; headers: Record<string, string>; body?: string };

export type Problem = { kind: 'missing' | 'invalid'; name: string } | { kind: 'json' };

/** A path value of `.` or `..` would be resolved by the browser and reach another endpoint. */
const unsafe = (value: string) => value === '.' || value === '..';

export function buildRequest(endpoint: Endpoint, input: Input): { request: Request } | { problem: Problem } {
  let path = endpoint.path;
  const query = new URLSearchParams();
  const headers: Record<string, string> = {};
  for (const parameter of endpoint.parameters) {
    const value = input.values[parameter.name] ?? '';
    if (value === '') {
      if (parameter.required) return { problem: { kind: 'missing', name: parameter.name } };
      continue;
    }
    if (parameter.in === 'path') {
      if (unsafe(value)) return { problem: { kind: 'invalid', name: parameter.name } };
      path = path.replace(`{${parameter.name}}`, encodeURIComponent(value));
    } else if (parameter.in === 'query') query.append(parameter.name, value);
    else headers[parameter.name] = value;
  }
  let body: string | undefined;
  if (endpoint.body && input.body.trim()) {
    try {
      JSON.parse(input.body);
    } catch {
      return { problem: { kind: 'json' } };
    }
    body = input.body;
    headers['Content-Type'] = 'application/json';
  }
  const search = query.toString();
  return {
    request: {
      method: endpoint.method,
      url: `/api/${endpoint.service}${path}${search ? `?${search}` : ''}`,
      headers,
      ...(body === undefined ? {} : { body }),
    },
  };
}

const quote = (text: string) => `'${text.replace(/'/g, `'\\''`)}'`;

/** The command never carries the typed token: it reads it from the environment. */
export function toCurl(request: Request, origin: string, options: { auth: boolean; download?: boolean }): string {
  const lines = [`curl${request.method === 'GET' ? '' : ` -X ${request.method}`} ${quote(origin + request.url)}`];
  if (options.auth) lines.push('-H "Authorization: Bearer $CEREBRO_TOKEN"');
  for (const [name, value] of Object.entries(request.headers)) lines.push(`-H ${quote(`${name}: ${value}`)}`);
  if (request.body !== undefined) lines.push(`-d ${quote(request.body)}`);
  if (options.download) lines.push('-OJ');
  return lines.join(' \\\n  ');
}

/** Above this a body is only offered as a file. */
export const SHOWN_LIMIT = 200_000;

export type Result = {
  status: number;
  ms: number;
  type: string;
  size: number;
  /** The body as shown; undefined when it is not text. */
  text?: string;
  truncated: boolean;
  /** Offered when the body is not all on screen, or came as an attachment. */
  file?: { blob: Blob; name: string };
};

export async function readResult(response: Response, ms: number): Promise<Result> {
  const type = response.headers.get('content-type') ?? '';
  const disposition = response.headers.get('content-disposition') ?? '';
  const attachment = /^\s*attachment/i.test(disposition);
  const blob = await response.blob();
  const textual = !attachment && (blob.size === 0 || /^(text\/|application\/(json|xml|problem\+json|yaml))/i.test(type));
  let text: string | undefined;
  let truncated = false;
  if (textual) {
    truncated = blob.size > SHOWN_LIMIT;
    text = await (truncated ? blob.slice(0, SHOWN_LIMIT) : blob).text();
    if (!truncated && type.includes('json') && text) {
      try {
        text = JSON.stringify(JSON.parse(text), null, 2);
      } catch {
        /* shown as it came */
      }
    }
  }
  const named = /filename="?([^";]+)"?/i.exec(disposition)?.[1];
  return {
    status: response.status,
    ms,
    type,
    size: blob.size,
    ...(text === undefined ? {} : { text }),
    truncated,
    ...(text === undefined || truncated ? { file: { blob, name: named ?? 'response' } } : {}),
  };
}
