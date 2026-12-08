import { X } from "lucide-react";
import type { ImageAttachment } from "../../api/chat";

export interface ImageAttachmentBarProps {
  images: ImageAttachment[];
  onRemove: (index: number) => void;
  error?: string | null;
}

export function ImageAttachmentBar({
  images,
  onRemove,
  error,
}: ImageAttachmentBarProps) {
  if (images.length === 0 && !error) {
    return null;
  }

  return (
    <div className="flex flex-col gap-1.5">
      {images.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2">
          {images.map((img, index) => (
            <div
              key={`${img.name}-${index}`}
              className="rounded-[4px] bg-surface border border-border-default p-1.5 pr-2 flex items-center gap-2 max-w-[200px]"
            >
              <img
                src={`data:${img.mime_type};base64,${img.data_base64}`}
                alt={img.name}
                width={44}
                height={44}
                className="w-[44px] h-[44px] rounded-[3px] object-cover bg-inset border border-border-subtle shrink-0"
              />
              <div className="min-w-0 flex-1">
                <span
                  className="block text-[12px] font-medium text-ink-primary truncate"
                  title={img.name}
                >
                  {img.name}
                </span>
                <span className="block text-[10px] text-ink-muted leading-[1.3]">
                  Attached image
                </span>
              </div>
              <button
                type="button"
                onClick={() => onRemove(index)}
                aria-label={`Remove ${img.name}`}
                className="w-5 h-5 rounded-[4px] text-ink-muted hover:text-ink-primary hover:bg-hover flex items-center justify-center shrink-0 cursor-pointer transition-colors"
              >
                <X className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
          ))}
        </div>
      ) : null}
      {error ? (
        <p role="alert" className="text-[11px] text-danger leading-[1.35] m-0">
          {error}
        </p>
      ) : null}
    </div>
  );
}
