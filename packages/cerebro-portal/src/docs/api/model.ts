// What the API reference shows, made from a service's OpenAPI document. Pure functions: no network.

export const SERVICE_IDS = ['memory', 'docs', 'flows', 'planner', 'hooks', 'calendar', 'auth'] as const;
export type ServiceId = (typeof SERVICE_IDS)[number];
export type Method = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
const METHODS = ['get', 'post', 'put', 'patch', 'delete'] as const;

export type Schema = {
  $ref?: string;
  type?: string;
  format?: string;
  enum?: unknown[];
  const?: unknown;
  anyOf?: Schema[];
  items?: Schema;
  properties?: Record<string, Schema>;
  required?: string[];
  default?: unknown;
  description?: string;
  minimum?: number;
  maximum?: number;
  minLength?: number;
  maxLength?: number;
  minItems?: number;
};

type RawParameter = { name: string; in: 'path' | 'query' | 'header'; required?: boolean; description?: string; schema: Schema };
type RawContent = { content?: Record<string, { schema?: Schema }> };
type RawOperation = {
  operationId: string;
  summary?: string;
  description?: string;
  tags?: string[];
  parameters?: RawParameter[];
  requestBody?: RawContent;
  responses?: Record<string, RawContent>;
};
export type Spec = {
  paths: Record<string, Partial<Record<(typeof METHODS)[number], RawOperation>>>;
  components?: { schemas?: Record<string, Schema> };
};

/** The Spanish texts of one service (content/docs/es/api-reference.json). */
export type Translation = {
  tags?: Record<string, string>;
  operations?: Record<string, { summary?: string; description?: string; params?: Record<string, string> }>;
  fields?: Record<string, string>;
};

/** What a type is made of; the page words it in the reader's language. */
export type TypeInfo = {
  kind: 'text' | 'integer' | 'number' | 'boolean' | 'object' | 'any' | 'list' | 'datetime' | 'uuid' | 'password' | 'choice';
  choices?: string[];
  of?: TypeInfo;
  min?: number;
  max?: number;
};

export type Row = {
  name: string;
  /** Depth of a field inside an object. */
  depth: number;
  type: TypeInfo;
  required: boolean;
  description: string;
  /** As text, when the schema states one. */
  fallback?: string;
};

export type Parameter = Row & { in: 'path' | 'query' | 'header' };

export type ResponseDoc = {
  status: number;
  /** Undefined when the document does not describe the body. */
  example?: unknown;
  download?: boolean;
};

export type Endpoint = {
  /** `api/<service>/<function name>`: the page of this endpoint. */
  id: string;
  service: ServiceId;
  method: Method;
  /** As the service declares it, without the `/api/<service>` prefix. */
  path: string;
  url: string;
  tag: string;
  /** The tag as the reader sees it. */
  group: string;
  summary: string;
  description: string;
  /** Takes a bearer token. */
  auth: boolean;
  parameters: Parameter[];
  body?: { fields: Row[]; example: string };
  responses: ResponseDoc[];
};

/** Endpoints whose answer is a file, which the document cannot tell. */
const DOWNLOADS = new Set(['auth POST /backup', 'docs GET /categories/{slug}/export', 'flows GET /categories/{slug}/export', 'docs GET /transfers/{token}', 'flows GET /transfers/{token}']);

/** Calls that destroy or cut off something without being a DELETE. */
const DESTRUCTIVE = new Set([
  'auth POST /logout',
  'auth PATCH /users/{name}',
  'auth PATCH /tokens/{token_id}',
  'auth POST /users/{name}/password',
  'auth POST /groups/{slug}/scopes',
  'calendar POST /feed/rotate',
  'calendar POST /integrations/microsoft/certificate/activate',
  'docs POST /categories/import',
  'docs PUT /transfers/{token}',
  'flows POST /categories/import',
  'flows PUT /transfers/{token}',
  'flows POST /runs/{run_id}/abort',
  'hooks POST /hooks/test',
  'hooks POST /hooks/{hook}/run',
  'hooks PUT /scripts/{script}',
  'memory POST /contexts/{slug}/compaction',
  'memory POST /contexts/{slug}/compaction/{compaction_id}/undo',
]);

export const isDestructive = (endpoint: Pick<Endpoint, 'service' | 'method' | 'path'>): boolean =>
  endpoint.method === 'DELETE' || DESTRUCTIVE.has(`${endpoint.service} ${endpoint.method} ${endpoint.path}`);

