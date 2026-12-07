/**
 * The signed-in user's saved assistant conversations (GET /api/chat/conversations):
 * resume one, rename it, delete it, or start a new one. Every row is the
 * server's record; nothing here is kept only in the browser.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { MessageSquarePlus, Pencil, Trash2 } from 'lucide-react';
import { aiAssistantApi } from '../../../hooks/useApi';
import type { ServerConversation } from './serverHistory';
import { describeFailure } from './useChatStream';

export interface ConversationListProps {
  /** The conversation on screen. */
  activeId: string | null;
  onSelect: (id: string | null) => void;
  onNew: () => void;
  /** Change this to re-read the list (e.g. after a send created a conversation). */
  refreshKey?: string | number | null;
  /** True while a reply is arriving: switching is refused until it finishes. */
  busy?: boolean;
}

const rowButton: React.CSSProperties = {
  background: 'transparent', border: 'none', color: 'var(--text-dim)', cursor: 'pointer',
  padding: 'var(--space-2) var(--space-4)', borderRadius: 4, fontSize: 'var(--fs-label)',
};

const ConversationList: React.FC<ConversationListProps> = ({ activeId, onSelect, onNew, refreshKey, busy }) => {
  const [items, setItems] = useState<ServerConversation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [confirming, setConfirming] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await aiAssistantApi.conversations(100);
      const list = (res?.data as { conversations?: ServerConversation[] } | undefined)?.conversations;
      setItems(Array.isArray(list) ? list : []);
      setError(null);
    } catch (err) {
      setError(`Saved conversations could not be read. ${describeFailure(err)}`);
    }
  }, []);

  useEffect(() => { void load(); }, [load, refreshKey]);

  const saveTitle = async (id: string) => {
    const title = draft.trim();
    if (!title) return;
    try {
      await aiAssistantApi.renameConversation(id, title.slice(0, 200));
      setItems((prev) => prev?.map((c) => (c.conversation_id === id ? { ...c, title } : c)) ?? prev);
      setRenaming(null);
    } catch (err) {
      setError(`The conversation could not be renamed. ${describeFailure(err)}`);
    }
  };

  const remove = async (id: string) => {
    try {
      await aiAssistantApi.deleteConversation(id);
      setItems((prev) => prev?.filter((c) => c.conversation_id !== id) ?? prev);
      setConfirming(null);
      if (id === activeId) onSelect(null);
    } catch (err) {
      setError(`The conversation could not be deleted. ${describeFailure(err)}`);
    }
  };

  return (
    <nav aria-label="Saved conversations" style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)', fontSize: 'var(--fs-body)' }}>
      <button type="button" onClick={onNew} disabled={busy} style={{ ...rowButton, color: 'var(--link)', textAlign: 'left' }}>
        <MessageSquarePlus size="1em" aria-hidden /> New conversation
      </button>
      {error && <div role="alert" style={{ color: 'var(--warn)', fontSize: 'var(--fs-label)' }}>{error}</div>}
      {items === null && !error && <div role="status" style={{ color: 'var(--text-muted)' }}>Loading conversations…</div>}
      {items !== null && items.length === 0 && <div style={{ color: 'var(--text-muted)' }}>No saved conversations yet.</div>}
      <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 'var(--space-2)' }}>
        {items?.map((c) => {
          const title = c.title || 'New conversation';
          const active = c.conversation_id === activeId;
          return (
            <li key={c.conversation_id} style={{
              display: 'flex', alignItems: 'center', gap: 'var(--space-4)', borderRadius: 6,
              background: active ? 'var(--chat-accent-soft)' : 'transparent',
            }}>
              {renaming === c.conversation_id ? (
                <>
                  <input
                    aria-label="New title" value={draft} maxLength={200} autoFocus
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => { if (e.key === 'Enter') void saveTitle(c.conversation_id); if (e.key === 'Escape') setRenaming(null); }}
                    style={{ flex: 1, minWidth: 0, background: 'var(--surface)', color: 'var(--text)', border: '1px solid var(--border)', borderRadius: 4, padding: 'var(--space-2) var(--space-4)' }}
                  />
                  <button type="button" style={rowButton} onClick={() => void saveTitle(c.conversation_id)}>Save title</button>
                  <button type="button" style={rowButton} onClick={() => setRenaming(null)}>Cancel</button>
                </>
              ) : (
                <>
                  <button
                    type="button" aria-current={active ? 'true' : undefined} disabled={busy && !active}
                    onClick={() => onSelect(c.conversation_id)}
                    style={{ ...rowButton, flex: 1, minWidth: 0, textAlign: 'left', color: active ? 'var(--text-strong)' : 'var(--text)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
                  >{title}</button>
                  <button type="button" aria-label={`Rename ${title}`} style={rowButton}
                    onClick={() => { setRenaming(c.conversation_id); setDraft(title); setConfirming(null); }}>
                    <Pencil size="1em" aria-hidden />
                  </button>
                  {confirming === c.conversation_id ? (
                    <button type="button" aria-label={`Confirm delete ${title}`} style={{ ...rowButton, color: 'var(--loss)' }}
                      onClick={() => void remove(c.conversation_id)}>Delete?</button>
                  ) : (
                    <button type="button" aria-label={`Delete ${title}`} style={rowButton}
                      onClick={() => setConfirming(c.conversation_id)}>
                      <Trash2 size="1em" aria-hidden />
                    </button>
                  )}
                </>
              )}
            </li>
          );
        })}
      </ul>
    </nav>
  );
};

export default ConversationList;
