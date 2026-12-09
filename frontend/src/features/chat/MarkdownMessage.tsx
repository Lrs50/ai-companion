import { Fragment, type ReactNode, useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";

export interface MarkdownMessageProps {
  content: string;
  justified?: boolean;
  compact?: boolean;
  className?: string;
}

type Segment =
  | { kind: "prose"; text: string }
  | { kind: "code"; language: string; code: string };

type ProseBlock =
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "ul"; items: string[] }
  | { kind: "ol"; items: string[] }
  | { kind: "paragraph"; lines: string[] };

const FENCE_OPEN_RE = /^```([a-zA-Z0-9_+-]*)\s*$/;
const FENCE_CLOSE_RE = /^```\s*$/;
const HEADING_RE = /^(#{1,3})\s+(.+)$/;
const BULLET_RE = /^\s*[-*]\s+(.+)$/;
const NUMBERED_RE = /^\s*\d+\.\s+(.+)$/;
const INLINE_TOKEN_RE =
  /`([^`\n]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)|\*\*([^*\n]+(?:\*(?!\*)[^*\n]*)*)\*\*|\*([^\s*](?:[^*\n]*[^\s*])?)\*/g;

function splitSegments(content: string): Segment[] {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  const segments: Segment[] = [];
  let proseLines: string[] = [];
  let inFence = false;
  let fenceLang = "";
  let codeLines: string[] = [];

  for (const line of lines) {
    if (!inFence) {
      const openMatch = FENCE_OPEN_RE.exec(line);
      if (openMatch) {
        if (proseLines.length > 0) {
          segments.push({ kind: "prose", text: proseLines.join("\n") });
          proseLines = [];
        }
        inFence = true;
        fenceLang = openMatch[1] ?? "";
        codeLines = [];
      } else {
        proseLines.push(line);
      }
    } else if (FENCE_CLOSE_RE.test(line)) {
      segments.push({
        kind: "code",
        language: fenceLang,
        code: codeLines.join("\n"),
      });
      inFence = false;
      fenceLang = "";
      codeLines = [];
    } else {
      codeLines.push(line);
    }
  }

  if (inFence) {
    segments.push({
      kind: "code",
      language: fenceLang,
      code: codeLines.join("\n"),
    });
  } else if (proseLines.length > 0) {
    segments.push({ kind: "prose", text: proseLines.join("\n") });
  }

  return segments;
}

function parseProseBlocks(text: string): ProseBlock[] {
  const lines = text.split("\n");
  const blocks: ProseBlock[] = [];

  for (const line of lines) {
    if (line.trim() === "") {
      const last = blocks[blocks.length - 1];
      if (last && last.kind === "paragraph" && last.lines.length > 0) {
        blocks.push({ kind: "paragraph", lines: [] });
      }
      continue;
    }

    const headingMatch = HEADING_RE.exec(line);
    if (headingMatch) {
      const hashes = headingMatch[1] ?? "#";
      const headingText = headingMatch[2] ?? "";
      const level = Math.min(3, Math.max(1, hashes.length)) as 1 | 2 | 3;
      blocks.push({ kind: "heading", level, text: headingText });
      continue;
    }

    const bulletMatch = BULLET_RE.exec(line);
    if (bulletMatch) {
      const itemText = bulletMatch[1] ?? "";
      const last = blocks[blocks.length - 1];
      if (last && last.kind === "ul") {
        last.items.push(itemText);
      } else {
        blocks.push({ kind: "ul", items: [itemText] });
      }
      continue;
    }

    const numberedMatch = NUMBERED_RE.exec(line);
    if (numberedMatch) {
      const itemText = numberedMatch[1] ?? "";
      const last = blocks[blocks.length - 1];
      if (last && last.kind === "ol") {
        last.items.push(itemText);
      } else {
        blocks.push({ kind: "ol", items: [itemText] });
      }
      continue;
    }

    const last = blocks[blocks.length - 1];
    if (last && last.kind === "paragraph") {
      last.lines.push(line);
    } else {
      blocks.push({ kind: "paragraph", lines: [line] });
    }
  }

  return blocks.filter((block) => block.kind !== "paragraph" || block.lines.length > 0);
}

function isSafeHttpUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

function renderInline(text: string, keyPrefix: string, depth = 0): ReactNode[] {
  const nodes: ReactNode[] = [];
  const regex = new RegExp(INLINE_TOKEN_RE.source, "g");
  let lastIndex = 0;
  let tokenIdx = 0;

  let match = regex.exec(text);
  while (match !== null) {
    if (match.index > lastIndex) {
      nodes.push(text.slice(lastIndex, match.index));
    }

    const inlineCode = match[1];
    const linkLabel = match[2];
    const linkHref = match[3];
    const boldText = match[4];
    const italicText = match[5];
    const tokenKey = `${keyPrefix}-${tokenIdx}`;
    tokenIdx += 1;

    if (inlineCode !== undefined) {
      nodes.push(
        <code
          key={tokenKey}
          className="px-1 py-0.5 rounded-[3px] bg-inset border border-border-subtle font-mono text-[0.9em] text-ink-primary"
        >
          {inlineCode}
        </code>,
      );
    } else if (linkLabel !== undefined && linkHref !== undefined) {
      if (isSafeHttpUrl(linkHref)) {
        nodes.push(
          <a
            key={tokenKey}
            href={linkHref}
            target="_blank"
            rel="noopener noreferrer"
            className="text-accent underline underline-offset-2 hover:text-accent-hover break-words"
          >
            {depth < 2 ? renderInline(linkLabel, `${tokenKey}-l`, depth + 1) : linkLabel}
          </a>,
        );
      } else {
        nodes.push(match[0]);
      }
    } else if (boldText !== undefined) {
      nodes.push(
        <strong key={tokenKey} className="font-semibold text-ink-primary">
          {depth < 2 ? renderInline(boldText, `${tokenKey}-b`, depth + 1) : boldText}
        </strong>,
      );
    } else if (italicText !== undefined) {
      nodes.push(
        <em key={tokenKey} className="italic">
          {depth < 2 ? renderInline(italicText, `${tokenKey}-i`, depth + 1) : italicText}
        </em>,
      );
    }

    lastIndex = match.index + match[0].length;
    match = regex.exec(text);
  }

  if (lastIndex < text.length) {
    nodes.push(text.slice(lastIndex));
  }

  return nodes;
}

