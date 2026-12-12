import { ArrowRight, Check, ChevronDown, ChevronUp } from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/endpoints';
import { useApi } from '../hooks/useApi';
import { useI18n } from '../i18n/I18nProvider';
import { useWorkspace } from '../state/WorkspaceProvider';
import { pathFor } from './navigation';

const COLLAPSE_KEY = 'exilens.onboardingCollapsed';

/** Setup checklist. Every tick comes from the server's view of the workspace, never from clicks in the UI. */
export function OnboardingChecklist() {
  const { t } = useI18n();
  const { isOwner, version } = useWorkspace();
  const state = useApi(() => api.onboarding(), [version]);
  const [collapsed, setCollapsed] = useState(() => window.localStorage.getItem(COLLAPSE_KEY) === '1');
  useEffect(() => window.localStorage.setItem(COLLAPSE_KEY, collapsed ? '1' : '0'), [collapsed]);
  const data = state.data;
  if (!data || data.complete) return null;
  const percent = Math.round((data.done / data.total) * 100);
  const nextStep = data.steps.find((step) => !step.done && (isOwner || !step.owner_only));

  return (
    <section className="ex-card" data-testid="onboarding" aria-labelledby="onboarding-title">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
        <h2 id="onboarding-title" className="text-[13px] font-semibold text-white">{t('Set up your workspace')}</h2>
        <div className="flex items-center gap-2.5">
          <div className="h-1 w-28 overflow-hidden rounded-sm bg-ink-700" role="progressbar" aria-valuenow={percent}
            aria-valuemin={0} aria-valuemax={100} aria-label={t('Setup progress')}>
            <div className="h-full bg-accent-500 transition-all" style={{ width: `${percent}%` }} />
          </div>
          <span className="font-mono text-xs text-zinc-400">{t('{done} of {total} steps complete', { done: data.done, total: data.total })}</span>
        </div>
        <div className="ml-auto flex items-center gap-2">
          {nextStep && (
            <Link to={pathFor(nextStep.page)} className="flex items-center gap-1 text-[13px] text-accent-400 hover:text-accent-300" data-testid="onboarding-next">
              {t('Next step')}: {t(nextStep.title)} <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Link>
          )}
          <button type="button" className="ex-btn-ghost p-1.5" onClick={() => setCollapsed(!collapsed)}
            aria-expanded={!collapsed} aria-label={collapsed ? t('Show checklist') : t('Hide checklist')}>
            {collapsed ? <ChevronDown className="h-4 w-4" aria-hidden="true" /> : <ChevronUp className="h-4 w-4" aria-hidden="true" />}
          </button>
        </div>
      </header>
      {!collapsed && (
        <ol className="grid border-t border-ink-700 sm:grid-cols-2 xl:grid-cols-3">
          {data.steps.map((step, index) => (
            <li key={step.id}>
              <Link to={pathFor(step.page)} data-testid={`onboarding-${step.id}`} data-done={step.done}
                className={`flex items-center gap-2.5 px-4 py-2 text-[13px] hover:bg-[var(--ex-row-hover)] ${step.done ? 'text-zinc-500' : 'text-zinc-200'}`}>
                {step.done
                  ? <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" aria-label={t('Done')} />
                  : <span className="w-3.5 shrink-0 text-center font-mono text-xs text-zinc-500" aria-label={t('To do')}>{index + 1}</span>}
                <span className={step.done ? 'line-through decoration-zinc-600' : ''}>{t(step.title)}</span>
                {step.owner_only && !isOwner && !step.done && <span className="ml-auto text-xs text-zinc-400">{t('Owner')}</span>}
              </Link>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
