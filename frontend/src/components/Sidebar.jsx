import { useState, useEffect, useRef, useLayoutEffect } from "react";

// Delete confirmation modal — matches the app's near-black palette.
function DeleteConfirmModal({ isOpen, onCancel, onConfirm }) {
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e) => {
      if (e.key === "Escape") onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [isOpen, onCancel]);

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-fade-in"
      onClick={onCancel}
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-modal-title"
    >
      <div
        className="w-full max-w-md bg-[#12141B] border border-slate-800 rounded-2xl shadow-2xl p-6"
        onClick={(e) => e.stopPropagation()}
      >
        <h2
          id="delete-modal-title"
          className="text-lg font-semibold text-white text-center mb-4"
        >
          Delete chat?
        </h2>

        <p className="text-sm text-slate-400 text-center leading-relaxed mb-6">
          This chat can't be recovered.
          <br />
          Share links from it will be disabled.
        </p>

        <div className="flex gap-3">
          <button
            onClick={onCancel}
            className="flex-1 py-2.5 px-4 rounded-lg text-sm font-medium text-slate-300 bg-slate-800/80 hover:bg-slate-700 transition-colors focus:outline-none focus:ring-2 focus:ring-slate-600"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            autoFocus
            className="flex-1 py-2.5 px-4 rounded-lg text-sm font-medium text-white bg-red-600 hover:bg-red-500 transition-colors focus:outline-none focus:ring-2 focus:ring-red-500 focus:ring-offset-2 focus:ring-offset-[#12141B]"
          >
            Delete chat
          </button>
        </div>
      </div>
    </div>
  );
}

// === CHANGED 2026-12-13: menu geometry constants ===
const MENU_HEIGHT = 156; // px — 3 items × 42px + ~12px padding + border
const MENU_GAP = 6;      // px — matches the "-6px" offset in the position classes
// === END CHANGED ===

