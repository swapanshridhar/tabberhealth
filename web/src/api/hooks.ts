// TanStack Query hooks for every endpoint the app reads, plus small mutation
// helpers. Keys are arrays starting with a resource name and the person id.

import { useMutation, useQuery, useQueryClient, type QueryKey } from '@tanstack/react-query';
import { api } from './client';
import type {
  AccessList,
  Account,
  Adherence,
  AppState,
  AuditEvent,
  BackupFile,
  BackupSettings,
  Calculator,
  Care,
  Catalog,
  ChatDetail,
  ChatSummary,
  CompareRow,
  Connections,
  ConnectionSettings,
  Cycle,
  Doc,
  DocDetail,
  Doctors,
  Emergency,
  Episode,
  FromHospitals,
  Exercise,
  Health,
  HeldScan,
  Hospital,
  ImagingStudy,
  JournalEntry,
  Me,
  Medication,
  Overview,
  Paperwork,
  Problem,
  ProfileItem,
  Question,
  Reminders,
  ScanImport,
  ScanStudyView,
  Series,
  SettingsAll,
  Summary,
  SupportCountry,
  TimelineEvent,
  Today,
  Usage,
  Visit,
  VisitChanges,
  VisitPrep,
  VisitRecordingState,
  Vital,
  Wellbeing,
} from './types';

export const keys = {
  state: ['state'] as const,
  connections: ['connections'] as const,
  connectionSettings: ['connection-settings'] as const,
  me: ['me'] as const,
  catalog: ['catalog'] as const,
  review: ['review'] as const,
  today: (pid: string) => ['today', pid] as const,
  summary: (pid: string) => ['summary', pid] as const,
  labs: (pid: string) => ['labs', pid] as const,
  series: (pid: string, slug: string, compare?: string) => ['series', pid, slug, compare ?? ''] as const,
  compare: (pid: string, pivot: string) => ['compare', pid, pivot] as const,
  calculators: (pid: string) => ['calculators', pid] as const,
  docs: (pid: string) => ['docs', pid] as const,
  doc: (id: string) => ['doc', id] as const,
  meds: (pid: string) => ['meds', pid] as const,
  adherence: (pid: string, days: number) => ['adherence', pid, days] as const,
  vitals: (pid: string) => ['vitals', pid] as const,
  journal: (pid: string) => ['journal', pid] as const,
  profile: (pid: string) => ['profile', pid] as const,
  emergency: (pid: string) => ['emergency', pid] as const,
  visits: (pid: string) => ['visits', pid] as const,
  imaging: (pid: string) => ['imaging', pid] as const,
  doctors: (pid: string) => ['doctors', pid] as const,
  fromHospitals: (pid: string) => ['from-hospitals', pid] as const,
  reminders: (pid: string) => ['reminders', pid] as const,
  prep: (pid: string, vid: string) => ['prep', pid, vid] as const,
  visitChanges: (pid: string, vid: string) => ['visit-changes', pid, vid] as const,
  recording: (pid: string, vid: string) => ['recording', pid, vid] as const,
  questions: (pid: string) => ['questions', pid] as const,
  episodes: (pid: string) => ['episodes', pid] as const,
  timeline: (pid: string) => ['timeline', pid] as const,
  chats: (pid: string) => ['chats', pid] as const,
  chat: (pid: string, cid: string) => ['chat', pid, cid] as const,
  access: (pid: string) => ['access', pid] as const,
  myReminders: ['my-reminders'] as const,
  audit: (pid: string) => ['audit', pid] as const,
  settings: ['settings'] as const,
  supportLines: ['support-lines'] as const,
  accounts: ['accounts'] as const,
  backups: ['backups'] as const,
  health: ['health'] as const,
  problems: ['problems'] as const,
  usage: ['usage'] as const,
  wellbeing: (pid: string, days: number) => ['wellbeing', pid, days] as const,
  cycle: (pid: string) => ['cycle', pid] as const,
  detect: ['detect'] as const,
  providers: ['providers'] as const,
  chatAI: (pid: string) => ['chat-ai', pid] as const,
  paperwork: (pid: string) => ['paperwork', pid] as const,
  care: (pid: string) => ['care', pid] as const,
  exercise: (pid: string) => ['exercise', pid] as const,
};

const P = (pid: string) => `/people/${pid}`;

export const useAppState = () => useQuery({ queryKey: keys.state, queryFn: () => api.get<AppState>('/state'), staleTime: 30_000 });
export const useMe = (enabled = true) =>
  useQuery({ queryKey: keys.me, queryFn: () => api.get<Me>('/me'), enabled, staleTime: 60_000 });
