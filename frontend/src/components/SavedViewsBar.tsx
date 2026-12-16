/**
 * components/SavedViewsBar.tsx — picker, save modal and column configuration
 * for a server-scoped blotter (WP-10, UI half).
 * HOPEFX-AI-TRADING — Copyright (c) 2025-2026 — AGPL-3.0, share all modifications.
 *
 * The design is the traversed flow prototype
 * (docs/audit/prototypes/WP-10-saved-views/saved-views.html, 12 scenes,
 * audit-2026-10/design/wp10-prototype-traverse.json 61/61): view select with
 * "(no saved view)", save this view…, columns…, an applied row the PAGE renders
 * from the server's echo, and these rules, each of which a prototype injection
 * proved catchable:
 *
 * - the store being unreadable prints ABSENCE ("could not be read … not a
 *   claim that you have no views"), never an empty picker;
 * - a refused save shows the server's invalid_saved_view message and keeps the
 *   modal open — the filters are not silently dropped;
 * - a stale write shows the named revision_conflict and re-reads the list, so
 *   the next attempt carries the new revision;
 * - the default view is applied on first load (that is what "default" means)
 *   and the picker can always clear it;
 * - column configuration lists the resource's canonical columns IN CANONICAL
 *   ORDER and the selection it emits is canonical-filtered, so a stored
 *   selection and the rendered table cannot disagree about order.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Bookmark, BookmarkPlus, Columns3, RefreshCw, Star, Trash2, X } from 'lucide-react';
import {
  SavedView,
  classifySavedViewError,
  savedViewsApi,
} from '../lib/savedViews';
import { useToast } from './Toast';

interface SavedViewsBarProps {
  /** The resource these views filter — 'orders' on the blotter. */
  resource: string;
  /** The filters a save would store (the page's current explicit filters). */
  filtersToSave: Record<string, string>;
  /** The column selection a save would store, and the selection rendered now. */
  columns: string[];
  onColumnsChange: (columns: string[]) => void;
  /** The view applied to the current read, or null for the unscoped book. */
  appliedViewId: string | null;
  onApplyView: (view: SavedView | null) => void;
  /**
   * Show this bar's own column dialog. Off where the page already has a column
   * chooser (/orders), so the page never shows two that could disagree.
   */
  showColumnsControl?: boolean;
  /**
   * Apply the default view once on load. Off when the page was opened with
   * explicit filters (a deep link), so a default never overrides what the
   * link asked for.
   */
  applyDefaultOnLoad?: boolean;
}

type ListState =
  | { kind: 'loading' }
  | { kind: 'ready'; views: SavedView[]; canonicalColumns: string[]; owner: string; scope: string }
  | { kind: 'unavailable'; message: string };

/** A modal that closes on Escape and returns focus to its opener. */
const Dialog: React.FC<{
  label: string;
  onClose: () => void;
  openerRef: React.RefObject<HTMLElement | null>;
  children: React.ReactNode;
}> = ({ label, onClose, openerRef, children }) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        onClose();
        openerRef.current?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose, openerRef]);

  return (
    <div className="fixed inset-0 z-modal flex items-start justify-center bg-overlay px-card py-s8" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={label}
        className="w-full max-w-sm rounded-lg2 border border-edge bg-surface shadow-e3"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-hairline px-card py-row">
          <h3 className="text-body font-semibold text-strong">{label}</h3>
          <button
            type="button"
            aria-label={`Close ${label}`}
            onClick={() => { onClose(); openerRef.current?.focus(); }}
            className="inline-flex min-h-touch items-center rounded-md2 px-s1 text-dim hover:text-strong cursor-pointer"
          >
            <X size={14} aria-hidden />
          </button>
        </div>
        <div className="px-card py-row">{children}</div>
      </div>
    </div>
  );
};

