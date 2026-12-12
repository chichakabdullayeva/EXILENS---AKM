import {
  ArrowRight, BadgeCheck, BellRing, Building2, DatabaseZap, EyeOff, FileBarChart2, FileWarning, Fingerprint, Gauge, Globe2,
  KeyRound, LockKeyhole, Radar, ShieldCheck, type LucideIcon,
} from 'lucide-react';
import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import analysisDark from '../assets/landing/analysis-dark.jpg';
import findingsDark from '../assets/landing/findings-dark.jpg';
import overviewDark from '../assets/landing/overview-dark.jpg';
import overviewLight from '../assets/landing/overview-light.jpg';
import { Brand, BrandMark } from '../components/Brand';
import { LanguageSelector } from '../components/LanguageSelector';
import { DetectionFeed, GridBackdrop, MaskedEvidenceCard, Reveal, useCycle, useReducedMotion } from '../components/MarketingVisuals';
import { ThemeSelector } from '../components/ThemeSelector';
import { useI18n } from '../i18n/I18nProvider';
import { useAuth } from '../state/AuthProvider';
import { useTheme } from '../state/ThemeProvider';

const SOURCES = ['Public Telegram channels', 'Paste sites', 'Forums', 'GitHub', 'Certificate Transparency', 'Known data breaches', 'Reddit'];

const FEATURES: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Radar, title: 'Automatic monitoring',
    text: 'Verify your domain once. EXILENS watches public Telegram channels, paste sites, forums, GitHub and certificate logs for you, with no sources to configure.' },
  { icon: DatabaseZap, title: 'Known data breaches', text: 'Your company email addresses are checked against known data breaches.' },
  { icon: FileWarning, title: 'Leak dump analysis', text: 'Upload a leaked file and see at once which of your emails, domains and secrets it contains.' },
  { icon: Gauge, title: 'Risk scoring and ownership', text: 'Every finding gets a risk level and an attribution decision, so the team knows what to fix first.' },
  { icon: BellRing, title: 'Instant alerts', text: 'Email, Telegram and signed webhooks the moment something is found; Jira for investigations.' },
  { icon: FileBarChart2, title: 'Reports', text: 'A weekly summary for the team and exportable reports for management.' },
];

const STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Building2, title: 'Create a workspace', text: 'Sign up with email or Google. No servers, no installation.' },
  { icon: Globe2, title: 'Verify your domain', text: 'Add one DNS TXT record; monitoring starts automatically.' },
  { icon: BellRing, title: 'Act on alerts', text: 'Review findings, open investigations and record decisions.' },
];

const SECURITY: { icon: LucideIcon; label: string }[] = [
  { icon: EyeOff, label: 'Evidence is masked by default' },
  { icon: Fingerprint, label: 'Secret fingerprints are hashed in your browser' },
  { icon: LockKeyhole, label: 'Every workspace is isolated' },
  { icon: KeyRound, label: 'Two-factor sign-in and Google sign-in' },
  { icon: ShieldCheck, label: 'Approved public sources only' },
  { icon: BadgeCheck, label: 'Integration keys are stored encrypted' },
];

const SCREENS = [
  { id: 'overview', label: 'Overview', src: overviewDark, alt: 'EXILENS overview: risk counters, findings over time and severity distribution' },
  { id: 'findings', label: 'Findings', src: findingsDark, alt: 'EXILENS findings list with masked indicators, risk and source' },
  { id: 'analysis', label: 'Analysis', src: analysisDark, alt: 'EXILENS analysis: timeline, risk distribution and findings by source' },
  { id: 'light', label: 'Light theme', src: overviewLight, alt: 'EXILENS overview in the light theme' },
] as const;

/** Signed in: straight to the platform. Signed out: to the sign-in page. */
function PlatformButton({ large = false }: { large?: boolean }) {
  const { t } = useI18n();
  const { status } = useAuth();
  const size = large ? 'px-4 py-2 text-sm' : '';
  return status === 'authenticated' ? (
    <Link to="/overview" className={`ex-btn-primary ${size}`} data-testid={large ? undefined : 'landing-open-platform'}>
      {t('Open the platform')} <ArrowRight className="h-4 w-4" aria-hidden="true" />
    </Link>
  ) : (
    <Link to="/login" className={`ex-btn-primary ${size}`} data-testid={large ? undefined : 'landing-sign-in'}>
      {t('Sign in')} <ArrowRight className="h-4 w-4" aria-hidden="true" />
    </Link>
  );
}