/** FastAPI makes an operationId out of the function, the path and the method: the function is enough. */
export function endpointName(operationId: string, path: string, method: string): string {
  const suffix = `${path.replace(/\W/g, '_')}_${method.toLowerCase()}`;
  return operationId.endsWith(suffix) ? operationId.slice(0, -suffix.length) || operationId : operationId;
}

function resolve(schema: Schema, spec: Spec): Schema {
  let found = schema;
  for (let i = 0; found.$ref && i < 8; i++) {
    const name = found.$ref.slice(found.$ref.lastIndexOf('/') + 1);
    found = spec.components?.schemas?.[name] ?? {};
  }
  return found;
}

/** `anyOf [X, null]` is how an optional field is written. */
function unwrap(schema: Schema, spec: Spec): Schema {
  const found = resolve(schema, spec);
  const option = found.anyOf?.find((o) => resolve(o, spec).type !== 'null');
  if (!option) return found;
  const { anyOf: _anyOf, ...rest } = found;
  return { ...rest, ...unwrap(option, spec) };
}

export function typeOf(schema: Schema, spec: Spec): TypeInfo {
  const found = unwrap(schema, spec);
  if (found.enum || found.const !== undefined) return { kind: 'choice', choices: (found.enum ?? [found.const]).map(String) };
  const range = { ...(found.minimum === undefined ? {} : { min: found.minimum }), ...(found.maximum === undefined ? {} : { max: found.maximum }) };
  switch (found.type) {
    case 'string':
      if (found.format === 'date-time') return { kind: 'datetime' };
      if (found.format === 'uuid') return { kind: 'uuid' };
      if (found.format === 'password') return { kind: 'password' };
      return { kind: 'text' };
    case 'integer':
    case 'number':
      return { kind: found.type, ...range };
    case 'boolean':
      return { kind: 'boolean' };
    case 'array':
      return { kind: 'list', of: typeOf(found.items ?? {}, spec) };
    case 'object':
      return { kind: 'object' };
    default:
      return { kind: found.properties ? 'object' : 'any' };
  }
}

/** A sample value of a schema, the same on every run. `required` keeps only what must be sent. */
export function example(schema: Schema, spec: Spec, required = false, depth = 0): unknown {
  const raw = resolve(schema, spec);
  if (raw.anyOf) {
    const options = raw.anyOf.filter((o) => resolve(o, spec).type !== 'null');
    // Where a response has several shapes, the whole one is what a plain call returns.
    const plain = options.find((o) => !/(Section|Outline|Summary)/.test(`${o.$ref ?? ''}${o.items?.$ref ?? ''}`));
    return options.length ? example(plain ?? options[0]!, spec, required, depth) : null;
  }
  if (raw.default !== undefined && raw.default !== null) return raw.default;
  if (raw.const !== undefined) return raw.const;
  if (raw.enum) return raw.enum[0];
  if (raw.properties) {
    if (depth > 4) return {};
    return Object.fromEntries(
      Object.entries(raw.properties)
        .filter(([name]) => !required || raw.required?.includes(name))
        .map(([name, sub]) => [name, example(sub, spec, required, depth + 1)]),
    );
  }
  switch (raw.type) {
    case 'array':
      return depth > 4 ? [] : [example(raw.items ?? {}, spec, required, depth + 1)];
    case 'object':
      return {};
    case 'integer':
    case 'number':
      return raw.minimum ?? 0;
    case 'boolean':
      return false;
    case 'string':
      if (raw.format === 'date-time') return '2026-01-01T00:00:00Z';
      if (raw.format === 'uuid') return '3fa85f64-5717-4562-b3fc-2c963f66afa6';
      // Long enough for what asks for a minimum, so the request is not refused for its sample.
      return 'string'.padEnd(raw.minLength ?? 0, '-');
    default:
      return null;
  }
}

const asText = (value: unknown): string | undefined => (value === undefined || value === null ? undefined : typeof value === 'string' ? value : JSON.stringify(value));

