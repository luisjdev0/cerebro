// The diagrams of the pages: a ```diagram block is a few lines of text, drawn as rows of boxes joined by
// arrows (Diagram.tsx). Being part of the page, their words are in its language, and they wrap on a
// narrow screen.
//
//   Row label :: Box; detail | Box        a row of boxes (label and details are optional)
//   ↓ what goes down                      an arrow to the next row (the text is optional)

export type Box = { name: string; detail?: string };
export type Step = { kind: 'row'; label?: string; boxes: Box[] } | { kind: 'arrow'; text: string };

export function parseDiagram(source: string): Step[] {
  return source
    .split('\n')
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line): Step => {
      if (line.startsWith('↓')) return { kind: 'arrow', text: line.slice(1).trim() };
      const at = line.indexOf(' :: ');
      const boxes = (at < 0 ? line : line.slice(at + 4)).split(' | ').map((box) => {
        // Only the first ";" splits: the rest belongs to the detail.
        const cut = box.indexOf(';');
        return cut < 0 ? { name: box.trim() } : { name: box.slice(0, cut).trim(), detail: box.slice(cut + 1).trim() };
      });
      return { kind: 'row', ...(at < 0 ? {} : { label: line.slice(0, at).trim() }), boxes };
    });
}
