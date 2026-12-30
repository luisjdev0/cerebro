import { describe, expect, it } from 'vitest';
import { byResource, example, isDestructive, readEndpoints, type Spec } from './model';
import { buildRequest, toCurl } from './request';

const spec: Spec = {
  paths: {
    '/memories/{memory_id}': {
      delete: {
        operationId: 'forget_memories__memory_id__delete',
        summary: 'Forget a memory',
        tags: ['Memories'],
        parameters: [
          { name: 'memory_id', in: 'path', required: true, schema: { type: 'string' } },
          { name: 'authorization', in: 'header', required: false, schema: { type: 'string' } },
        ],
        responses: { '204': {} },
      },
    },
    '/memories': {
      post: {
        operationId: 'remember_memories_post',
        summary: 'Save a memory',
        tags: ['Memories'],
        parameters: [{ name: 'authorization', in: 'header', schema: { type: 'string' } }],
        requestBody: { content: { 'application/json': { schema: { $ref: '#/components/schemas/New' } } } },
        responses: { '201': { content: { 'application/json': { schema: { type: 'object' } } } } },
      },
    },
  },
  components: {
    schemas: {
      New: {
        type: 'object',
        required: ['text'],
        properties: { text: { type: 'string', description: 'The fact' }, tags: { type: 'array', items: { type: 'string' } } },
      },
    },
  },
};

const read = (translation?: Parameters<typeof readEndpoints>[2]) => readEndpoints('memory', spec, translation);
const named = (name: string) => read().find((e) => e.id === `api/memory/${name}`)!;

describe('API reference', () => {
  it('reads endpoints from the OpenAPI document, hiding the authorization header', () => {
    const forget = named('forget');
    expect(forget).toMatchObject({ method: 'DELETE', url: '/api/memory/memories/{memory_id}', auth: true });
    expect(forget.parameters.map((p) => p.name)).toEqual(['memory_id']);
    expect(forget.responses.map((r) => r.status)).toEqual([204, 401, 403, 404]);
    expect(byResource(read()).map((e) => e.group)).toEqual(['Memories', 'Memories']);
  });

  it('uses the Spanish texts when there are any, and the English ones otherwise', () => {
    const spanish = read({ operations: { remember_memories_post: { summary: 'Guardar una memoria' } }, fields: {} });
    expect(spanish.map((e) => e.summary).sort()).toEqual(['Forget a memory', 'Guardar una memoria']);
  });

  it('builds an example body from the schema', () => {
    expect(named('remember').body?.fields.map((f) => f.name)).toEqual(['text', 'tags']);
    expect(example(spec.components!.schemas!.New!, spec, true)).toEqual({ text: 'string' });
  });

  it('asks first before deleting or cutting off', () => {
    expect(isDestructive({ service: 'memory', method: 'DELETE', path: '/memories/{memory_id}' })).toBe(true);
    expect(isDestructive({ service: 'auth', method: 'POST', path: '/logout' })).toBe(true);
    expect(isDestructive({ service: 'memory', method: 'POST', path: '/memories' })).toBe(false);
  });

  it('builds the request, encoding path values and refusing the ones that change the path', () => {
    const forget = named('forget');
    const built = buildRequest(forget, { values: { memory_id: 'a/b?' }, body: '' });
    expect('request' in built && built.request).toMatchObject({ method: 'DELETE', url: '/api/memory/memories/a%2Fb%3F' });
    expect(buildRequest(forget, { values: { memory_id: '..' }, body: '' })).toMatchObject({ problem: { kind: 'invalid' } });
    expect(buildRequest(forget, { values: {}, body: '' })).toMatchObject({ problem: { kind: 'missing' } });
    expect(buildRequest(named('remember'), { values: {}, body: '{' })).toMatchObject({ problem: { kind: 'json' } });
  });

  it('copies cURL with a variable in place of the token', () => {
    const built = buildRequest(named('remember'), { values: {}, body: '{"text":"it\'s"}' });
    if (!('request' in built)) throw new Error('not built');
    const curl = toCurl(built.request, 'https://cerebro.test', { auth: true, download: false });
    expect(curl).toContain('Authorization: Bearer $CEREBRO_TOKEN');
    expect(curl).toContain("it'\\''s");
    expect(curl).toContain('https://cerebro.test/api/memory/memories');
  });
});
