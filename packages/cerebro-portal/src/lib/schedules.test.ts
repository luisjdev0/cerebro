import { describe, expect, it } from 'vitest';
import {
  buildCron,
  createPayload,
  describeSchedule,
  formatMoment,
  formFrom,
  formProblem,
  joinArgs,
  newForm,
  parseCron,
  scriptFileProblem,
  secretsNeeded,
  splitArgs,
  testPayload,
  updatePayload,
  wallClock,
  type Schedule,
} from './schedules';

const webhook: Schedule = {
  id: 'h1',
  name: 'Report',
  kind: 'webhook',
  enabled: true,
  cron: '0 7 * * 1',
  run_at: null,
  timezone: 'America/Bogota',
  next_run_at: null,
  last_run_status: null,
  last_run_at: null,
  timeout_seconds: 30,
  method: 'POST',
  url: 'https://example.com/a',
  headers: [
    { name: 'Content-Type', value: 'application/json', secret: false },
    { name: 'Authorization', value: null, secret: true },
  ],
  body: '{"a":1}',
  retries: 2,
  command: null,
  script: null,
  args: [],
};

describe('arguments', () => {
  it('reads quotes and backslashes, and writes back the same list', () => {
    expect(splitArgs(`one  "two words" 'a\\b' c\\ d ""`)).toEqual(['one', 'two words', 'a\\b', 'c d', '']);
    const args = ['plain', 'two words', '', 'say "hi"', 'back\\slash', "it's", 'line\nbreak'];
    expect(splitArgs(joinArgs(args))).toEqual(args);
  });
});

describe('repetition', () => {
  it('reads what it writes', () => {
    for (const cron of ['* * * * *', '*/15 * * * *', '0 * * * *', '0 */6 * * *', '30 2 * * *', '0 7 * * 1', '5 8 31 * *']) {
      expect(parseCron(cron).repeat).not.toBe('cron');
      expect(buildCron(parseCron(cron))).toBe(cron);
    }
    expect(parseCron('0 0 * * 7').weekday).toBe(0);
  });
  it('keeps anything else as an expression', () => {
    for (const cron of ['*/7 * * * *', '30 */6 * * *', '0 9 * * 1-5', '0 9 1 1 *', '0 9 1 * 1', 'nonsense']) {
      expect(parseCron(cron)).toMatchObject({ repeat: 'cron', cron });
      expect(buildCron(parseCron(cron))).toBe(cron);
    }
  });
  it('says what a schedule is', () => {
    const t = (key: string, values?: Record<string, unknown>) => `${key} ${Object.values(values ?? {}).join(' ')}`.trim();
    expect(describeSchedule(null, t, 'en')).toBe('schedules.describe.once');
    expect(describeSchedule('0 7 * * 1', t, 'en')).toBe('schedules.describe.weekly Monday 07:00');
    expect(describeSchedule('0 9 * * 1-5', t, 'en')).toBe('0 9 * * 1-5');
  });
});

describe('dates', () => {
  const now = new Date('2026-12-31T17:00:00Z');
  it('reads the clock of a zone', () => {
    expect(wallClock(new Date('2027-01-01T02:30:00Z'), 'America/Bogota')).toEqual({ date: '2026-12-31', time: '21:30' });
  });
  it('names near days and dates the others', () => {
    expect(formatMoment('2026-12-31T18:00:00Z', 'en', 'UTC', now)).toMatch(/^today, /);
    expect(formatMoment('2027-01-01T02:00:00Z', 'en', 'UTC', now)).toMatch(/^tomorrow, /);
    expect(formatMoment('2027-01-04T07:00:00Z', 'en', 'UTC', now)).toMatch(/^Mon, Jan 4, /);
    expect(formatMoment('2027-12-04T07:00:00Z', 'en', 'UTC', now)).toContain('2027');
  });
});

describe('the form', () => {
  it('changes nothing when nothing was changed', () => {
    expect(updatePayload(formFrom(webhook), webhook)).toEqual({});
  });
  it('sends only what changed, and a kept secret without its value', () => {
    const form = formFrom(webhook);
    expect(updatePayload({ ...form, retries: 0 }, webhook)).toEqual({ retries: 0 });
    expect(updatePayload({ ...form, time: '08:00' }, webhook)).toEqual({ cron: '0 8 * * 1', timezone: 'America/Bogota' });
    const headers = [...form.headers, { name: 'X-A', value: '1', secret: false }];
    expect(updatePayload({ ...form, headers }, webhook).headers).toEqual([
      { name: 'Content-Type', value: 'application/json', secret: false },
      { name: 'Authorization', secret: true },
      { name: 'X-A', value: '1', secret: false },
    ]);
  });
  it('asks for stored secrets again when the URL points to another server', () => {
    const form = formFrom(webhook);
    expect(secretsNeeded({ ...form, url: 'https://example.com:443/b' }, webhook)).toBe(false);
    for (const url of ['http://example.com/a', 'https://example.com:8443/a', 'https://other.example/a']) {
      expect(secretsNeeded({ ...form, url }, webhook)).toBe(true);
      expect(formProblem({ ...form, url }, webhook)).toBe('secrets');
    }
    const typed = form.headers.map((h) => (h.secret ? { ...h, value: 'again' } : h));
    expect(formProblem({ ...form, url: 'https://other.example/a', headers: typed }, webhook)).toBeNull();
  });
  it('needs a value for a secret that was renamed or is no longer secret', () => {
    const form = formFrom(webhook);
    for (const patch of [{ name: 'X-Key' }, { secret: false }]) {
      const headers = form.headers.map((h) => (h.secret ? { ...h, ...patch } : h));
      expect(formProblem({ ...form, headers }, webhook)).toBe('headers');
    }
  });
  it('builds a new command and a test of a saved webhook', () => {
    const form = { ...newForm('UTC'), name: ' Backup ', kind: 'command' as const, commandMode: 'script' as const, script: 'b.sh', args: 'a "b c"', when: 'once' as const, runDate: '2027-01-02', runTime: '09:00' };
    expect(createPayload(form)).toEqual({ name: 'Backup', kind: 'command', timeout_seconds: 300, script: 'b.sh', args: ['a', 'b c'], run_at: '2027-01-02T09:00:00', timezone: 'UTC' });
    expect(testPayload(formFrom(webhook), webhook).secrets_from).toBe('h1');
    expect(testPayload(newForm('UTC'), null)).not.toHaveProperty('secrets_from');
  });
  it('tests without a name or a schedule', () => {
    const form = { ...newForm('UTC'), url: 'https://example.com' };
    expect(formProblem(form, null)).toBe('name');
    expect(formProblem(form, null, true)).toBeNull();
  });
});

describe('script files', () => {
  it('checks the name and the size', () => {
    expect(scriptFileProblem('a-1.sh', 'echo')).toBeNull();
    expect(scriptFileProblem('a b.sh', 'echo')).toBe('name');
    expect(scriptFileProblem('a.txt', 'echo')).toBe('name');
    expect(scriptFileProblem('a.sh', '')).toBe('empty');
    expect(scriptFileProblem('a.sh', 'x'.repeat(64 * 1024 + 1))).toBe('size');
  });
});
