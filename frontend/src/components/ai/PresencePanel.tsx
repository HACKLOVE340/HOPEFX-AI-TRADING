/**
 * components/ai/PresencePanel.tsx — the AI presence, inside the AI Core page.
 *
 * Phase 1 of the AI Hub specification (§4, §5, §7, §17, §27).
 *
 * ## Why it lives here and not on a route of its own
 *
 * The first attempt at this built a separate `/hub` page, which was wrong: it
 * produced a second AI screen beside the AI screen. §4 asks for the AI Hub to
 * be the primary interface, with AI Core providing its backend capabilities.
 * Since 2026-10-18 the Hub is the Super Admin's alone (AI_HUB_DECISIONS D5), so
 * the presence is gated where it renders, not only where it is linked.
 * So the Hub presence is hosted as a tab on the existing AI Core route, and it
 * is the tab that opens first — every other tab
 * (Workbench, Overview, Model chain, Spend, Calls, Governance) is exactly where
 * it was.
 *
 * ## Everything shown is derived, nothing is decorative
 *
 * State comes from `hub/presence.ts`, a pure function of the WebSocket status,
 * the stale-feed watchdog, live job counts and provider reachability. §22 forbids
 * fake live values, and this page's own predecessor — `HologramPanel`, whose
 * comment admits it "narrated an analysis that never happened" — is why that
 * rule is written down.
 */

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { PresenceLayout } from '../../lib/presenceLayout';

import { PresenceStage } from '../../hub/PresenceStage';
import type { PlaneFacts } from '../../hub/presence/panelField';
import { channelLevels, derivePresence, type PresenceAlert, type PresenceChannels, type PresenceInputs } from '../../hub/presence';
import { ConversationTurn, type TranscriptLine } from '../../hub/conversation';
import { Workspace, type Surface } from '../../hub/workspace';
import { readIntent } from '../../hub/intent';
import { LAYOUTS, readLayout, suggestLayout, type LayoutName } from '../../hub/layout';
import { SnapshotStore, capacityFor, readHistoryIntent } from '../../hub/history';
import { spokenFocus } from '../../hub/reference';
import { warRoomSurfaces } from '../../hub/warRoom';
import { surfaceData } from '../../hub/surfaceData';
import { resolveReference } from '../../hub/resolveReference';
import type { SceneGraph } from '../../hub/sceneGraph';
import { asksForSummary, summarise } from '../../hub/summary';
import { LayerStack, readNavigation, readZoom, type Layer, type Position } from '../../hub/spatial';
import { resolveMode, readMode, type ModeId } from '../../hub/modes';
import {
  minimiseProjections, readProjection, representationFor, repositionProjections,
  singleProjection, splitProjection, type Projection,
} from '../../hub/projection';
import { useViewportWidth } from '../../hub/useViewportWidth';
import { useStore, selectAiJobs, selectKillSwitch } from '../../store';
import { useVoice } from '../../hooks/useVoice';
import { useListeningGate } from '../../hub/useListeningGate';
import { persistSession, recallSession } from '../../hub/workspaceStore';
import { useChatStream } from '../chat/core/useChatStream';
import { markFocusedReviewableSurface } from '../../hub/reviewTracking';
import { readPresentationForm, writePresentationForm, type PresentationForm } from '../../hub/presentationForm';
import { useVadBargeIn } from '../../hub/vad';
import { TurnExportButton } from '../../hub/TurnExportButton';

export interface PresencePanelProps {
  /** From the page's existing summary query — no second request for it. */
  providersReachable?: number;
  /**
   * Risk headroom 0–1 from the page's measured constraints, or null/absent when
   * unmeasured. The presence never assumes full headroom.
   */
  riskHeadroom?: number | null;
  /**
   * How many tasks the job pool is running, from the runner's own snapshot.
   *
   * Null or absent means the pool was not observed. The Agents panel then says
   * so instead of drawing `0 running`, which would be an idle pool the plane
   * never measured — the same rule `riskHeadroom` above follows.
   */
  activeAgents?: number | null;
  /**
   * The symbol the feed has actually quoted, not the one the plane asked for.
   * Null means no subscription has produced a quote yet, and the Market panel
   * says that rather than showing a ticker nobody observed.
   */
  marketSymbol?: string | null;
  /**
   * The data layer's verdict on the feed (`market.value.freshness` on
   * `/api/ai-core/presence`), or null when the endpoint could not be read.
   *
   * `feedStale` below is this client's watchdog and needs a tick to compare
   * against; a process that has never received one reads as fresh while the
   * server reports an outage. Anything but `healthy` marks the plane stale, the
   * same rule `hub/presenceSources.ts` already applies to the same field.
   */
  feedFreshness?: string | null;
  /**
   * Whether those inputs have actually arrived.
   *
   * The greeting waits for this. Without it the panel greeted at mount with
   * "Nothing needs you", the summary then landed reporting no reachable vendor,
   * and the caption changed to "I cannot answer" while the transcript still
   * held the earlier line — the AI on record saying something that had stopped
   * being true. Found in the browser; `presence_greeting_is_true.test.tsx` is
   * the test that would have found it first.
   */
  ready?: boolean;
  /** Leave the immersive stage and go back to the page's tabs. */
  onExit?: () => void;
  /** Open a workspace path from the picture's panels. */
  onOpenPath?: (path: string) => void;
  /**
   * Which idle composition the plane wears. Default `stage` — the approved
   * artwork, the owner's face of the presence (ADR 0045). `command_center`,
   * the ambient panel field, is kept reachable for callers and tests that
   * consume the field, but it is not the default face: it held that seat for
   * three days and was reversed.
   */
  composition?: 'stage' | 'command_center';
  /** The operator's layout choice; with `onLayoutChange` the stage shows the switch. */
  presenceLayout?: PresenceLayout;
  onLayoutChange?: (layout: PresenceLayout) => void;
  /** The operator's monthly AI spend ceiling, from the server. Null when not loaded. */
  aiBudget?: AiBudgetReading | null;
}

