import { isValidElement, type ReactNode, useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

export interface MarkdownMessageProps {
  content: string;
  justified?: boolean;
  compact?: boolean;
  className?: string;
}

function isSafeHttpUrl(raw: string | undefined): raw is string {
  if (!raw) {
    return false;
  }
  try {
    const parsed = new URL(raw);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

function extractText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") {
    return String(node);
  }
  if (Array.isArray(node)) {
    return node.map(extractText).join("");
  }
  if (isValidElement<{ children?: ReactNode }>(node)) {
    return extractText(node.props.children);
  }
  return "";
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
  const components: Components = {
    h1: ({ children }) => (
      <h1 className="text-[1.15em] font-semibold leading-[1.35] text-ink-primary pt-1 first:pt-0">
        {children}
      </h1>
    ),
    h2: ({ children }) => (
      <h2 className="text-[1.08em] font-semibold leading-[1.35] text-ink-primary pt-1 first:pt-0">
        {children}
      </h2>
    ),
    h3: ({ children }) => (
      <h3 className="text-[1em] font-semibold leading-[1.35] text-ink-primary pt-0.5 first:pt-0">
        {children}
      </h3>
    ),
    h4: ({ children }) => (
      <h4 className="text-[0.96em] font-semibold leading-[1.35] text-ink-primary">{children}</h4>
    ),
    p: ({ children }) => <p className={justified ? "text-justify m-0" : "m-0"}>{children}</p>,
    a: ({ href, children }) =>
      isSafeHttpUrl(href) ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="text-accent underline underline-offset-2 hover:text-accent-hover break-words"
        >
          {children}
        </a>
      ) : (
        <span>{children}</span>
      ),
    strong: ({ children }) => <strong className="font-semibold text-ink-primary">{children}</strong>,
    em: ({ children }) => <em className="italic">{children}</em>,
    del: ({ children }) => <del className="line-through text-ink-muted">{children}</del>,
    hr: () => <hr className="border-0 border-t border-border-subtle my-2" />,
    blockquote: ({ children }) => (
      <blockquote className="border-l-2 border-accent/60 pl-3 my-1 text-ink-secondary italic space-y-1">
        {children}
      </blockquote>
    ),
    ul: ({ children }) => (
      <ul className={`list-disc ${compact ? "pl-4 space-y-1" : "pl-5 space-y-1"}`}>{children}</ul>
    ),
    ol: ({ children }) => (
      <ol className={`list-decimal ${compact ? "pl-4 space-y-1" : "pl-5 space-y-1"}`}>
        {children}
      </ol>
    ),
    li: ({ children }) => <li className="[&>p]:inline [&>ul]:mt-1 [&>ol]:mt-1">{children}</li>,
    input: ({ type, checked }) =>
      type === "checkbox" ? (
        <input
          type="checkbox"
          checked={Boolean(checked)}
          readOnly
          className="mr-1.5 align-middle accent-accent pointer-events-none"
        />
      ) : null,
    pre: ({ children }) => {
      if (isValidElement<{ className?: string; children?: ReactNode }>(children)) {
        const match = /language-([a-zA-Z0-9_+-]+)/.exec(children.props.className ?? "");
        const lang = match?.[1] ?? "";
        const rawCode = extractText(children.props.children).replace(/\n$/, "");
        return <CodeBlock code={rawCode} language={lang} />;
      }
      return <CodeBlock code={extractText(children).replace(/\n$/, "")} language="" />;
    },
    code: ({ className: codeClass, children }) => {
      if (codeClass && /language-/.test(codeClass)) {
        return <code className={codeClass}>{children}</code>;
      }
      return (
        <code className="px-1 py-0.5 rounded-[3px] bg-inset border border-border-subtle font-mono text-[0.9em] text-ink-primary">
          {children}
        </code>
      );
    },
    table: ({ children }) => (
      <div className="my-1.5 w-full overflow-x-auto rounded-[5px] border border-border-subtle bg-inset/60">
        <table className="w-full border-collapse text-left text-[12px] leading-[1.45]">
          {children}
        </table>
      </div>
    ),
    thead: ({ children }) => (
      <thead className="bg-inset border-b border-border-subtle text-ink-secondary">
        {children}
      </thead>
    ),
    tbody: ({ children }) => <tbody className="divide-y divide-border-subtle/60">{children}</tbody>,
    tr: ({ children }) => <tr className="hover:bg-hover/40 transition-colors">{children}</tr>,
    th: ({ children }) => (
      <th className="px-2.5 py-1.5 font-semibold text-ink-primary whitespace-nowrap">{children}</th>
    ),
    td: ({ children }) => (
      <td className="px-2.5 py-1.5 text-ink-primary align-top">{children}</td>
    ),
  };

  return (
    <div
      className={`${
        compact ? "space-y-1.5 text-[12.5px] leading-[1.48]" : "space-y-2 leading-[1.5]"
      } text-ink-primary break-words ${className ?? ""}`.trim()}
    >
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {content}
      </ReactMarkdown>
    </div>
  );
}
