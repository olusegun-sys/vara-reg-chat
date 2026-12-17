import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useState } from "react";

function markdownToPlainText(md) {
  if (!md) return "";
  return md
    .replace(/```[\s\S]*?```/g, (block) =>
      block.replace(/^```[a-zA-Z]*\n?/, "").replace(/\n?```$/, "").trim()
    )
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/(\*\*|__)(.*?)\1/g, "$2")
    .replace(/(\*|_)(.*?)\1/g, "$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1 ($2)")
    .replace(/^[-*_]{3,}\s*$/gm, "")
    .replace(/^>\s?/gm, "")
    .replace(/^(\s*)[*+]\s+/gm, "$1- ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

// === CHANGED 2026-12-17: v10-compatible citation chip rendering ===
// ReactMarkdown v10 doesn't honor `components.text` — text nodes pass through
// the default renderer. So we intercept at the container level instead:
// walk the children array of `<p>`, `<li>`, `<strong>`, etc., find [N] tokens
// in text children, and replace them with clickable <button> chips.
//
// This works on v8, v9, and v10 — no version-specific API, no rehype plugins.

const CITATION_REGEX = /(?<!\[)\[(\d+)\](?!\])/g;

function renderTextWithCitations(text, sourceCount, onCitationClick) {
  if (!text || sourceCount === 0 || typeof text !== "string") return text;

  const parts = [];
  let lastIndex = 0;
  let match;
  CITATION_REGEX.lastIndex = 0; // reset stateful regex

  while ((match = CITATION_REGEX.exec(text)) !== null) {
    const idx = parseInt(match[1], 10) - 1;
    if (idx < 0 || idx >= sourceCount) continue; // invalid index — skip

    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }

    parts.push(
      <button
        key={`cite-${match.index}`}
        type="button"
        onClick={(e) => {
          e.preventDefault();
          e.stopPropagation();
          if (onCitationClick) onCitationClick(idx);
        }}
        className="inline-flex items-center justify-center min-w-[20px] h-[20px] px-1.5 mx-0.5 rounded-md text-[10px] font-semibold bg-brand-600/25 text-brand-300 hover:bg-brand-600/40 hover:text-brand-200 transition-colors align-baseline cursor-pointer border border-brand-600/30"
        title={`Jump to source ${idx + 1}`}
        aria-label={`Jump to source ${idx + 1}`}
      >
        {idx + 1}
      </button>
    );

    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }

  return parts.length > 0 ? parts : text;
}

function renderChildrenWithCitations(children, sourceCount, onCitationClick) {
  if (children == null) return children;

  const processNode = (node, key) => {
    // String → find [N] tokens, replace with chips
    if (typeof node === "string") {
      return renderTextWithCitations(node, sourceCount, onCitationClick);
    }
    // Array → recurse each child
    if (Array.isArray(node)) {
      return node.map((child, i) => {
        const processed = processNode(child, i);
        return processed === child ? child : <span key={i}>{processed}</span>;
      });
    }
    // React element → recurse its props.children
    if (node && typeof node === "object" && node.props && node.props.children !== undefined) {
      const newChildren = renderChildrenWithCitations(node.props.children, sourceCount, onCitationClick);
      if (newChildren === node.props.children) return node;
      // Clone element with new children
      return { ...node, props: { ...node.props, children: newChildren } };
    }
    return node;
  };

  return processNode(children);
}
// === END CHANGED ===


