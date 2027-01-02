import { describe, expect, it } from 'vitest';
import { allowedActions } from './commands';
import { requestIntent, takeIntent } from './intents';
import { allowedPanels } from './shell';

const ids = (panels: ReturnType<typeof allowedPanels>, master = false) => allowedActions(panels, master).map((a) => a.id);

describe('search actions', () => {
  it('offers only what the session may do', () => {
    const user = ids(allowedPanels((module) => module === 'docs', false));
    expect(user).toEqual(['newDocument', 'newDocCategory', 'importDocCategory', 'changePassword']);
    expect(ids(allowedPanels(() => true, true))).toContain('newUser');
    expect(ids(allowedPanels(() => true, true), true)).not.toContain('changePassword');
  });
  it('gives a request to the screen once', () => {
    requestIntent('users');
    expect(takeIntent('groups')).toBe(false);
    expect(takeIntent('users')).toBe(true);
    expect(takeIntent('users')).toBe(false);
  });
});
