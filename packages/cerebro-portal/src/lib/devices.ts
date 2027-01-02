// The app passwords that let a person's phone or desktop calendar reach cerebro over CalDAV
// (`/auth/me/app-passwords`). A password comes back once, when it is created, and is kept nowhere.
import { api } from './api';

const BASE = '/auth/me/app-passwords';

export type Device = { id: string; name: string; include_dates: boolean; created_at: string; last_used_at: string | null };
/** What the device has to be told: the user name to type and where cerebro is reached from outside. */
export type DeviceAccess = { username: string; server_url: string | null };
export type DeviceList = DeviceAccess & { items: Device[] };
export type NewDevice = DeviceAccess & Device & { password: string };

export const listDevices = () => api<DeviceList>(BASE);
export const createDevice = (body: { name: string; include_dates: boolean }) => api<NewDevice>(BASE, { method: 'POST', json: body });
export const revokeDevice = (id: string) => api<void>(`${BASE}/${encodeURIComponent(id)}`, { method: 'DELETE' });

/** The public address of the portal, or the one in the browser when none is configured. `server` is
 *  what an iPhone asks for (host and port); `url` is the whole CalDAV address other apps ask for. */
export function davAddress(serverUrl: string | null, origin: string) {
  const base = new URL(serverUrl || origin);
  const path = base.pathname.replace(/\/+$/, '');
  return { server: base.host, url: `${base.origin}${path}/dav/`, secure: base.protocol === 'https:' };
}
