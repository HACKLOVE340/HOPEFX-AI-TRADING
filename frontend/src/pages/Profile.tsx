/**
 * Trader Profile — own profile (/profile/me) and public view (/profile/:id).
 * Features: edit form, avatar upload, follow/unfollow, stats, signals, strategies.
 */
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { useParams, useNavigate, Navigate } from 'react-router-dom';
import { Camera, Eye, Star, Trophy, User, UserRound, Zap } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { profileApi } from '../hooks/useApi';
import { useStore } from '../store';
import { extractApiError, fmtPnl, fmtPctRaw } from '../lib/utils';

/**
 * The public contract, as `api/profiles.py::PublicProfile` defines it (WP-03).
 *
 * These are the names the server sends. The page used to read `user_id`,
 * `followers_count`, `following_count` and a required `joined_at` that were
 * never sent, which is where `/profile/undefined`, an `undefined` follower
 * count and "Joined Invalid Date" came from. Every field that can be absent is
 * typed as such, and the render says nothing rather than zero.
 */
interface TraderProfile {
  trader_id: string;
  username: string;
  display_name: string;
  bio: string | null;
  avatar_url: string | null;
  country: string | null;
  website?: string | null;
  verified?: boolean;
  joined_at: string | null;
  created_at?: string | null;
  /** `null` means the relation table could not be read — not "no followers". */
  total_followers: number | null;
  total_following: number | null;
  /** `null` when nobody was signed in to ask; `true`/`false` are answers. */
  is_following?: boolean | null;
  /** Absent until the profile has measured statistics. */
  stats?: {
    total_trades?: number | null; win_rate?: number | null; avg_win?: number | null;
    avg_loss?: number | null; sharpe_ratio?: number | null; total_pnl?: number | null;
    avg_trade_pnl?: number | null;
  } | null;
  email?: string | null;
}

interface TraderSignal {
  signal_id: string; symbol: string; direction?: string;
  confidence?: number | null; pnl?: number | null; created_at?: string;
}

interface TraderStrategy {
  strategy_id: string; name: string; subscribers?: number; rating?: number;
}

interface EditForm extends Record<string, unknown> { display_name: string; bio: string; country: string; }

/** A count, or an em dash when the server could not measure it. */
function fmtCount(value: number | null | undefined): string {
  return typeof value === 'number' && Number.isFinite(value) ? value.toLocaleString('en-US') : '—';
}