function rows(schema: Schema, spec: Spec, describe: (name: string, own: string) => string, prefix = '', depth = 0): Row[] {
  const object = unwrap(schema, spec);
  return Object.entries(object.properties ?? {}).flatMap(([name, sub]) => {
    const inner = unwrap(sub, spec);
    const full = prefix + name;
    const fallback = asText(sub.default);
    const row: Row = {
      name: full,
      depth,
      type: typeOf(sub, spec),
      required: object.required?.includes(name) ?? false,
      description: describe(full, sub.description ?? inner.description ?? ''),
      ...(fallback === undefined ? {} : { fallback }),
    };
    const nested = inner.type === 'array' ? unwrap(inner.items ?? {}, spec) : inner;
    const children = nested.properties && depth < 3 ? rows(nested, spec, describe, `${full}${inner.type === 'array' ? '[]' : ''}.`, depth + 1) : [];
    return [row, ...children];
  });
}

export function readEndpoints(service: ServiceId, spec: Spec, translation?: Translation): Endpoint[] {
  const found: Endpoint[] = [];
  for (const [path, methods] of Object.entries(spec.paths ?? {})) {
    for (const key of METHODS) {
      const operation = methods[key];
      if (!operation) continue;
      const method = key.toUpperCase() as Method;
      const spanish = translation?.operations?.[operation.operationId];
      const tag = operation.tags?.[0] ?? 'Service';
      const raw = operation.parameters ?? [];
      const auth = raw.some((p) => p.in === 'header' && p.name.toLowerCase() === 'authorization');
      const parameters = raw
        .filter((p) => !(p.in === 'header' && p.name.toLowerCase() === 'authorization'))
        .map((p): Parameter => {
          const fallback = asText(p.schema.default);
          return {
            name: p.name,
            in: p.in,
            depth: 0,
            type: typeOf(p.schema, spec),
            required: p.required ?? false,
            description: spanish?.params?.[p.name] ?? p.description ?? p.schema.description ?? '',
            ...(fallback === undefined ? {} : { fallback }),
          };
        });

      const bodySchema = operation.requestBody?.content?.['application/json']?.schema;
      let body: Endpoint['body'];
      if (bodySchema) {
        const model = bodySchema.$ref?.slice(bodySchema.$ref.lastIndexOf('/') + 1) ?? '';
        body = {
          fields: rows(bodySchema, spec, (name, own) => translation?.fields?.[`${model}.${name}`] ?? own),
          example: JSON.stringify(example(bodySchema, spec, true), null, 2),
        };
      }

      const download = DOWNLOADS.has(`${service} ${method} ${path}`);
      const responses: ResponseDoc[] = Object.entries(operation.responses ?? {}).map(([status, response]) => {
        const schema = response.content?.['application/json']?.schema;
        if (download && status === '200') return { status: Number(status), download: true };
        if (status === '422') return { status: 422, example: { detail: [{ type: 'missing', loc: ['body', 'field'], msg: 'Field required' }] } };
        const described = schema && Object.keys(schema).some((k) => k !== 'title');
        return { status: Number(status), ...(described ? { example: example(schema, spec) } : {}) };
      });
      // Not in the document, but every protected call can answer them.
      const add = (status: number, detail: string) => {
        if (!responses.some((r) => r.status === status)) responses.push({ status, example: { detail } });
      };
      if (auth) {
        add(401, 'missing or invalid Authorization: Bearer <token>');
        add(403, 'not allowed');
      }
      if (path.includes('{')) add(404, 'not found');
      responses.sort((a, b) => a.status - b.status);

      found.push({
        id: `api/${service}/${endpointName(operation.operationId, path, method)}`,
        service,
        method,
        path,
        url: `/api/${service}${path}`,
        tag,
        group: translation?.tags?.[tag] ?? tag,
        summary: spanish?.summary ?? operation.summary ?? `${method} ${path}`,
        description: spanish?.description ?? operation.description ?? '',
        auth,
        parameters,
        ...(body ? { body } : {}),
        responses,
      });
    }
  }
  return found;
}

/** The order of the sidebar: by resource, then by path and method. Health goes last. */
export function byResource(endpoints: Endpoint[]): Endpoint[] {
  const tags = [...new Set(endpoints.map((e) => e.tag))];
  const size = (tag: string) => (tag === 'Service' ? -1 : endpoints.filter((e) => e.tag === tag).length);
  tags.sort((a, b) => size(b) - size(a));
  const rank = (e: Endpoint) => METHODS.indexOf(e.method.toLowerCase() as (typeof METHODS)[number]);
  return tags.flatMap((tag) => endpoints.filter((e) => e.tag === tag).sort((a, b) => a.path.localeCompare(b.path) || rank(a) - rank(b)));
}
