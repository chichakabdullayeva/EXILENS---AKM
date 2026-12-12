import markUrl from '../assets/exilens-mark.svg';
import { useI18n } from '../i18n/I18nProvider';

/** The original EXILENS hexagon mark, not a redrawn copy. */
export function BrandMark({ size = 36, className = '' }: { size?: number; className?: string }) {
  return <img src={markUrl} width={size} height={size} alt="" aria-hidden="true" className={`shrink-0 ${className}`} />;
}

/** Lowercase "exilens." wordmark with the crimson dot and the platform subtitle. */
export function Wordmark({ large = false, compact = false }: { large?: boolean; compact?: boolean }) {
  const { t } = useI18n();
  return (
    <span className="flex flex-col justify-center leading-none">
      <span className="flex items-baseline">
        <span className={`${large ? 'text-[28px]' : 'text-[17px]'} font-bold lowercase tracking-tight text-white`}>exilens</span>
        <span
          aria-hidden="true"
          className={`${large ? 'ml-[2px] h-[7px] w-[7px]' : 'ml-[1.5px] h-[5px] w-[5px]'} inline-block rounded-full bg-crimson-500`}
        />
      </span>
      {!compact && (
        <span className={`${large ? 'mt-2 text-[10px]' : 'mt-1 text-[8px]'} font-bold uppercase tracking-[0.2em] text-zinc-400`}>
          {t('Threat intelligence platform')}
        </span>
      )}
    </span>
  );
}

/** `compact` is the top-bar form: a smaller mark and no subtitle. */
export function Brand({ large = false, compact = false }: { large?: boolean; compact?: boolean }) {
  return (
    <span className={`flex items-center ${compact ? 'gap-2' : 'gap-2.5'}`} aria-label="EXILENS">
      <BrandMark size={large ? 48 : compact ? 22 : 28} />
      <Wordmark large={large} compact={compact} />
    </span>
  );
}