/** A product screen in a plain window frame: a hairline border and a title bar, no glow. */
function Screenshot({ src, alt, className = '' }: { src: string; alt: string; className?: string }) {
  return (
    <figure className={`overflow-hidden rounded border border-ink-600 bg-[var(--ex-card)] ${className}`}>
      <div className="flex h-7 items-center gap-1.5 border-b border-ink-700 bg-[var(--ex-th)] px-3" aria-hidden="true">
        <span className="h-2 w-2 rounded-full bg-ink-600" /><span className="h-2 w-2 rounded-full bg-ink-600" /><span className="h-2 w-2 rounded-full bg-ink-600" />
        <span className="ml-3 font-mono text-[11px] text-zinc-500">exilens.site</span>
      </div>
      <img src={src} alt={alt} width={1440} height={900} loading="lazy" className="block w-full" />
    </figure>
  );
}

/** The hero screen starts tipped back and settles flat as it scrolls up into view (still with reduced motion). */
function TiltedScreenshot({ src, alt }: { src: string; alt: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const [progress, setProgress] = useState(1);
  useEffect(() => {
    if (reduced) { setProgress(1); return undefined; }
    let frame = 0;
    const measure = () => {
      frame = 0;
      const node = ref.current;
      if (!node) return;
      const top = node.getBoundingClientRect().top;
      const vh = window.innerHeight || 1;
      setProgress(Math.min(1, Math.max(0, (vh - top) / (vh * 0.75))));
    };
    const onScroll = () => { if (!frame) frame = window.requestAnimationFrame(measure); };
    measure();
    window.addEventListener('scroll', onScroll, { passive: true });
    window.addEventListener('resize', onScroll);
    return () => { window.removeEventListener('scroll', onScroll); window.removeEventListener('resize', onScroll); window.cancelAnimationFrame(frame); };
  }, [reduced]);
  const eased = 1 - (1 - progress) ** 2;
  const style: CSSProperties = reduced ? {} : {
    transform: `perspective(1800px) rotateX(${(1 - eased) * 16}deg) scale(${0.93 + eased * 0.07})`,
    transformOrigin: '50% 0%',
  };
  return (
    <div ref={ref} style={style} className="will-change-transform">
      <Screenshot src={src} alt={alt} className="shadow-[0_40px_80px_-40px_rgb(0_0_0/0.6)]" />
    </div>
  );
}

/** A section: a numbered heading on the left rule, content on the right (stacks on phones). */
function Section({ id, index, title, intro, children }: { id?: string; index: string; title: string; intro?: string; children: ReactNode }) {
  return (
    <section id={id} className="mx-auto max-w-6xl scroll-mt-20 px-4 py-16 sm:px-6">
      <div className="grid gap-8 border-t border-ink-700 pt-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,2.2fr)]">
        <Reveal>
          <p className="font-mono text-xs text-accent-400">{index}</p>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-white sm:text-[28px] sm:leading-9">{title}</h2>
          {intro && <p className="mt-3 text-[15px] leading-6 text-zinc-400">{intro}</p>}
        </Reveal>
        <div className="min-w-0">{children}</div>
      </div>
    </section>
  );
}

export default function LandingPage() {
  const { t } = useI18n();
  const { status } = useAuth();
  const [screen, setScreen] = useState<(typeof SCREENS)[number]['id']>('overview');
  const current = SCREENS.find((item) => item.id === screen)!;
  const anonymous = status !== 'authenticated';
  const light = useTheme().theme === 'light';
  const navLink = 'rounded px-2.5 py-1.5 hover:bg-ink-800 hover:text-white';
  const checking = useCycle(SOURCES.length, 1400);
  const rise = (delay: number) => ({ style: { '--d': `${delay}ms` } as CSSProperties });

  return (
    <div className="min-h-screen bg-[var(--ex-page)]" data-testid="landing">
      <header className="sticky top-0 z-40 border-b border-t-2 border-b-ink-700 border-t-accent-500 bg-[var(--ex-chrome)]">
        <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4 sm:px-6">
          <Link to="/" className="shrink-0">
            {/* On phones only the mark is shown; the name stays readable for screen readers. */}
            <span className="sr-only sm:hidden">exilens</span>
            <span className="sm:hidden"><BrandMark size={28} /></span>
            <span className="hidden sm:block"><Brand compact /></span>
          </Link>
          <nav className="ml-4 hidden items-center gap-0.5 text-[13px] text-zinc-300 md:flex" aria-label={t('Page sections')}>
            <a href="#features" className={navLink}>{t('Features')}</a>
            <a href="#screens" className={navLink}>{t('Screens')}</a>
            <a href="#how" className={navLink}>{t('How it works')}</a>
            <a href="#security" className={navLink}>{t('Security')}</a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <ThemeSelector />
            <LanguageSelector />
            <PlatformButton />
          </div>
        </div>
      </header>

      <main>
        {/* Hero: the claim and what is watched on the left, example detections on the right, the product underneath. */}
        <section className="relative overflow-hidden border-b border-ink-700">
          <GridBackdrop scan />
          <div className="relative mx-auto max-w-6xl px-4 pb-16 pt-14 sm:px-6 sm:pt-20">
            <div className="grid gap-12 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] lg:items-center">
              <div>
                <p {...rise(0)} className="ex-rise flex items-center gap-2 font-mono text-xs uppercase tracking-[0.14em] text-zinc-400">
                  <span className="h-1.5 w-1.5 bg-accent-500" aria-hidden="true" />{t('Threat intelligence platform')}
                </p>
                <h1 {...rise(90)} className="ex-rise mt-5 max-w-3xl text-[38px] font-semibold leading-[1.06] tracking-tight text-white sm:text-[58px]">
                  {t('See leaked company data before attackers use it')}
                </h1>
                <p {...rise(180)} className="ex-rise mt-6 max-w-xl text-base leading-7 text-zinc-300 sm:text-[17px]">
                  {t('EXILENS monitors the open web and leak sources for your domains, emails and secrets, scores every finding and alerts your team, automatically.')}
                </p>
                <div {...rise(270)} className="ex-rise mt-8 flex flex-wrap items-center gap-2">
                  {anonymous ? (
                    <>
                      <Link to="/register" className="ex-btn-primary px-5 py-2.5 text-sm" data-testid="landing-register">
                        {t('Create a workspace')} <ArrowRight className="h-4 w-4" aria-hidden="true" />
                      </Link>
                      <Link to="/login" className="ex-btn-secondary px-5 py-2.5 text-sm">{t('Sign in')}</Link>
                    </>
                  ) : <PlatformButton large />}
                </div>
                <div {...rise(360)} className="ex-rise mt-10 border-t border-ink-700 pt-4">
                  <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-500">{t('Sources EXILENS watches')}</p>
                  <ul className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1.5 text-[13px] text-zinc-300" aria-label={t('Sources EXILENS watches')}>
                    {SOURCES.map((source, index) => (
                      <li key={source} className={`flex items-center gap-1.5 transition-colors duration-500 ${index === checking ? 'text-white' : ''}`}>
                        <span aria-hidden="true" className={`h-1 w-1 rounded-full transition-colors duration-500 ${index === checking
                          ? 'ex-live-dot bg-accent-500' : 'bg-zinc-500'}`} />{t(source)}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
              <div {...rise(240)} className="ex-rise"><DetectionFeed /></div>
            </div>
            <div className="mt-16">
              <TiltedScreenshot src={light ? overviewLight : overviewDark} alt={t(light ? SCREENS[3].alt : SCREENS[0].alt)} />
            </div>
          </div>
        </section>

        <Section id="features" index="01" title={t('Everything a security team needs to catch leaks')}
          intro={t('One platform from discovery to decision. No scripts, no servers, no manual source lists.')}>
          <div className="grid gap-px overflow-hidden rounded border border-ink-700 bg-ink-700 sm:grid-cols-2">
            {FEATURES.map((feature, index) => (
              <Reveal key={feature.title} as="article" delay={(index % 2) * 90 + Math.floor(index / 2) * 70}
                className="group relative bg-[var(--ex-card)] p-5 hover:bg-[var(--ex-th)]">
                <span aria-hidden="true" className="absolute inset-y-0 left-0 w-0.5 origin-top scale-y-0 bg-accent-500 transition-transform duration-300 group-hover:scale-y-100" />
                <h3 className="flex items-center gap-2.5 text-[15px] font-semibold text-white">
                  <feature.icon className="h-4 w-4 text-accent-400" strokeWidth={1.75} aria-hidden="true" />{t(feature.title)}
                </h3>
                <p className="mt-2 text-[13px] leading-6 text-zinc-400">{t(feature.text)}</p>
              </Reveal>
            ))}
          </div>
        </Section>

        <Section id="screens" index="02" title={t('See it in action')} intro={t('Real screens of the platform with synthetic demo data.')}>
          <div className="mb-4 flex gap-4 overflow-x-auto border-b border-ink-700" role="group" aria-label={t('Screens')}>
            {SCREENS.map((item) => (
              <button key={item.id} type="button" aria-pressed={item.id === screen} onClick={() => setScreen(item.id)}
                data-testid={`landing-screen-${item.id}`}
                className={`-mb-px whitespace-nowrap border-b-2 px-0.5 py-2 text-[13px] font-medium transition-colors ${item.id === screen
                  ? 'border-accent-500 text-white' : 'border-transparent text-zinc-400 hover:text-zinc-200'}`}>
                {t(item.label)}
              </button>
            ))}
          </div>
          <Reveal><div key={current.id} className="ex-rise"><Screenshot src={current.src} alt={t(current.alt)} /></div></Reveal>
        </Section>

        <Section id="how" index="03" title={t('Up and running in minutes')}>
          <Reveal>
          <ol className="relative grid gap-8 md:grid-cols-3 md:gap-6">
            <span aria-hidden="true" className="absolute left-4 right-4 top-4 hidden h-px bg-ink-600 md:block" />
            <span aria-hidden="true" className="ex-draw absolute left-4 right-4 top-4 hidden h-px bg-accent-500 md:block" />
            {STEPS.map((step, index) => (
              <Reveal as="li" key={step.title} delay={200 + index * 380} className="relative">
                <span className={`relative flex h-8 w-8 items-center justify-center rounded-full border font-mono text-xs ${index === 0
                  ? 'border-accent-500 bg-accent-500 text-snow' : 'border-ink-600 bg-[var(--ex-page)] text-zinc-300'}`}>
                  {String(index + 1).padStart(2, '0')}
                </span>
                <h3 className="mt-4 flex items-center gap-2.5 text-[15px] font-semibold text-white">
                  <step.icon className="h-4 w-4 text-zinc-400" strokeWidth={1.75} aria-hidden="true" />{t(step.title)}
                </h3>
                <p className="mt-2 text-[13px] leading-6 text-zinc-400">{t(step.text)}</p>
              </Reveal>
            ))}
          </ol>
          </Reveal>
        </Section>

        <Section id="security" index="04" title={t('Built for sensitive data')}
          intro={t('A leak monitoring tool must not become a leak itself. EXILENS keeps evidence masked and every customer separate.')}>
          <div className="grid gap-4 md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
            <ul className="divide-y divide-ink-700 rounded border border-ink-700 bg-[var(--ex-card)]">
              {SECURITY.map((item, index) => (
                <Reveal as="li" key={item.label} delay={index * 70} className="flex items-center gap-3 px-4 py-2.5 text-[13px] text-zinc-200">
                  <item.icon className="h-4 w-4 shrink-0 text-accent-400" strokeWidth={1.75} aria-hidden="true" />
                  {t(item.label)}
                </Reveal>
              ))}
            </ul>
            <Reveal delay={150}><MaskedEvidenceCard /></Reveal>
          </div>
        </Section>

        <section className="mx-auto max-w-6xl px-4 pb-20 pt-4 sm:px-6">
          <Reveal className="relative overflow-hidden rounded border border-ink-700 bg-[var(--ex-chrome)]">
            <GridBackdrop scan />
            <div className="relative flex flex-wrap items-center justify-between gap-6 border-l-2 border-accent-500 px-8 py-10">
              <div>
                <h2 className="text-2xl font-semibold tracking-tight text-white sm:text-[28px]">{t('Start monitoring your company today')}</h2>
                <p className="mt-2 text-[15px] text-zinc-400">{t('Create a workspace, verify your domain and let EXILENS do the watching.')}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                {anonymous && (
                  <Link to="/register" className="ex-btn-primary px-5 py-2.5 text-sm">
                    {t('Create a workspace')} <ArrowRight className="h-4 w-4" aria-hidden="true" />
                  </Link>
                )}
                {anonymous ? <Link to="/login" className="ex-btn-secondary px-5 py-2.5 text-sm">{t('Sign in')}</Link> : <PlatformButton large />}
              </div>
            </div>
          </Reveal>
        </section>
      </main>

      <footer className="border-t border-ink-700 bg-[var(--ex-chrome)]">
        <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 text-[13px] sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)] sm:px-6">
          <div>
            <Brand />
            <p className="mt-4 max-w-sm text-zinc-400">{t('One platform from discovery to decision. No scripts, no servers, no manual source lists.')}</p>
          </div>
          <nav aria-label="EXILENS">
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-500">EXILENS</p>
            <ul className="mt-3 space-y-2 text-zinc-300">
              <li><a href="#features" className="hover:text-white">{t('Features')}</a></li>
              <li><a href="#screens" className="hover:text-white">{t('Screens')}</a></li>
              <li><a href="#how" className="hover:text-white">{t('How it works')}</a></li>
              <li><a href="#security" className="hover:text-white">{t('Security')}</a></li>
            </ul>
          </nav>
          <nav aria-label={t('Legal')}>
            <p className="font-mono text-[11px] uppercase tracking-[0.14em] text-zinc-500">{t('Legal')}</p>
            <ul className="mt-3 space-y-2 text-zinc-300">
              <li><Link to="/terms" className="hover:text-white">{t('Terms of Service')}</Link></li>
              <li><Link to="/privacy" className="hover:text-white">{t('Privacy Policy')}</Link></li>
            </ul>
          </nav>
        </div>
        <div className="border-t border-ink-700">
          <p className="mx-auto max-w-6xl px-4 py-4 font-mono text-[11px] text-zinc-500 sm:px-6">© 2026 EXILENS</p>
        </div>
      </footer>
    </div>
  );
}