export default function Sidebar({ 
  sessions, 
  currentSessionId, 
  onSelectSession, 
  onNewChat,
  onRename,
  onDelete,
  onTogglePin,
  isOpen,
  onClose
}) {
  const [editingId, setEditingId] = useState(null);
  const [editTitle, setEditTitle] = useState("");
  const [menuOpenId, setMenuOpenId] = useState(null);
  const [deleteConfirmId, setDeleteConfirmId] = useState(null);

  // === CHANGED 2026-12-13: menu direction + trigger refs ===
  const [menuDirection, setMenuDirection] = useState("down"); // "down" | "up"
  const triggerRefs = useRef({}); // per-session trigger refs for measurement
  // === END CHANGED ===

  const menuContainerRef = useRef(null);

  const sortedSessions = [...sessions].sort((a, b) => {
    if (a.is_pinned && !b.is_pinned) return -1;
    if (!a.is_pinned && b.is_pinned) return 1;
    return 0; 
  });

  // Close the popover on any outside click or Escape press.
  useEffect(() => {
    if (menuOpenId === null) return;
    const onDocClick = (e) => {
      if (e.target.closest('[data-session-menu]')) return;
      setMenuOpenId(null);
    };
    const onEsc = (e) => {
      if (e.key === "Escape") setMenuOpenId(null);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("touchstart", onDocClick);
    document.addEventListener("keydown", onEsc);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("touchstart", onDocClick);
      document.removeEventListener("keydown", onEsc);
    };
  }, [menuOpenId]);

  // === CHANGED 2026-12-13: compute menu direction from available space ===
  // If the trigger is near the bottom of the scrollable container, opening the
  // menu downward would clip it. Open upward instead. Uses getBoundingClientRect
  // so scroll position, transforms, and layout shifts are accounted for.
  useLayoutEffect(() => {
    if (menuOpenId === null) return;
    const trigger = triggerRefs.current[menuOpenId];
    const container = menuContainerRef.current;
    if (!trigger || !container) {
      setMenuDirection("down");
      return;
    }
    const triggerRect = trigger.getBoundingClientRect();
    const containerRect = container.getBoundingClientRect();
    const spaceBelow = containerRect.bottom - triggerRect.bottom;
    const spaceAbove = triggerRect.top - containerRect.top;

    if (spaceBelow >= MENU_HEIGHT + MENU_GAP) {
      setMenuDirection("down");
    } else if (spaceAbove >= MENU_HEIGHT + MENU_GAP) {
      setMenuDirection("up");
    } else {
      setMenuDirection(spaceAbove > spaceBelow ? "up" : "down");
    }
  }, [menuOpenId]);

  // Close popover on scroll — the menu is absolutely positioned relative to the
  // row, so scrolling the container detaches it from the visual alignment.
  useEffect(() => {
    if (menuOpenId === null) return;
    const container = menuContainerRef.current;
    if (!container) return;
    const onScroll = () => setMenuOpenId(null);
    container.addEventListener("scroll", onScroll, { passive: true });
    return () => container.removeEventListener("scroll", onScroll);
  }, [menuOpenId]);
  // === END CHANGED ===

  const handleEditSubmit = (id) => {
    if (editTitle.trim()) {
      onRename(id, editTitle.trim());
    }
    setEditingId(null);
  };

  const handleConfirmDelete = () => {
    if (deleteConfirmId) {
      onDelete(deleteConfirmId);
    }
    setDeleteConfirmId(null);
  };

  return (
    <>
      {isOpen && (
        <div 
          className="fixed inset-0 bg-black/50 z-40 md:hidden" 
          onClick={onClose}
        />
      )}

      <div className={`
        fixed inset-y-0 left-0 z-50 w-64 bg-luxury text-slate-300 flex flex-col h-full border-r border-slate-800 
        transform transition-transform duration-300 ease-in-out md:relative md:translate-x-0
        ${isOpen ? "translate-x-0" : "-translate-x-full"}
      `}>
        <div className="p-3">
          <button
            onClick={() => { onNewChat(); onClose(); }}
            className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg bg-brand-600 hover:bg-brand-500 transition-all text-sm font-medium text-white shadow-lg shadow-brand-900/50"
          >
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="w-4 h-4">
              <line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" />
            </svg>
            New Session
          </button>
        </div>

        <div
          ref={menuContainerRef}
          className="flex-1 overflow-y-auto px-3 py-2 space-y-1 custom-scrollbar"
        >
          {sortedSessions.map((session) => (
            <div key={session.id} className="relative">
              {editingId === session.id ? (
                <input
                  type="text" autoFocus value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  onBlur={() => handleEditSubmit(session.id)}
                  onKeyDown={(e) => e.key === "Enter" && handleEditSubmit(session.id)}
                  className="w-full text-sm bg-slate-800 text-white px-3 py-2 rounded-lg border border-slate-600 focus:outline-none"
                />
              ) : (
                <button
                  onClick={() => { onSelectSession(session.id); onClose(); }}
                  className={`w-full text-left pl-3 pr-10 py-2.5 rounded-lg text-sm truncate transition-all flex items-center gap-2 ${currentSessionId === session.id ? "bg-luxury-light text-white shadow-sm" : "hover:bg-slate-800/50 text-slate-400 hover:text-slate-200"}`}
                >
                  {session.is_pinned && (
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" className="w-3.5 h-3.5 text-luxury-accent shrink-0 rotate-45">
                      <path d="M16 4a1 1 0 0 1 1 1v5l2 2v2H5v-2l2-2V5a1 1 0 0 1 1-1h8zM12 20a1 1 0 0 1-1-1v-2h2v2a1 1 0 0 1-1 1z" />
                    </svg>
                  )}
                  <span className="truncate">{session.title}</span>
                </button>
              )}

              {!editingId && (
                <button
                  ref={(el) => { if (el) triggerRefs.current[session.id] = el; }}   // === CHANGED 2026-12-13 ===
                  data-session-menu
                  onClick={(e) => {
                    e.stopPropagation();
                    setMenuOpenId(menuOpenId === session.id ? null : session.id);
                  }}
                  className="absolute right-1 top-1/2 -translate-y-1/2 p-1.5 rounded-md text-slate-500 hover:text-white hover:bg-slate-800 transition-colors"
                  aria-label="Session actions"
                  aria-haspopup="menu"
                  aria-expanded={menuOpenId === session.id}
                >
                  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" className="w-4 h-4">
                    <circle cx="5" cy="12" r="1.6" />
                    <circle cx="12" cy="12" r="1.6" />
                    <circle cx="19" cy="12" r="1.6" />
                  </svg>
                </button>
              )}

              {menuOpenId === session.id && (
                <div
                  data-session-menu
                  role="menu"
                  className={`absolute right-1 z-30 w-36 bg-[#12141B] border border-slate-700 rounded-lg shadow-xl py-1 animate-fade-in ${
                    menuDirection === "up"
                      ? "bottom-[calc(100%-6px)]"   // === CHANGED 2026-12-13 ===
                      : "top-[calc(100%-6px)]"      // === CHANGED 2026-12-13 ===
                  }`}
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    role="menuitem"
                    onClick={() => { onTogglePin(session.id); setMenuOpenId(null); }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-sm text-slate-300 hover:bg-slate-800 hover:text-white transition-colors"
                  >
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="w-3.5 h-3.5">
                      <line x1="12" y1="17" x2="12" y2="22" /><path d="M5 17h14v-1.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.55V6a2 2 0 0 0-2-2h-2a2 2 0 0 0-2 2v4.55a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24Z" />
                    </svg>
                    {session.is_pinned ? "Unpin" : "Pin"}
                  </button>

                  <button
                    role="menuitem"
                    onClick={() => { setEditingId(session.id); setEditTitle(session.title); setMenuOpenId(null); }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-sm text-slate-300 hover:bg-slate-800 hover:text-white transition-colors"
                  >
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="w-3.5 h-3.5">
                      <path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z" />
                    </svg>
                    Rename
                  </button>

                  <button
                    role="menuitem"
                    onClick={() => { setDeleteConfirmId(session.id); setMenuOpenId(null); }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-sm text-red-400 hover:bg-red-500/10 hover:text-red-300 transition-colors"
                  >
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="w-3.5 h-3.5">
                      <polyline points="3 6 5 6 21 6" /><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" />
                    </svg>
                    Delete
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>
        
        <div className="p-4 border-t border-slate-800/50 text-xs text-slate-500 text-center font-medium tracking-wide">
          VARA Intelligence
        </div>
      </div>

      <DeleteConfirmModal
        isOpen={deleteConfirmId !== null}
        onCancel={() => setDeleteConfirmId(null)}
        onConfirm={handleConfirmDelete}
      />
    </>
  );
}