export const SavedViewsBar: React.FC<SavedViewsBarProps> = ({
  resource,
  filtersToSave,
  columns,
  onColumnsChange,
  appliedViewId,
  onApplyView,
  showColumnsControl = true,
  applyDefaultOnLoad = true,
}) => {
  const toast = useToast();
  const [list, setList] = useState<ListState>({ kind: 'loading' });
  const [saveOpen, setSaveOpen] = useState(false);
  const [columnsOpen, setColumnsOpen] = useState(false);
  const [name, setName] = useState('');
  const [makeDefault, setMakeDefault] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [draftColumns, setDraftColumns] = useState<string[] | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<string | null>(null);

  const saveButtonRef = useRef<HTMLButtonElement | null>(null);
  const columnsButtonRef = useRef<HTMLButtonElement | null>(null);
  const nameInputRef = useRef<HTMLInputElement | null>(null);
  const defaultAppliedRef = useRef(false);

  const load = useCallback(async () => {
    setList({ kind: 'loading' });
    try {
      const res = await savedViewsApi.list(resource);
      const data = res.data;
      setList({
        kind: 'ready',
        views: data.views ?? [],
        canonicalColumns: data.resources?.[resource]?.columns ?? [],
        owner: data.owner ?? '',
        scope: data.scope ?? '',
      });
      return data.views ?? [];
    } catch (e) {
      const { kind, message } = classifySavedViewError(e);
      if (kind === 'unavailable') {
        setList({ kind: 'unavailable', message });
      } else {
        // Any other failure is also absence-not-empty: the picker must not
        // render "no views" from a read that never completed.
        setList({ kind: 'unavailable', message: message || 'the saved-view list could not be read' });
      }
      return null;
    }
  }, [resource]);

  useEffect(() => {
    void (async () => {
      const views = await load();
      // Apply the default view once per mount, and only when nothing is
      // applied yet — "default" means the blotter comes back the way the
      // operator left it, and the picker can always clear it.
      if (views && applyDefaultOnLoad && !defaultAppliedRef.current && appliedViewId === null) {
        const def = views.find((v) => v.is_default);
        if (def) {
          defaultAppliedRef.current = true;
          onApplyView(def);
        }
      }
      if (views) defaultAppliedRef.current = true;
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  const openSave = () => {
    setName('');
    setMakeDefault(false);
    setSaveError(null);
    setSaveOpen(true);
    window.setTimeout(() => nameInputRef.current?.focus(), 0);
  };

  const submitSave = async () => {
    setSaving(true);
    setSaveError(null);
    try {
      await savedViewsApi.create({
        resource,
        name: name.trim(),
        filters: filtersToSave,
        columns,
        is_default: makeDefault,
      });
      setSaveOpen(false);
      toast.success(`View “${name.trim()}” saved`);
      await load();
    } catch (e) {
      // A refused save keeps the modal open and prints the server's own
      // invalid_saved_view message — the filters are not silently dropped.
      const { message } = classifySavedViewError(e);
      setSaveError(message || 'the view could not be saved');
    } finally {
      setSaving(false);
    }
  };

  const patchView = async (view: SavedView, body: { is_default?: boolean; name?: string }) => {
    setActionError(null);
    try {
      await savedViewsApi.update(view.view_id, { revision: view.revision, ...body });
      await load();
    } catch (e) {
      const { kind, message } = classifySavedViewError(e);
      setActionError(message || 'the change was refused');
      if (kind === 'conflict') {
        // The conflict is named, never swallowed — and the list is re-read so
        // the next attempt carries the new revision instead of failing the
        // same way forever.
        toast.error('revision_conflict — this view changed since it was read; the list has been refreshed');
        await load();
      }
    }
  };

  const deleteView = async (view: SavedView) => {
    setActionError(null);
    try {
      await savedViewsApi.remove(view.view_id);
      setPendingDelete(null);
      if (appliedViewId === view.view_id) onApplyView(null);
      toast.success(`View “${view.name}” deleted`);
      await load();
    } catch (e) {
      const { message } = classifySavedViewError(e);
      setActionError(message || 'the view could not be deleted');
      await load();
    }
  };

  const filterSummary = Object.entries(filtersToSave)
    .map(([k, v]) => `${k}=${v}`)
    .join(', ');

  return (
    <div className="mb-grid rounded-md2 border border-hairline bg-surface px-card py-row" data-testid="saved-views-bar">
      <div className="flex flex-wrap items-center gap-s2">
        <span className="inline-flex items-center gap-s1 text-label font-semibold text-dim">
          <Bookmark size={13} aria-hidden /> Saved views
        </span>

        {list.kind === 'unavailable' ? (
          /* role=status, not alert: on the blotter this line coexists with the
             orders error alert, and an absence is not an emergency — the page
             must keep exactly one assertive live region for the read failure. */
          <span role="status" className="text-label text-warn" data-testid="saved-views-unavailable">
            Saved views unavailable — {list.message}. This is not a claim that you have no views.{' '}
            <button
              type="button"
              onClick={() => void load()}
              className="inline-flex items-center gap-s1 underline cursor-pointer"
            >
              <RefreshCw size={11} aria-hidden /> try again
            </button>
          </span>
        ) : (
          <>
            <label className="inline-flex items-center gap-s1 text-label text-dim">
              <span className="sr-only">Apply a saved view</span>
              <select
                data-testid="view-picker"
                value={appliedViewId ?? ''}
                disabled={list.kind === 'loading'}
                onChange={(e) => {
                  const id = e.target.value;
                  if (!id) {
                    onApplyView(null);
                    return;
                  }
                  if (list.kind === 'ready') {
                    const view = list.views.find((v) => v.view_id === id);
                    if (view) onApplyView(view);
                  }
                }}
                className="min-h-touch rounded-md2 border border-edge bg-raised px-s2 py-row text-label text-strong cursor-pointer"
              >
                <option value="">{list.kind === 'loading' ? 'loading your views…' : '(no saved view)'}</option>
                {list.kind === 'ready' &&
                  list.views.map((v) => (
                    <option key={v.view_id} value={v.view_id}>
                      {v.name}
                      {v.is_default ? ' · default' : ''}
                    </option>
                  ))}
              </select>
            </label>

            <button
              ref={saveButtonRef}
              type="button"
              onClick={openSave}
              data-testid="open-save-view"
              className="inline-flex min-h-touch items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label font-semibold text-link hover:bg-raised cursor-pointer"
            >
              <BookmarkPlus size={13} aria-hidden /> save this view…
            </button>

            {showColumnsControl && (
            <button
              ref={columnsButtonRef}
              type="button"
              onClick={() => {
                setDraftColumns(columns);
                setColumnsOpen(true);
              }}
              data-testid="open-columns"
              className="inline-flex min-h-touch items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label font-semibold text-link hover:bg-raised cursor-pointer"
            >
              <Columns3 size={13} aria-hidden /> columns…
            </button>
            )}
          </>
        )}
      </div>

      {list.kind === 'ready' && list.views.length > 0 && (
        <details className="mt-row">
          <summary className="text-label text-dim cursor-pointer">
            {list.views.length} view{list.views.length === 1 ? '' : 's'} · owner {list.owner}
          </summary>
          <ul className="mt-row space-y-row" data-testid="saved-views-list">
            {list.views.map((v) => (
              <li key={v.view_id} className="flex flex-wrap items-center gap-s2 text-label text-dim">
                <span className="font-semibold text-strong">{v.name}</span>
                <span className="text-muted">revision {v.revision}</span>
                {v.is_default && <span className="text-accent">· default</span>}
                <button
                  type="button"
                  onClick={() => void patchView(v, { is_default: !v.is_default })}
                  className="inline-flex items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label text-link hover:bg-raised cursor-pointer"
                  aria-label={v.is_default ? `Remove ${v.name} as default` : `Make ${v.name} the default`}
                >
                  <Star size={11} aria-hidden /> {v.is_default ? 'un-default' : 'make default'}
                </button>
                {pendingDelete === v.view_id ? (
                  <span className="inline-flex items-center gap-s1">
                    <button
                      type="button"
                      onClick={() => void deleteView(v)}
                      className="inline-flex items-center gap-s1 rounded-md2 border border-loss px-chip-x py-chip-y text-label font-semibold text-loss hover:bg-raised cursor-pointer"
                      aria-label={`Confirm deleting ${v.name}`}
                    >
                      <Trash2 size={11} aria-hidden /> confirm delete
                    </button>
                    <button
                      type="button"
                      onClick={() => setPendingDelete(null)}
                      className="rounded-md2 px-chip-x py-chip-y text-label text-dim hover:text-strong cursor-pointer"
                    >
                      keep
                    </button>
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => { setPendingDelete(v.view_id); setActionError(null); }}
                    className="inline-flex items-center gap-s1 rounded-md2 border border-edge px-chip-x py-chip-y text-label text-loss hover:bg-raised cursor-pointer"
                    aria-label={`Delete ${v.name}`}
                  >
                    <Trash2 size={11} aria-hidden /> delete
                  </button>
                )}
              </li>
            ))}
          </ul>
          <p className="mt-row text-micro text-muted">{list.scope}</p>
        </details>
      )}

      {actionError && (
        <p role="status" className="mt-row text-label text-loss" data-testid="saved-views-action-error">
          {actionError}
        </p>
      )}

      {saveOpen && (
        <Dialog label="Save this view" onClose={() => setSaveOpen(false)} openerRef={saveButtonRef}>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submitSave();
            }}
          >
            <label className="block text-label text-dim">
              Name
              <input
                ref={nameInputRef}
                data-testid="save-view-name"
                aria-label="View name"
                value={name}
                maxLength={64}
                required
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. BTC buys still working"
                className="mt-s1 w-full rounded-md2 border border-edge bg-raised px-s2 py-row text-body text-strong"
              />
            </label>
            <p className="mt-row text-micro text-muted" data-testid="save-view-summary">
              Stores the filters the server applied ({filterSummary || 'none'}) and the {columns.length} selected
              column{columns.length === 1 ? '' : 's'} for {resource}. A saved view is a query the platform runs
              later, on your behalf — it is validated before it is stored.
            </p>
            <label className="mt-row flex items-center gap-s1 text-label text-dim">
              <input
                type="checkbox"
                data-testid="save-view-default"
                aria-label={`Make this my default view for ${resource}`}
                checked={makeDefault}
                onChange={(e) => setMakeDefault(e.target.checked)}
              />
              Make this my default view for {resource}
            </label>
            {saveError && (
              <p role="alert" className="mt-row text-label text-loss" data-testid="save-view-error">
                {saveError}
              </p>
            )}
            <div className="mt-row flex items-center justify-end gap-s2">
              <button
                type="button"
                onClick={() => { setSaveOpen(false); saveButtonRef.current?.focus(); }}
                className="rounded-md2 px-chip-x py-chip-y text-label text-dim hover:text-strong cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving || name.trim().length === 0}
                data-testid="save-view-submit"
                className="rounded-md2 bg-accent px-card py-row text-label font-semibold text-on-accent disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
              >
                {saving ? 'Saving…' : 'Save view'}
              </button>
            </div>
          </form>
        </Dialog>
      )}

      {columnsOpen && list.kind === 'ready' && (
        <Dialog label="Columns" onClose={() => setColumnsOpen(false)} openerRef={columnsButtonRef}>
          <p className="text-micro text-muted">
            The canonical columns for {resource}, in canonical order — a stored selection and the rendered table
            cannot disagree about order.
          </p>
          <ul className="mt-row space-y-row" data-testid="column-config">
            {list.canonicalColumns.map((c) => {
              const checked = (draftColumns ?? columns).includes(c);
              return (
                <li key={c}>
                  <label className="flex items-center gap-s1 text-label text-dim">
                    <input
                      type="checkbox"
                      aria-label={`Show column ${c}`}
                      checked={checked}
                      onChange={(e) => {
                        setDraftColumns(
                          e.target.checked
                            ? // Re-emit in canonical order, whatever order the clicks came in.
                              list.canonicalColumns.filter((x) => [...(draftColumns ?? columns), c].includes(x))
                            : list.canonicalColumns.filter((x) => x !== c && (draftColumns ?? columns).includes(x)),
                        );
                      }}
                    />
                    {c}
                  </label>
                </li>
              );
            })}
          </ul>
          <div className="mt-row flex items-center justify-end gap-s2">
            <button
              type="button"
              onClick={() => { setColumnsOpen(false); columnsButtonRef.current?.focus(); }}
              className="rounded-md2 px-chip-x py-chip-y text-label text-dim hover:text-strong cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              data-testid="apply-columns"
              disabled={(draftColumns ?? columns).length === 0}
              onClick={() => {
                // Canonical-filter one more time on the way out: the selection
                // that reaches the table is canonical order by construction.
                onColumnsChange(list.canonicalColumns.filter((c) => (draftColumns ?? columns).includes(c)));
                setColumnsOpen(false);
                columnsButtonRef.current?.focus();
              }}
              className="rounded-md2 bg-accent px-card py-row text-label font-semibold text-on-accent disabled:cursor-not-allowed disabled:opacity-40 cursor-pointer"
            >
              Apply columns
            </button>
          </div>
        </Dialog>
      )}
    </div>
  );
};

export default SavedViewsBar;
