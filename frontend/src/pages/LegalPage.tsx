import { ArrowLeft } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Brand } from '../components/Brand';
import { LanguageSelector } from '../components/LanguageSelector';
import { useI18n } from '../i18n/I18nProvider';
import { legalDocument, type LegalKind } from '../lib/legalText';
import { useAuth } from '../state/AuthProvider';

/** Public Terms of Service and Privacy Policy (reachable signed in or out). */
export default function LegalPage({ kind }: { kind: LegalKind }) {
  const { t, locale } = useI18n();
  const { status } = useAuth();
  const doc = legalDocument(kind, locale);
  const other: LegalKind = kind === 'terms' ? 'privacy' : 'terms';
  return (
    <div className="min-h-screen bg-[var(--ex-page)] px-4 py-8 sm:px-8">
      <div className="mx-auto max-w-3xl">
        <header className="mb-8 flex items-center justify-between gap-4">
          <Brand />
          <LanguageSelector />
        </header>
        <article className="ex-card p-6 sm:p-10" data-testid={`legal-${kind}`}>
          <h1 className="text-2xl font-semibold text-white">{doc.title}</h1>
          <p className="mt-1 text-sm text-zinc-400">{doc.updated}</p>
          <div className="mt-8 space-y-7">
            {doc.sections.map((section) => (
              <section key={section.heading}>
                <h2 className="text-base font-semibold text-white">{section.heading}</h2>
                {section.body.map((paragraph) => (
                  <p key={paragraph.slice(0, 40)} className="mt-2 text-sm leading-6 text-zinc-300">{paragraph}</p>
                ))}
              </section>
            ))}
          </div>
          <footer className="mt-10 flex flex-wrap items-center justify-between gap-3 border-t border-ink-700 pt-6 text-sm">
            <Link to={status === 'authenticated' ? '/overview' : '/login'} className="inline-flex items-center gap-1.5 text-zinc-300 hover:text-white">
              <ArrowLeft className="h-4 w-4" aria-hidden="true" /> {status === 'authenticated' ? t('Back to EXILENS') : t('Back to sign in')}
            </Link>
            <Link to={`/${other}`} className="text-accent-400 hover:text-accent-300">
              {other === 'terms' ? t('Terms of Service') : t('Privacy Policy')}
            </Link>
          </footer>
        </article>
      </div>
    </div>
  );
}
