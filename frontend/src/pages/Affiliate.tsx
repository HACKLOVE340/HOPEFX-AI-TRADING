/**
 * Affiliate Program — full 4-tab dashboard.
 * Tabs: Overview · Referrals · Commissions · Leaderboard
 */
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { Check, Medal, Repeat, Share2, Trophy } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { affiliateApi } from '../hooks/useApi';
import { useStore } from '../store';
import { extractApiError } from '../lib/utils';

/**
 * `pending_commissions` is optional and nullable on purpose: the commission ledger can
 * refuse (503 with `unavailable_reason`) while the account itself loads, and the page must be
 * able to say so. A `number` here would be a type that lies, and the nullish-to-zero fallback
 * that used to sit on the read path was the lie's runtime form: an outage became "$0.00 available to withdraw",
 * a number the user reconciles against their statement. Observability already refuses to draw
 * unavailable telemetry as a healthy zero (`src/lib/telemetry.ts`); a financial tile is the same
 * case with a sharper edge.
 */
interface AffiliateMetrics { total_referrals: number; converted_referrals: number; total_revenue: number; total_commissions: number; pending_commissions?: number | null; conversion_rate: number; }
interface AffiliateAccount { affiliate_id: string; code: string; level: 'bronze'|'silver'|'gold'|'platinum'; commission_rate: number; status: string; }
interface Referral { referral_id: string; referred_user_id: string; status: 'pending'|'converted'|'paid'|'expired'; created_at: string; converted_at?: string; commission_amount?: number; }
interface Commission { commission_id: string; referral_id: string; amount: number; status: 'pending'|'paid'|'cancelled'; period: string; paid_at?: string; }
interface LeaderboardEntry { rank: number; affiliate_id: string; code: string; level: string; total_commissions: number; converted_referrals: number; }
type Tab = 'overview'|'referrals'|'commissions'|'leaderboard';

const LEVEL_COLORS: Record<string,string> = { bronze:'#cd7f32', silver:'var(--text-dim)', gold:'var(--warn)', platinum:'var(--ai-model)' };
const LEVEL_RATES: Record<string,string>  = { bronze:'10%', silver:'15%', gold:'20%', platinum:'25%' };
/** Stated on the panel and now enforced before the request is sent. */
const MIN_WITHDRAWAL = 50;

const fmt = (n:number|null|undefined,d=2) => (n == null || !Number.isFinite(n)) ? '—' : n.toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
const fmtUSD = (n:number|null|undefined) => (n == null || !Number.isFinite(n)) ? '—' : '$'+fmt(n);

const statusBadge=(s:string)=>{ const m:Record<string,{bg:string;color:string}>={pending:{bg:'var(--accent-soft)',color:'var(--focus)'},converted:{bg:'#14532d',color:'var(--gain)'},paid:{bg:'#1a2e1a',color:'var(--gain)'},expired:{bg:'#2d1b1b',color:'var(--loss)'},cancelled:{bg:'#2d1b1b',color:'var(--loss)'},active:{bg:'#14532d',color:'var(--gain)'}}; const c=m[s]??{bg:'var(--border-strong)',color:'var(--text-muted)'}; return <span style={{...st.badge,background:c.bg,color:c.color}}>{s}</span>; };
const MetricCard:React.FC<{label:string;value:string;sub?:string}>=({label,value,sub})=>(<div style={st.metricCard}><div style={st.metricValue}>{value}</div><div style={st.metricLabel}>{label}</div>{sub&&<div style={st.metricSub}>{sub}</div>}</div>);

/**
 * Leaderboard rank, 1st/2nd/3rd. The medal colour is a hint, never the only
 * signal — the numeral is always drawn too, and `aria-label` names the place
 * for a screen reader, so rank is never conveyed by colour alone.
 */
const RANK_TOKENS: Record<number,string> = { 1:'var(--rank-gold)', 2:'var(--rank-silver)', 3:'var(--rank-bronze)' };
const RANK_LABELS: Record<number,string> = { 1:'1st place', 2:'2nd place', 3:'3rd place' };
const RankBadge:React.FC<{rank:number}> = ({rank}) => {
  const tone = RANK_TOKENS[rank];
  if (!tone) return <>{rank}</>;
  return (
    <span aria-label={RANK_LABELS[rank]} style={{display:'inline-flex',alignItems:'center',gap: 'var(--space-4)',color:tone,fontWeight:700}}>
      <Medal size="1em" aria-hidden="true" />
      {rank}
    </span>
  );
};

