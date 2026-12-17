/**
 * pages/Academy.tsx
 * HOPEFX Academy — the video tutorial series surfaced from docs/VIDEO_TUTORIALS.md.
 *
 * - Fetches the episode catalogue from GET /api/tutorials (each episode carries a
 *   `locked` flag computed server-side from the caller's plan).
 * - Locked episodes show a plan badge and route to /upgrade.
 * - Unlocked episodes open a detail panel; if the episode is published it embeds
 *   the player, otherwise it shows the written lesson (the full script, parsed
 *   into blocks from docs/VIDEO_TUTORIALS.md) with the timed chapters beside it.
 * - Every episode in the series has a script, so "Coming soon" now means only
 *   what it says — the video is in production — and the reader has the lesson.
 *
 * Gating is enforced by the backend — the frontend lock UI is a convenience, not
 * a security boundary (GET /api/tutorials/{id} returns 403 + required_plan when
 * the plan is insufficient).
 */

import { PageShell } from '../components/system/PageShell';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertTriangle, BookOpen, Clapperboard, GraduationCap, Lock, Play } from 'lucide-react';
import { tutorialsApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { useToast } from '../components/Toast';

function safeCrossOriginHttpsUrl(raw?: string | null): string | null {
  if (!raw) return null;
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== 'https:') return null;
    if (typeof window !== 'undefined' && parsed.origin === window.location.origin) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}
import { Modal } from '../components/Modal';
import { PLAN_LABELS, PLAN_COLORS, type Plan } from '../lib/subscription';

// ── Types ───────────────────────────────────────────────────────────────────

/** One renderable piece of a lesson: the parser's output, not markdown. */
type LessonBlock = {
  kind: 'heading' | 'paragraph' | 'bullets' | 'code';
  text?: string;
  level?: number;
  items?: string[];
};

interface Episode {
  episode: number;
  title: string;
  level: string;
  duration_min: number;
  plan: Plan;
  status: string;
  summary: string;
  /** Optional — the API omits it for unpublished episodes. */
  chapters?: string[];
  thumbnail_text: string;
  locked: boolean;
  published: boolean;
  video_url?: string | null;
  /** True when the server has written content for this episode. */
  has_lesson?: boolean;
  /** The lesson blocks — present on the detail endpoint only. */
  lesson?: LessonBlock[] | null;
}

// ── Helpers ─────────────────────────────────────────────────────────────────

function planColor(plan: Plan): string {
  return PLAN_COLORS[plan] ?? 'var(--text-faint)';
}

function levelColor(level: string): string {
  const l = level.toLowerCase();
  if (l.includes('advanced')) return 'var(--loss)';
  if (l.includes('intermediate')) return 'var(--warn)';
  return 'var(--gain)'; // beginner / all levels
}

// ── Lesson rendering ─────────────────────────────────────────────────────────

/**
 * Inline formatting for lesson text: `**bold**` and `` `code` ``.
 *
 * A full markdown parser belongs in a dependency; this is the subset the scripts
 * in docs/VIDEO_TUTORIALS.md actually use, and the split keeps the delimiters so
 * each part is judged on its own.
 */
