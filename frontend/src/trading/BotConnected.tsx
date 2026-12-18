import AccountPositions from './AccountPositions';
import {sameProtection} from './ProtectionEditor';
import OpenOrders, {type OrderCheck} from './OpenOrders';
import {useMarkStream} from './markStream';
import BotPlanAnalytics from './BotPlanAnalytics';
import { useVisiblePolling } from "../useVisiblePolling";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import BotPlanForm from "./BotPlanForm";
import {GridMonitor} from "./GridTicket";
import BotFeedback from "./BotFeedback";
import BotLiveReview from "./BotLiveReview";
import BotLiveCommands from "./BotLiveCommands";
import {
  botRequest,
  BotApiError,
  jobProblem,
  BotJobTrackingError,
  runBotJob,
  verifyJob,
  draftForServer,
  parseJobSummary,
  type BotJob,
  type BotStatus,
  type BotSnapshot,
  type BotAnalytics,
  type BotReviewResult,
  type CommandInput,
  type CommandResult,
} from "./botApi";
import { parseBotSnapshot, parseCachedBotSnapshot, validSnapshotCommand, snapshotLifetimeMs, positionEvidenceLifetimeMs } from "./botSnapshot";
import {firstMonitorPending, cancellationText, jobNames, jobReceipts} from "./botOutcome";
import {JobRecords, CommandRecords, IncomeHistory} from "./BotRecords";
import {pairIntentHeaders,isProtectiveOperation,workerCanExecute,workerCanPreviewNewRisk,workerCanRead,workerIssue} from "./botConnection";
import type {OrderPriceFilter} from "./botReferencePrice";
import type { BotDraft } from "./orderDraft";
const manualAccountKey = 'agentrader.account.manual';
function manualAccountPreference() {
  try { return window.localStorage.getItem(manualAccountKey)==='1'; }
  catch { return false; }
}

// A missed observation is not a close. Compare decimal strings without losing precision.
function trackedPositions(rows: NonNullable<BotStatus['monitors']>, previous: Map<string,string>|null) {
  const current = new Map<string,string>();
  for (const row of rows) {
    const amount = row.monitor.last_position?.amount;
    const valid = amount && /^-?\d+(?:\.\d+)?$/.test(amount);
    const normalized = valid ? amount.replace(/^(-?)0+(?=\d)/, '$1').replace(/(\.\d*?)0+$/, '$1').replace(/\.$/,'') : previous?.get(row.session_id) ?? '';
    current.set(row.session_id, normalized==='-0'?'0':normalized);
  }
  return current;
}

type Props = {
  draft: BotDraft;
  onDraft: (d: BotDraft) => void;
  onChart: (s: string) => void;
  symbols?: string[];
  markets?: import('../types').Market[];
  priceFilter?: OrderPriceFilter;
  sourceChanged?: boolean;
  compact?: boolean;
  onTerminal?: () => void;
  active?: boolean;
};
type SessionStatus = { enabled: boolean; authenticated: boolean; local_auto_login?: boolean; session_owner?: string };
type SessionWork = AbortController & { owner: string };

const sections = ["Hesap", "Yeni işlem", "Emirler", "Geçmiş", "Yönetim", "Kayıtlar"];