function CodeBlock({ code, language }: { code: string; language: string }) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      timerRef.current = window.setTimeout(() => {
        setCopied(false);
        timerRef.current = null;
      }, 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="rounded-[4px] bg-inset border border-border-subtle overflow-hidden">
      <div className="flex items-center justify-between gap-2 px-2.5 py-1 border-b border-border-subtle">
        <span className="font-mono text-[10px] uppercase tracking-[0.04em] text-ink-muted">
          {language || "code"}
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="inline-flex items-center gap-1 rounded-[4px] px-1.5 py-0.5 text-[11px] text-ink-secondary hover:text-ink-primary hover:bg-hover transition-colors cursor-pointer"
        >
          {copied ? (
            <>
              <Check className="w-3 h-3 text-positive" aria-hidden="true" />
              <span className="text-positive">Copied</span>
            </>
          ) : (
            <>
              <Copy className="w-3 h-3" aria-hidden="true" />
              <span>Copy</span>
            </>
          )}
        </button>
      </div>
      <pre className="p-2.5 m-0 font-mono text-[12px] leading-[1.5] text-ink-primary overflow-x-auto">
        <code>{code}</code>
      </pre>
    </div>
  );
}

export function MarkdownMessage({
  content,
  justified = false,
  compact = false,
  className,
}: MarkdownMessageProps) {
  const segments = splitSegments(content);

  return (
    <div
      className={`${
        compact ? "space-y-1.5 text-[12.5px] leading-[1.48]" : "space-y-2 leading-[1.5]"
      } text-ink-primary break-words ${className ?? ""}`.trim()}
    >
      {segments.map((segment, segIdx) => {
        if (segment.kind === "code") {
          return (
            <CodeBlock
              key={`seg-${segIdx}`}
              code={segment.code}
              language={segment.language}
            />
          );
        }

        const blocks = parseProseBlocks(segment.text);
        return (
          <Fragment key={`seg-${segIdx}`}>
            {blocks.map((block, blockIdx) => {
              const blockKey = `seg-${segIdx}-blk-${blockIdx}`;

              if (block.kind === "heading") {
                if (block.level === 1) {
                  return (
                    <h1
                      key={blockKey}
                      className="text-[1.15em] font-semibold leading-[1.35] text-ink-primary"
                    >
                      {renderInline(block.text, blockKey)}
                    </h1>
                  );
                }
                if (block.level === 2) {
                  return (
                    <h2
                      key={blockKey}
                      className="text-[1.08em] font-semibold leading-[1.35] text-ink-primary"
                    >
                      {renderInline(block.text, blockKey)}
                    </h2>
                  );
                }
                return (
                  <h3
                    key={blockKey}
                    className="text-[1em] font-semibold leading-[1.35] text-ink-primary"
                  >
                    {renderInline(block.text, blockKey)}
                  </h3>
                );
              }

              if (block.kind === "ul") {
                return (
                  <ul
                    key={blockKey}
                    className={`list-disc ${compact ? "pl-4 space-y-1" : "pl-5 space-y-1"}`}
                  >
                    {block.items.map((item, itemIdx) => (
                      <li key={`${blockKey}-li-${itemIdx}`}>
                        {renderInline(item, `${blockKey}-li-${itemIdx}`)}
                      </li>
                    ))}
                  </ul>
                );
              }

              if (block.kind === "ol") {
                return (
                  <ol
                    key={blockKey}
                    className={`list-decimal ${compact ? "pl-4 space-y-1" : "pl-5 space-y-1"}`}
                  >
                    {block.items.map((item, itemIdx) => (
                      <li key={`${blockKey}-li-${itemIdx}`}>
                        {renderInline(item, `${blockKey}-li-${itemIdx}`)}
                      </li>
                    ))}
                  </ol>
                );
              }

              return (
                <p
                  key={blockKey}
                  className={justified ? "text-justify m-0" : "m-0"}
                >
                  {block.lines.map((line, lineIdx) => (
                    <Fragment key={`${blockKey}-ln-${lineIdx}`}>
                      {lineIdx > 0 ? <br /> : null}
                      {renderInline(line, `${blockKey}-ln-${lineIdx}`)}
                    </Fragment>
                  ))}
                </p>
              );
            })}
          </Fragment>
        );
      })}
    </div>
  );
}
