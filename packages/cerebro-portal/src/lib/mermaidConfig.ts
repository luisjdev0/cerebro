// The one Mermaid configuration of the portal. Diagram labels come from stored flow text, so
// whatever HTML they carry is limited to plain text formatting: no forms or controls, no
// images or other remote content, no links and no styles.

import type { MermaidConfig } from 'mermaid';

export function mermaidConfig(overrides: MermaidConfig): MermaidConfig {
  return {
    ...overrides,
    startOnLoad: false,
    securityLevel: 'strict',
    // Keys a directive inside a diagram cannot change (Mermaid's defaults plus the last two).
    secure: ['secure', 'securityLevel', 'startOnLoad', 'maxTextSize', 'suppressErrorRendering', 'maxEdges', 'themeCSS', 'dompurifyConfig'],
    // Replaces Mermaid's label sanitizer settings with an allow list.
    dompurifyConfig: {
      ALLOWED_TAGS: ['b', 'br', 'code', 'div', 'em', 'i', 'p', 'span', 'strong'],
      ALLOWED_ATTR: ['class'],
    },
  };
}
