import { describe, expect, it } from 'vitest';
import { diagramNodeId, runDuration, yamlSteps } from './flows';

describe('yamlSteps', () => {
  it('reads id, type and line of each step, ignoring what is nested', () => {
    const yaml = `metadata:
  name: x
  id: not-a-step
entry: a
procedure:
  # a comment
  - id: a
    type: task
    description: |
      - id: inside-a-description
  - type: decision
    id: "b"   # quoted
    branches:
      yes: a
    checkpoint:
      required: true
      type: nope
  - {id: c, type: delegate}
tools:
  - id: not-a-step-either
`;
    expect(yamlSteps(yaml)).toEqual([
      { id: 'a', type: 'task', line: 6 },
      { id: 'b', type: 'decision', line: 10 },
      { id: 'c', type: 'delegate', line: 17 },
    ]);
  });
  it('accepts a list that is not indented and a bare dash', () => {
    const yaml = 'procedure:\n- id: a\n  type: task\n-\n  id: b\n  type: task\nentry: a\n';
    expect(yamlSteps(yaml).map((s) => s.id)).toEqual(['a', 'b']);
  });
  it('gives nothing for what has no procedure', () => {
    expect(yamlSteps('')).toEqual([]);
    expect(yamlSteps('metadata:\n  name: x\n')).toEqual([]);
  });
});

describe('runDuration', () => {
  const run = (completed_at: string | null) => ({ started_at: '2026-01-01T10:00:00Z', completed_at });
  it('uses the two largest units', () => {
    expect(runDuration(run('2026-01-01T10:00:23Z'))).toBe('23 s');
    expect(runDuration(run('2026-01-01T10:03:29Z'))).toBe('3 min 29 s');
    expect(runDuration(run('2026-01-01T11:55:10Z'))).toBe('1 h 55 min');
  });
  it('is a dash until the run ends', () => {
    expect(runDuration(run(null))).toBe('\u2014');
  });
});

describe('diagramNodeId', () => {
  it('follows the ids of the API diagram', () => {
    expect(diagramNodeId('list-open.mr')).toBe('s_list_open_mr');
  });
});
