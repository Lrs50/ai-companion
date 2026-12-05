interface PixelIconProps {
  src: string;
  alt?: string;
  size?: 24 | 32 | 40 | 64;
  className?: string;
}

export function PixelIcon({ src, alt = "", size = 24, className = "" }: PixelIconProps) {
  return (
    <img
      src={src}
      alt={alt}
      width={size}
      height={size}
      draggable={false}
      className={`pixelated shrink-0 select-none ${className}`}
      style={{ width: `${size}px`, height: `${size}px` }}
    />
  );
}