const Affiliate:React.FC=()=>{
  const navigate=useNavigate();
  const user=useStore(s=>s.user); const userId=user?.id;
  const [account,setAccount]=useState<AffiliateAccount|null>(null);
  const [metrics,setMetrics]=useState<AffiliateMetrics|null>(null);
  const [referrals,setReferrals]=useState<Referral[]>([]);
  const [commissions,setCommissions]=useState<Commission[]>([]);
  const [leaderboard,setLeaderboard]=useState<LeaderboardEntry[]>([]);
  const [loading,setLoading]=useState(true);
  const [apiError,setApiError]=useState<string|null>(null);
  const [subErrors,setSubErrors]=useState<Record<string,string>>({});
  const [copied,setCopied]=useState(false);
  const copiedTimerRef=React.useRef<ReturnType<typeof setTimeout>|null>(null);
  const mountedRef=useRef(true);
  const [signupLoading,setSignupLoading]=useState(false);
  const [activeTab,setActiveTab]=useState<Tab>('overview');
  const [withdrawAmt,setWithdrawAmt]=useState('');
  const [withdrawing,setWithdrawing]=useState(false);
  const [withdrawMsg,setWithdrawMsg]=useState('');
  // Explicit, not sniffed: this banner tested withdrawMsg.includes('success'),
  // so any failure phrased without that word rendered green.
  const [withdrawOk,setWithdrawOk]=useState(true);

  // Cleanup copy timer on unmount
  React.useEffect(()=>()=>{if(copiedTimerRef.current)clearTimeout(copiedTimerRef.current);},[]);

  useEffect(()=>{mountedRef.current=true;return()=>{mountedRef.current=false;};},[]);

  const loadData=useCallback(async()=>{
    if(!userId)return; setLoading(true); setApiError(null); setSubErrors({});
    try{
      const res=await affiliateApi.account(userId);
      if(!mountedRef.current)return;
      const data=res.data as {has_affiliate_account:boolean;affiliate:AffiliateAccount;metrics:AffiliateMetrics};
      if(data.has_affiliate_account){
        setAccount(data.affiliate); setMetrics(data.metrics);
        const affId=data.affiliate.affiliate_id;
        const [rRes,cRes,lRes]=await Promise.allSettled([affiliateApi.referrals(affId),affiliateApi.commissions(affId),affiliateApi.leaderboard({limit:10})]);
        if(!mountedRef.current)return;
        if(rRes.status==='fulfilled'){const rd=rRes.value.data as {referrals?:Referral[]}|Referral[];setReferrals(Array.isArray(rd)?rd:(rd.referrals??[]));}
        else setSubErrors(p=>({...p,referrals:extractApiError(rRes.reason,'Failed to load referrals')}));
        if(cRes.status==='fulfilled'){const cd=cRes.value.data as {commissions?:Commission[]}|Commission[];setCommissions(Array.isArray(cd)?cd:(cd.commissions??[]));}
        else setSubErrors(p=>({...p,commissions:extractApiError(cRes.reason,'Failed to load commissions')}));
        if(lRes.status==='fulfilled'){const ld=lRes.value.data as {leaderboard?:LeaderboardEntry[]}|LeaderboardEntry[];setLeaderboard(Array.isArray(ld)?ld:(ld.leaderboard??[]));}
        else setSubErrors(p=>({...p,leaderboard:extractApiError(lRes.reason,'Failed to load leaderboard')}));
      } else {
        affiliateApi.leaderboard({limit:10}).then(r=>{if(!mountedRef.current)return;const ld=r.data as {leaderboard?:LeaderboardEntry[]}|LeaderboardEntry[];setLeaderboard(Array.isArray(ld)?ld:(ld.leaderboard??[]));}).catch(()=>{});
      }
    }catch(err){
      if(!mountedRef.current)return;
      setApiError(extractApiError(err,'Failed to load affiliate data.'));
    }
    finally{if(mountedRef.current)setLoading(false);}
  },[userId]);

  useEffect(()=>{loadData();},[loadData]);

  const handleSignup=async()=>{
    if(!userId)return; setSignupLoading(true);
    try{await affiliateApi.signup({user_id:userId});await loadData();}
    catch(err){setApiError(extractApiError(err,'Signup failed.'));}
    finally{setSignupLoading(false);}
  };

  const handleWithdraw=async()=>{
    if(!account||!withdrawAmt)return;
    const amount=parseFloat(withdrawAmt);
    if(isNaN(amount)||amount<=0){setWithdrawOk(false);setWithdrawMsg('Enter a valid amount.');return;}
    // The panel has always stated a $50 minimum; nothing enforced it, so a $5
    // request was submitted and rejected downstream.
    if(amount<MIN_WITHDRAWAL){
      setWithdrawOk(false);
      setWithdrawMsg(`Minimum withdrawal is ${fmtUSD(MIN_WITHDRAWAL)}.`);
      return;
    }
    const available=metrics?.pending_commissions;
    if(available==null||!Number.isFinite(available)){
      // Not "0". The distinction is the whole point: a balance that could not be read does not
      // license the platform to refuse the user's money by quoting them a figure it never
      // measured, and it must not be reported as a failure of *their* request either.
      setWithdrawOk(false);
      setWithdrawMsg('Your pending balance is not available, so nothing was submitted. This is not a zero — retry once the ledger answers.');
      return;
    }
    if(amount>available){
      setWithdrawOk(false);
      setWithdrawMsg(`You have ${fmtUSD(available)} available to withdraw.`);
      return;
    }
    setWithdrawing(true); setWithdrawMsg('');
    try{
      await affiliateApi.withdraw(account.affiliate_id,amount);
      setWithdrawOk(true);
      setWithdrawMsg(`Withdrawal of ${fmtUSD(amount)} requested successfully.`);
      setWithdrawAmt(''); await loadData();
    }catch(err){setWithdrawOk(false);setWithdrawMsg(extractApiError(err,'Withdrawal failed.'));}
    finally{setWithdrawing(false);}
  };

  const copyLink=()=>{
    if(!account)return;
    navigator.clipboard.writeText(referralLink).then(()=>{setCopied(true);if(copiedTimerRef.current)clearTimeout(copiedTimerRef.current);copiedTimerRef.current=setTimeout(()=>setCopied(false),2500);});
  };

  /*
   * One shell, outliving the five branches.
   *
   * Signed-out, loading, errored, not-yet-enrolled and enrolled each returned
   * their own root. Three of the five carried no heading at all, so a visitor
   * who was simply not signed in saw one sentence on a blank page. The two that
   * DID carry one repeated `<h1 style={st.heading}>Affiliate Program</h1>`
   * verbatim, which is the duplication this pattern exists to remove: the page
   * says what it is once, and the branch decides only the body.
   */
  const shell = {
    title: 'Affiliate Program',
    icon: Share2,
    width: 'standard' as const,
    subtitle: 'Refer traders and earn recurring commission',
  };

  if(!userId)return(<PageShell {...shell}><p style={{color:'var(--text-dim)'}}>Please log in to view your affiliate dashboard.</p></PageShell>);
  if(loading)return(<PageShell {...shell}><p style={{color:'var(--text-dim)'}}>Loading affiliate data…</p></PageShell>);
  if(apiError)return(<PageShell {...shell}><div style={st.errorBox}><strong>Error:</strong> {apiError}<button onClick={loadData} style={st.retryBtn}>Retry</button></div></PageShell>);

  if(!account)return(
    <PageShell {...shell}>
      <div style={st.enrollCard}>
        <h2 style={{fontSize: 'var(--fs-head)',marginBottom: 'var(--space-12)',color:'var(--text-strong)'}}>Earn by referring traders</h2>
        <p style={{color:'var(--text-dim)',marginBottom: 'var(--space-24)',lineHeight:1.6}}>Share your referral link and earn recurring commissions. Commissions range from <strong style={{color:'var(--text-strong)'}}>10% (Bronze)</strong> to <strong style={{color:'var(--ai-model)'}}>25% (Platinum)</strong>.</p>
        <div style={st.tierGrid}>{Object.entries(LEVEL_RATES).map(([level,rate])=>(<div key={level} style={{...st.tierCard,border:`1px solid ${LEVEL_COLORS[level]}`}}><div style={{color:LEVEL_COLORS[level],fontWeight:700,textTransform:'capitalize',marginBottom: 'var(--space-4)'}}>{level}</div><div style={{fontSize: 'var(--fs-head)',fontWeight:800,color:'var(--text-strong)'}}>{rate}</div><div style={{fontSize: 'var(--fs-body)',color:'var(--text-muted)'}}>commission</div></div>))}</div>
        <button onClick={handleSignup} disabled={signupLoading} style={{...st.primaryBtn,marginTop: 'var(--space-24)',opacity:signupLoading?0.6:1}}>{signupLoading?'Joining…':'Join the affiliate program'}</button>
      </div>
    </PageShell>
  );

  // /register?ref= is the only URL that attributes without relying on the landing
  // page to forward the code. The backend's generate_referral_link now emits the
  // same shape.
  const referralLink=`${window.location.origin}/register?ref=${account.code}`;
  return(
    <PageShell {...shell}>
      <div style={st.pageHeader}>
        <div>
          <div style={{display:'flex',alignItems:'center',gap: 'var(--space-10)'}}>
            <span style={{...st.levelBadge,background:LEVEL_COLORS[account.level]+'22',color:LEVEL_COLORS[account.level],border:`1px solid ${LEVEL_COLORS[account.level]}`}}>{account.level.toUpperCase()}</span>
            <span style={{color:'var(--text-muted)',fontSize: 'var(--fs-body)'}}>{Number.isFinite(account.commission_rate) ? (account.commission_rate*100).toFixed(0) : '—'}% commission · {statusBadge(account.status)}</span>
          </div>
        </div>
        <div style={{display:'flex',gap: 'var(--space-8)',alignItems:'center'}}>
          <button onClick={()=>navigate('/copy-trading')} style={st.refreshBtn}><Repeat size="1em" aria-hidden /> Copy Trading</button>
          <button onClick={()=>navigate('/leaderboard')} aria-label="Global leaderboard" style={st.refreshBtn}><Trophy size="1em" aria-hidden /> Leaderboard</button>
          <button onClick={loadData} style={st.refreshBtn}>↻ Refresh</button>
        </div>
      </div>

      <div style={st.linkCard}>
        <div style={st.linkLabel}>Your referral link</div>
        <div style={st.linkRow}><code style={st.linkCode}>{referralLink}</code><button onClick={copyLink} style={st.copyBtn}>{copied?<><Check size="1em" aria-hidden="true" /> Copied</>:'Copy link'}</button></div>
        <div style={{fontSize: 'var(--fs-body)',color:'var(--text-muted)',marginTop: 'var(--space-8)'}}>Code: <strong style={{color:'var(--text-dim)'}}>{account.code}</strong></div>
      </div>

      <div style={st.tabs}>
        {(['overview','referrals','commissions','leaderboard'] as Tab[]).map(tab=>(
          <button key={tab} onClick={()=>setActiveTab(tab)} style={{...st.tab,...(activeTab===tab?st.tabActive:{})}}>{tab.charAt(0).toUpperCase()+tab.slice(1)}</button>
        ))}
      </div>

      {/* The `?? 0` that used to sit on the withdraw path made an unreadable ledger look like an
          empty one. With the fallback gone, `!metrics` has to be *said* rather than rendered as an
          absent panel: the server answers `metrics_available: false` when the commissions ledger has
          no row, and silence in the middle of an enrolled dashboard reads as "nothing to show". */}
      {activeTab==='overview'&&!metrics&&(
        <div style={st.card}>
          <h3 style={st.cardTitle}>Overview</h3>
          <p style={{color:'var(--text-muted)',fontSize: 'var(--fs-body)'}}>
            Your balance is <strong>not available</strong> — the commissions ledger returned no reading for
            this account. This is not a zero: nothing here says you are owed nothing. Withdrawals are
            closed while the balance cannot be read, because a request cannot be checked against a figure
            the platform does not have.
          </p>
          <button onClick={loadData} style={st.retryBtn}>Retry</button>
        </div>
      )}

      {activeTab==='overview'&&metrics&&(
        <>
          <div style={st.metricsGrid}>
            <MetricCard label="Total referrals" value={String(metrics.total_referrals)}/>
            <MetricCard label="Converted" value={String(metrics.converted_referrals)} sub={`${fmt(metrics.conversion_rate,1)}% rate`}/>
            <MetricCard label="Total earned" value={fmtUSD(metrics.total_commissions)}/>
            {/* A null field says "Not available", not "—" and not "$0.00": an em dash is close
                enough to a zero that a user reads it as one, and this is the number they
                reconcile against. */}
            <MetricCard label="Pending payout" value={metrics.pending_commissions==null||!Number.isFinite(metrics.pending_commissions)?'Not available':fmtUSD(metrics.pending_commissions)} sub={metrics.pending_commissions==null||!Number.isFinite(metrics.pending_commissions)?'The commission ledger did not answer — this is not a zero':'Next payout: 1st of month'}/>
          </div>
          <div style={st.card}>
            <h3 style={st.cardTitle}>Request Commission Withdrawal</h3>
            <p style={{color:'var(--text-muted)',fontSize: 'var(--fs-body)',marginBottom: 'var(--space-12)'}}>Minimum withdrawal: <strong style={{color:'var(--text-dim)'}}>{fmtUSD(MIN_WITHDRAWAL)}</strong></p>
            <div style={{display:'flex',gap: 'var(--space-10)',alignItems:'center'}}>
              <input aria-label="Amount (USD)" type="number" min={MIN_WITHDRAWAL} step="0.01" value={withdrawAmt} onChange={e=>setWithdrawAmt(e.target.value)} placeholder="Amount (USD)" style={st.input}/>
              <button onClick={handleWithdraw} disabled={withdrawing||!withdrawAmt} style={{...st.primaryBtn,opacity:withdrawing||!withdrawAmt?0.6:1}}>{withdrawing?'Processing…':'Withdraw'}</button>
            </div>
            {withdrawMsg&&<div style={{marginTop: 'var(--space-10)',fontSize: 'var(--fs-body)',color:withdrawOk?'var(--gain)':'var(--loss)'}}>{withdrawMsg}</div>}
          </div>
          <div style={st.card}>
            <h3 style={st.cardTitle}>How commissions work</h3>
            <ul style={st.howList}>
              <li>Share your referral link — anyone who signs up through it is tracked for 30 days.</li>
              <li>When a referral subscribes to any paid plan, you earn a commission on their monthly fee.</li>
              <li>Commissions are paid out on the 1st of each month via your registered payment method.</li>
              <li>Reach higher tiers: Silver (5+ conversions), Gold (15+), Platinum (30+).</li>
            </ul>
          </div>
        </>
      )}

      {activeTab==='referrals'&&(
        <div style={st.card}>
          <h3 style={st.cardTitle}>Referral history</h3>
          {subErrors.referrals&&<div style={st.subError}>{subErrors.referrals}</div>}
          {referrals.length===0&&!subErrors.referrals?(<p style={{color:'var(--text-muted)',fontSize: 'var(--fs-body)'}}>No referrals yet. Share your link to get started.</p>):(
            <table style={st.table}><thead><tr><th style={st.th}>User ID</th><th style={st.th}>Status</th><th style={st.th}>Referred</th><th style={st.th}>Converted</th><th style={st.th}>Commission</th></tr></thead>
            <tbody>{referrals.map(r=>(<tr key={r.referral_id} style={st.tr}><td style={{...st.td,fontFamily:'monospace',fontSize: 'var(--fs-body)'}}>{r.referred_user_id}</td><td style={st.td}>{statusBadge(r.status)}</td><td style={st.td}>{new Date(r.created_at).toLocaleDateString()}</td><td style={st.td}>{r.converted_at?new Date(r.converted_at).toLocaleDateString():'—'}</td><td style={st.td}>{r.commission_amount!=null?fmtUSD(r.commission_amount):'—'}</td></tr>))}</tbody></table>
          )}
        </div>
      )}

      {activeTab==='commissions'&&(
        <div style={st.card}>
          <h3 style={st.cardTitle}>Commission history ({commissions.length})</h3>
          {subErrors.commissions&&<div style={st.subError}>{subErrors.commissions}</div>}
          {commissions.length===0&&!subErrors.commissions?(<p style={{color:'var(--text-muted)',fontSize: 'var(--fs-body)'}}>No commissions yet.</p>):(
            <table style={st.table}><thead><tr><th style={st.th}>Period</th><th style={st.th}>Amount</th><th style={st.th}>Status</th><th style={st.th}>Paid At</th></tr></thead>
            <tbody>{commissions.map(c=>(<tr key={c.commission_id} style={st.tr}><td style={st.td}>{c.period}</td><td style={{...st.td,color:'var(--gain)',fontWeight:600}}>{fmtUSD(c.amount)}</td><td style={st.td}>{statusBadge(c.status)}</td><td style={st.td}>{c.paid_at?new Date(c.paid_at).toLocaleDateString():'—'}</td></tr>))}</tbody></table>
          )}
        </div>
      )}

      {activeTab==='leaderboard'&&(
        <div style={st.card}>
          <div style={{display:'flex',justifyContent:'space-between',alignItems:'center',marginBottom: 'var(--space-16)'}}>
            <h3 style={{...st.cardTitle,marginBottom:0}}>Top affiliates</h3>
            <button onClick={()=>navigate('/leaderboard')} style={{background:'color-mix(in srgb, var(--link) 10%, var(--surface))',border:'1px solid rgb(var(--link-rgb) / 0.3)',borderRadius:6,color:'var(--link)',fontSize: 'var(--fs-body)',fontWeight:600,padding:'4px 12px',cursor:'pointer'}}>View full leaderboard →</button>
          </div>
          {subErrors.leaderboard&&<div style={st.subError}>{subErrors.leaderboard}</div>}
          {!subErrors.leaderboard&&(
            <table style={st.table}><thead><tr><th style={st.th}>#</th><th style={st.th}>Code</th><th style={st.th}>Level</th><th style={st.th}>Conversions</th><th style={st.th}>Earned</th></tr></thead>
            <tbody>{leaderboard.map(e=>(<tr key={e.affiliate_id} style={{...st.tr,background:e.affiliate_id===account.affiliate_id?'var(--accent-soft)':undefined}}><td style={st.td}><RankBadge rank={e.rank} /></td><td style={{...st.td,fontFamily:'monospace',color:'var(--text)'}}>{e.code}</td><td style={{...st.td,color:LEVEL_COLORS[e.level]??'var(--text-dim)',textTransform:'capitalize'}}>{e.level}</td><td style={st.td}>{e.converted_referrals}</td><td style={{...st.td,color:'var(--gain)'}}>{fmtUSD(e.total_commissions)}</td></tr>))}</tbody></table>
          )}
        </div>
      )}
    </PageShell>
  );
};

