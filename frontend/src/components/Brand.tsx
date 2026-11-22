// The Undercurrent mark: a surface line and, beneath it, a current that runs from a node near the surface
// down to a node at depth: the connection you do not see from the surface. Sources in /brand.
export function Mark({ size = 28, reverse = false }: { size?: number; reverse?: boolean }) {
  const tile = reverse ? "#F3F1E9" : "#142B36";
  const surface = reverse ? "#142B36" : "#F3F1E9";
  const current = reverse ? "#1E5960" : "#A9C9BE";
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <rect width="64" height="64" rx="14" fill={tile} />
      <path d="M14 19.5H50" stroke={surface} strokeWidth="4.5" strokeLinecap="round" />
      <path d="M15.5 30.5C28 30.5 30.5 45.5 46.5 45.5" fill="none" stroke={current} strokeWidth="4.5" strokeLinecap="round" />
      <circle cx="15.5" cy="30.5" r="4.2" fill="#3B8580" />
      <circle cx="47" cy="45.5" r="5" fill="#A99468" />
    </svg>
  );
}

export const POSITIONING = "See what connects. Understand what changes. Act with evidence.";