export const useCatalog = () =>
  useQuery({ queryKey: keys.catalog, queryFn: () => api.get<Catalog>('/catalog'), staleTime: Infinity });

export const useReviewQueue = (poll = false) =>
  useQuery({
    queryKey: keys.review,
    queryFn: () => api.get<{ documents: Doc[]; scans: HeldScan[] }>('/review'),
    refetchInterval: (q) => {
      const docs = q.state.data?.documents ?? [];
      return poll || docs.some((d) => d.status === 'queued' || d.status === 'processing') ? 2500 : false;
    },
    // only while something is being read: to tell a phone that has moved on to another app
    refetchIntervalInBackground: !poll,
  });

export const useToday = (pid: string) =>
  useQuery({
    queryKey: keys.today(pid),
    queryFn: () => api.get<Today>(`${P(pid)}/today`),
    enabled: !!pid,
    refetchInterval: (q) => (q.state.data?.needs_review.processing ? 4000 : false),
  });

export const useLabs = (pid: string) =>
  useQuery({ queryKey: keys.labs(pid), queryFn: () => api.get<Overview>(`${P(pid)}/labs`), enabled: !!pid });

export const useSeries = (pid: string, slug: string, compare?: string) =>
  useQuery({
    queryKey: keys.series(pid, slug, compare),
    queryFn: () => api.get<Series>(`${P(pid)}/labs/${encodeURIComponent(slug)}${compare ? `?compare=${compare}` : ''}`),
    placeholderData: (prev) => (prev && prev.analyte === slug ? prev : undefined),
  });

export const useCompare = (pid: string, pivot: string | null) =>
  useQuery({
    queryKey: keys.compare(pid, pivot ?? ''),
    queryFn: () => api.get<{ pivot: string; rows: CompareRow[] }>(`${P(pid)}/compare?pivot=${pivot}`),
    enabled: !!pivot,
  });

export const useCalculators = (pid: string) =>
  useQuery({ queryKey: keys.calculators(pid), queryFn: () => api.get<{ calculators: Calculator[]; note: string | null }>(`${P(pid)}/calculators`) });

export const useDocuments = (pid: string) =>
  useQuery({
    queryKey: keys.docs(pid),
    queryFn: () => api.get<{ documents: Doc[] }>(`${P(pid)}/documents`),
    refetchInterval: (q) =>
      (q.state.data?.documents ?? []).some((d) => d.status === 'queued' || d.status === 'processing') ? 2500 : false,
  });

export const useDocument = (id: string) =>
  useQuery({
    queryKey: keys.doc(id),
    queryFn: () => api.get<DocDetail>(`/documents/${id}`),
    refetchInterval: (q) => {
      const s = q.state.data?.document.status;
      return s === 'queued' || s === 'processing' ? 2500 : false;
    },
  });

export const useMeds = (pid: string) =>
  useQuery({ queryKey: keys.meds(pid), queryFn: () => api.get<{ current: Medication[]; past: Medication[] }>(`${P(pid)}/medications`) });

export const useAdherence = (pid: string, days = 30) =>
  useQuery({ queryKey: keys.adherence(pid, days), queryFn: () => api.get<Adherence>(`${P(pid)}/medications/adherence?days=${days}`) });

export const useVitals = (pid: string) =>
  useQuery({ queryKey: keys.vitals(pid), queryFn: () => api.get<{ vitals: Vital[] }>(`${P(pid)}/vitals`) });

export const useJournal = (pid: string) =>
  useQuery({ queryKey: keys.journal(pid), queryFn: () => api.get<{ entries: JournalEntry[] }>(`${P(pid)}/journal`) });

export const useProfile = (pid: string) =>
  useQuery({ queryKey: keys.profile(pid), queryFn: () => api.get<{ items: ProfileItem[] }>(`${P(pid)}/profile`) });

export const useEmergency = (pid: string) =>
  useQuery({ queryKey: keys.emergency(pid), queryFn: () => api.get<Emergency>(`${P(pid)}/emergency`) });

export const useDoctors = (pid: string) => useQuery({ queryKey: keys.doctors(pid), queryFn: () => api.get<Doctors>(`${P(pid)}/doctors`) });

export const useImaging = (pid: string) =>
  useQuery({ queryKey: keys.imaging(pid), queryFn: () => api.get<{ studies: ImagingStudy[]; modalities: Record<string, string> }>(`${P(pid)}/imaging`) });

