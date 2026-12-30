// The changelog page is the repository's CHANGELOG.md under the page's own title, so there is one file to
// keep. The portal's image gets it from the `repo` build context (compose.yaml).
import changelog from '../../../../CHANGELOG.md?raw';

export const CHANGELOG_PAGE = 'server/changelog';

/** The versions and their notes: without the file's own title, and without the brackets and link
 * definitions of its headings, which only some versions have. */
export const releases = (source: string): string =>
  source
    .slice(source.indexOf('\n## ') + 1)
    .replace(/^## \[([^\]]+)\]/gm, '## $1')
    .replace(/^\[[^\]]+\]: \S+\n?/gm, '');

export const withChangelog = (files: Record<string, string>): Record<string, string> =>
  Object.fromEntries(
    Object.entries(files).map(([path, source]) => [path, path.endsWith(`/${CHANGELOG_PAGE}.md`) ? `${source}\n${releases(changelog)}` : source]),
  );
