export function PixelSun({ warm }: { warm: boolean }) {
  const outer = warm ? "#E2895E" : "#F2BE66";
  const core = warm ? "#F2BE66" : "#F4EDE2";
  return (
    <svg
      width="24"
      height="24"
      viewBox="0 0 12 12"
      className="pixelated"
      shapeRendering="crispEdges"
      aria-hidden="true"
    >
      <rect x="4" y="1" width="4" height="10" fill={outer} />
      <rect x="1" y="4" width="10" height="4" fill={outer} />
      <rect x="2" y="2" width="8" height="8" fill={outer} />
      <rect x="3" y="3" width="6" height="6" fill={core} />
      <rect x="4" y="2" width="4" height="8" fill={core} />
      <rect x="2" y="4" width="8" height="4" fill={core} />
    </svg>
  );
}

export function PixelMoon() {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 10 10"
      className="pixelated"
      shapeRendering="crispEdges"
      aria-hidden="true"
    >
      <rect x="3" y="1" width="4" height="1" fill="#F4EDE2" />
      <rect x="2" y="2" width="3" height="1" fill="#F4EDE2" />
      <rect x="1" y="3" width="3" height="4" fill="#F4EDE2" />
      <rect x="2" y="7" width="3" height="1" fill="#F4EDE2" />
      <rect x="3" y="8" width="4" height="1" fill="#F4EDE2" />
      <rect x="5" y="2" width="1" height="1" fill="#E7DEC8" />
      <rect x="4" y="3" width="1" height="4" fill="#E7DEC8" />
      <rect x="5" y="7" width="1" height="1" fill="#E7DEC8" />
    </svg>
  );
}
