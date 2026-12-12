import { Bell, Eye, FileSearch, GitMerge, Globe, Radar, Scale, UserCheck } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { Link } from 'react-router-dom';
import { api } from '../api/endpoints';
import type { ExposureTimeline as Timeline, TimelineKind } from '../api/types';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { ErrorState, LoadingState } from './ui';

const KINDS: Record<TimelineKind, { icon: LucideIcon; tone: string }> = {
  published: { icon: Globe, tone: 'text-zinc-400' },
  detected: { icon: Radar, tone: 'text-sky-300' },
  seen_again: { icon: Eye, tone: 'text-zinc-300' },
  also_seen: { icon: Bell, tone: 'text-amber-300' },
  correlated: { icon: GitMerge, tone: 'text-violet-300' },
  review: { icon: UserCheck, tone: 'text-emerald-300' },
  cluster_decision: { icon: Scale, tone: 'text-emerald-300' },
  investigation: { icon: FileSearch, tone: 'text-sky-300' },
};

/** Lag between publication and detection, in words. */
export function lagText(hours: number | null, t: (key: string, values?: Record<string, string | number>) => string): string | null {
  if (hours === null) return null;
  if (hours < 1) return t('Detected within an hour of publication.');
  if (hours < 48) return t('Detected {n} hours after publication.', { n: Math.round(hours) });
  return t('Detected {n} days after publication.', { n: Math.round(hours / 24) });
}

/** The exposure's life in order: published, detected, seen again elsewhere, correlated, reviewed, investigated. */
export function ExposureTimelineView({ data }: { data: Timeline }) {
  const { t, formatDate } = useI18n();
  const translated = (values: Record<string, string>) =>
    Object.fromEntries(Object.entries(values).map(([key, value]) => [key, key === 'title' || key === 'name' ? value : t(value)]));
  const lag = lagText(data.summary.detection_lag_hours, t);
  if (!data.events.length) return <p className="text-xs text-zinc-400">{t('No recorded events yet.')}</p>;
  return (
    <div data-testid="exposure-timeline">
      <p className="mb-3 text-xs text-zinc-400">
        {t('Events: {count} ({first} – {last}).', {
          count: data.summary.events, first: formatDate(data.summary.first_event ?? ''), last: formatDate(data.summary.last_event ?? ''),
        })}
        {lag && <> {lag}</>}
      </p>
      <ol className="relative space-y-3 border-l border-ink-700 pl-5">
        {data.events.map((event, index) => {
          const { icon: Icon, tone } = KINDS[event.kind] ?? KINDS.detected;
          return (
            <li key={`${event.kind}-${index}`} className="relative text-sm">
              <span className="absolute -left-[29px] top-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-ink-900">
                <Icon className={`h-3.5 w-3.5 ${tone}`} aria-hidden="true" />
              </span>
              <p className="text-zinc-200">{t(event.text, translated(event.values))}</p>
              <p className="ex-mono mt-0.5 text-xs text-zinc-500">
                {event.at ? formatDate(event.at) : t('Time not recorded')}
                {event.actor && <> · {event.actor}</>}
                {event.indicator && <> · {event.indicator}</>}
                {event.finding_id !== undefined && event.kind === 'also_seen' && <> · {t('Finding #{id}', { id: event.finding_id })}</>}
              </p>
              {event.note && <p className="mt-0.5 text-xs text-zinc-400">{event.note}</p>}
              {event.case_id !== undefined && event.kind === 'investigation' && (
                <Link to={`/investigations?id=${event.case_id}`} className="text-xs text-sky-300 underline underline-offset-2 hover:text-sky-200">
                  {t('Open investigation')}
                </Link>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function FindingTimeline({ id }: { id: number }) {
  const timeline = useApi(() => api.findingTimeline(id), [id]);
  if (timeline.error) return <ErrorState message={timeline.error.message} onRetry={timeline.reload} />;
  if (!timeline.data) return <LoadingState />;
  return <ExposureTimelineView data={timeline.data} />;
}

export function ClusterTimeline({ id }: { id: number }) {
  const timeline = useApi(() => api.clusterTimeline(id), [id]);
  if (timeline.error) return <ErrorState message={timeline.error.message} onRetry={timeline.reload} />;
  if (!timeline.data) return <LoadingState />;
  return <ExposureTimelineView data={timeline.data} />;
}