/** The operator's AI budget as the server measured it. */
export interface AiBudgetReading {
  headroomUsd: number;
  ceilingUsd: number;
}

/** Budget exhaustion is an alert. Measured headroom of zero or less means calls are refused. */
export function budgetAlert(budget: AiBudgetReading | null | undefined): PresenceAlert | null {
  if (!budget || !Number.isFinite(budget.headroomUsd) || budget.headroomUsd > 0) return null;
  return {
    severity: 'high',
    text: 'This month\'s AI budget is spent. AI calls are refused until it resets.',
  };
}

export const PresencePanel: React.FC<PresencePanelProps> = ({
  providersReachable,
  ready = true,
  onExit,
  riskHeadroom,
  activeAgents = null,
  marketSymbol = null,
  feedFreshness = null,
  onOpenPath,
  aiBudget,
  composition = 'stage',
  presenceLayout,
  onLayoutChange,
}) => {
  const wsStatus = useStore((s) => s.wsStatus);
  /**
   * The one signal that must reach the presence.
   *
   * `alert` was hard-coded to null here with a note deferring it to Phase 4,
   * which made `alerting` unreachable in the running app — and with it the
   * emergency mode promotion, the alert tone and the interrupting reason. A
   * control that cannot fire is not a control (F176), and this one guards the
   * kill switch.
   *
   * Read through `selectKillSwitch`, the single source the S2-01 audit
   * established, rather than from `riskSnapshot` directly: that selector is a
   * deliberate OR across two sources so a safety indicator can over-report but
   * never under-report.
   */
  const killSwitch = useStore(selectKillSwitch);
  const feedStale = useStore((s) => s.feedStale);
  const lastDataAt = useStore((s) => s.lastDataAt);

  /**
   * How old the last update is, ticked only while the feed is stale.
   *
   * `PlaneFacts.feedAgeSeconds` was never supplied either, so a stale panel said
   * *"the time of the last update was not recorded"* while the store was holding
   * that timestamp all along. `humanAge` then reports it in the operator's units.
   * The interval exists only in the state that reads it — a live plane does not
   * re-render once a second to show a number it does not display.
   */
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    if (!feedStale) return undefined;
    setNowMs(Date.now());
    const timer = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [feedStale]);

  const feedAgeSeconds = useMemo(
    () => (feedStale && lastDataAt != null ? Math.max(0, Math.round((nowMs - lastDataAt) / 1000)) : undefined),
    [feedStale, lastDataAt, nowMs],
  );
  const jobs = useStore(selectAiJobs);
  const voice = useVoice('en-US', { filteredInput: true, surface: 'presence' });
  // VAD barge-in, OFF unless 'hopefx.presence.vad' is set to 'on'; push-to-talk stays the default.
  useVadBargeIn(voice.speaking);
  // Gate B item e: when the recogniser last heard words this turn. Only a
  // changed, non-empty recogniser transcript moves it; nothing else does.
  const [lastHeardAt, setLastHeardAt] = useState<number | null>(null);
  useEffect(() => {
    if (!voice.listening) {
      setLastHeardAt(null);
      return;
    }
    if (voice.transcript.trim()) setLastHeardAt(performance.now());
  }, [voice.listening, voice.transcript]);

  const [muted, setMuted] = useState(false);
  const [transcript, setTranscript] = useState<readonly TranscriptLine[]>([]);
  const [presentationForm, setPresentationForm] = useState<PresentationForm>(readPresentationForm);

  const onPresentationForm = useCallback((next: PresentationForm) => {
    setPresentationForm(next);
    writePresentationForm(next);
    turnRef.current?.say(next === 'human' ? 'I will explain this in plain language, keeping the same evidence.' : next === 'neutral' ? 'Text-first explanation selected. I will keep the evidence visible.' : 'Evidence-first operator selected.');
    if (turnRef.current) setTranscript([...turnRef.current.transcript]);
  }, []);

  const jobCounts = useMemo(() => {
    const all = Object.values(jobs);
    return {
      running: all.filter((j) => j.state === 'running').length,
      queued: all.filter((j) => j.state === 'queued').length,
    };
  }, [jobs]);

  const inputs: PresenceInputs = {
    wsStatus,
    feedStale,
    micOpen: voice.listening,
    speaking: voice.speaking,
    // The one measured feed state, the same one the market card shows, so the
    // sentence cannot say "live" beside a STALE card (iPad report 2026-12-01).
    // Null when AI Core has not read it: the sentence then says "not measured".
    feedFreshness,
    jobsRunning: jobCounts.running,
    jobsQueued: jobCounts.queued,
    // Measured by the hosting page from the same constraints as the risk bar.
    // `null` when none can be measured: the presence draws no ring rather than a
    // full one.
    riskHeadroom: riskHeadroom ?? null,
    alert: killSwitch
      ? {
          severity: 'critical' as const,
          text: 'The kill switch is tripped. Trading is halted until it is cleared.',
        }
      : budgetAlert(aiBudget),
    providersReachable: providersReachable ?? null,
  };

  const presence = derivePresence(inputs);
  // ADR 0049: the same inputs, read per-panel, drive the picture's light.
  // Recomputed per render on purpose: `inputs` is rebuilt each render anyway,
  // and this is a five-key object of comparisons.
  const channels: PresenceChannels = channelLevels(inputs);

  // `useVoice.speak` reports completion through its `speaking` flag rather than
  // a callback, so the signal is bridged here. Adapting at the boundary is what
  // keeps `ConversationTurn` testable without a browser.
  const pendingDone = useRef<(() => void) | null>(null);
  useEffect(() => {
    if (!voice.speaking && pendingDone.current) {
      const done = pendingDone.current;
      pendingDone.current = null;
      done();
    }
  }, [voice.speaking]);

  // The microphone goes through the listening gate (hub/listening.ts). Its
  // adapter reads the latest voice functions through a ref, so the gate never
  // holds a stale closure; the gate itself closes the microphone when the tab
  // hides or the window loses focus.
  const micFns = useRef({ start: () => {}, stop: () => {} });
  const gate = useListeningGate({ start: () => micFns.current.start(), stop: () => micFns.current.stop() });

  const turnRef = useRef<ConversationTurn | null>(null);
  if (turnRef.current === null) {
    turnRef.current = new ConversationTurn(
      {
        speak: (text, done) => {
          pendingDone.current = done;
          voice.speak(text);
        },
        cancel: () => {
          pendingDone.current = null;
          voice.cancelSpeak();
        },
      },
      { start: () => gate.press(), stop: () => gate.release() },
      { muted },
    );
  }
  const turn = turnRef.current;

  // A microphone still capturing after the tab changes is a privacy problem,
  // not an untidiness one.
  useEffect(() => () => turn.dispose(), [turn]);

  // Greet once. Browsers refuse synthesis until the page has been interacted
  // with, so the caption appears immediately and the first click gives it a
  // voice — a real constraint, surfaced rather than hidden.
  const greeted = useRef(false);
  useEffect(() => {
    // Not until the inputs are real.
    if (greeted.current || !ready) return;
    greeted.current = true;
    turn.say(presence.reason);
    setTranscript([...turn.transcript]);
  }, [presence.reason, turn, ready]);

  const onTalk = useCallback(() => {
    if (voice.listening) voice.stopListening();
    else turn.userStartedSpeaking();
    setTranscript([...turn.transcript]);
  }, [turn, voice]);

  // A stop that arrives without a delivered phrase — Talk clicked on silence,
  // or the recognizer errored — must still end the turn: the voice hook
  // promotes a final only when something was heard, `gate.press()` no-ops
  // while held, and a turn left listening would make the next Talk click a
  // no-op that never reopens the microphone. A phrase that was heard reaches
  // `onCommand` from inside the recognition handlers, before React commits
  // the listening flip this effect reads, so nothing already committed is
  // dropped here; what this ends is a turn that was never given anything.
  const wasListening = useRef(false);
  useEffect(() => {
    const before = wasListening.current;
    wasListening.current = voice.listening;
    if (before && !voice.listening && turn.state === 'listening') {
      turn.userStoppedSpeaking('');
      setTranscript([...turn.transcript]);
    }
  }, [voice.listening, turn]);

  // The head shares the Assistant's authenticated gateway through the shared
  // chat core (useChatStream, plan Task 1.5) and keeps its own history.
  // Local plane commands never spend a model call; an ordinary question does.
  // Stop/unmount cancels the request, and a stopped answer is never spoken.
  const chat = useChatStream({ profile: 'user', conversationId: 'presence', withNotices: false });
  const spokenAnswers = useRef(new Set<string>());

  const onStop = useCallback(() => {
    chat.stop();
    turn.dispose();
    setTranscript([...turn.transcript]);
  }, [turn, chat]);

  const answerQuestion = useCallback(async (phrase: string) => {
    if (chat.sending || !chat.send(phrase)) {
      turn.say('I am still answering the previous question. Stop it before asking another.');
      setTranscript([...turn.transcript]);
    }
  }, [turn, chat]);

  // Speak each finished answer once, with where it came from.
  useEffect(() => {
    const last = chat.turns[chat.turns.length - 1];
    if (!last || last.role !== 'assistant' || last.streaming || spokenAnswers.current.has(last.id)) return;
    spokenAnswers.current.add(last.id);
    if (last.notice === 'Generation stopped by you.') return;
    if (last.failed) {
      const status = last.failureStatus;
      turn.say(status === 401
        ? 'Your session has expired. Sign in again to ask the assistant.'
        : status === 403
          ? 'Your account does not have permission to use the assistant.'
        : status === 429
          ? 'The AI usage limit has been reached. Try again later.'
          : 'The assistant could not answer. Check the AI Core model status and try again.');
      setTranscript([...turn.transcript]);
      return;
    }
    const answer = last.content.trim();
    const provenance = last.offline
      ? 'No model answered; this is the platform reference.'
      : last.servedBy
        ? `Answered by ${last.servedBy.replace(' · ', ' ')}.`
        : 'The answering model was not identified.';
    // The offline answer already ends with its own honest caveat, and the
    // workspace chat renders the fix-it notice separately — joining the notice
    // here said every word twice (the 2026-11-06 screenshot).
    turn.say([answer || 'The assistant returned no answer.', provenance].filter(Boolean).join(' '));
    setTranscript([...turn.transcript]);
  }, [chat.turns, turn]);

  // The plane. One engine for the life of the panel — rebuilding it would wipe
  // whatever the operator had summoned on every render.
  const workspaceRef = useRef<Workspace | null>(null);
  if (workspaceRef.current === null) workspaceRef.current = new Workspace();
  const workspace = workspaceRef.current;

  const [surfaces, setSurfaces] = useState<readonly Surface[]>([]);
  const [focusedId, setFocusedId] = useState<string | null>(null);

  // §19 review cadence is about what the OPERATOR actually opened, not what
  // the AI mentioned. Only an exact declared surface key is reportable; panel
  // labels/meaning are free text and must never be guessed into a review id.
  const lastReportedReviewRef = useRef<string | null>(null);
  useEffect(() => {
    if (focusedId === null) {
      lastReportedReviewRef.current = null;
      return;
    }
    if (lastReportedReviewRef.current === focusedId) return;
    const surface = surfaces.find((candidate) => candidate.id === focusedId);
    if (!surface) return;
    lastReportedReviewRef.current = focusedId;
    void markFocusedReviewableSurface(surface);
  }, [focusedId, surfaces]);

  /**
   * The layout the operator NAMED, or null for "you decide".
   *
   * Kept as two states rather than one so that asking for a war room stays a
   * war room after the next surface opens. If the named choice were folded into
   * a single resolved value, every command would re-derive it from the object
   * count and quietly overrule what was asked for — the plane rearranging
   * itself under someone who told it not to.
   */
  const [namedLayout, setNamedLayout] = useState<LayoutName | null>(null);

  /**
   * §6 presentation mode. A preference — unless something is wrong.
   *
   * `resolveMode` promotes emergency whenever the presence is alerting, so a
   * kill switch that trips during an executive briefing is not kept quiet by
   * the briefing's calm register. Selecting a mode is a preference; an alert is
   * a fact.
   */
  const [chosenMode, setChosenMode] = useState<ModeId | null>(null);
  const mode = resolveMode(chosenMode, presence.state);

  // The mode's layout is a default, not an override: naming a layout out loud
  // has to win over the one the mode came with, or "compare these" stops
  // working the moment somebody is in mission control.
  const layout = namedLayout ?? mode.layout ?? suggestLayout(surfaces, focusedId);

  /**
   * §9 layer navigation. One stack for the life of the panel, mirrored into
   * state so React re-renders — the class is the source of truth and the array
   * is a copy of it, never the other way round.
   */
  const layersRef = useRef<LayerStack | null>(null);
  if (layersRef.current === null) layersRef.current = new LayerStack('Plane');
  const layers = layersRef.current;
  const [trail, setTrail] = useState<readonly Layer[]>(() => [...layers.trail]);

  /** §7 multiple projections: where the presence is and how many of it. */
  const [projections, setProjections] = useState<Projection[]>(singleProjection);

  /** Measured positions of the panels, reported up by the stage (§9). */
  const [positions, setPositions] = useState<Record<string, Position>>({});
  /**
   * The measured scene (§9), reported by the stage from the same pass.
   *
   * A ref, not state: it changes on every layout frame and nothing renders
   * from it — only the command path reads it, and re-rendering the whole plane
   * because a rectangle moved two pixels would be a frame budget spent on
   * nothing.
   */
  const sceneRef = useRef<SceneGraph | null>(null);
  const onScene = useCallback((next: SceneGraph) => {
    sceneRef.current = next;
  }, []);

  const onPositions = useCallback((next: Record<string, Position>) => {
    setPositions((prev) => {
      // Replacing an identical map on every animation frame would re-render the
      // whole plane forever.
      const keys = Object.keys(next);
      if (keys.length === Object.keys(prev).length &&
          keys.every((k) => prev[k]?.phrase === next[k]?.phrase)) {
        return prev;
      }
      return next;
    });
  }, []);

  // History (§8: "bring back yesterday's workspace"). One store for the life of
  // the panel; it reads and writes localStorage and fails soft when that is
  // unavailable, which is every server render and Safari's private mode.
  const historyRef = useRef<SnapshotStore | null>(null);
  if (historyRef.current === null) historyRef.current = new SnapshotStore();
  const history = historyRef.current;

  /**
   * §8's "subject to device capacity", and the degrade-rather-than-fail half.
   *
   * Applied on every width change rather than only at mount: rotating a phone
   * to portrait with twelve surfaces open must reduce them now, not leave a
   * twelve-screen scroll standing until somebody asks for a thirteenth.
   */
  const viewportWidth = useViewportWidth();
  useEffect(() => {
    // The smaller of the two ceilings. A mode asking for twenty surfaces does
    // not get them on a phone, and a phone does not get four when the operator
    // asked for minimal focus.
    workspace.setCapacity(Math.min(mode.density, capacityFor(viewportWidth)));
    setSurfaces([...workspace.surfaces]);
    setFocusedId(workspace.focused);
  }, [viewportWidth, workspace, mode.density]);

  /**
   * Keep an automatic snapshot of the plane, at most once a minute.
   *
   * Without this, "bring back yesterday's workspace" only ever finds
   * arrangements somebody thought to name, which is almost none of them — the
   * command would work perfectly and answer "there is nothing from yesterday"
   * forever.
   */
  const lastAuto = useRef(0);
  useEffect(() => {
    if (surfaces.length === 0) return;
    const now = Date.now();
    if (now - lastAuto.current < 60_000) return;
    lastAuto.current = now;
    history.save(workspace.snapshot(), { auto: true, layout: namedLayout });
  }, [surfaces, history, workspace, namedLayout]);

  const syncWorkspace = useCallback(() => {
    const next = [...workspace.surfaces];
    setSurfaces(next);
    setFocusedId(workspace.focused);
    // The arrangement survives a reload (hub/workspaceStore.ts). Plain data
    // only: the content is re-resolved from each surface's key on return.
    persistSession({
      surfaces: next.map((s) => ({ id: s.id, kind: s.kind, intent: s.meaning, priority: s.priority, span: s.span, key: s.key })),
      focus: workspace.focused,
      layout: namedLayout ?? 'auto',
    });
    // A breadcrumb pointing at a surface that was closed navigates nowhere,
    // which is worse than no breadcrumb.
    layers.prune(new Set(next.map((s) => s.id)));
    setTrail([...layers.trail]);
  }, [workspace, layers, namedLayout]);

  // Restore once, on the first render. A refusal or a dropped surface is said
  // in the conversation, not left out: an arrangement that comes back one panel
  // short without a word looks like the operator's work was lost.
  const restoredOnce = useRef(false);
  useEffect(() => {
    if (restoredOnce.current) return;
    restoredOnce.current = true;
    const recalled = recallSession();
    if (recalled === null) return;
    let note = '';
    if (!recalled.ok || !recalled.session) {
      note = `I could not restore the saved workspace: ${recalled.reason}.`;
    } else {
      const idMap = new Map<string, string>();
      const dropped = [...recalled.dropped];
      for (const stored of recalled.session.surfaces) {
        try {
          idMap.set(stored.id, workspace.open({ kind: stored.kind, intent: stored.intent, priority: stored.priority, key: stored.key }));
        } catch {
          dropped.push({ id: stored.id, reason: 'it could not be reopened' });
        }
      }
      const focusId = recalled.session.focus ? idMap.get(recalled.session.focus) : undefined;
      if (focusId) workspace.focus(focusId);
      // Only a layout this build still knows is restored. An unknown name is
      // left out rather than applied as a guess.
      const savedLayout = recalled.session.layout;
      if (savedLayout !== 'auto' && (LAYOUTS as readonly string[]).includes(savedLayout)) {
        setNamedLayout(savedLayout as LayoutName);
      }
      syncWorkspace();
      if (dropped.length > 0) {
        note = `I restored ${idMap.size} of ${recalled.session.surfaces.length} saved surfaces. Not restored: ${dropped.map((d) => `${d.id} (${d.reason})`).join('; ')}.`;
      }
    }
    if (note) {
      turn.say(note);
      setTranscript([...turn.transcript]);
    }
  }, [workspace, syncWorkspace, turn]);

  /**
   * What happens when someone asks for something.
   *
   * The local reader handles the obvious commands instantly and for free. What
   * it does not recognise is answered by the AI in words rather than silently
   * dropped — a workspace that ignores a sentence it cannot parse teaches
   * people to stop talking to it.
   */
  /**
   * Restore, save or list an arrangement. Returns true when it handled the
   * phrase, so the ordinary surface commands are not also run against it.
   *
   * Checked BEFORE `readIntent`, because "bring back yesterday's workspace"
   * names no subject and would otherwise fall through as unhandled — the
   * specification's own example, answered with a refusal.
   */
  const onHistory = useCallback(
    (phrase: string): boolean => {
      const intent = readHistoryIntent(phrase);
      if (!intent) return false;

      const restore = (snapshot: ReturnType<SnapshotStore['latest']>, missing: string) => {
        if (!snapshot) {
          // Not "here is something else". An operator who cannot tell that the
          // plane they got is not the plane they asked for is worse off than
          // one who was told there is nothing.
          turn.say(missing);
          return;
        }
        const { restored, skipped } = workspace.restore(snapshot.surfaces);
        setNamedLayout(snapshot.layout);
        syncWorkspace();
        turn.say(
          skipped.length > 0
            ? `Restored ${snapshot.name} — ${restored} of ${restored + skipped.length} surfaces. ` +
                `${skipped.length} could not be rebuilt: this version no longer draws ${skipped.join(', ')}.`
            : `Restored ${snapshot.name}, ${restored} ${restored === 1 ? 'surface' : 'surfaces'}.`,
        );
      };

      switch (intent.kind) {
        case 'restore_yesterday':
          restore(history.yesterday(), 'There is no workspace saved from yesterday.');
          break;
        case 'restore_previous':
          restore(history.previous(), 'There is no earlier workspace saved.');
          break;
        case 'restore_named':
          restore(history.byName(intent.name), `I have no workspace called \u201c${intent.name}\u201d.`);
          break;
        case 'save': {
          const saved = history.save(workspace.snapshot(), { name: intent.name, layout: namedLayout });
          turn.say(
            saved
              ? `Saved as \u201c${saved.name}\u201d.`
              : workspace.snapshot().length === 0
                ? 'There is nothing on the plane to save.'
                : 'I could not keep that — this browser is refusing to store it.',
          );
          break;
        }
        case 'list': {
          const all = history.list();
          turn.say(
            all.length === 0
              ? 'No workspaces are saved yet.'
              : `${all.length} saved: ${all.slice(0, 6).map((s) => s.name).join(', ')}.`,
          );
          break;
        }
      }
      setTranscript([...turn.transcript]);
      return true;
    },
    [history, turn, workspace, syncWorkspace, namedLayout],
  );

  const onCommand = useCallback(
    (phrase: string) => {
      turn.userStoppedSpeaking(phrase);
      if (onHistory(phrase)) return;

      // §10: "summarise across surfaces and name relationships." Checked before
      // the surface reader for the same reason history is — "what am I looking
      // at" names no subject and would otherwise open nothing and be refused.
      if (asksForSummary(phrase)) {
        const summary = summarise(surfaces);
        // §9 coordinate awareness, used where it is worth something: naming
        // where a panel is only when that was actually measured. A panel with
        // no measured rect is named without a position rather than guessed at.
        const placed = surfaces
          .map((s) => {
            const where = positions[s.id];
            return where ? `${s.meaning} is in ${where.phrase}` : null;
          })
          .filter((line): line is string => line !== null)
          .slice(0, 3);
        const text = summary.text
          ? [summary.text, ...(placed.length > 0 ? [`${placed.join('; ')}.`] : [])].join(' ')
          : '';
        turn.say(text || 'The plane is empty — there is nothing to summarise yet.');
        setTranscript([...turn.transcript]);
        return;
      }

      // §7: minimise, move, split or merge the presence itself.
      const projectionIntent = readProjection(phrase);
      if (projectionIntent) {
        switch (projectionIntent.kind) {
          case 'minimise':
            setProjections((current) => minimiseProjections(current, true));
            turn.say('Out of the way.');
            break;
          case 'restore':
            setProjections((current) => minimiseProjections(current, false));
            turn.say('Back.');
            break;
          case 'split': {
            const split = splitProjection(workspace.surfaces);
            setProjections(split);
            turn.say(
              split.length > 1
                ? `Split into ${split.length}, one for each of the first ${split.length}.`
                : 'There is only one thing on the plane to attend to, so I have stayed as one.',
            );
            break;
          }
          case 'merge':
            setProjections(singleProjection());
            turn.say('One of me again.');
            break;
          case 'move':
            setProjections((current) => repositionProjections(current, projectionIntent.anchor));
            turn.say(`Moved to the ${projectionIntent.anchor.replace('_', ' ')}.`);
            break;
        }
        setTranscript([...turn.transcript]);
        return;
      }

      // §6: change the register the AI is speaking in, and what it puts up.
      const namedMode = readMode(phrase);
      if (namedMode) {
        setChosenMode(namedMode === 'professional_core' ? null : namedMode);
        const entering = resolveMode(namedMode, presence.state);
        setNamedLayout(null);
        workspace.setCapacity(Math.min(entering.density, capacityFor(viewportWidth)));
        for (const request of entering.opens) workspace.open(request);
        syncWorkspace();
        turn.say(entering.greeting);
        setTranscript([...turn.transcript]);
        return;
      }

      // §9 navigation: "go back", "back to the top".
      const nav = readNavigation(phrase);
      if (nav) {
        const now = nav === 'root' ? layers.reset() : layers.back();
        setTrail([...layers.trail]);
        if (now.surfaceId === null) {
          workspace.focus(null);
          // Leaving a layer leaves its zoom behind with it. A chart still
          // showing a sliced range after you navigated out of that view is a
          // chart quietly lying about its range.
          for (const surface of workspace.surfaces) {
            if (surface.data.zoom) {
              workspace.open({
                kind: surface.kind,
                intent: surface.meaning,
                priority: surface.priority,
                key: surface.key,
                data: { ...surface.data, zoom: undefined },
              });
            }
          }
        } else {
          workspace.focus(now.surfaceId);
        }
        syncWorkspace();
        turn.say(now.surfaceId === null ? 'Back to the plane.' : `Back to ${now.label}.`);
        setTranscript([...turn.transcript]);
        return;
      }

      // §9 zoom into a data region. Only against a surface that is actually
      // open — zooming "the gold chart" when no chart is on the plane is a
      // request that cannot be honoured, and saying so beats doing nothing.
      const target = workspace.resolve(phrase) ?? focusedId;
      const targetSurface = target ? workspace.surfaces.find((s) => s.id === target) : undefined;
      if (targetSurface) {
        const series = (targetSurface.data.points as unknown[] | undefined)?.length ?? 0;
        const zoom = readZoom(phrase, series > 0 ? series : 100);
        if (zoom) {
          workspace.open({
            kind: targetSurface.kind,
            intent: targetSurface.meaning,
            priority: targetSurface.priority,
            key: targetSurface.key,
            data: { ...targetSurface.data, zoom },
          });
          workspace.focus(targetSurface.id);
          layers.enter({ surfaceId: targetSurface.id, label: targetSurface.meaning, zoom });
          setTrail([...layers.trail]);
          syncWorkspace();
          turn.say(`Zoomed into ${targetSurface.meaning}.`);
          setTranscript([...turn.transcript]);
          return;
        }
      }

      const intent = readIntent(phrase);

      if (intent.refusal) {
        turn.say(intent.refusal);
        setTranscript([...turn.transcript]);
        return;
      }

      if (intent.clear) {
        workspace.clear();
        // "Simplify this" resets the arrangement too. Leaving a war room
        // standing over two surfaces answers half the request.
        setNamedLayout(null);
      }
      for (const request of intent.open) workspace.open(request);
      if (intent.focus) {
        // Meaning first, then the scene. `workspace.resolve` matches the words
        // against what a panel MEANS and returns null for "the one on the
        // right" — and that null went straight into `workspace.focus(null)`,
        // so asking for a panel by its position UNFOCUSED everything and said
        // nothing about it. §9's scene model exists to answer exactly this,
        // and until the stage started reporting it there was nothing to ask.
        let chosen = workspace.resolve(intent.focus);
        let refusal = '';
        if (chosen === null && sceneRef.current) {
          const relative = resolveReference(intent.focus, workspace.surfaces, sceneRef.current, { focusedId });
          if (relative.resolved) chosen = relative.id;
          else refusal = relative.why;
        }
        if (chosen === null) {
          // Not `focus(null)`. A phrase nobody could resolve is not a request
          // to clear the selection, and taking away what the operator had is a
          // second wrong answer on top of the first.
          turn.say(
            refusal
              ? `${refusal.charAt(0).toUpperCase()}${refusal.slice(1)}.`
              : 'I could not tell which panel you meant.',
          );
        } else {
          workspace.focus(chosen);
          const surface = workspace.surfaces.find((s) => s.id === chosen);
          if (surface) {
            layers.enter({ surfaceId: surface.id, label: surface.meaning });
            setTrail([...layers.trail]);
          }
        }
      }

      // §8's layout commands. Read locally and instantly for the same reason
      // the rest of `intent.ts` is: rearranging the plane should not cost a
      // model call or stop working when a vendor is unreachable.
      const named = readLayout(phrase);
      if (named) setNamedLayout(named === 'auto' ? null : named);

      // §20. A war room is GENERATED, not rearranged. `readLayout` has always
      // returned `war_room` for the phrase, and arranging an empty plane into
      // a war room arranges nothing — which reads as the command being broken.
      // The panels are assembled from the feeds that actually have something,
      // and the ones left out are said aloud rather than silently missing.
      let warRoomSaid = '';
      if (named === 'war_room') {
        const built = warRoomSurfaces((key) => !surfaceData({ kind: 'table', key }).empty);
        for (const request of built.surfaces) workspace.open(request);
        warRoomSaid = built.reason;
      }

      syncWorkspace();

      if (warRoomSaid) {
        turn.say(warRoomSaid);
      } else if (named) {
        turn.say(named === 'auto' ? 'Back to the default arrangement.' : `${named.replace('_', ' ')} layout.`);
      } else if (intent.unhandled) {
        void answerQuestion(phrase);
      } else if (intent.clear && intent.open.length === 0) {
        turn.say('Cleared.');
      } else if (intent.open.length > 0) {
        const what = intent.open.map((r) => r.intent).join(', ');
        turn.say(`Showing ${what}.`);
      }
      setTranscript([...turn.transcript]);
    },
    [turn, workspace, syncWorkspace, onHistory, answerQuestion, surfaces, layers, focusedId, positions,
     presence.state, viewportWidth],
  );
  micFns.current = {
    start: () => voice.startListening((phrase) => {
      if (turn.state === 'listening') onCommand(phrase);
    }),
    stop: () => voice.stopListening(),
  };

  /**
   * §9/§10: what the AI is talking about lights up while it says it.
   *
   * Driven by a real measurement — `speechProgress` is a character index from
   * the synthesis engine or a playback position from the audio element, and it
   * is null when neither exists. On null the highlight covers everything the
   * whole utterance refers to instead of stepping from a timer, which would
   * drift within two sentences and point at the wrong panel.
   */
  const focus = useMemo(
    () => spokenFocus({ utterance: voice.spokenText, surfaces, progress: voice.speechProgress }),
    [voice.spokenText, voice.speechProgress, surfaces],
  );

  // Measured facts for the ambient field. Anything this page does not measure
  // is left out rather than defaulted, so a panel says it is blind instead of
  // showing a green dot it did not earn.
  // Two measurements, one panel. The server's pool reading is authoritative and
  // arrives as a number or null; the live job stream is this client's own
  // observation, and a job it can see running is running whatever the pool says.
  // The stream is only ever used to claim that work exists — never to claim the
  // pool is idle, because a stream with no jobs in it is not evidence of an
  // idle orchestrator.
  const agentsRunning = useMemo(
    () => (typeof activeAgents === 'number' ? activeAgents : jobCounts.running > 0 ? jobCounts.running : null),
    [activeAgents, jobCounts.running],
  );

  const planeFacts = useMemo<PlaneFacts>(
    () => ({
      feedStale,
      // Undefined unless there is a real timestamp behind it; `stateReason` then
      // keeps the honest "not recorded" sentence instead of claiming 0s.
      feedAgeSeconds,
      // The page counts reachable providers; the field only needs to know
      // whether any answered. `undefined` stays undefined — unmeasured.
      providersReachable: providersReachable === undefined ? undefined : providersReachable > 0,
      ready,
      riskHeadroom: riskHeadroom ?? null,
      routeName: mode.name,
      // Both arrive measured from `/api/ai-core/presence`, or stay null. The
      // field is what decides whether that is enough to draw a panel: it asks
      // `typeof activeAgents === 'number'` and a truthy `marketSymbol`, so an
      // unobserved pool and an unquoted symbol reach the same `empty`.
      activeAgents: agentsRunning,
      marketSymbol,
      // `undefined` when the endpoint has not answered, which is not the same
      // as `healthy` — an unread verdict must not freshen the plane.
      feedFreshness: feedFreshness ?? undefined,
    }),
    [feedStale, feedAgeSeconds, providersReachable, ready, riskHeadroom, mode.name, agentsRunning, marketSymbol, feedFreshness],
  );

  return (
    <>
    <PresenceStage
      presence={presence}
      channels={channels}
      // ADR 0045 (2026-11-06): the presence's face is the approved artwork.
      // `command_center` — the panel-stack chamber — held this seat for three
      // days and was reversed by the owner; the drawn head must not stand in
      // for the picture. Callers may still ask for the field explicitly.
      composition={composition}
      planeFacts={planeFacts}
      presenceLayout={presenceLayout}
      onLayoutChange={onLayoutChange}
      surfaces={surfaces}
      focusedId={focusedId}
      listening={voice.listening}
      lastHeardAt={lastHeardAt}
      muted={muted}
      sttSupported={voice.sttSupported}
      microphoneStatus={voice.microphoneStatus}
      transcript={transcript}
      layout={layout}
      spokenAbout={focus.ids}
      utterance={voice.spokenText}
      speechProgress={voice.speechProgress}
      speaking={voice.speaking}
      projections={projections}
      representation={representationFor(
        surfaces.find((s) => s.id === (focus.ids[0] ?? focusedId)) ?? null,
      )}
      trail={trail}
      modeName={mode.name}
      accent={mode.accent}
      presentationForm={presentationForm}
      onPresentationForm={onPresentationForm}
      onPositions={onPositions}
      onScene={onScene}
      onBreadcrumb={(index) => {
        const now = layers.to(index);
        setTrail([...layers.trail]);
        workspace.focus(now.surfaceId);
        syncWorkspace();
      }}
      onCommand={onCommand}
      onTalk={onTalk}
      onStop={onStop}
      onToggleMute={() => setMuted((m) => !m)}
      onCloseSurface={(id) => {
        workspace.close(id);
        syncWorkspace();
      }}
      onDrillSurface={(surface, label) => {
        // §21 drill-down reuses §9's layer stack: the crumb is named after the
        // mark that was clicked, not after the panel, so a trail of three reads
        // as three things rather than as the same panel three times.
        workspace.focus(surface.id);
        layers.enter({ surfaceId: surface.id, label });
        setTrail([...layers.trail]);
        syncWorkspace();
        turn.say(`Looking at ${label}.`);
        setTranscript([...turn.transcript]);
      }}
      onPinSurface={(id) => {
        const current = surfaces.find((x) => x.id === id);
        workspace.pin(id, !current?.pinned);
        syncWorkspace();
      }}
      onOpenPath={onOpenPath}
      aiBudget={aiBudget ?? null}
      onExit={() => onExit?.()}
    />
    <TurnExportButton />
    </>
  );
};