export default function MessageBubble({ role, content, sources, isLoading, onEdit, onViewSources, onCitationClick }) {
  const isUser = role === "user";
  const [copied, setCopied] = useState(false);

  const isWebSearch = sources && sources.some(s => s.section === "Web Search Result");
  const sourceCount = sources?.length || 0;

  const handleCopy = () => {
    navigator.clipboard.writeText(markdownToPlainText(content));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const Tooltip = ({ text, children }) => (
    <div className="relative group flex items-center justify-center">
      {children}
      <span className="absolute -top-8 scale-0 transition-all rounded bg-slate-800 p-1.5 text-xs text-white group-hover:scale-100 whitespace-nowrap z-50 shadow-md border border-slate-700">
        {text}
      </span>
    </div>
  );

  // Helper: wrap children with citation chips
  const withCitations = (children) => renderChildrenWithCitations(children, sourceCount, onCitationClick);

  return (
    <div className={`flex flex-col ${isUser ? "items-end" : "items-start"} w-full`}>
      <div
        className={`
          max-w-[95%] sm:max-w-[85%] rounded-2xl px-4 sm:px-5 py-3 sm:py-4 shadow-sm text-[15px]
          ${isUser
            ? "bg-brand-600 text-white rounded-br-sm"
            : "bg-[#12141B] text-slate-200 border border-slate-800/60 rounded-bl-sm shadow-premium"}
        `}
      >
        {isLoading ? (
          <div className="flex items-center gap-1.5 py-1">
            <span className="typing-dot w-2 h-2 rounded-full bg-brand-500" />
            <span className="typing-dot w-2 h-2 rounded-full bg-brand-500" />
            <span className="typing-dot w-2 h-2 rounded-full bg-brand-500" />
          </div>
        ) : (
          <>
            {isUser ? (
              <p className="whitespace-pre-wrap break-words leading-relaxed">
                {content}
              </p>
            ) : (
              <div className="leading-relaxed overflow-hidden prose prose-invert max-w-none text-slate-200">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  components={{
                    p: ({ node, children, ...props }) => <p className="mb-3 last:mb-0" {...props}>{withCitations(children)}</p>,
                    ul: ({ node, ...props }) => <ul className="list-disc pl-5 mb-3 space-y-1" {...props} />,
                    ol: ({ node, ...props }) => <ol className="list-decimal pl-5 mb-3 space-y-1" {...props} />,
                    li: ({ node, children, ...props }) => <li className="text-slate-200" {...props}>{withCitations(children)}</li>,
                    strong: ({ node, children, ...props }) => <strong className="font-semibold text-white" {...props}>{withCitations(children)}</strong>,
                    em: ({ node, children, ...props }) => <em {...props}>{withCitations(children)}</em>,
                    a: ({ node, ...props }) => <a className="text-brand-400 hover:underline" {...props} />,
                    blockquote: ({ node, children, ...props }) => <blockquote {...props}>{withCitations(children)}</blockquote>,
                    table: ({ node, ...props }) => (
                      <div className="w-full min-w-0 overflow-x-auto my-4 border border-slate-700/60 rounded-lg shadow-sm">
                        <table className="w-full text-[13.5px] text-left border-collapse" {...props} />
                      </div>
                    ),
                    thead: ({ node, ...props }) => <thead className="bg-slate-800/80 border-b border-slate-700/60" {...props} />,
                    tbody: ({ node, ...props }) => <tbody className="divide-y divide-slate-700/40 bg-slate-900/20" {...props} />,
                    tr: ({ node, ...props }) => <tr className="hover:bg-slate-800/40 transition-colors" {...props} />,
                    th: ({ node, children, ...props }) => <th className="px-3 sm:px-4 py-2 sm:py-2.5 font-medium text-slate-200 whitespace-nowrap" {...props}>{withCitations(children)}</th>,
                    td: ({ node, children, ...props }) => <td className="px-3 sm:px-4 py-2 sm:py-2.5 text-slate-300 align-top" {...props}>{withCitations(children)}</td>,
                  }}
                >
                  {content}
                </ReactMarkdown>
              </div>
            )}

            {!isUser && isWebSearch && (
              <div className="mt-3 flex items-start gap-2 bg-amber-900/20 border border-amber-700/40 rounded-lg p-2.5">
                <svg className="w-4 h-4 text-amber-500 shrink-0 mt-0.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"></path>
                </svg>
                <p className="text-[11px] text-amber-200/90 leading-tight">
                  <strong className="font-semibold text-amber-200">Web Search Fallback:</strong> This answer includes live web results because it falls outside the ingested rulebooks. Verify independently.
                </p>
              </div>
            )}

            {sources && sources.length > 0 && (
              <div className="mt-4 pt-3 border-t border-slate-700/60 w-full">
                <button
                  onClick={() => onViewSources(sources)}
                  className="flex items-center gap-2 text-xs font-medium text-slate-400 hover:text-brand-400 bg-slate-800/40 hover:bg-slate-800/80 px-3 py-1.5 rounded-full border border-slate-700/50 transition-colors"
                >
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 6.253v13m0-13C10.832 5.477 9.246 5 7.5 5S4.168 5.477 3 6.253v13C4.168 18.477 5.754 18 7.5 18s3.332.477 4.5 1.253m0-13C13.168 5.477 14.754 5 16.5 5c1.747 0 3.332.477 4.5 1.253v13C19.832 18.477 18.247 18 16.5 18c-1.746 0-3.332.477-4.5 1.253"></path>
                  </svg>
                  {sources.length} {sources.length === 1 ? 'Source' : 'Sources'}
                </button>
              </div>
            )}
          </>
        )}
      </div>

      {!isLoading && (
        <div className={`flex items-center gap-1 mt-1.5 px-1 ${isUser ? "flex-row-reverse" : "flex-row"}`}>
          <Tooltip text={copied ? "Copied!" : "Copy"}>
            <button onClick={handleCopy} className="p-1.5 text-slate-500 hover:text-slate-300 transition-colors">
              {copied ? (
                <svg className="w-4 h-4 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M5 13l4 4L19 7"></path></svg>
              ) : (
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z"></path></svg>
              )}
            </button>
          </Tooltip>

          {isUser && (
            <Tooltip text="Edit">
              <button onClick={() => onEdit && onEdit(content)} className="p-1.5 text-slate-500 hover:text-slate-300 transition-colors">
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z"></path></svg>
              </button>
            </Tooltip>
          )}

          {!isUser && (
            <>
              <Tooltip text="Good Response">
                <button className="p-1.5 text-slate-500 hover:text-green-400 transition-colors">
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M14 10h4.764a2 2 0 011.789 2.894l-3.5 7A2 2 0 0115.263 21h-4.017c-.163 0-.326-.02-.485-.06L7 20m7-10V5a2 2 0 00-2-2h-.095c-.5 0-.905.405-.905.905 0 .714-.211 1.412-.608 2.006L7 11v9m7-10h-2M7 20H5a2 2 0 01-2-2v-6a2 2 0 012-2h2.5"></path></svg>
                </button>
              </Tooltip>
              <Tooltip text="Bad Response">
                <button className="p-1.5 text-slate-500 hover:text-red-400 transition-colors">
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M10 14H5.236a2 2 0 01-1.789-2.894l3.5-7A2 2 0 018.736 3h4.018a2 2 0 01.485.06l3.76.94m-7 10v5a2 2 0 002 2h.096c.5 0 .905-.405.905-.904 0-.715.211-1.413.608-2.008L17 13V4m-7 10h2m5-10h2a2 2 0 012 2v6a2 2 0 01-2 2h-2.5"></path></svg>
                </button>
              </Tooltip>
              <Tooltip text="Share">
                <button className="p-1.5 text-slate-500 hover:text-slate-300 transition-colors">
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M8.684 13.342C8.886 12.938 9 12.482 9 12c0-.482-.114-.938-.316-1.342m0 2.684a3 3 0 110-2.684m0 2.684l6.632 3.316m-6.632-6l6.632-3.316m0 0a3 3 0 105.367-2.684 3 3 0 00-5.367 2.684zm0 9.316a3 3 0 105.368 2.684 3 3 0 00-5.368-2.684z"></path></svg>
                </button>
              </Tooltip>
            </>
          )}
        </div>
      )}
    </div>
  );
}