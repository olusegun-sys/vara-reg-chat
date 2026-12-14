import { useEffect, useRef } from "react";

export default function SourceDrawer({ isOpen, onClose, sources, selectedSourceIndex }) {
  // === CHANGED 2026-12-14: refs for scroll-to-source ===
  const cardRefs = useRef({});

  // Prevent background scrolling when drawer is open on mobile
  useEffect(() => {
    if (isOpen) {
      document.body.style.overflow = "hidden";
    } else {
      document.body.style.overflow = "unset";
    }
    return () => { document.body.style.overflow = "unset"; };
  }, [isOpen]);

  // Close on Escape key
  useEffect(() => {
    const handleEsc = (e) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleEsc);
    return () => window.removeEventListener("keydown", handleEsc);
  }, [onClose]);

  // === CHANGED 2026-12-14: scroll to selected card when it changes ===
  useEffect(() => {
    if (!isOpen || selectedSourceIndex == null) return;
    const el = cardRefs.current[selectedSourceIndex];
    if (el) {
      // Use requestAnimationFrame to wait for drawer to finish transitioning open
      requestAnimationFrame(() => {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    }
  }, [isOpen, selectedSourceIndex]);
  // === END CHANGED ===

  return (
    <>
      {/* Backdrop */}
      <div
        className={`fixed inset-0 bg-black/50 backdrop-blur-sm z-[60] transition-opacity duration-300 ${
          isOpen ? "opacity-100 visible" : "opacity-0 invisible"
        }`}
        onClick={onClose}
      />

      {/* Drawer Panel */}
      <div
        className={`fixed inset-y-0 right-0 z-[70] w-full sm:w-[400px] bg-[#12141B] border-l border-slate-800 shadow-2xl transform transition-transform duration-300 ease-in-out flex flex-col ${
          isOpen ? "translate-x-0" : "translate-x-full"
        }`}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-4 border-b border-slate-800 shrink-0">
          <h2 className="text-sm font-semibold text-white uppercase tracking-wider">
            Sources Referenced
          </h2>
          <button
            onClick={onClose}
            className="p-1.5 rounded-md text-slate-400 hover:text-white hover:bg-slate-800 transition-colors"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* Source List */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar">
          {sources && sources.length > 0 ? (
            sources.map((source, i) => {
              const isSelected = selectedSourceIndex === i;
              return (
                <a
                  key={i}
                  ref={(el) => { if (el) cardRefs.current[i] = el; }}
                  href={source.source_url || "#"}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={`block group border rounded-xl p-4 transition-all ${
                    isSelected
                      ? "bg-brand-900/30 border-brand-500 ring-1 ring-brand-500/50 shadow-lg shadow-brand-900/30"
                      : "bg-slate-800/40 hover:bg-slate-800/80 border-slate-700/50 hover:border-brand-500/50"
                  }`}
                >
                  <div className="flex items-start gap-3">
                    {/* === CHANGED 2026-12-14: [N] badge replaces doc icon === */}
                    <div className="shrink-0 mt-0.5">
                      <span
                        className={`inline-flex items-center justify-center min-w-[24px] h-[24px] px-1.5 rounded-md text-[11px] font-bold ${
                          isSelected
                            ? "bg-brand-600 text-white"
                            : "bg-brand-600/20 text-brand-400 group-hover:bg-brand-600/30"
                        }`}
                      >
                        {i + 1}
                      </span>
                    </div>
                    {/* === END CHANGED === */}
                    <div className="flex-1 min-w-0">
                      <h3 className={`text-sm font-medium leading-tight mb-1 transition-colors ${
                        isSelected ? "text-white" : "text-slate-200 group-hover:text-white"
                      }`}>
                        {source.document}
                        {source.section && source.section !== "General" && source.section !== "Web Search Result" && (
                          <span className="text-slate-400 font-normal"> ({source.section})</span>
                        )}
                      </h3>

                      {source.authority_tier && (
                        <span className="inline-block text-[10px] font-semibold text-brand-400 uppercase tracking-wide mb-2 bg-brand-900/30 px-2 py-0.5 rounded-sm">
                          {source.authority_tier}
                        </span>
                      )}

                      {source.snippet && (
                        <p className="text-xs text-slate-400 italic leading-relaxed mt-2 line-clamp-4">
                          "{source.snippet}..."
                        </p>
                      )}

                      <div className="flex items-center gap-1.5 mt-3 text-[11px] text-slate-500 group-hover:text-brand-400 transition-colors">
                        <span>Open Source</span>
                        <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M10 6H6a2 2 0 00-2 2v10a2 2 0 002 2h10a2 2 0 002-2v-4M14 4h6m0 0v6m0-6L10 14" />
                        </svg>
                      </div>
                    </div>
                  </div>
                </a>
              );
            })
          ) : (
            <div className="text-center text-slate-500 text-sm mt-10">
              No sources available for this message.
            </div>
          )}
        </div>
      </div>
    </>
  );
}