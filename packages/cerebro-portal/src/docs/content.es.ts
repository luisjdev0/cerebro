// The Spanish pages. A chunk of its own: a reader downloads only the languages they read (content.ts).
export default import.meta.glob<string>('../../content/docs/es/*/*.md', { query: '?raw', import: 'default', eager: true });
