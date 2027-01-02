// What the sign-in form shows while the credentials are checked: a square of dots swept along its diagonals.

/** The place of each dot of the 5x5 square in that sweep, row by row. */
const SWEEP = [0, 1, 5, 6, 14, 2, 4, 7, 13, 15, 3, 8, 12, 16, 21, 9, 11, 17, 20, 22, 10, 18, 19, 23, 24];

/** Without motion the sweep stands still, brighter and glowing towards its end. */
const still = (place: number) => ({
  '--cb-place': place,
  '--cb-still': place <= 6 ? 0.337 + place * 0.015 : 1 - (24 - place) * 0.0314,
  '--cb-glow': `${Math.max(0, place - 11.27) * 0.0785}`,
}) as React.CSSProperties;

export function SigningIn({ title, description }: { title: string; description: string }) {
  return (
    <div role="status" aria-live="polite" aria-busy="true" aria-label={title} className="flex flex-col items-center justify-center py-12 text-center">
      <span className="cb-signing mb-6" aria-hidden="true">
        {SWEEP.map((place) => (
          <i key={place} style={still(place)} />
        ))}
      </span>
      <h2 className="text-xl font-bold tracking-tight text-foreground">{title}</h2>
      <p className="mt-2 text-xs text-muted-foreground">{description}</p>
    </div>
  );
}
