import { describe, expect, it } from 'vitest';
import changelog from '../../../../CHANGELOG.md?raw';
import { version } from '../../package.json';

describe('portal version', () => {
  it('is the newest release in CHANGELOG.md', () => {
    const released = /^## \[(\d+\.\d+\.\d+)\]/m.exec(changelog)?.[1];
    expect(version).toBe(released);
    expect(__CEREBRO_VERSION__).toBe(released);
  });
});