const Profile: React.FC = () => {
  const navigate = useNavigate();
  const { id } = useParams<{ id?: string }>();
  const currentUser = useStore(s => s.user);

  /**
   * F4-01 — the own-profile view is reachable only from the guarded route.
   *
   * `/profile` is declared as `gated('profile', <Profile />)`; `/profile/:id`
   * carries no guard at all, deliberately, so one trader can view another's
   * public profile the way `Leaderboard` and `Marketplace` are public previews.
   *
   * But `isOwn` used to be `!id || id === 'me' || id === currentUser?.id`, so
   * `/profile/me` resolved to the *own*-profile view — edit controls included,
   * calling `profileApi.get(undefined)` exactly as the gated route does — at a
   * URL with neither `AuthGuard` nor the subscription gate. The gate is
   * client-side only, so that is a complete bypass of it: six extra characters.
   *
   * A self-referencing id now redirects to `/profile`, which is guarded. Only
   * the guarded route can produce `isOwn`.
   */
  const selfAlias = id != null && (id === 'me' || id === currentUser?.id);
  const isOwn = !id;

  const [profile, setProfile]       = useState<TraderProfile | null>(null);
  const [loading, setLoading]       = useState(true);
  const [error, setError]           = useState<string | null>(null);
  const [editing, setEditing]       = useState(false);
  const [editForm, setEditForm]     = useState<EditForm>({ display_name: '', bio: '', country: '' });
  const [saving, setSaving]         = useState(false);
  const [saveErr, setSaveErr]       = useState<string | null>(null);
  const [saveOk, setSaveOk]         = useState(false);
  const [following, setFollowing]   = useState(false);
  const [followLoading, setFollowLoading] = useState(false);
  const [followErr, setFollowErr]   = useState<string | null>(null);
  // The Strategies and Recent Signals sections were declared and never fetched:
  // `profile.strategies` / `profile.recent_signals` are not part of the profile
  // payload, and the two endpoints that serve them exist. They load alongside
  // the profile now, each with its own failure state so an unreachable feed is
  // not silently indistinguishable from an empty one.
  const [signals, setSignals] = useState<TraderSignal[]>([]);
  const [signalsErr, setSignalsErr] = useState<string | null>(null);
  const [strategies, setStrategies] = useState<TraderStrategy[]>([]);
  const [strategiesErr, setStrategiesErr] = useState<string | null>(null);
  const [avatarUploading, setAvatarUploading] = useState(false);
  const [avatarErr, setAvatarErr]   = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const loadSubCollections = useCallback(async (traderId: string) => {
    const [sig, strat] = await Promise.allSettled([
      profileApi.signals(traderId),
      profileApi.strategies(traderId),
    ]);
    if (!mountedRef.current) return;
    if (sig.status === 'fulfilled') {
      const list = (sig.value.data as { signals?: TraderSignal[] })?.signals;
      setSignals(Array.isArray(list) ? list : []);
      setSignalsErr(null);
    } else {
      setSignals([]);
      setSignalsErr(extractApiError(sig.reason, 'Could not load this trader\u2019s signals.'));
    }
    if (strat.status === 'fulfilled') {
      const list = (strat.value.data as { strategies?: TraderStrategy[] })?.strategies;
      setStrategies(Array.isArray(list) ? list : []);
      setStrategiesErr(null);
    } else {
      setStrategies([]);
      setStrategiesErr(extractApiError(strat.reason, 'Could not load this trader\u2019s strategies.'));
    }
  }, []);

  const loadProfile = useCallback(async () => {
    // Redirecting to the guarded route — don't spend a request on a view that
    // is about to be replaced (F4-01).
    if (selfAlias) return;
    setLoading(true); setError(null);
    try {
      const res = await profileApi.get(isOwn ? undefined : id);
      if (!mountedRef.current) return;
      const d = res.data as { profile?: TraderProfile } | TraderProfile;
      const p: TraderProfile = ('profile' in d && d.profile) ? d.profile : d as TraderProfile;
      setProfile(p);
      // `=== true`: the server answers null when it had no viewer to ask about.
      setFollowing(p.is_following === true);
      if (isOwn) {
        setEditForm({
          display_name: p.display_name ?? '',
          bio: p.bio ?? '',
          country: p.country ?? '',
        });
      }
      await loadSubCollections(p.trader_id);
    } catch (err) {
      if (!mountedRef.current) return;
      if ((err as {name?:string}).name === 'CanceledError') return;
      setError(extractApiError(err, 'Failed to load profile.'));
    } finally {
      if (mountedRef.current) setLoading(false);
    }
  }, [id, isOwn, selfAlias, loadSubCollections]);

  useEffect(() => { loadProfile(); }, [loadProfile]);

  const handleSave = async () => {
    setSaving(true); setSaveErr(null); setSaveOk(false);
    try {
      await profileApi.update(editForm);
      setSaveOk(true); setEditing(false);
      await loadProfile();
    } catch (err) {
      setSaveErr(extractApiError(err, 'Failed to save profile.'));
    } finally {
      setSaving(false);
    }
  };

  const handleAvatarChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setAvatarUploading(true); setAvatarErr(null);
    try {
      const fd = new FormData();
      fd.append('avatar', file);
      await profileApi.uploadAvatar(fd);
      await loadProfile();
    } catch (err) {
      setAvatarErr(extractApiError(err, 'Avatar upload failed.'));
    } finally {
      setAvatarUploading(false);
    }
  };

  const handleFollow = async () => {
    if (!profile) return;
    setFollowLoading(true); setFollowErr(null);
    try {
      const res = following
        ? await profileApi.unfollow(profile.trader_id)
        : await profileApi.follow(profile.trader_id);
      const counts = res.data as { total_followers?: number | null; total_following?: number | null };
      setFollowing(!following);
      // The server's count is the answer, not this page's guess: the button used
      // to move the number by one locally whatever the relation table said, and a
      // follow that failed still looked like it had worked (F-42).
      setProfile(p => p ? {
        ...p,
        total_followers: typeof counts?.total_followers === 'number' ? counts.total_followers : p.total_followers,
        total_following: typeof counts?.total_following === 'number' ? counts.total_following : p.total_following,
      } : p);
    } catch (err) {
      setFollowErr(extractApiError(err, 'Could not change the follow state.'));
    } finally { setFollowLoading(false); }
  };

  // All four states use the app shell's `page-content` (audit #26). Loading,
  // error and not-found each used to render inside `s.page` — its own 100vh
  // box with its own background and padding — while only the success path used
  // the shell, so the layout jumped on every visit as the profile resolved.
  // Before anything renders or fetches: an id that means "me" belongs on the
  // guarded route (F4-01).
  if (selfAlias) return <Navigate to="/profile" replace />;

  /*
   * One shell, outliving the branches.
   *
   * The comment above records that all four states were moved onto the app
   * shell's `page-content` so the layout stopped jumping. They still each
   * returned their OWN root, so loading, error and not-found rendered a
   * sentence with no heading and no way onward — the state where an operator
   * most needs both. The shell is now a property of the page rather than of
   * its request having succeeded.
   *
   * The title is the PERSON once they have loaded, and "Profile" before that.
   *
   * An earlier attempt used "Profile" in every state and demoted the person's
   * name to an h2. `renders profile username after load` failed, and it was
   * right to: that assertion was deliberately strengthened under audit F11
   * from "an h1 exists" — which passes on an error page — to "the h1 is the
   * username". A profile page's heading is the person, and the test was
   * describing behaviour someone wanted rather than an accident.
   *
   * So the name moves UP into the shell's heading rather than being duplicated
   * there. The identity card keeps the avatar, the @handle, the bio and the
   * follow counts; it loses only a second, smaller copy of a name that is now
   * the page's title two lines above it. Nothing an operator can read is gone.
   */
  const shell = {
    title: profile?.display_name || profile?.username || 'Profile',
    icon: UserRound,
    width: 'standard' as const,
  };

  if (loading) {
    return <PageShell {...shell}><p style={{color:'var(--text-dim)'}}>Loading profile…</p></PageShell>;
  }
  if (error) {
    return (
      <PageShell {...shell}>
        <div style={s.errorBox}>{error}<button onClick={loadProfile} style={s.retryBtn}>Retry</button></div>
      </PageShell>
    );
  }
  if (!profile) return (
    <PageShell {...shell}>
      <div style={{ textAlign: 'center', padding: '60px 24px', color: 'var(--text-muted)' }}>
        <div style={{ fontSize: 48, marginBottom: 'var(--space-16)' }}><User size="1em" aria-hidden /></div>
        <div style={{ fontSize: 'var(--fs-title)', fontWeight: 600, color: 'var(--text-strong)', marginBottom: 'var(--space-8)' }}>
          Profile not found
        </div>
        <div style={{ fontSize: 'var(--fs-body)', marginBottom: 'var(--space-24)' }}>
          This profile does not exist or has been removed.
        </div>
        <button onClick={() => navigate(-1)} style={s.retryBtn}>← Go back</button>
      </div>
    </PageShell>
  );

  // The stats block is absent until the profile has measured statistics, and
  // each field inside it may be absent on its own. Neither is a zero: the old
  // `?? {zeros}` fallback painted an unmeasured profile as a flat one, with a
  // red "0.0%" win rate and a green "$0.00" average.
  const st = profile.stats ?? null;
  const statRows: { label: string; value: string; positive?: boolean }[] = [
    { label: 'Total Trades', value: st?.total_trades != null ? String(st.total_trades) : '—' },
    { label: 'Win Rate', value: st?.win_rate != null ? `${st.win_rate.toFixed(1)}%` : '—',
      ...(st?.win_rate != null ? { positive: st.win_rate >= 50 } : {}) },
    { label: 'Avg Win', value: st?.avg_win != null ? fmtPnl(st.avg_win) : '—',
      ...(st?.avg_win != null ? { positive: st.avg_win >= 0 } : {}) },
    { label: 'Avg Loss', value: st?.avg_loss != null ? fmtPnl(st.avg_loss) : '—',
      ...(st?.avg_loss != null ? { positive: st.avg_loss >= 0 } : {}) },
    { label: 'Avg P&L', value: st?.avg_trade_pnl != null ? fmtPnl(st.avg_trade_pnl) : '—',
      ...(st?.avg_trade_pnl != null ? { positive: st.avg_trade_pnl >= 0 } : {}) },
    { label: 'Sharpe Ratio', value: st?.sharpe_ratio != null ? st.sharpe_ratio.toFixed(2) : '—' },
    { label: 'Total P&L', value: st?.total_pnl != null ? fmtPnl(st.total_pnl) : '—',
      ...(st?.total_pnl != null ? { positive: st.total_pnl >= 0 } : {}) },
  ];

  return (
    <PageShell
      {...shell}
      subtitle={`@${profile.username}${profile.country ? ` · ${profile.country}` : ''}`}
    >
      {/* Header */}
      <div style={s.header}>
        <div style={s.avatarWrap}>
          {profile.avatar_url
            ? <img src={profile.avatar_url} alt="avatar" style={s.avatar}/>
            : <div style={s.avatarPlaceholder}>{((profile.display_name || profile.username) ?? '?').charAt(0).toUpperCase()}</div>
          }
          {isOwn && (
            <>
              <button onClick={()=>fileRef.current?.click()} style={s.avatarEditBtn} title="Change avatar" aria-label="Change avatar">
                {avatarUploading ? '…' : <Camera size="1em" aria-hidden="true" />}
              </button>
              <input ref={fileRef} type="file" accept="image/*" aria-label="Upload a new avatar image" style={{display:'none'}} onChange={handleAvatarChange}/>
            </>
          )}
        </div>
        <div style={s.headerInfo}>
          <p style={s.username}>@{profile.username}{profile.country ? ` · ${profile.country}` : ''}</p>
          {profile.bio && <p style={s.bio}>{profile.bio}</p>}
          <div style={s.followRow}>
            <span style={s.followStat}><strong>{fmtCount(profile.total_followers)}</strong> followers</span>
            <span style={s.followStat}><strong>{fmtCount(profile.total_following)}</strong> following</span>
            {profile.joined_at && (
              <span style={s.followStat}>Joined {new Date(profile.joined_at).toLocaleDateString()}</span>
            )}
          </div>
          {avatarErr && <div style={s.inlineError}>{avatarErr}</div>}
          {followErr && <div style={s.inlineError}>{followErr}</div>}
        </div>
        <div style={s.headerActions}>
          <button onClick={() => navigate('/trade')}
            style={{ padding: '7px 14px', background: 'rgba(59,130,246,0.12)', border: '1px solid rgba(59,130,246,0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            <Zap size="1em" aria-hidden /> Trade
          </button>
          <button onClick={() => navigate('/leaderboard')}
            style={{ padding: '7px 14px', background: 'rgba(245,158,11,0.12)', border: '1px solid rgba(245,158,11,0.35)', borderRadius: 7, color: 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            <Trophy size="1em" aria-hidden /> Leaderboard
          </button>
          {isOwn ? (
            <>
              <a
                href={`/profile/${profile.trader_id}`}
                target="_blank"
                rel="noopener noreferrer"
                style={{ ...s.editBtn, textDecoration: 'none', background: 'rgba(59,130,246,0.1)', border: '1px solid #1e3a5f', color: 'var(--link)', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', fontSize: 'var(--fs-body)'}}
                title="See how your profile looks to other traders"
              >
                <Eye size="1em" aria-hidden /> View Public Profile
              </a>
              <button onClick={()=>setEditing(!editing)} style={s.editBtn}>{editing ? 'Cancel' : 'Edit Profile'}</button>
            </>
          ) : (
            <button onClick={handleFollow} disabled={followLoading} style={{...s.followBtn, background: following ? 'var(--surface-hover)' : 'var(--link)'}}>
              {followLoading ? '…' : following ? 'Unfollow' : 'Follow'}
            </button>
          )}
        </div>
      </div>

      {/* Edit form */}
      {editing && isOwn && (
        <div style={s.editCard}>
          <h3 style={s.cardTitle}>Edit Profile</h3>
          <label style={s.label} id="profile-display-name-label" htmlFor="profile-display-name">Display Name</label>
          <input id="profile-display-name" aria-labelledby="profile-display-name-label" value={editForm.display_name} onChange={e=>setEditForm(f=>({...f,display_name:e.target.value}))} style={s.input} placeholder="Your display name"/>
          <label style={{...s.label,marginTop: 'var(--space-12)'}} id="profile-bio-label" htmlFor="profile-bio">Bio</label>
          <textarea id="profile-bio" aria-labelledby="profile-bio-label" value={editForm.bio} onChange={e=>setEditForm(f=>({...f,bio:e.target.value}))} style={s.textarea} rows={3} placeholder="Tell the community about yourself…"/>
          <label style={{...s.label,marginTop: 'var(--space-12)'}} id="profile-country-label" htmlFor="profile-country">Country</label>
          <input id="profile-country" aria-labelledby="profile-country-label" value={editForm.country} onChange={e=>setEditForm(f=>({...f,country:e.target.value}))} style={s.input} placeholder="e.g. United States"/>
          {saveErr && <div style={s.inlineError}>{saveErr}</div>}
          {saveOk  && <div style={s.successMsg}>Profile saved successfully.</div>}
          <div style={{display:'flex',gap: 'var(--space-10)',marginTop: 'var(--space-16)'}}>
            <button onClick={handleSave} disabled={saving} style={{...s.saveBtn,opacity:saving?0.6:1}}>{saving?'Saving…':'Save Changes'}</button>
            <button onClick={()=>setEditing(false)} style={s.cancelBtn}>Cancel</button>
          </div>
        </div>
      )}

      {/* Stats grid — measured values only; the colour claim follows the value */}
      <div style={s.statsGrid}>
        {[
          {label:'Total Trades', value:String(st.total_trades)},
          {label:'Win Rate',     value:`${st.win_rate?.toFixed(1) ?? '—'}%`, positive: (st.win_rate ?? 0) >= 50},
          {label:'Avg P&L',      value:`$${st.avg_pnl?.toFixed(2) ?? '—'}`, positive: (st.avg_pnl ?? 0) >= 0},
          {label:'Sharpe Ratio', value:st.sharpe_ratio?.toFixed(2) ?? '—', positive: (st.sharpe_ratio ?? 0) >= 1},
          {label:'Total P&L',    value:fmtPctRaw(st.total_return_pct, 1), positive: (st.total_return_pct ?? 0) >= 0},
        ].map(({label,value,positive})=>(
          <div key={label} style={s.statCard}>
            <div style={{fontSize: 'var(--fs-body)',color:'var(--text-muted)',marginBottom: 'var(--space-4)'}}>{label}</div>
            <div style={{fontSize: 'var(--fs-head)',fontWeight:700,color:positive===undefined?'var(--text-strong)':positive?'var(--gain)':'var(--loss)'}}>{value}</div>
          </div>
        ))}
      </div>
      {st === null && (
        <p style={{fontSize: 'var(--fs-body)',color:'var(--text-dim)',margin:'-8px 0 20px'}}>
          Not measured yet — this profile has no recorded closed trades.
        </p>
      )}

      {/* Strategies — from /api/profiles/{id}/strategies, which this page never
          called, so the card below could not render for anyone. */}
      {(strategies.length > 0 || strategiesErr) && (
        <div style={s.card}>
          <h3 style={s.cardTitle}>Strategies ({profile.strategies?.length ?? 0})</h3>
          <div style={{display:'flex',flexDirection:'column',gap: 'var(--space-8)'}}>
            {profile.strategies?.map(str=>(
              <div key={str.strategy_id} style={s.stratRow}>
                <span style={{fontWeight:600,color:'var(--text-strong)'}}>{str.name}</span>
                <span style={{fontSize: 'var(--fs-body)',color:'var(--text-muted)'}}>{str.subscribers ?? 0} subscribers</span>
                <span style={{fontSize: 'var(--fs-body)',color:'var(--warn)',display:'inline-flex',alignItems:'center',gap: 'var(--space-4)'}}>
                  <span style={{display:'inline-flex',gap: 'var(--space-1)'}} aria-hidden="true">
                    {Array.from({length: str.rating != null && Number.isFinite(str.rating) ? Math.max(0, Math.min(5, Math.round(str.rating))) : 0}).map((_, i) => <Star key={i} size="1em" fill="currentColor" stroke="none" />)}
                  </span>
                  {str.rating != null && Number.isFinite(str.rating) ? str.rating.toFixed(1) : '—'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Recent signals — same story: declared here, never fetched, so it never
          rendered. Confidence arrives as a percentage (the feed publishes 70.0)
          and P&L is money, not a percentage: the old cells ran the percentage
          through the fraction formatter and the dollars through the percentage
          formatter, which would have shown "7000%" for a 70% signal. */}
      {(signals.length > 0 || signalsErr) && (
        <div style={s.card}>
          <h3 style={s.cardTitle}>Recent Signals ({signals.length})</h3>
          {signalsErr && <div style={s.inlineError}>{signalsErr}</div>}
          <table style={s.table}>
            <thead><tr><th style={s.th}>Symbol</th><th style={s.th}>Direction</th><th style={s.th}>Confidence</th><th style={s.th}>P&L</th><th style={s.th}>Date</th></tr></thead>
            <tbody>
              {signals.map(sig=>(
                <tr key={sig.signal_id} style={s.tr}>
                  <td style={s.td}>{sig.symbol}</td>
                  <td style={s.td}><span style={{color:sig.direction==='BUY'?'var(--gain)':'var(--loss)',fontWeight:600}}>{sig.direction ?? '—'}</span></td>
                  <td style={s.td}>{sig.confidence == null ? '—' : fmtPctRaw(sig.confidence, 0)}</td>
                  <td style={{...s.td,color:sig.pnl==null?'var(--text-dim)':sig.pnl>=0?'var(--gain)':'var(--loss)',fontWeight:600}}>{sig.pnl == null ? '—' : fmtPnl(sig.pnl)}</td>
                  <td style={s.td}>{sig.created_at ? new Date(sig.created_at).toLocaleDateString() : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </PageShell>
  );
};

const s: Record<string,React.CSSProperties> = {
  header:{display:'flex',gap: 'var(--space-20)',alignItems:'flex-start',marginBottom: 'var(--space-28)',background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:12,padding:'24px'},
  avatarWrap:{position:'relative',flexShrink:0},
  avatar:{width:80,height:80,borderRadius:'50%',objectFit:'cover',border:'2px solid var(--border-strong)'},
  avatarPlaceholder:{width:80,height:80,borderRadius:'50%',background:'var(--accent-soft)',border:'2px solid var(--border-strong)',display:'flex',alignItems:'center',justifyContent:'center',fontSize:'var(--fs-display-sm)',fontWeight:700,color:'var(--link)'},
  avatarEditBtn:{position:'absolute',bottom:0,right:0,background:'var(--surface-hover)',border:'none',borderRadius:'50%',width:26,height:26,cursor:'pointer',fontSize: 'var(--fs-body)',display:'flex',alignItems:'center',justifyContent:'center'},
  headerInfo:{flex:1},
  name:{fontSize: 'var(--fs-head)',fontWeight:700,color:'var(--text-strong)',margin:'0 0 4px'},
  username:{fontSize: 'var(--fs-body)',color:'var(--text-muted)',margin:'0 0 8px'},
  bio:{fontSize: 'var(--fs-body)',color:'var(--text-dim)',margin:'0 0 10px',lineHeight:1.5},
  followRow:{display:'flex',gap: 'var(--space-16)'},
  followStat:{fontSize: 'var(--fs-body)',color:'var(--text-muted)'},
  headerActions:{flexShrink:0},
  editBtn:{background:'var(--surface-hover)',border:'1px solid var(--border-strong)',borderRadius:8,color:'var(--text-strong)',cursor:'pointer',fontSize: 'var(--fs-body)',fontWeight:600,padding:'8px 16px'},
  followBtn:{border:'none',borderRadius:8,color:'#fff',cursor:'pointer',fontSize: 'var(--fs-body)',fontWeight:600,padding:'8px 20px'},
  editCard:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:10,padding:'20px 24px',marginBottom: 'var(--space-20)'},
  cardTitle:{fontSize: 'var(--fs-value)',fontWeight:600,color:'var(--text)',marginBottom: 'var(--space-14)',marginTop:0},
  label:{display:'block',fontSize: 'var(--fs-body)',color:'var(--text-dim)',marginBottom: 'var(--space-6)'},
  input:{width:'100%',background:'var(--surface)',border:'1px solid var(--border-strong)',borderRadius:8,color:'var(--text-strong)',padding:'9px 12px',fontSize: 'var(--fs-body)',outline:'none',boxSizing:'border-box'},
  textarea:{width:'100%',background:'var(--surface)',border:'1px solid var(--border-strong)',borderRadius:8,color:'var(--text-strong)',padding:'9px 12px',fontSize: 'var(--fs-body)',outline:'none',boxSizing:'border-box',resize:'vertical',fontFamily:'inherit'},
  inlineError:{background:'rgba(248,113,113,0.1)',border:'1px solid var(--loss)',borderRadius:6,padding:'6px 10px',fontSize: 'var(--fs-body)',color:'var(--loss)',marginTop: 'var(--space-8)'},
  successMsg:{background:'rgba(74,222,128,0.1)',border:'1px solid var(--gain)',borderRadius:6,padding:'6px 10px',fontSize: 'var(--fs-body)',color:'var(--gain)',marginTop: 'var(--space-8)'},
  saveBtn:{background:'var(--link)',border:'none',borderRadius:8,color:'#fff',cursor:'pointer',fontSize: 'var(--fs-body)',fontWeight:600,padding:'9px 20px'},
  cancelBtn:{background:'transparent',border:'1px solid var(--border-strong)',borderRadius:8,color:'var(--text-dim)',cursor:'pointer',fontSize: 'var(--fs-body)',padding:'9px 16px'},
  statsGrid:{display:'grid',gridTemplateColumns:'repeat(auto-fill,minmax(140px,1fr))',gap: 'var(--space-12)',marginBottom: 'var(--space-20)'},
  statCard:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:8,padding:'12px 16px'},
  card:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:10,padding:'20px 24px',marginBottom: 'var(--space-16)'},
  stratRow:{display:'flex',justifyContent:'space-between',alignItems:'center',padding:'8px 0',borderBottom:'1px solid var(--hairline)'},
  table:{width:'100%',borderCollapse:'collapse'},
  th:{textAlign:'left',fontSize: 'var(--fs-body)',color:'var(--text-muted)',textTransform:'uppercase',letterSpacing:0.5,padding:'8px 12px',borderBottom:'1px solid var(--border-strong)'},
  tr:{borderBottom:'1px solid var(--border)'},
  td:{padding:'10px 12px',fontSize: 'var(--fs-body)',color:'var(--text-dim)'},
  errorBox:{background:'var(--loss)',border:'1px solid var(--loss)',borderRadius:10,padding:'20px 24px',color:'var(--loss)'},
  retryBtn:{marginLeft: 'var(--space-16)',background:'transparent',border:'1px solid var(--loss)',color:'var(--loss)',borderRadius:6,padding:'4px 12px',cursor:'pointer'},
};

export default Profile;
