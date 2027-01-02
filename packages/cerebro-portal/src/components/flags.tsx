// Drawn here because emoji flags do not render on Windows.
const FLAG = 'h-3 w-[18px] rounded-[2px] ring-1 ring-black/10';

/** United States, for English. */
export function UsFlag() {
  return (
    <svg viewBox="0 0 39 26" className={FLAG} aria-hidden>
      <rect width="39" height="26" fill="#fff" />
      {[0, 2, 4, 6, 8, 10, 12].map((i) => (
        <rect key={i} y={i * 2} width="39" height="2" fill="#b22234" />
      ))}
      <rect width="18" height="14" fill="#3c3b6e" />
      {[3, 7, 11].flatMap((y) => [3, 7, 11, 15].map((x) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.1" fill="#fff" />))}
    </svg>
  );
}

/** Spain, for Spanish; the coat of arms is reduced to what reads at this size. */
export function EsFlag() {
  return (
    <svg viewBox="0 0 39 26" className={FLAG} aria-hidden>
      <rect width="39" height="26" fill="#aa151b" />
      <rect y="6.5" width="39" height="13" fill="#f1bf00" />
      <path d="M9 10h6v4.5a3 3 0 0 1-6 0Z" fill="#aa151b" />
      <rect x="9" y="8.6" width="6" height="1.4" fill="#8a6d1d" />
    </svg>
  );
}