/** Scan files on their way in, and scans waiting for someone to say whose they are. */
export const useScans = (pid: string) =>
  useQuery({
    queryKey: ['scans', pid],
    queryFn: () => api.get<{ imports: ScanImport[]; held: HeldScan[]; max_bytes: number }>(`${P(pid)}/scans`),
    refetchInterval: (q) => ((q.state.data?.imports ?? []).some((i) => i.status === 'queued' || i.status === 'reading') ? 2500 : false),
  });

export const useScanStudy = (pid: string, id: string) =>
  useQuery({ queryKey: ['scan', pid, id], queryFn: () => api.get<ScanStudyView>(`${P(pid)}/scans/${id}`), retry: false });

export const useScanSeries = (pid: string, id: string, series: string | null) =>
  useQuery({
    queryKey: ['scan-series', pid, id, series],
    queryFn: () => api.get<{ images: { id: string; frames: number }[] }>(`${P(pid)}/scans/${id}/series/${series}`),
    enabled: !!series,
  });

export const useReminders = (pid: string) =>
  useQuery({ queryKey: keys.reminders(pid), queryFn: () => api.get<Reminders>(`${P(pid)}/reminders`) });

export const useFromHospitals = (pid: string) =>
  useQuery({ queryKey: keys.fromHospitals(pid), queryFn: () => api.get<FromHospitals>(`${P(pid)}/from-hospitals`) });

export const useVisits = (pid: string) =>
  useQuery({ queryKey: keys.visits(pid), queryFn: () => api.get<{ upcoming: Visit[]; past: Visit[] }>(`${P(pid)}/visits`) });

export const usePrep = (pid: string, vid: string) =>
  useQuery({ queryKey: keys.prep(pid, vid), queryFn: () => api.get<VisitPrep>(`${P(pid)}/visits/${vid}/prep`) });

export const useVisitChanges = (pid: string, vid: string) =>
  useQuery({ queryKey: keys.visitChanges(pid, vid), queryFn: () => api.get<VisitChanges>(`${P(pid)}/visits/${vid}/changes`) });

/** A visit's recordings and their words. While one is on its way to becoming words, it's asked again every few seconds. */
export const useRecording = (pid: string, vid: string) =>
  useQuery({
    queryKey: keys.recording(pid, vid),
    queryFn: () => api.get<VisitRecordingState>(`${P(pid)}/visits/${vid}/recording`),
    refetchInterval: (q) => (q.state.data?.recordings.some((r) => r.status === 'queued' || r.status === 'working') ? 3000 : false),
  });

export const useSummary = (pid: string) => useQuery({ queryKey: keys.summary(pid), queryFn: () => api.get<Summary>(`${P(pid)}/summary`) });

export const useQuestions = (pid: string) =>
  useQuery({ queryKey: keys.questions(pid), queryFn: () => api.get<{ questions: Question[] }>(`${P(pid)}/questions`) });

export const useEpisodes = (pid: string) =>
  useQuery({ queryKey: keys.episodes(pid), queryFn: () => api.get<{ episodes: Episode[] }>(`${P(pid)}/episodes`) });

export const useTimeline = (pid: string) =>
  useQuery({ queryKey: keys.timeline(pid), queryFn: () => api.get<{ events: TimelineEvent[] }>(`${P(pid)}/timeline`) });

export const useChats = (pid: string) =>
  useQuery({ queryKey: keys.chats(pid), queryFn: () => api.get<{ chats: ChatSummary[] }>(`${P(pid)}/chats`) });

export const useChat = (pid: string, cid: string | undefined) =>
  useQuery({
    queryKey: keys.chat(pid, cid ?? ''),
    queryFn: () => api.get<ChatDetail>(`${P(pid)}/chats/${cid}`),
    enabled: !!cid,
  });

export const useAccess = (pid: string) =>
  useQuery({ queryKey: keys.access(pid), queryFn: () => api.get<AccessList>(`${P(pid)}/access`) });

export const useAudit = (pid: string, enabled = true) =>
  useQuery({ queryKey: keys.audit(pid), queryFn: () => api.get<{ events: AuditEvent[] }>(`${P(pid)}/audit`), enabled });

export const useSettings = (enabled = true) =>
  useQuery({ queryKey: keys.settings, queryFn: () => api.get<SettingsAll>('/settings'), enabled });

export const useSupportLines = () =>
  useQuery({ queryKey: keys.supportLines, queryFn: () => api.get<{ country: SupportCountry | null }>('/support-lines'), staleTime: 300_000 });

export const useAccounts = (enabled = true) =>
  useQuery({ queryKey: keys.accounts, queryFn: () => api.get<{ accounts: Account[] }>('/accounts'), enabled });