const st:Record<string,React.CSSProperties>={
  page:{maxWidth:900,margin:'0 auto',padding:'32px 16px',fontFamily:'system-ui,-apple-system,sans-serif',color:'var(--text-strong)',background:'var(--surface)',minHeight:'100vh'},
  pageHeader:{display:'flex',justifyContent:'space-between',alignItems:'flex-start',marginBottom: 'var(--space-28)'},
  heading:{fontSize: 'var(--fs-hero)',fontWeight:700,marginBottom: 'var(--space-6)',color:'var(--text-strong)'},
  levelBadge:{fontSize: 'var(--fs-label)',fontWeight:700,padding:'2px 10px',borderRadius:20,letterSpacing:1},
  refreshBtn:{background:'transparent',border:'1px solid var(--border-strong)',borderRadius:6,color:'var(--text-dim)',cursor:'pointer',fontSize: 'var(--fs-body)',padding:'6px 12px'},
  enrollCard:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:12,padding:'32px 28px',maxWidth:600},
  tierGrid:{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(140px,1fr))',gap: 'var(--space-12)'},
  tierCard:{background:'var(--surface)',borderRadius:8,padding:'14px 10px',textAlign:'center'},
  primaryBtn:{padding:'10px 24px',background:'var(--link)',color:'var(--accent-ink)',border:'none',borderRadius:8,fontSize: 'var(--fs-body)',fontWeight:600,cursor:'pointer'},
  linkCard:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:10,padding:'16px 20px',marginBottom: 'var(--space-24)'},
  linkLabel:{fontSize: 'var(--fs-body)',color:'var(--text-muted)',marginBottom: 'var(--space-8)',textTransform:'uppercase',letterSpacing:0.5},
  linkRow:{display:'flex',alignItems:'center',gap: 'var(--space-12)'},
  linkCode:{flex:1,background:'var(--surface)',border:'1px solid var(--border-strong)',borderRadius:6,padding:'8px 12px',fontSize: 'var(--fs-body)',color:'var(--focus)',wordBreak:'break-all'},
  copyBtn:{padding:'8px 16px',background:'var(--link)',color:'var(--accent-ink)',border:'none',borderRadius:6,fontSize: 'var(--fs-body)',cursor:'pointer',whiteSpace:'nowrap'},
  tabs:{display:'flex',gap: 'var(--space-4)',marginBottom: 'var(--space-20)',borderBottom:'1px solid var(--border)'},
  tab:{padding:'10px 20px',background:'transparent',border:'none',color:'var(--text-muted)',fontSize: 'var(--fs-body)',cursor:'pointer',borderBottom:'2px solid transparent',fontWeight:500},
  tabActive:{color:'var(--link)',borderBottom:'2px solid var(--info)'},
  metricsGrid:{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(180px,1fr))',gap: 'var(--space-12)',marginBottom: 'var(--space-20)'},
  metricCard:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:10,padding:'16px 18px'},
  metricValue:{fontSize: 'var(--fs-hero)',fontWeight:700,color:'var(--text-strong)',marginBottom: 'var(--space-4)'},
  metricLabel:{fontSize: 'var(--fs-body)',color:'var(--text-muted)',textTransform:'uppercase',letterSpacing:0.5},
  metricSub:{fontSize: 'var(--fs-body)',color:'var(--gain)',marginTop: 'var(--space-4)'},
  card:{background:'var(--raised)',border:'1px solid var(--border-strong)',borderRadius:10,padding:'20px 24px',marginBottom: 'var(--space-16)'},
  cardTitle:{fontSize: 'var(--fs-value)',fontWeight:600,color:'var(--text)',marginBottom: 'var(--space-16)',marginTop:0},
  input:{background:'var(--surface)',border:'1px solid var(--border-strong)',borderRadius:8,color:'var(--text-strong)',padding:'9px 12px',fontSize: 'var(--fs-body)',width:180,outline:'none'},
  subError:{background:'color-mix(in srgb, var(--loss) 10%, var(--surface))',border:'1px solid var(--loss)',borderRadius:6,padding:'8px 12px',fontSize: 'var(--fs-body)',color:'var(--loss)',marginBottom: 'var(--space-12)'},
  errorBox:{background:'var(--raised)',border:'1px solid var(--loss)',borderRadius:10,padding:'20px 24px',color:'var(--loss)'},
  retryBtn:{marginLeft: 'var(--space-16)',background:'transparent',border:'1px solid var(--loss)',color:'var(--loss)',borderRadius:6,padding:'4px 12px',cursor:'pointer'},
  howList:{color:'var(--text-dim)',fontSize: 'var(--fs-body)',lineHeight:2,paddingLeft: 'var(--space-20)',margin:0},
  table:{width:'100%',borderCollapse:'collapse'},
  th:{textAlign:'left',fontSize: 'var(--fs-body)',color:'var(--text-muted)',textTransform:'uppercase',letterSpacing:0.5,padding:'8px 12px',borderBottom:'1px solid var(--border-strong)'},
  tr:{borderBottom:'1px solid var(--border)'},
  td:{padding:'10px 12px',fontSize: 'var(--fs-body)',color:'var(--text-dim)'},
  badge:{fontSize: 'var(--fs-label)',fontWeight:600,padding:'2px 8px',borderRadius:20,textTransform:'capitalize'},
};

export default Affiliate;