export default function BotConnected({
  draft,
  onDraft,
  onChart,
  symbols,
  markets,
  priceFilter,
  sourceChanged,
  compact,
  onTerminal,
  active = true,
}: Props) {
  const [session, setSession] = useState<SessionStatus | null>(null),
    [token, setToken] = useState(""),
    [pairing, setPairing] = useState(false),
    [sessionIssue, setSessionIssue] = useState(""),
    [status, setStatus] = useState<BotStatus | null>(null),
    [snapshot, setSnapshot] = useState<BotSnapshot | null>(null),
    [ticketMark, setTicketMark] = useState<BotSnapshot['mark']>(null),
    [snapshotIssue, setSnapshotIssue] = useState<string | null>(null),
    [jobs, setJobs] = useState<BotJob[]>([]),
    [jobsIssue,setJobsIssue] = useState<string | null>(null),
    [jobsReady,setJobsReady] = useState(false),
    [showReadings,setShowReadings] = useState(false),
    [busy, setBusy] = useState(false),
    [refreshing, setRefreshing] = useState(false),
    [error, setError] = useState(""),
    [tab, setTab] = useState(() => {
      const section = new URLSearchParams(window.location.search).get(
        "section",
      );
      return section && (sections.includes(section) || section === "Geri bildirim") ? section : "Hesap";
    }),
    [review, setReview] = useState<{
      job: BotJob;
      value: BotReviewResult;
      opener?: HTMLElement | null;
      automaticReference?: boolean;
      ticketSetting?: boolean;
      positionNote?: string;
    } | null>(null),
    [now, setNow] = useState(Date.now());
  const [confirmationAttempt,setConfirmationAttempt] = useState<{reviewId:string;jobId?:string}|null>(null);
  const gate = useRef(false);
  const sessionWork = useRef<SessionWork | null>(null);
  const surface = useRef<HTMLElement>(null);
  const visible = useRef(active);
  const jobsView = useRef(showReadings);
  jobsView.current = showReadings;

  function clearSessionWork() {
    sessionWork.current?.abort();
    sessionWork.current = null;
    accountSerial.current++;
    accountReading.current = false;
    needsNewAccountRead.current = false;
    analyticsReading.current = false;
    initialRead.current = true;
    positionsSeen.current = null;
    lastSettlement.current = null;
    gate.current = false;
    setStatus(null);
    setTicketMark(null);
    setSnapshot(null);
    setSnapshotIssue(null);
    setJobs([]);
    setJobsIssue(null);
    setJobsReady(false);
    setReview(null);
    setConfirmationAttempt(null);
    setError('');
    setSessionIssue('');
    setBusy(false);
    setRefreshing(false);
  }

  function adoptSession(status: SessionStatus) {
    const owner = status.authenticated === true && typeof status.session_owner === "string" && status.session_owner;
    if (sessionWork.current && sessionWork.current.owner !== owner) clearSessionWork();
    setSession({ ...status, authenticated: Boolean(owner) });
    return owner ? sessionWork.current ??= Object.assign(new AbortController(), { owner }) : null;
  }

  function currentWork(work: SessionWork | null) {
    return Boolean(work && sessionWork.current === work && !work.signal.aborted && live.current && visible.current);
  }
  const noticeRef = useRef<HTMLParagraphElement>(null);
  const live = useRef(true);
  const refreshSerial = useRef(0);
  const autoAttempted = useRef(false);
  const accountReading = useRef(false);
  const analyticsReading = useRef(false);
  const initialRead = useRef(true);
  const positionsSeen = useRef<Map<string,string>|null>(null);
  const lastSettlement = useRef<string | null>(null);
  const [manualAccount,setManualAccount] = useState(manualAccountPreference);
  const manualOnly = useRef(manualAccount);
  function accountMode(manual:boolean) {
    manualOnly.current=manual;
    setManualAccount(manual);
  }
  useLayoutEffect(()=>{
    if(!active)return;
    const sync=()=>accountMode(manualAccountPreference());
    sync();
    window.addEventListener('storage',sync);
    return ()=>window.removeEventListener('storage',sync);
  },[active]);
  const needsNewAccountRead = useRef(false);
  const accountSerial = useRef(0);
  const ticketOpen = compact || tab === "Yeni işlem";
  useEffect(() => {
    accountSerial.current++;
    accountReading.current = false;
    setRefreshing(false);
    initialRead.current=true;
    setTicketMark(null);
    setSnapshot(null);
    setSnapshotIssue(null);
  },[draft.symbol]);
  const fail = (e: unknown) => {
    if (live.current)
      setError(
        e instanceof Error
          ? e.message
          : "Bağlantı doğrulanamadı. Kayıtlı iş kimliğini kontrol edin.",
      );
  };
  async function statusRefresh(
    includeSnapshots = showReadings,
    onStatus?: (status: BotStatus) => Promise<void>,
    accessToken?: string,
  ) {
    const generation = ++refreshSerial.current;
    const currentRefresh = () => live.current && visible.current && generation === refreshSerial.current;
    let work: SessionWork | null;
    try {
      if (accessToken !== undefined) {
        const response = await fetch("/api/session", {
          method: "POST",
          credentials: "same-origin",
          signal: AbortSignal.timeout(15000),
          headers: { ...pairIntentHeaders(), Authorization: "Bearer " + accessToken },
        });
        if (!currentRefresh()) return;
        if (!response.ok) throw Error("Erişim anahtarı doğrulanamadı.");
      }
      let status = await botRequest<SessionStatus>("/api/session");
      if (!currentRefresh()) return;
      work = adoptSession(status);
      if (work) autoAttempted.current = false;
      if (status.authenticated === false && status.local_auto_login && !autoAttempted.current) {
        autoAttempted.current = true;
        const response = await fetch("/api/session", {
          method: "POST",
          credentials: "same-origin",
          signal: AbortSignal.timeout(15000),
          headers: { ...pairIntentHeaders(), "X-Agentrader-Local-Session": "1" },
        });
        if (!currentRefresh()) return;
        if (!response.ok) throw Error("Yerel oturum açılamadı. Sayfayı yenileyin.");
        status = await botRequest<SessionStatus>("/api/session");
        if (!currentRefresh()) return;
        work = adoptSession(status);
        if (work) autoAttempted.current = false;
      }
      setSessionIssue("");
    } catch (error) {
      if (!currentRefresh()) return;
      if (onStatus) setStatus(null);
      setSessionIssue(error instanceof Error
        ? error.message
        : "Bağlantı doğrulanamadı. Kayıtlı iş kimliğini kontrol edin.");
      return;
    }
    if (!work) return;
    const { signal, owner } = work;
    const current = () => currentWork(work) && generation === refreshSerial.current;
    const statusRead = botRequest<BotStatus>("/api/bot/status", undefined, undefined, signal, owner)
      .then(async st => {
        if (!current()) return;
        setStatus(st);
        await onStatus?.(st);
      })
      .catch(error => {
        if (!current()) return;
        setStatus(null);
        if (!handleSessionError(error, work)) fail(error);
      });
    const jobsRead = botRequest<unknown>("/api/bot/jobs?summary=true&include_snapshots="+includeSnapshots,
      undefined, undefined, signal, owner)
      .then(parseJobSummary)
      .then(rows => {
        if (!current()) return;
        setJobsIssue(null);
        setJobsReady(true);
        setJobs(previous => {
          const prior = new Map(previous.map(row => [row.job_id,row]));
          return rows.map(row => {
            const old = prior.get(row.job_id);
            if (old && old.updated_at > row.updated_at) return old;
            if (row.result_loaded === false && old?.updated_at === row.updated_at && old.result != null)
              return {...row,result:old.result};
            return row;
          });
        });
      })
      .catch(error => {
        if (!current()) return;
        if (!handleSessionError(error, work)) {
          setJobsReady(false);
          setJobsIssue('İş kayıtları doğrulanamadı. Gösterilen kayıtlar önceki okumaya ait olabilir.');
        }
      });
    await Promise.all([statusRead, jobsRead]);
  }

  function handleSessionError(error: unknown, work: SessionWork) {
    if (!currentWork(work)) return false;
    const failure = error instanceof BotJobTrackingError ? error.cause : error;
    if (failure instanceof BotApiError && (failure.code === 'UNAUTHORIZED' || failure.code === 'SESSION_CHANGED')) {
      refreshSerial.current++;
      clearSessionWork();
      setSession(previous => previous && {...previous,authenticated:false});
      return true;
    }
    return false;
  }

  useLayoutEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
      refreshSerial.current++;
      accountSerial.current++;
      sessionWork.current?.abort();
      sessionWork.current = null;
    };
  }, []);
  useLayoutEffect(() => {
    visible.current = active;
    if (!active) {
      refreshSerial.current++;
      clearSessionWork();
      setSession(null);
    }
  }, [active]);

  const openedOwner = useRef<string | null>(null);
  useVisiblePolling(async () => {
    if (!active || pairing) return;
    setNow(Date.now());
    await statusRefresh(showReadings, async st => {
      if (Array.isArray(st.monitors)) {
        const before=positionsSeen.current;
        const after=trackedPositions(st.monitors,before);
        if (before && (before.size!==after.size || [...after].some(([id,amount])=>before.get(id)!==amount))) {
          needsNewAccountRead.current=true;
        }
        positionsSeen.current=after;
        // A cancel or reconciliation can settle without changing net quantity.
        // Only a fresh snapshot may replace the displayed order or close result.
        const entry = snapshot?.sessions.find(s => s.entry_observation && (!after.has(s.session_id) ||
          (['NEW','PARTIALLY_FILLED','PENDING_CANCEL'].includes(s.entry_observation.status) &&
           st.monitors?.some(m => m.session_id === s.session_id && m.terminal_entry))));
        const reduction = snapshot?.commands.find(c => ['UNKNOWN','SUBMITTING'].includes(c.state) &&
          Array.isArray(st.settled_reductions) && st.settled_reductions.includes(c.command_id));
        // The worker may return the same unresolved entry on the next read.
        const settlement = entry || reduction ? JSON.stringify([entry?.session_id, reduction?.command_id]) : null;
        if (settlement && settlement !== lastSettlement.current && !manualOnly.current) needsNewAccountRead.current=true;
        lastSettlement.current = settlement;
      }
      if (!workerCanRead(st) || gate.current || analyticsReading.current) return;
      if (initialRead.current || needsNewAccountRead.current) await refreshAccount();
    });
  }, () => {}, status?.monitors?.length===0 && !busy && !review && !status.queue?.pending &&
      !status.queue?.running && tab!=='Kayıtlar' ? 15000 : 5000, active);

  // Only the quote is shared. Account readiness still requires its own evidence.
  function rememberMark(mark: BotSnapshot['mark']) {
    if (!mark || mark.symbol !== draft.symbol) return;
    const age = Date.now()/1000 - mark.observed_at;
    if (!(age >= 0 && age <= 15)) return;
    setTicketMark(old => old?.symbol === mark.symbol && old.observed_at >= mark.observed_at ? old : mark);
  }
  async function refreshAccount(force = false) {
    const work = sessionWork.current;
    if (!work || !currentWork(work) || accountReading.current || gate.current ||
        document.visibilityState === "hidden") return;
    accountReading.current = true;
    const generation = ++accountSerial.current;
    initialRead.current = false;
    const opening = !compact && tab === 'Hesap' && openedOwner.current !== work.owner;
    openedOwner.current = work.owner;
    const invalidated = needsNewAccountRead.current;
    const skipCache = force || invalidated;
    needsNewAccountRead.current = false;
    if (skipCache && !force && manualOnly.current) {
      accountReading.current=false;
      setSnapshot(null);
      return;
    }
    let discardPrevious = invalidated;
    if (force) setRefreshing(true);
    try {
      const current = () => currentWork(work) && generation === accountSerial.current;
      const path = '/api/bot/snapshot?symbol=' + encodeURIComponent(draft.symbol);
      const response = skipCache ? {snapshot:null} : await botRequest<unknown>(path,undefined,1500,work.signal, work.owner)
        .catch((error:unknown) => {
          if (error instanceof BotApiError && (error.code === 'UNAUTHORIZED' || error.code === 'SESSION_CHANGED')) throw error;
          return {snapshot:null};
        });
      if (!current()) return;
      let cached: BotSnapshot | null = null;
      try { cached = parseCachedBotSnapshot(response,draft.symbol); }
      catch (error) {
        setSnapshot(null);
        setSnapshotIssue(error instanceof Error ? error.message : 'Hesap görünümü doğrulanamadı.');
      }
      if (cached) {
        const cachedSnapshot = cached;
        const age = Date.now()/1000 - cached.observed_at;
        if (age >= 0) {
          rememberMark(cachedSnapshot.mark);
          setSnapshot(previous => previous && previous.observed_at >= cachedSnapshot.observed_at ? previous : cachedSnapshot);
          setSnapshotIssue(null);
          setNow(Date.now());
        }
        if (age >= 0 && (!opening || age * 1000 <= snapshotLifetimeMs)) return;
      }
      if (gate.current || (!force && manualOnly.current)) return;
      setRefreshing(true);
      const job = await runBotJob('SNAPSHOT', { symbol: draft.symbol }, undefined, work.signal, work.owner, force);
      if (!current()) return;
      if (job.state !== 'SUCCEEDED') throw Error('Hesap verisi alınamadı. Hesabı yenile ile tekrar deneyin.');
      discardPrevious = true;
      const verified = parseBotSnapshot(job.result,draft.symbol);
      if (verified.observed_at * 1000 > Date.now()) throw Error('Hesap verisinin zamanı doğrulanamadı.');
      rememberMark(verified.mark);
      setSnapshot(verified);
      setSnapshotIssue(null);
      setNow(Date.now());
    } catch (error) {
      if (currentWork(work) && generation === accountSerial.current && !handleSessionError(error, work)) {
        if (discardPrevious) setSnapshot(null);
        setSnapshotIssue(error instanceof Error ? error.message : 'Hesap görünümü doğrulanamadı.');
      }
    } finally {
      if (currentWork(work) && generation === accountSerial.current) {
        accountReading.current = false;
        setRefreshing(false);
      }
    }
  }

  async function task<T = unknown>(
    action: string,
    payload: Record<string, unknown>,
    done?: (j: BotJob<T> & { result: T; opener: HTMLElement | null }) => void,
  ) {
    const work = sessionWork.current;
    if (!work || !currentWork(work) || gate.current) return;
    gate.current = true;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setBusy(true);
    setError("");
    try {
      const j = await runBotJob<T>(action, payload, (j) => {
        if (!currentWork(work)) return;
        setJobs((prev) => [j, ...prev.filter((x) => x.job_id !== j.job_id)]);
        if (action === "CONFIRM" && typeof payload.review_id === "string")
          setConfirmationAttempt({reviewId:payload.review_id,jobId:j.job_id});
      }, work.signal, work.owner);
      if (currentWork(work)) {
        if (j.state === "SUCCEEDED" && j.result !== null)
          done?.({ ...j, result: j.result, opener });
        else setError(jobProblem(j) ?? "Yeni emir göndermeden kayıtlı sonucu kontrol edin.");
      }
      if (currentWork(work)) await statusRefresh(jobsView.current);
    } catch (e) {
      if (currentWork(work) && !handleSessionError(e, work)) {
        fail(e);
        setTimeout(() => { if (currentWork(work)) noticeRef.current?.focus(); }, 0);
      }
    } finally {
      if (currentWork(work)) {
        gate.current = false;
        setBusy(false);
        if (needsNewAccountRead.current) void refreshAccount();
      }
    }
  }
  async function checkConfirmation(reviewId: string) {
    const work = sessionWork.current;
    if (!work || !currentWork(work) || gate.current) return;
    gate.current = true;
    setBusy(true);
    try {
      const job = await botRequest<BotJob>('/api/bot/reviews/' + encodeURIComponent(reviewId) + '/confirmation',undefined,undefined,work.signal, work.owner);
      if (!currentWork(work)) return;
      verifyJob(job, 'CONFIRM', confirmationAttempt?.jobId);
      setConfirmationAttempt({reviewId, jobId: job.job_id});
      setJobs(previous => [job, ...previous.filter(row => row.job_id !== job.job_id)]);
      setError('');
    } catch (error) {
      if (!currentWork(work) || handleSessionError(error, work)) return;
      if (error instanceof BotApiError && error.code === 'BOT_JOB_NOT_FOUND' && !confirmationAttempt?.jobId) {
        setConfirmationAttempt(null);
        setError('Bu önizleme için kayıtlı onay bulunamadı. Süresi geçerliyse aynı önizlemeyi tekrar onaylayabilirsiniz.');
      } else fail(error);
    } finally {
      if (currentWork(work)) { gate.current = false; setBusy(false); }
    }
  }

  const analyticsWork = sessionWork.current;
  const refresh = () => { void refreshAccount(true); };
  const preview = (command: CommandInput, positionNote?: string, checkOrder?: OrderCheck) =>
    task<BotReviewResult>("PREVIEW_COMMAND", command, (j) => {
      if (positionNote) {
        const request = j.result.kind === 'COMMAND' ? j.result.data.request : undefined;
        const expected = command.parameters.reduction as {kind:string; value:string} | undefined;
        const actual = request?.parameters?.reduction as typeof expected;
        if (!request || j.result.account_ref !== snapshot?.account_ref || request.operation !== command.operation ||
            !('account_ref' in request) || request.account_ref !== snapshot?.account_ref ||
            !('product' in request) || request.product !== 'USD-M' ||
            !('environment' in request) || request.environment !== 'demo' ||
            !('exchange' in request) || request.exchange !== 'binance' ||
            request.scope?.symbol !== command.scope.symbol || request.parameters?.session_id !== command.parameters.session_id ||
            actual?.kind !== expected?.kind || actual?.value !== expected?.value ||
            (checkOrder && (j.result.kind !== 'COMMAND' || !checkOrder(j.result.data)))) {
          setError(checkOrder ? 'Emir veya dolum bilgisi değişti. Hesabı yenileyin.' :
            'Ön kontrol seçilen pozisyonla eşleşmedi. Hesabı yenileyin.');
          return;
        }
      }
      setReview({job:j, value:j.result, opener:j.opener, positionNote});
    });
  const read = (command: CommandInput, done?: (result: CommandResult) => void) =>
    task<CommandResult>("READ_COMMAND", command, job => done?.(job.result));
  const observedMs = snapshot ? snapshot.observed_at * 1000 : null;
  const stale = observedMs === null || !!snapshotIssue || now < observedMs || now - observedMs > snapshotLifetimeMs;
  const expiresAt = snapshot && [
    ...snapshot.positions.map(p=>p.management?.observed_at),
    ...snapshot.sessions.map(s=>s.runtime_health?.grid ? s.runtime_health.observed_at : undefined),
  ].reduce<number>((next, stamp) => {
    const expiry = stamp && stamp * 1000 + positionEvidenceLifetimeMs;
    return expiry && expiry >= now ? Math.min(next, expiry) : next;
  }, snapshot.observed_at * 1000 + snapshotLifetimeMs);
  // Expire the displayed values even when polling is slow or manual refresh is selected.
  useEffect(() => {
    if (!active || expiresAt == null || stale) return;
    const delay = Math.max(0, Math.ceil(expiresAt - Date.now()) + 1);
    const expiry = window.setTimeout(() => setNow(Date.now()), delay);
    return () => window.clearTimeout(expiry);
  }, [active, expiresAt, stale]);
  const workerReady = session?.authenticated === true && workerCanRead(status);
  useEffect(() => {
    if (active && workerReady && initialRead.current && !review && !analyticsReading.current) void refreshAccount();
  }, [active, draft.symbol, workerReady]);
  const streamed = useMarkStream(draft.symbol,active && ticketOpen && session?.authenticated===true);
  const quote = streamed && (!ticketMark || streamed.time >= ticketMark.time) ? streamed : ticketMark;
  const markAge = quote?.symbol === draft.symbol ? Math.max(now,Date.now())/1000 - quote.observed_at : Infinity;
  const marketPrice = markAge >= 0 && markAge <= 15 ? quote?.price : undefined;
  function acceptAnalysisQuote(work: SessionWork, data: BotAnalytics) {
    if (!currentWork(work) || data.symbol !== draft.symbol || data.execution_authorized !== false ||
        data.order_sent !== false || !Number.isFinite(data.mark_local_time) || !Number.isFinite(data.mark_time) ||
        typeof data.mark_price !== 'string' || !/^\d+(?:\.\d+)?$/.test(data.mark_price) ||
        !(Number(data.mark_price)>0 && Number.isFinite(Number(data.mark_price)))) return;
    rememberMark({symbol:data.symbol,price:data.mark_price,time:data.mark_time,observed_at:data.mark_local_time!/1000});
  }
  const balance = !stale && snapshot?.symbol===draft.symbol && snapshot.product==='USD-M' && snapshot.environment==='demo'
    ? snapshot.account.availableBalance : undefined;
  const entryAvailable = !snapshotIssue && !snapshot?.entry_halted;
  const newRiskPreview = workerReady && entryAvailable && workerCanPreviewNewRisk(status);
  const canProtect = workerReady && workerCanExecute(status,true);
  const canIncrease = workerReady && entryAvailable && workerCanExecute(status);
  async function pair(e: React.FormEvent) {
    e.preventDefault();
    if (pairing) return;
    setPairing(true);
    setToken("");
    try {
      await statusRefresh(jobsView.current, undefined, token);
    } finally {
      setPairing(false);
    }
  }
  const queued = jobs.some(
    (j) => ["PENDING", "RUNNING"].includes(j.state) && j.action === "CONFIRM",
  );
  const controlsDisabled = busy || !workerReady || stale || queued;
  const protectiveDisabled = controlsDisabled || !(canProtect || newRiskPreview);
  const commandDisabled = (operation: string) => {
    if (isProtectiveOperation(operation)) return protectiveDisabled;
    const symbolSetting = operation === 'SET_MARGIN_TYPE' || operation === 'SET_LEVERAGE';
    return busy || !workerReady || queued || (!symbolSetting && stale) || !newRiskPreview || !jobsReady;
  };
  const reviewCanExecute = Boolean(review && workerReady && !snapshotIssue && (
    review.value.kind === "CONTROL" || (review.value.kind === "COMMAND" &&
      isProtectiveOperation(review.value.data.request?.operation ?? ""))
      ? canProtect : jobsReady && canIncrease
  ) && !(review.value.kind === "PLAN" && sourceChanged));
  useEffect(() => {
    if (compact || !active) return;
    const url = new URL(window.location.href);
    url.searchParams.set("view", "bot");
    url.searchParams.set("section", tab);
    window.history.replaceState(window.history.state, "", url);
  }, [tab, compact, active]);
  function loadJobDetail(job: BotJob) {
    const work = sessionWork.current;
    if (!work || !currentWork(work) || job.result_loaded !== false || job.result) return;
    botRequest<BotJob>(
      "/api/bot/jobs/" + encodeURIComponent(job.job_id), undefined, undefined, work.signal, work.owner,
    ).then(detail => {
      if (!currentWork(work)) return;
      verifyJob(detail, job.action, job.job_id);
      setJobs(rows => rows.map(row =>
        row.job_id === detail.job_id && row.updated_at <= detail.updated_at ? detail : row
      ));
    }).catch(error => {
      if (currentWork(work) && !handleSessionError(error, work)) fail(error);
    });
  }

  function loadCommandDetail(commandId: string) {
    void task<CommandResult>('COMMAND_DETAIL', {command_id:commandId}, job => {
      const detail = job.result;
      if (!validSnapshotCommand(detail) || detail.command_id !== commandId) {
        fail(Error('Komut ayrıntısı doğrulanamadı.'));
        return;
      }
      setSnapshot(previous => previous && ({
        ...previous,
        commands: previous.commands.map(item => item.command_id === commandId ? detail : item),
      }));
    });
  }

  const {receipts, reviewJobs, latestReview} = jobReceipts(jobs, snapshot, status);
  const closedSessions = snapshot?.plans.filter(plan => plan.state === 'CLOSED' && plan.released_session_id).map(plan => (
    <article className="bot-live-session" key={plan.released_session_id}>
      <strong>{plan.plan.symbol} · Oturum kapandı. Risk rezervi bırakıldı.</strong>
      {plan.canceled_entry && <p>{cancellationText(plan)}</p>}
      {plan.stop_without_fill && <span>Bir stop emri tetiklendi ancak bağlı emir hiç dolmadı.</span>}
      {plan.stop_with_fill && <span>Borsadaki stop emri tetiklendi. Stopa bağlı bir emirde gerçekleşme doğrulandı.</span>}
      {plan.stop_triggered && !plan.stop_without_fill && !plan.stop_with_fill &&
        <span>Borsadaki stop emri tetiklendi.</span>}
      <small>{plan.plan.plan_id} · {plan.released_session_id}</small>
    </article>
  ));
  return (
    <section
      ref={surface}
      tabIndex={-1}
      className={
        "bot-terminal bot-connected" +
        (compact ? " bot-connected-compact" : "") +
        (tab !== "Yeni işlem" ? " bot-live-fullwidth" : "") +
        (tab === "Yeni işlem" ? " bot-live-ticket-only" : "")
      }
      aria-label="Demo hesap terminali"
    >
      <header className="bot-toolbar">
        <div className="bot-live-heading">
          <h1>{compact ? "İşlem paneli" : "Bot terminali"}</h1>
          <small>
            {draft.symbol} <span>·</span> Binance Demo
          </small>
        </div>
        <button
          className="bot-chart-link"
          onClick={() => onChart(draft.symbol)}
        >
          Grafiğe dön
        </button>
        {compact && (
          <button
            className="bot-open-terminal"
            onClick={() =>
              onTerminal ? onTerminal() : location.assign("/?view=bot")
            }
          >
            Tam terminal
          </button>
        )}
        <button disabled={busy || refreshing || !workerReady} onClick={refresh} aria-busy={refreshing}>
          {refreshing ? "Hesap yenileniyor…" : "Hesabı yenile"}
        </button>
        <span role="status">
          {!session?.authenticated
            ? "Yerel oturum kapalı"
            : status
              ? status.worker === "FRESH"
                ? canIncrease
                  ? snapshot?.sessions.some(s=>s.state==='MANAGING_WITHOUT_STOP')
                    ? "Demo açık · Stop Loss kapalı pozisyon var"
                    : "Demo işlemleri açık"
                  : snapshotIssue
                    ? "Yeni risk beklemede · hesap görünümü doğrulanamadı"
                    : status.error_code === "WORKER_READINESS_STORAGE_UNAVAILABLE"
                    ? "Yeni risk beklemede · readiness kaydı doğrulanamadı"
                    : Array.isArray(status.readiness?.reasons) && !status.readiness.reasons.includes("READ_ONLY")
                      ? "Yeni risk beklemede · " + status.readiness.reasons.map(reason =>
                        reason === 'SESSION_NOT_FRESH' ? 'Güncel oturum takibi bekleniyor' : reason).join(', ')
                      : "Demo hesabı · salt okunur"
                : "Hesap bağlantısı kapalı"
              : "Bağlantı kontrol ediliyor"}
        </span>
      </header>
      {session?.authenticated&&status?.queue&&status.queue.pending+status.queue.running>0&&<p className="bot-queue-status" role="status">Kuyrukta {status.queue.pending} talep · İşleniyor {status.queue.running}{(status.queue.oldest_pending_age_seconds??0)>30&&<> · En eski talep {status.queue.oldest_pending_age_seconds} saniyedir bekliyor</>}</p>}
      {status?.worker==='FRESH'&&status.progress&&now/1000-status.progress.updated_at>30&&<p role="alert" className="bot-live-notice">Worker bağlantısı canlı; {status.progress.phase==='MONITORING'?'oturum uzlaştırması':'mevcut iş'} {Math.floor(now/1000-status.progress.updated_at)} saniyedir tamamlanmadı. Talep yeniden gönderilmedi.</p>}
      {status?.monitors?.filter(row => row.monitor_paused || row.monitor.health !== 'FRESH').map(row => firstMonitorPending(row, now, status) ? (
        <p key={row.session_id} role="status" className="bot-queue-status">
          {row.symbol} · İlk izleme bekleniyor. Güncel sonuç gelene kadar yeni girişler kapalı.
        </p>
      ) : (
        <p key={row.session_id} role="alert" className="bot-live-notice">
          {row.symbol} · {row.monitor_paused ? 'Otomatik takip duraklatılmış.'
            : row.monitor.health === 'STOPPED' ? 'Otomatik takip durmuş.'
            : row.monitor.health === 'NOT_OBSERVED' ? 'Başarılı izleme kaydı henüz oluşmadı.'
            : 'Son izleme turu güncel veya başarılı değil.'}
          {row.monitor.last_position && <span> {row.session_id} · Son bilinen net miktar {row.monitor.last_position.amount}
            {' · '}{new Date(row.monitor.last_position.observed_at*1000).toLocaleString('tr-TR')} (canlı değil).</span>}
          {row.monitor.last_success_at ? ' Son başarılı izleme ' +
            new Date(row.monitor.last_success_at * 1000).toLocaleTimeString('tr-TR') + '.' : ''}
          {' '}Yeni giriş onayı için güncel izleme gerekiyor.{' '}
          {['MONITOR_BUDGET_DEFERRED','MONITOR_TIMER_DEFERRED'].includes(row.monitor.state??'')
            ? 'Worker sonraki turda yeniden deneyecek.' : 'Hesap bölümünde oturumu ve korumaları inceleyin.'}
          <button onClick={() => setTab('Hesap')}>Oturumu incele</button>
        </p>
      ))}
      {snapshotIssue && <p role="alert" className="bot-live-notice">{snapshotIssue}</p>}
      {(error || sessionIssue) && (
        <p ref={noticeRef} tabIndex={-1} role="alert" className="bot-live-notice">
          {error || sessionIssue}
          <button onClick={() => error ? setError("") : setSessionIssue("")}>Kapat</button>
        </p>
      )}
      {!session?.authenticated ? (
        <div className="bot-live-setup">
          <h2>Yerel erişim</h2>
          <p>Hesap bilgileri ve işlem komutları kimlik doğrulama gerektirir.</p>
          {session?.enabled ? (
            <form onSubmit={pair}>
              <label>
                Web erişim anahtarı
                <input
                  type="password"
                  autoComplete="off"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                />
              </label>
              <button disabled={pairing || !token}>Oturumu aç</button>
            </form>
          ) : (
            <p>
              API ortamında AGENTRADER_WEB_TOKEN tanımlayın ve API'yi yeniden
              başlatın.
            </p>
          )}
          <p>
            Borsa anahtarları yalnızca worker ortamında tutulur. Bu alana borsa
            anahtarı girmeyin.
          </p>
        </div>
      ) : (
        <>
          {!status?.enabled && (
            <div className="bot-live-setup">
              <h2>Bot bağlantısı kapalı</h2>
              <p>
                API ve worker için AGENTRADER_BOT_ENABLED=1 ayarlayın. Ayrılmış
                Demo işlem veritabanını ve risk profilini yapılandırın. Worker
                ayrı bir süreç olarak başlatılır.
              </p>
              <code>python -m agentrader web bot-worker</code>
              <p>
                Bu komut salt okunurdur. Demo yürütmesi ayrıca --execute-demo
                gerektirir.
              </p>
            </div>
          )}
          <div className="bot-metrics" hidden={compact || tab !== "Hesap"}>
            {[
              ["Cüzdan", snapshot?.account.totalWalletBalance],
              ["Kullanılabilir", snapshot?.account.availableBalance],
              ["Açık kâr / zarar", snapshot?.account.totalUnrealizedProfit],
            ].map(([label, value]) => (
              <div key={label}>
                <small>{label} · USDT</small>
                <strong>
                  {value === undefined
                    ? "—"
                    : new Intl.NumberFormat("tr-TR", {
                        maximumFractionDigits: 2,
                      }).format(Number(value))}
                </strong>
              </div>
            ))}
            <div>
              <small>{manualAccount ? "Veri zamanı · elle yenileme" : "Veri zamanı"}</small>
              <strong className="bot-data-time">
                {snapshot
                  ? new Date(snapshot.observed_at * 1000).toLocaleString('tr-TR')
                  : snapshotIssue ? "Doğrulanamadı" : "—"}
              </strong>
              <small>
                {refreshing && snapshot
                  ? "Yenileniyor · önceki değerler gösteriliyor"
                  : stale
                  ? "Son kayıt · canlı değil"
                  : "Son hesap görüntüsü"}
              </small>
            </div>
          </div>
          <nav
            className="bot-live-nav"
            hidden={compact}
            aria-label="Demo hesap bölümleri"
          >
            {sections.map((t) => (
              <button
                key={t}
                aria-pressed={tab === t}
                onClick={() => setTab(t)}
              >
                {t}
              </button>
            ))}
          </nav>
          {!compact && ["Hesap", "Yeni işlem"].includes(tab) && (
            <div className="bot-live-context">
              <div>
                <strong>{tab === "Hesap" ? "Hesaba genel bakış" : "Yeni işlem oluştur"}</strong>
                <span>
                  {tab === "Hesap"
                    ? "Pozisyonları ve botun yönettiği oturumları buradan takip edin."
                    : "Planı oluşturun, hesap ön kontrolünü inceleyin ve ayrı adımda onaylayın."}
                </span>
              </div>
              {tab === "Hesap" && (
                <button
                  className="bot-new-plan"
                  onClick={() => setTab("Yeni işlem")}
                >
                  Yeni işlem oluştur
                </button>
              )}
            </div>
          )}
          {session.authenticated &&
            tab !== "Geri bildirim" &&
            tab !== "Kayıtlar" &&
            (!snapshot || stale || !status?.execution_enabled) && (
              <div className="bot-live-guidance" role="status">
                <span>
                  {!workerReady
                    ? workerIssue(status)
                    : refreshing
                      ? "Güncel hesap verileri alınıyor…"
                    : snapshotIssue
                    ? "Hesap görünümü doğrulanamadı. Hesabı yenile ile tekrar deneyin."
                    : !snapshot
                    ? manualAccount ? "Elle yenileme açık. Güncel veriler için Hesabı yenile düğmesini kullanın." : "Hesap görünümü bekleniyor."
                    : stale
                      ? "Son alınan hesap görünümü. Pozisyona bağlı işlemler için hesabı yenileyin."
                      : canProtect && !canIncrease
                        ? "Yeni risk kapalı. Hesap ve izinli risk azaltma işlemleri kullanılabilir."
                      : !status?.execution_enabled
                        ? "Salt okunur bağlantı · Hesabı inceleyebilir ve plan önizleyebilirsiniz. Emir gönderimi kapalı."
                        : ""}
                </span>
              </div>
            )}
          <div className="bot-workspace">
            <div
              className="bot-content"
              hidden={compact || tab === "Yeni işlem"}
            >
              {tab === "Geri bildirim" && <BotFeedback />}
              {tab === "Hesap" && (
                <>
                  <label className="bot-check account-refresh">
                    <input type="checkbox" checked={manualAccount} onChange={event=>{
                      const manual=event.target.checked;
                      accountMode(manual);
                      try { window.localStorage.setItem(manualAccountKey,manual?'1':'0'); }
                      catch { /* The preference remains valid for this view. */ }
                      if(!manual && !snapshot && workerReady) void refreshAccount();
                    }}/>
                    Hesabı yalnızca elle yenile
                  </label>
                  <p className="bot-note">{manualAccount
                    ? 'Elle yenileme tüm bot sekmelerinde ve grafik panelinde açık. Bot pozisyonları izlemeye devam eder.'
                    : 'Hesap açılışında gerekirse ve işlem değişikliklerinde yenilenir. Fiyatlar kayıt anına aittir.'}</p>
                  <AccountPositions snapshot={snapshot} stale={stale} now={now} markets={markets} onChart={onChart}
                    refresh={refresh} refreshDisabled={busy || refreshing || !workerReady}
                    analyzeProtection={(payload,done)=>task('ANALYZE_PROTECTION',payload,j=>done(j.result))}
                    reviewProtection={protectiveDisabled ? undefined : (target,basis,change,comparison)=>{
                      const session_id=target.session_id;
                      const payload={...change,session_id,basis,close_position:false};
                      task<BotReviewResult>('PREVIEW_CONTROL',payload,j=>{
                        const r=j.result;
                        if (r.kind!=='CONTROL' || r.account_ref!==snapshot?.account_ref ||
                            !sameProtection(r.payload,payload) ||
                            r.data.session_id!==session_id || r.data.symbol!==target.symbol || r.data.engine!=='v2' ||
                            r.data.plan_ref?.digest!==target.plan_ref.digest || r.data.plan_ref.version!==target.plan_ref.version ||
                            r.data.plan_ref.plan_id!==target.plan_ref.plan_id ||
                            r.data.old_stop!==comparison.old_stop || r.data.old_pnl!==comparison.old_pnl ||
                            r.data.new_pnl!==comparison.new_pnl || r.data.quantity!==comparison.quantity ||
                            r.data.completed_targets!==(comparison.completed_targets??undefined) ||
                            r.data.closed_quantity!==(comparison.closed_quantity??undefined) ||
                            r.data.target!==target.plan.targets?.at(-1)?.price ||
                            ((change.kind==='MOVE_TO_ENTRY'||change.kind==='CHANGE_STOP_POLICY') &&
                              (r.data.entry_stop!==comparison.entry_stop || r.data.new_stop!==comparison.new_stop ||
                              !sameProtection(r.data.levels,target.plan.targets) ||
                              !sameProtection(r.data.stages,comparison.targets) ||
                              !sameProtection(r.data.old_policy,{trailing:target.plan.management?.trailing??null,
                                break_even_after_target:target.plan.management?.break_even_after_target??null}))) ||
                            (change.kind==='CHANGE_TARGETS' && (!sameProtection(r.data.old_targets,target.plan.targets) ||
                              !sameProtection(r.data.stages,comparison.targets)))) {
                          setError('Koruma ön kontrolü karşılaştırmayla eşleşmedi. Hesabı yenileyin.');
                          return;
                        }
                        setReview({job:j,value:r,opener:j.opener});
                      });
                    }}
                    preview={preview} disabled={commandDisabled} pending={refreshing || !!review || !jobsReady}/>
                  <h2>
                    Botun yönettiği oturumlar{" "}
                    <small>{snapshot?.sessions.length ?? "—"}</small>
                  </h2>
                  {snapshot?.sessions.length === 0 && !closedSessions?.length && (
                    <p>Bu günlükte doğrulanmış bot oturumu yok.</p>
                  )}
                  {snapshot?.sessions.map((s) => (
                    <article className="bot-live-session" key={s.session_id}>
                      <strong>
                        {s.symbol} · {s.engine==='grid-v2'?'Yönlü grid':s.engine==='neutral-v2'?'Nötr grid':s.engine} · {s.state==='MANAGING_WITHOUT_STOP'?'İzleniyor · Stop Loss kapalı':s.state}
                      </strong>
                      <details className="bot-technical">
                        <summary>Oturum kimliği</summary>
                        <small>{s.session_id}</small>
                      </details>
                      {['grid-v2','neutral-v2'].includes(s.engine) &&
                        <GridMonitor session={s} now={now} stale={stale}/>}
                      {s.entry_observation && <p>
                        Giriş gerçekleşmesi {s.entry_observation.filled} / {s.entry_observation.quantity}
                        {" · "}{s.entry_observation.status === 'CANCELED' ? 'Kalan giriş iptal edildi' : s.entry_observation.status}
                        {" · "}Dolmayan miktar {s.entry_observation.unfilled}{" · "}
                        {new Date(s.entry_observation.observed_ms).toLocaleString("tr-TR")}
                      </p>}
                      {s.engine === 'v2' && !s.entry_observation && <p>Giriş miktarı henüz doğrulanmadı.</p>}
                      {s.entry_observation?.cancel_pending && <p role="alert">
                        Giriş iptali teyit bekliyor. Kalan miktar hâlâ dolabilir.
                        İptal tekrar gönderilmeyecek. Yönetim ekranında azaltma için ön kontrol yapabilirsiniz.
                        Giriş sonuçlanmadan risk rezervi bırakılmaz.
                      </p>}
                      {s.engine === 'v2' && (s.runtime_health?.state==='EXIT_REQUIRED'
                        ? <p role="alert">Son kontrolde çıkış seviyesi aşıldı. {s.state==='PROTECTED'
                            ? 'Son gözlemde stop emri açık görünüyor.'
                            : 'Etkin stop doğrulanmadı.'} Kapanış henüz doğrulanmadı.</p>
                        : s.state === 'PROTECTED' && <p>Son oturum kaydında stop etkin. Güncel emir durumunu açık pozisyonlardan kontrol edin.</p>)}
                      {s.monitor_paused && (
                        <p role="alert">
                          Otomatik izleme durduruldu; oturumu inceleyin ve salt
                          okunur uzlaştırma sonrası devam edin. Yeniden başlatma
                          bu durumu temizlemez.
                        </p>
                      )}
                      {s.monitor_paused && (
                        <button
                          disabled={busy || !workerReady || queued || !(canProtect || newRiskPreview)}
                          onClick={() =>
                            task<BotReviewResult>(
                              "PREVIEW_CONTROL",
                              {
                                session_id: s.session_id,
                                kind: "RESUME_MONITOR",
                                close_position: false,
                              },
                              (j) => setReview({ job: j, value: j.result, opener: j.opener }),
                            )
                          }
                        >
                          İzlemeye dönüşü incele
                        </button>
                      )}
                      {s.runtime_health && (
                        <small>
                          {s.monitor_pause&&<>Duraklama: {s.monitor_pause.reason??'REVIEW_REQUIRED'} · Borsa kodu: {s.monitor_pause.diagnostic?.code??'—'}<br/></>}
                          {s.runtime_health.read_attempt!=null&&<>Okuma denemesi: {s.runtime_health.read_attempt} · Borsa kodu: {s.runtime_health.diagnostic?.code??'—'}<br/></>}
                          Son izleme: {s.runtime_health.state} ·{" "}
                          {new Date(
                            s.runtime_health.observed_at * 1000,
                          ).toLocaleTimeString("tr-TR")}
                          {s.runtime_health.state==='EXIT_DELIVERY_PENDING'&&<><br/>Çıkış emrinin sonucu doğrulanıyor. Emir tekrar gönderilmeyecek. Güncel miktar doğrulanana kadar yeni azaltma bekliyor.</>}
                          {s.runtime_health.state==='CLEANUP_REQUIRED'&&s.runtime_health.net_position_amount==='0'&&<><br/>Son kontrolde pozisyon sıfır. Emirlerin son durumu doğrulanana kadar risk rezervi tutuluyor.</>}
                          {s.runtime_health.net_position_amount!=null&&<><br/>
                            {now/1000-s.runtime_health.observed_at>=0&&now/1000-s.runtime_health.observed_at<=30
                              ?'Doğrulanan net miktar':'Önceki gözlemdeki net miktar'} {s.runtime_health.net_position_amount}</>}
                          {s.runtime_health.close_status?.map(leg=>{
                            const broker=leg.broker_verified;
                            const lot=broker?.market_lot;
                            const age=now/1000-s.runtime_health!.observed_at;
                            const current=age>=0&&age<=30;
                            const positionRows=snapshot.positions.filter(p=>p.symbol===s.symbol&&p.positionSide===leg.position_side);
                            const positionAge=now/1000-snapshot.observed_at;
                            const position=positionRows.length===1&&positionAge>=0&&positionAge<=30?positionRows[0]:null;
                            return <span key={leg.position_side} style={{display:'block'}}>
                              {leg.position_side}{leg.direction&&leg.direction!==leg.position_side&&' / '+leg.direction}
                              {' · '}{broker?(current?'Doğrulanan miktar ':'Önceki gözlemdeki miktar ')+broker.position_amount:'Borsa durumu doğrulanamadı'}
                              {!broker&&position&&' · Hesap anlık görüntüsündeki miktar '+position.positionAmt}
                              {' · '}Sonraki parça {leg.next_quantity} · Rezerv {leg.reservation_state??'—'}
                              {lot&&<><br/>MARKET min {lot.min_qty} · maks {lot.max_qty} · adım {lot.step_size}</>}
                              {leg.effective_lot&&<><br/>Ortak lot {leg.effective_lot.min_qty}–{leg.effective_lot.max_qty} · adım {leg.effective_lot.step_size}</>}
                              {leg.blocker&&<><br/>Kapanış engeli {leg.blocker}{leg.lot_blocker&&leg.lot_blocker!==leg.blocker&&' · '+leg.lot_blocker}</>}
                              {leg.blocker==='CLOSE_ORDER_PENDING'&&<><br/>Önceki emir hâlâ dolabilir. Ayrıca azaltılabilecek miktar doğrulanmadı.</>}
                              {leg.pending_plan_exit&&<><br/>{current?'Son':'Önceki'} gözlemde bekleyen azaltmaların dolmayan toplamı {leg.pending_plan_exit.remaining}
                                {' · '}Bu emirlerin dışında kalan pozisyon {leg.pending_plan_exit.outside_order}</>}
                              {broker&&<><br/>{current&&broker.protections.every(order=>Number.isInteger(order.broker_algo_id))
                                ?'Doğrulanan borsa korumaları':'Önceki koruma kaydı'} {broker.protections.map(order=>order.type+' '+order.state).join(', ')||'—'}</>}
                              {leg.local_protections?.map(order=><span key={order.client_algo_id} style={{display:'block'}}>
                                Yerel koruma {order.type} · {order.intent_state} · Teslim {order.delivery_status??'—'}
                                {' · Kimlik '+order.client_algo_id}
                                {order.response_code!=null&&' · Yanıt kodu '+order.response_code}
                                {order.last_broker_record&&' · Son kayıtlı borsa durumu '+(order.last_broker_record.state??'—')}
                                {order.observed_broker_record&&order.evidence_status!=='VERIFIED'&&
                                  ' · Doğrulanamayan borsa gözlemi '+order.observed_broker_record.algo_id+' / '+(order.observed_broker_record.state??'—')}
                                {order.evidence_status==='MISSING'&&!order.observed_broker_record&&' · Güncel borsa kanıtı yok'}
                                {order.evidence_reason&&' · '+order.evidence_reason}
                                {order.evidence_source&&' · Kaynak '+({DETAIL:'Emir ayrıntısı',OPEN_LIST:'Açık emir listesi',DETAIL_AND_OPEN_LIST:'Emir ayrıntısı ve açık emir listesi'}[order.evidence_source])}
                                {order.evidence_observed_at!=null&&
                                  ' · '+(current?'Gözlem ':'Önceki gözlem ')+new Date(order.evidence_observed_at*1000).toLocaleTimeString()}
                              </span>)}
                              {leg.pending_orders.map(order=><span key={order.client_order_id} style={{display:'block'}}>
                                Emir {order.client_order_id} · Yerel {order.intent_state??'—'} · Borsa {order.broker_status??'doğrulanmadı'}
                              </span>)}
                            </span>;
                          })}
                        </small>
                      )}
                      <button
                        disabled={protectiveDisabled}
                        onClick={() =>
                          task<BotReviewResult>(
                            "PREVIEW_CONTROL",
                            {
                              session_id: s.session_id,
                              kind: "HALT_ENTRY",
                              close_position: false,
                            },
                            (j) => setReview({ job: j, value: j.result, opener: j.opener }),
                          )
                        }
                      >
                        Yeni girişleri durdur
                      </button>
                      {['grid-v2','neutral-v2'].includes(s.engine) && [false,true].map(close_position=>(
                        <button key={String(close_position)} disabled={protectiveDisabled}
                          onClick={()=>task<BotReviewResult>('PREVIEW_CONTROL',
                            {session_id:s.session_id,kind:'STOP_GRID',close_position},
                            j=>setReview({job:j,value:j.result,opener:j.opener}))}>
                          {close_position?'Gridi durdur ve kapat':'Gridi durdur · korumayı bırak'}
                        </button>
                      ))}
                    </article>
                  ))}
                  {closedSessions}
                </>
              )}
              {tab === "Emirler" && (
                <OpenOrders snapshot={snapshot} stale={stale} preview={preview} disabled={commandDisabled}
                  pending={refreshing || !!review || !jobsReady} onChart={onChart}/>
              )}
              {tab === "Geçmiş" && (
                <IncomeHistory key={snapshot?.account_ref} account={snapshot?.account_ref}
                  disabled={busy || !workerReady || !!snapshotIssue} read={read} />
              )}
              {(tab === "Yönetim" || tab === "Hesap" || tab === "Emirler") && (
                <BotLiveCommands key={tab} section={tab}
                  snapshot={snapshot}
                  symbol={draft.symbol}
                  disabled={commandDisabled}
                  readDisabled={busy || !workerReady}
                  preview={preview}
                  read={read}
                />
              )}
              {tab === "Kayıtlar" && (
                <>
                  <div className="bot-actions">
                    <button onClick={() => setTab("Geri bildirim")}>Geri bildirim</button>
                  </div>
                  <h2>Kalıcı iş günlüğü</h2>
                  <p>
                    Emrin gerçekleşmesi ve oturumun kapanması ayrı doğrulanır. Belirsiz talepler otomatik yeniden gönderilmez.
                  </p>
                  <label className="bot-check"><input type="checkbox" checked={showReadings} onChange={e=>{setShowReadings(e.target.checked);void statusRefresh(e.target.checked);}}/>Otomatik okumaları ve hesaplamaları da göster</label><p className="bot-note">{showReadings?'Son 100 talep gösteriliyor.':'Son 100 işlem talebi gösteriliyor; otomatik okumalar ve hesaplamalar gizli.'}</p>
                  {jobsIssue && <p role="alert">{jobsIssue}</p>}
                  {!jobsIssue&&!jobsReady&&<p role="status">İş kayıtları okunuyor…</p>}
                  {jobsReady&&jobs.length===0&&<p className="bot-empty">Bu filtrede henüz işlem kaydı yok.</p>}
                  <JobRecords receipts={receipts} onDetail={loadJobDetail} />
                  <h2>Borsa komutları</h2>
                  {closedSessions}
                  {snapshot && (
                    <CommandRecords
                      commands={snapshot.commands}
                      disabled={busy || !workerReady}
                      onReconcile={id => void task("RECONCILE", {command_id:id})}
                      onDetail={loadCommandDetail}
                    />
                  )}
                </>
              )}
            </div>
            {(compact || tab === "Yeni işlem") && (
              <>
              {snapshot?.sessions.filter(s => s.state === 'MANAGING_WITHOUT_STOP').map(s => (
                <p key={s.session_id} className="bot-warning" role="status">
                  {s.symbol} pozisyonunda Stop Loss kapalı. Yeni SINGLE girişinde izole teminat ve toplam risk yeniden kontrol edilir.
                </p>
              ))}
              {!busy && !sourceChanged && (!newRiskPreview || !jobsReady || queued) && (
                <p className="bot-note" role="status">
                  Önizleme bekliyor. {queued ? 'Önceki onayın sonucunu İş kayıtları bölümünde izleyin.'
                    : !jobsReady ? 'İş kayıtları henüz doğrulanmadı.'
                    : snapshotIssue || (snapshot?.entry_halted ? 'Yeni girişler durduruldu. Hesap bölümündeki engeli inceleyin.'
                    : !workerReady ? 'İşçi henüz hazır değil.' : 'Yeni giriş için işçi durumunu ve açık oturumları kontrol edin.')}
                </p>
              )}
              <BotPlanForm
                draft={draft}
                onDraft={onDraft}
                symbols={symbols}
                priceFilter={priceFilter}
                pending={busy}
                marketPrice={marketPrice}
                markExpiresAt={quote ? quote.observed_at*1000+15000 : undefined}
                settingsStale={stale}
                balance={balance} balanceExpiresAt={observedMs===null?undefined:observedMs+snapshotLifetimeMs}
                accountSettings={snapshot?.symbol===draft.symbol ? snapshot.settings : undefined}
                commandDisabled={commandDisabled}
                onSettingPreview={command=>{if(!commandDisabled(command.operation))void task<BotReviewResult>("PREVIEW_COMMAND",command,j=>setReview({job:j,value:j.result,opener:j.opener,ticketSetting:true}));}}
                marketPending={refreshing}
                canSave={workerReady && !busy}
                canPreview={!busy && newRiskPreview && jobsReady && !queued && !sourceChanged}
                onPreview={(mode, effectiveDraft) => {
                  task<BotReviewResult>(
                    mode ?? "PREVIEW_PLAN",
                    { draft: draftForServer(effectiveDraft) },
                    (j) => {
                      if (mode === "SAVE_PLAN") {
                        setSnapshot(null);
                        setTab("Kayıtlar");
                      } else setReview({ job: j, value: j.result, opener: j.opener,
                        automaticReference: draft.kind === 'SINGLE' && draft.orderType === 'MARKET' && !draft.entry });
                    },
                  );
                }}
              >{analyticsWork && <BotPlanAnalytics balance={balance} onQuote={data=>acceptAnalysisQuote(analyticsWork,data)} marketPrice={marketPrice} priceTick={priceFilter?.tickSize} key={analyticsWork.owner} owner={analyticsWork.owner} signal={analyticsWork.signal} draft={draft} active={active&&(compact||tab==='Yeni işlem')} enabled={workerReady&&!busy&&!snapshotIssue&&!review} readGate={accountReading} onPending={pending => { if (currentWork(analyticsWork)) analyticsReading.current = pending; }}/>}</BotPlanForm>
              </>
            )}
          </div>
          {sourceChanged && (
            <p role="alert">Kaynak çizim değişti; grafikten yeniden aktarın.</p>
          )}
          {jobsIssue && tab !== "Kayıtlar" && <p role="alert">{jobsIssue}</p>}
          {latestReview && (
            <p role={reviewJobs.some(j => j.job_id === confirmationAttempt?.jobId) ? 'alert' : 'status'}>
              Listede inceleme bekleyen {reviewJobs.length} talep var. Son kayıt{' '}
              {new Date(latestReview.updated_at * 1000).toLocaleString('tr-TR')} · {jobNames[latestReview.action] ?? latestReview.action}
              {' '}<button onClick={() => setTab('Kayıtlar')}>Kayıtları incele</button>
            </p>
          )}
          {queued && (
            <p role="status">
              Onaylı işin sonucu bekleniyor. Kayıtlar bölümünden kontrol edin.
            </p>
          )}
        </>
      )}
      {active && session?.authenticated && review && (
        <BotLiveReview
          key={review.job.job_id}
          review={review.value}
          positionNote={review.positionNote}
          error={error}
          confirmationAttempted={confirmationAttempt?.reviewId===review.job.job_id}
          confirmation={confirmationAttempt?.reviewId===review.job.job_id ? jobs.find(j=>j.job_id===confirmationAttempt.jobId) : undefined}
          onCheckConfirmation={() => void checkConfirmation(review.job.job_id)}
          onShowRecords={()=>{setReview(null);setTab("Kayıtlar");}}
          pending={busy}
          canExecute={reviewCanExecute}
          returnFocus={review.opener}
          fallbackFocus={surface}
          onRepreview={review.value.kind === "PLAN" && newRiskPreview && jobsReady && !sourceChanged &&
              (!review.automaticReference || (marketPrice && review.value.payload.draft.symbol === draft.symbol)) ? () => {
            const previous = review.value;
            if (previous.kind !== "PLAN") return;
            task<BotReviewResult>(previous.payload.authorize_only ? "PREVIEW_PLAN_AUTHORIZATION" : "PREVIEW_PLAN",
              {draft: draftForServer(review.automaticReference && marketPrice
                ? {...previous.payload.draft, entry:marketPrice} : previous.payload.draft)},
              (j) => {setConfirmationAttempt(null);setReview({job:j,value:j.result,opener:review.opener,automaticReference:review.automaticReference});});
          } : undefined}
          onClose={() => setReview(null)}
          onConfirm={() => {
            if (!reviewCanExecute || gate.current || confirmationAttempt?.reviewId===review.job.job_id) return;
            setConfirmationAttempt({reviewId:review.job.job_id});
            void task(
              "CONFIRM",
              {
                review_id: review.job.job_id,
                review_digest: review.value.review_digest,
                account_ref: review.value.account_ref,
                execute_demo: true,
              },
              () => {
                setReview(null);
                accountSerial.current++;
                accountReading.current=false;
                needsNewAccountRead.current=true;
                setRefreshing(false);
                setSnapshot(null);
                setTab(review.ticketSetting ? "Yeni işlem" : "Kayıtlar");
              },
            );
          }}
        />
      )}
    </section>
  );
}