/** Names and emails only; any signed-in account may read it, to share a record. */
export const useAccountDirectory = (enabled = true) =>
  useQuery({
    queryKey: [...keys.accounts, 'directory'],
    queryFn: () => api.get<{ accounts: Pick<Account, 'id' | 'name' | 'email'>[] }>('/accounts/directory'),
    enabled,
  });

export const useBackups = (enabled = true, refetchInterval: number | false = false) =>
  useQuery({
    queryKey: keys.backups,
    queryFn: () => api.get<{ backups: BackupFile[]; settings: BackupSettings }>('/backup'),
    enabled,
    refetchInterval,
  });

export const usePaperwork = (pid: string, kind: string, q: string) =>
  useQuery({
    queryKey: [...keys.paperwork(pid), kind, q],
    queryFn: () => api.get<Paperwork>(`${P(pid)}/paperwork?${new URLSearchParams({ ...(kind !== 'all' ? { kind } : {}), ...(q ? { q } : {}) })}`),
    placeholderData: (prev, before) => (before?.queryKey[1] === pid ? prev : undefined), // another week or search, not another person
    // The words on a new paper are read in the background; search finds them once that's done.
    refetchInterval: (query) => (query.state.data?.reading ? 3000 : false),
  });
export const useCare = (pid: string) => useQuery({ queryKey: keys.care(pid), queryFn: () => api.get<Care>(`${P(pid)}/care`) });

export const useExercise = (pid: string, week: string | null, enabled = true) =>
  useQuery({
    queryKey: [...keys.exercise(pid), week ?? ''],
    queryFn: () => api.get<Exercise>(`${P(pid)}/exercise${week ? `?week=${week}` : ''}`),
    placeholderData: (prev, before) => (before?.queryKey[1] === pid ? prev : undefined), // another week or search, not another person
    enabled,
  });

export const useCycle = (pid: string) => useQuery({ queryKey: keys.cycle(pid), queryFn: () => api.get<Cycle>(`${P(pid)}/cycle`) });

export const useWellbeing = (pid: string, days = 180) =>
  useQuery({ queryKey: keys.wellbeing(pid, days), queryFn: () => api.get<Wellbeing>(`${P(pid)}/wellbeing?days=${days}`) });

export const useUsage = (enabled = true) =>
  useQuery({ queryKey: keys.usage, queryFn: () => api.get<Usage>('/usage'), enabled, staleTime: 60_000 });

/** Checks run in the worker: while one is going, look again every two seconds. */
export const useHospitals = (enabled: boolean) =>
  useQuery({ queryKey: ['hospitals'], queryFn: () => api.get<{ hospitals: Hospital[]; updated: string | null; shared_secret: boolean; uses_secrets: boolean }>('/connections/hospitals'), enabled, staleTime: 3_600_000 });

export const useConnections = () =>
  useQuery({
    queryKey: keys.connections,
    queryFn: () => api.get<Connections>('/connections'),
    refetchInterval: (q) => (q.state.data?.people.some((p) => p.connections.some((c) => c.checking)) ? 2_000 : 60_000),
  });

export const useConnectionSettings = (enabled = true) =>
  useQuery({ queryKey: keys.connectionSettings, queryFn: () => api.get<ConnectionSettings>('/settings/connections'), enabled });

export const useProblems = (enabled = true) =>
  useQuery({ queryKey: keys.problems, queryFn: () => api.get<{ problems: Problem[] }>('/problems'), enabled, refetchInterval: 30_000 });

export const useHealth = (enabled = true) =>
  useQuery({ queryKey: keys.health, queryFn: () => api.get<Health>('/health'), enabled, refetchInterval: 15_000 });

/**
 * A mutation that invalidates the given keys when it settles. Pages use this
 * for writes where an optimistic update isn't worth the code.
 */
export function useAction<TArgs, TOut = unknown>(fn: (args: TArgs) => Promise<TOut>, invalidate: QueryKey[] = []) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSettled: () => Promise.all(invalidate.map((k) => qc.invalidateQueries({ queryKey: k }))),
  });
}

/** Invalidate everything that summarises a person's record. */
export function invalidatePerson(qc: ReturnType<typeof useQueryClient>, pid: string) {
  for (const k of ['today', 'summary', 'labs', 'series', 'compare', 'docs', 'timeline', 'calculators', 'prep', 'visit-changes', 'imaging', 'scans', 'reminders', 'paperwork', 'care', 'exercise', 'vitals']) {
    qc.invalidateQueries({ queryKey: [k, pid] });
  }
  qc.invalidateQueries({ queryKey: keys.review });
}