const INLINE_RE = /(\*\*[^*]+\*\*|`[^`]+`)/g;

const Inline: React.FC<{ text: string }> = ({ text }) => (
  <>
    {text.split(INLINE_RE).filter((part) => part !== '').map((part, i) => {
      if (part.startsWith('**') && part.endsWith('**')) {
        return <strong key={i} style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{part.slice(2, -2)}</strong>;
      }
      if (part.startsWith('`') && part.endsWith('`')) {
        return (
          <code key={i} style={{
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace', fontSize: '0.92em',
            background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 4, padding: '1px 5px',
          }}>
            {part.slice(1, -1)}
          </code>
        );
      }
      return <React.Fragment key={i}>{part}</React.Fragment>;
    })}
  </>
);

const SECTION_LABEL = {
  fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)',
  textTransform: 'uppercase' as const, letterSpacing: '0.08em',
};

/** The written lesson: headings, prose, bullet lists and the demo commands. */
const Lesson: React.FC<{ blocks: LessonBlock[] }> = ({ blocks }) => (
  <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
    {blocks.map((b, i) => {
      if (b.kind === 'heading') {
        return b.level === 2 ? (
          <h3 key={i} style={{ fontSize: 'var(--fs-body)', fontWeight: 800, color: 'var(--text-strong)', margin: '6px 0 0' }}>
            {b.text}
          </h3>
        ) : (
          <h4 key={i} style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--accent-ink, var(--text-strong))', margin: '4px 0 0' }}>
            {b.text}
          </h4>
        );
      }
      if (b.kind === 'bullets') {
        return (
          <ul key={i} style={{ margin: 0, paddingLeft: 'var(--space-20)', display: 'flex', flexDirection: 'column', gap: 'var(--space-5)' }}>
            {(b.items ?? []).map((item, j) => (
              <li key={j} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6 }}>
                <Inline text={item} />
              </li>
            ))}
          </ul>
        );
      }
      if (b.kind === 'code') {
        return (
          <pre key={i} style={{
            margin: 0, padding: '12px 14px', background: 'var(--sunken, #0a1220)',
            border: '1px solid var(--border)', borderRadius: 8, overflowX: 'auto',
            fontFamily: 'ui-monospace, SFMono-Regular, Menlo, monospace',
            fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.65,
          }}>
            <code>{b.text}</code>
          </pre>
        );
      }
      return (
        <p key={i} style={{ margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.65 }}>
          <Inline text={b.text ?? ''} />
        </p>
      );
    })}
  </div>
);

// ── Episode card ──────────────────────────────────────────────────────────────

const EpisodeCard: React.FC<{ ep: Episode; onOpen: (ep: Episode) => void }> = ({ ep, onOpen }) => {
  const accent = planColor(ep.plan);
  return (
    <button
      onClick={() => onOpen(ep)}
      style={{
        textAlign: 'left', cursor: 'pointer', display: 'flex', flexDirection: 'column',
        background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12,
        overflow: 'hidden', transition: 'border-color 0.15s, transform 0.15s',
      }}
      onMouseEnter={(e) => { e.currentTarget.style.borderColor = ep.locked ? 'var(--border-strong)' : 'var(--link)'; e.currentTarget.style.transform = 'translateY(-2px)'; }}
      onMouseLeave={(e) => { e.currentTarget.style.borderColor = 'var(--border)'; e.currentTarget.style.transform = 'translateY(0)'; }}
    >
      {/* Thumbnail strip (text-based until artwork is uploaded) */}
      <div style={{
        position: 'relative', height: 116, display: 'flex', alignItems: 'center', justifyContent: 'center',
        padding: 'var(--space-14)', background: 'linear-gradient(135deg, var(--bg) 0%, #0d1f33 100%)',
        borderBottom: '1px solid var(--border)',
      }}>
        <span style={{
          position: 'absolute', top: 8, left: 10, fontSize: 'var(--fs-label)', fontWeight: 800,
          color: 'var(--text-muted)', letterSpacing: '0.08em',
        }}>
          EP {ep.episode.toString().padStart(2, '0')}
        </span>
        <span style={{
          textAlign: 'center', fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', lineHeight: 1.4,
        }}>
          {ep.thumbnail_text}
        </span>
        {/* Play / lock overlay */}
        <div style={{
          position: 'absolute', bottom: 8, right: 10, fontSize: 'var(--fs-title)',
          opacity: ep.locked ? 0.85 : 1,
        }}>
          {ep.locked
            ? <Lock size={14} strokeWidth={2} aria-label="Locked on your plan" />
            : ep.published
              ? <Play size={14} strokeWidth={2} aria-label="Ready to watch" />
              : ep.has_lesson
                ? <BookOpen size={14} strokeWidth={2} aria-label="Written lesson ready" />
                : <Clapperboard size={14} strokeWidth={2} aria-label="Not published yet" />}
        </div>
      </div>

      {/* Body */}
      <div style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 'var(--space-8)', flex: 1 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
          <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', flex: 1, minWidth: 0 }}>
            {ep.title}
          </span>
        </div>
        <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', lineHeight: 1.5, margin: 0, flex: 1 }}>
          {ep.summary}
        </p>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', flexWrap: 'wrap', marginTop: 'var(--space-2)' }}>
          <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, color: levelColor(ep.level) }}>{ep.level}</span>
          <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>· {ep.duration_min} min</span>
          <span style={{ flex: 1 }} />
          {ep.locked ? (
            <span style={{
              fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 7px', borderRadius: 4,
              background: `${accent}18`, color: accent, border: `1px solid ${accent}40`,
              textTransform: 'uppercase', letterSpacing: '0.05em',
            }}>
              <Lock size="1em" aria-hidden /> {PLAN_LABELS[ep.plan]}
            </span>
          ) : ep.published ? (
            <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 7px', borderRadius: 4, background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', color: 'var(--gain)', border: '1px solid color-mix(in srgb, var(--gain) 35%, transparent)', textTransform: 'uppercase' }}>
              Watch
            </span>
          ) : ep.has_lesson ? (
            /* The script is written. Saying "Coming soon" over a finished lesson
               was the page's own defect: it had something to teach and showed a
               placeholder instead. */
            <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 7px', borderRadius: 4, background: 'color-mix(in srgb, var(--link) 12%, var(--surface))', color: 'var(--link)', border: '1px solid color-mix(in srgb, var(--link) 35%, transparent)', textTransform: 'uppercase' }}>
              <BookOpen size="1em" aria-hidden /> Read
            </span>
          ) : (
            <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 7px', borderRadius: 4, background: 'var(--raised)', color: 'var(--text-dim)', border: '1px solid var(--border-strong)', textTransform: 'uppercase' }}>
              Coming soon
            </span>
          )}
        </div>
      </div>
    </button>
  );
};

// ── Detail modal ──────────────────────────────────────────────────────────────

/**
 * Episode detail dialog.
 *
 * Uses the shared `Modal` (audit #65/#66). This hand-rolled a second modal that
 * declared `role="dialog" aria-modal="true"` while delivering none of the
 * behaviour those attributes promise: the Escape handler sat on a non-focusable
 * `<div>` with no tabIndex and nothing autofocusing it, so `onKeyDown` could
 * never fire — the key looked implemented and did nothing. There was also no
 * focus trap and no focus restore, and body scroll continued behind the
 * overlay. `Modal` already provides all four, plus a portal.
 */
const EpisodeDetail: React.FC<{ ep: Episode; onClose: () => void; hydrating: boolean }> = ({ ep, onClose, hydrating }) => {
  const hasLesson = Boolean(ep.lesson && ep.lesson.length > 0);
  return (
    <Modal open onClose={onClose} maxWidth={760}>
      <div>
        {/* Header */}
        <div style={{ display: 'flex', alignItems: 'flex-start', gap: 'var(--space-12)', paddingBottom: 'var(--space-14)', borderBottom: '1px solid var(--border)' }}>
          <div style={{ flex: 1, minWidth: 0 }}>
            <span style={{ fontSize: 'var(--fs-label)', fontWeight: 800, color: 'var(--text-muted)', letterSpacing: '0.08em' }}>
              EPISODE {ep.episode.toString().padStart(2, '0')} · {ep.level} · {ep.duration_min} min
            </span>
            <h2 id="academy-detail-title" style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: 'var(--text-strong)', margin: '4px 0 0' }}>
              {ep.title}
            </h2>
          </div>
          <button onClick={onClose} aria-label="Close"
            style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', fontSize: 'var(--fs-head)', cursor: 'pointer', lineHeight: 1, padding: 0 }}>
            ×
          </button>
        </div>

        {/* Player or preview */}
        <div style={{ paddingTop: 'var(--space-20)', display: 'flex', flexDirection: 'column', gap: 'var(--space-16)' }}>
          {ep.published && ep.video_url ? (() => {
            const safeVideoUrl = safeCrossOriginHttpsUrl(ep.video_url);
            return safeVideoUrl ? (
              <div style={{ position: 'relative', paddingTop: '56.25%', background: 'rgba(0, 0, 0, .55)', borderRadius: 10, overflow: 'hidden' }}>
                <iframe
                  src={safeVideoUrl}
                  title={ep.title}
                  sandbox="allow-scripts allow-same-origin allow-presentation"
                  referrerPolicy="no-referrer"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                  allowFullScreen
                  style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', border: 'none' }}
                />
              </div>
            ) : (
              <div style={{
                display: 'flex', alignItems: 'center', gap: 'var(--space-8)', padding: '10px 12px',
                background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 8,
              }}>
                <Clapperboard size={14} aria-hidden />
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                  Video embed blocked — URL must be a cross-origin HTTPS address.
                </span>
              </div>
            );
          })() : hasLesson ? (
            /* The video is what is missing, not the content. Say which. */
            <div style={{
              display: 'flex', alignItems: 'center', gap: 'var(--space-8)', padding: '10px 12px',
              background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 8,
            }}>
              <Clapperboard size={14} aria-hidden />
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                Video in production — the full written lesson is below.
              </span>
            </div>
          ) : hydrating ? (
            <div style={{
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              padding: '36px 20px', background: 'var(--raised)',
              borderRadius: 10, border: '1px dashed var(--border)',
              fontSize: 'var(--fs-body)', color: 'var(--text-muted)',
            }}>
              Loading the lesson…
            </div>
          ) : (
            <div style={{
              display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
              gap: 'var(--space-8)', padding: '36px 20px', background: 'linear-gradient(135deg, var(--bg) 0%, #0d1f33 100%)',
              borderRadius: 10, border: '1px dashed var(--border)',
            }}>
              <span style={{ fontSize: 'var(--fs-hero)'}}><Clapperboard size="1em" aria-hidden /></span>
              <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)' }}>Coming soon</span>
              <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textAlign: 'center', maxWidth: 420 }}>
                This episode is scripted and in production. The full chapter outline is below so you
                can preview what it covers.
              </span>
            </div>
          )}

          <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6, margin: 0 }}>{ep.summary}</p>

          {hasLesson && (
            <div>
              <span style={SECTION_LABEL}>Lesson</span>
              <div style={{ marginTop: 'var(--space-10)' }}>
                <Lesson blocks={ep.lesson ?? []} />
              </div>
            </div>
          )}

          {/* Timed outline of the video that will be produced from this lesson */}
          <div>
            <span style={SECTION_LABEL}>Chapters</span>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-2)', marginTop: 'var(--space-8)' }}>
              {(ep.chapters ?? []).map((c) => {
                // Chapters arrive as "MM:SS Title". Splitting on the first space
                // unconditionally meant a chapter without a leading timestamp
                // lost its first word into the time column. Only treat the first
                // token as a time when it looks like one.
                const m = /^(\d{1,2}:\d{2}(?::\d{2})?)\s+(.*)$/.exec(c.trim());
                const time  = m ? m[1] : '';
                const title = m ? m[2] : c.trim();
                return (
                  <div key={c} style={{ display: 'flex', gap: 'var(--space-12)', padding: '6px 0', borderBottom: '1px solid #0f1a2a' }}>
                    <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--link)', fontVariantNumeric: 'tabular-nums', minWidth: 44 }}>{time}</span>
                    <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{title}</span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </Modal>
  );
};

// ── Page ────────────────────────────────────────────────────────────────────

const Academy: React.FC = () => {
  const navigate = useNavigate();
  const toast = useToast();
  const [episodes, setEpisodes] = useState<Episode[]>([]);
  const [userPlan, setUserPlan] = useState<Plan>('free');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Episode | null>(null);
  // The catalogue carries no lesson text, so the dialog opens with the episode's
  // summary and hydrates. Without this flag the reader saw "Coming soon" for the
  // moment the request took — the one state the whole page exists to stop showing.
  const [hydrating, setHydrating] = useState(false);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const r = await tutorialsApi.list();
      if (!mountedRef.current) return;
      const data = r.data as { episodes?: Episode[]; user_plan?: Plan };
      setEpisodes(data.episodes ?? []);
      setUserPlan(data.user_plan ?? 'free');
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load tutorials'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const handleOpen = useCallback(async (ep: Episode) => {
    if (ep.locked) {
      toast.info(`Episode ${ep.episode} requires the ${PLAN_LABELS[ep.plan]} plan or above.`);
      navigate('/upgrade');
      return;
    }
    // Open immediately with the catalogue entry (shows the script preview), then
    // hydrate the playable video_url from the gated detail endpoint in the
    // background. If the fetch fails we keep the preview rather than blanking.
    setSelected(ep);
    setHydrating(true);
    try {
      const r = await tutorialsApi.get(ep.episode);
      if (!mountedRef.current) return;
      const full = r.data as Episode;
      setSelected((cur) => (cur && cur.episode === ep.episode ? { ...cur, ...full } : cur));
    } catch {
      /* keep the preview — detail hydration is best-effort */
    } finally {
      if (mountedRef.current) setHydrating(false);
    }
  }, [navigate, toast]);

  // `!locked` means the user's PLAN permits the episode, not that there is
  // anything to watch. Counting it as "available" told every subscriber that
  // 15 episodes were available when none were published (audit F201).
  const unlockedCount  = episodes.filter((e) => !e.locked).length;
  const watchableCount = episodes.filter((e) => !e.locked && e.published).length;
  // Readable today, on this plan: the written lessons behind the videos.
  const lessonCount    = episodes.filter((e) => !e.locked && e.has_lesson).length;

  return (
    <PageShell
      // The graduation cap was in the title AND in `icon`. One of them is the
      // icon; the other rendered from a different font and could not take the
      // heading's colour.
      title="HOPEFX Academy"
      icon={GraduationCap}
      subtitle="Step-by-step video tutorials — from your first backtest to production deployment"
      breadcrumbs={[{ label: 'Dashboard', href: '/dashboard' }, { label: 'Academy' }]}
      width="wide"
      badge={
        // F-123: `${colour}18` is a hex-alpha suffix — it only works while the
        // colour is a literal, and it silently drops the ground when the value
        // is a token.
        <span style={{ fontSize: 'var(--fs-micro)', fontWeight: 800, padding: '2px 8px', borderRadius: 10, background: `color-mix(in srgb, ${PLAN_COLORS[userPlan]} 10%, var(--surface))`, color: PLAN_COLORS[userPlan], border: `1px solid color-mix(in srgb, ${PLAN_COLORS[userPlan]} 35%, var(--surface))`, letterSpacing: 1 }}>
          {PLAN_LABELS[userPlan]}
        </span>
      }
    >
      <div style={{ flex: 1, minHeight: 0 }}>
        {loading ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 'var(--space-48)', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
            Loading tutorials…
          </div>
        ) : error ? (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-10)', padding: 'var(--space-48)' }}>
            <span style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)'}}><AlertTriangle size="1em" aria-hidden /> {error}</span>
            <button onClick={() => void load()} style={{ background: 'var(--border)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-dim)', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '6px 14px', cursor: 'pointer' }}>
              Retry
            </button>
          </div>
        ) : episodes.length === 0 ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 'var(--space-48)', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
            No tutorials available yet.
          </div>
        ) : (
          <>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-12)' }}>
              {episodes.length} episodes ·{' '}
              {watchableCount > 0
                ? `${watchableCount} available to watch now`
                : lessonCount > 0
                  ? `${lessonCount} written lessons to read — the videos are in production`
                  : unlockedCount > 0
                    ? `${unlockedCount} included in your plan — none published yet`
                    : 'none included in your plan yet'}
              {unlockedCount < episodes.length && (
                <>
                  {' · '}
                  <button onClick={() => navigate('/upgrade')}
                    style={{ background: 'transparent', border: 'none', color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', padding: 0, textDecoration: 'underline' }}>
                    Upgrade to unlock all
                  </button>
                </>
              )}
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 'var(--space-14)' }}>
              {episodes.map((ep) => (
                <EpisodeCard key={ep.episode} ep={ep} onOpen={handleOpen} />
              ))}
            </div>
          </>
        )}
      </div>

      {selected && (
        <EpisodeDetail
          ep={selected}
          hydrating={hydrating}
          onClose={() => { setSelected(null); setHydrating(false); }}
        />
      )}
    </PageShell>
  );
};

export default Academy;
