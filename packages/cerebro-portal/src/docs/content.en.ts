// The English pages. A chunk of its own: a reader downloads only the languages they read (content.ts).
import { withChangelog } from './changelog';

export default withChangelog(import.meta.glob<string>('../../content/docs/en/*/*.md', { query: '?raw', import: 'default', eager: true }));
