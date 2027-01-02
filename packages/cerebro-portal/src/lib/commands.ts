// The actions of the search, besides going to a screen. Only those the session may do are offered.
import type { Intent } from './intents';
import type { PanelId } from './shell';

/** `panel` is where each one happens: an action is offered when its screen is. `intent` tells that
 * screen which of its actions it is; without it, the screen's main one. */
export const ACTIONS = [
  { id: 'newMemory', panel: 'memory', words: 'create' },
  { id: 'newContext', panel: 'contexts', words: 'create' },
  { id: 'newDocument', panel: 'documents', words: 'create' },
  { id: 'newDocCategory', panel: 'categories', words: 'create' },
  { id: 'importDocCategory', panel: 'categories', words: 'importing', intent: 'importDocCategory' },
  { id: 'newFlow', panel: 'workflows', words: 'create' },
  { id: 'newFlowCategory', panel: 'flowCategories', words: 'create' },
  { id: 'importFlowCategory', panel: 'flowCategories', words: 'importing', intent: 'importFlowCategory' },
  { id: 'newProject', panel: 'projects', words: 'create' },
  { id: 'newTask', panel: 'myTasks', words: 'create' },
  { id: 'newSchedule', panel: 'schedules', words: 'create' },
  { id: 'newEvent', panel: 'calendar', words: 'create' },
  { id: 'connectCalendar', panel: 'connections', words: 'create' },
  { id: 'connectDevice', panel: 'devices', words: 'create' },
  { id: 'newUser', panel: 'users', words: 'create' },
  { id: 'newGroup', panel: 'groups', words: 'create' },
  { id: 'newToken', panel: 'tokens', words: 'create' },
  { id: 'downloadBackup', panel: 'backup', words: 'backup' },
  { id: 'changePassword', panel: 'account', words: 'password' },
] as const satisfies readonly { id: string; panel: PanelId; words: string; intent?: Intent }[];

/** The master user has no password to change here. */
export const allowedActions = (panels: PanelId[], master: boolean) =>
  ACTIONS.filter((action) => panels.includes(action.panel) && !(master && action.id === 'changePassword'));
