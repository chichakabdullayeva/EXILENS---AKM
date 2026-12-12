import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
// @ts-expect-error -- plain ESM helper shared with the CLI check
import { usedKeys } from '../../scripts/i18n-keys.mjs';
import { ApiError, buildQuery, request, setCsrfToken, setUnauthorizedHandler } from '../api/client';
import { filterQuery } from '../api/endpoints';
import { DataTable } from '../components/DataTable';
import { GlobalSearch } from '../components/GlobalSearch';
import { LanguageSelector } from '../components/LanguageSelector';
import { SeverityBadge, StatusBadge } from '../components/ui';
import { ToastProvider } from '../components/Toast';
import { hasTranslation, I18nProvider, translate, useI18n } from '../i18n/I18nProvider';
import { LoginPage } from '../pages/AuthPages';
import { AuthProvider } from '../state/AuthProvider';
import { DEFAULT_FILTERS, FiltersProvider } from '../state/FiltersProvider';

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const fetchMock = vi.fn();
beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  setCsrfToken(null);
});
afterEach(() => {
  vi.unstubAllGlobals();
  setUnauthorizedHandler(null);
});

describe('localization', () => {
  it('fills placeholders and translates into Azerbaijani and Russian', () => {
    expect(translate('en', '{count} matching findings', { count: 3 })).toBe('3 matching findings');
    expect(translate('az', 'Findings')).toBe('Tapıntılar');
    expect(translate('ru', 'Findings')).toBe('Находки');
    expect(translate('ru', 'An unknown message')).toBe('An unknown message');
  });

  it('has an Azerbaijani and Russian entry for every key the app uses', () => {
    const missing = (usedKeys() as string[]).filter((key) => !hasTranslation(key));
    expect(missing).toEqual([]);
  });

  it('keeps placeholders intact in every translation', () => {
    for (const key of usedKeys() as string[]) {
      const tokens = key.match(/\{\w+\}/g) ?? [];
      for (const locale of ['az', 'ru'] as const) {
        const text = translate(locale, key);
        for (const token of tokens) expect(text, `${locale}: ${key}`).toContain(token);
      }
    }
  });
});

describe('API client', () => {
  it('builds repeated query parameters and drops empty values', () => {
    expect(buildQuery({ risk: ['HIGH', 'LOW'], q: '', page: 2, demo: false, none: null })).toBe('?risk=HIGH&risk=LOW&page=2&demo=false');
  });

  it('sends the CSRF header on state changes only and never puts it in the URL', async () => {
    setCsrfToken('token-123');
    fetchMock.mockResolvedValue(json({ ok: true }));
    await request('/assets');
    await request('/assets', { method: 'POST', body: { kind: 'Domain' } });
    const [getUrl, getInit] = fetchMock.mock.calls[0];
    const [postUrl, postInit] = fetchMock.mock.calls[1];
    expect(getInit.headers['X-CSRF-Token']).toBeUndefined();
    expect(postInit.headers['X-CSRF-Token']).toBe('token-123');
    expect(postInit.credentials).toBe('same-origin');
    expect(`${getUrl}${postUrl}`).not.toContain('token-123');
  });

  it('raises typed errors and signals an expired session', async () => {
    const expired = vi.fn();
    setUnauthorizedHandler(expired);
    fetchMock.mockResolvedValue(json({ error: { status: 401, message: 'Your session has expired. Sign in again.' } }, 401));
    await expect(request('/workspace')).rejects.toMatchObject({ status: 401, message: 'Your session has expired. Sign in again.' });
    expect(expired).toHaveBeenCalledOnce();
    fetchMock.mockResolvedValue(json({ error: { status: 422, message: 'Check the highlighted fields.', fields: [{ field: 'value', message: 'x' }] } }, 422));
    const error = (await request('/assets', { method: 'POST', body: {} }).catch((e: unknown) => e)) as ApiError;
    expect(error).toBeInstanceOf(ApiError);
    expect(error.fields).toHaveLength(1);
  });

  it('reports an unreachable service without leaking details', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch http://internal'));
    await expect(request('/workspace')).rejects.toMatchObject({ status: 0, message: 'The EXILENS service could not be reached.' });
  });

  it('omits default filters from the query', () => {
    expect(filterQuery(DEFAULT_FILTERS)).toMatchObject({ risk: undefined, source: undefined, attribution: undefined });
    expect(filterQuery({ ...DEFAULT_FILTERS, risk: ['HIGH'] }).risk).toEqual(['HIGH']);
  });
});

describe('components', () => {
  it('renders translated severity and status badges', () => {
    render(<I18nProvider initial="ru"><SeverityBadge risk="HIGH" /><StatusBadge label="Verified" tone="success" /></I18nProvider>);
    expect(screen.getByText('Высокий')).toBeInTheDocument();
    expect(screen.getByText('Подтверждено')).toBeInTheDocument();
  });

  it('shows the empty state for an empty table', () => {
    render(<I18nProvider initial="en"><DataTable caption="x" rows={[]} rowKey={() => 1} columns={[]} empty={<p>Nothing here</p>} /></I18nProvider>);
    expect(screen.getByText('Nothing here')).toBeInTheDocument();
  });

  it('switches language from the flag-only selector', () => {
    render(<I18nProvider initial="en"><LanguageSelector /><Probe /></I18nProvider>);
    expect(screen.getByTestId('probe')).toHaveTextContent('Findings');
    fireEvent.click(screen.getByTestId('language-selector'));
    fireEvent.click(screen.getByTestId('language-az'));
    expect(screen.getByTestId('probe')).toHaveTextContent('Tapıntılar');
    expect(window.localStorage.getItem('exilens.locale')).toBe('az');
    expect(screen.getByTestId('language-selector')).not.toHaveTextContent(/Azərbaycan/);
  });
});

function Probe() {
  const { t } = useI18n();
  return <span data-testid="probe">{t('Findings')}</span>;
}

describe('global search', () => {
  function renderSearch() {
    return render(
      <I18nProvider initial="en"><FiltersProvider><MemoryRouter><GlobalSearch /></MemoryRouter></FiltersProvider></I18nProvider>,
    );
  }

  it('opens with Ctrl+K, debounces the server query, groups results and closes with Escape', async () => {
    fetchMock.mockResolvedValue(json({ query: 'trai', total: 1, groups: [{ category: 'indicators', more: false, items: [{
      category: 'indicators', key: 'finding:1:indicators', title: '#1 · tr***@training.example', detail: 'training.example',
      severity: 'HIGH', state: null, source: 'pastebin', page: 'findings', record_id: 1 }] }] }));
    renderSearch();
    act(() => { fireEvent.keyDown(window, { key: 'k', ctrlKey: true }); });
    const input = await screen.findByTestId('global-search-input');
    fireEvent.change(input, { target: { value: 't' } });
    fireEvent.change(input, { target: { value: 'tr' } });
    fireEvent.change(input, { target: { value: 'trai' } });
    await waitFor(() => expect(screen.getByText('#1 · tr***@training.example')).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(fetchMock.mock.calls[0][0])).toContain('/api/v1/search?q=trai');
    expect(screen.getByText('Masked indicators')).toBeInTheDocument();
    fireEvent.keyDown(input, { key: 'Escape' });
    await waitFor(() => expect(screen.queryByTestId('global-search-input')).not.toBeInTheDocument());
  });

  it('matches navigation pages locally and shows an empty state', async () => {
    fetchMock.mockResolvedValue(json({ query: 'zz', total: 0, groups: [] }));
    renderSearch();
    fireEvent.click(screen.getByTestId('global-search'));
    const input = await screen.findByTestId('global-search-input');
    fireEvent.change(input, { target: { value: 'report' } });
    await waitFor(() => expect(screen.getByRole('option', { name: /Reports/ })).toBeInTheDocument());
    fireEvent.change(input, { target: { value: 'zzzz' } });
    await waitFor(() => expect(screen.getByText('No results in this workspace.')).toBeInTheDocument());
  });
});

describe('login page', () => {
  function renderLogin() {
    fetchMock.mockResolvedValueOnce(json({ error: { status: 401, message: 'x' } }, 401));
    return render(
      <I18nProvider initial="en"><ToastProvider><MemoryRouter><AuthProvider><LoginPage /></AuthProvider></MemoryRouter></ToastProvider></I18nProvider>,
    );
  }

  it('validates the email before calling the API', async () => {
    renderLogin();
    fireEvent.change(screen.getByTestId('login-email'), { target: { value: 'not-an-email' } });
    fireEvent.change(screen.getByTestId('login-password'), { target: { value: 'secret-value-1' } });
    fireEvent.click(screen.getByTestId('login-submit'));
    expect(await screen.findByText('Enter a valid email address.')).toBeInTheDocument();
    // Only the initial session probe and the public sign-in options; the invalid address never reaches /auth/login.
    const paths = fetchMock.mock.calls.map(([url]) => String(url));
    expect(paths).toHaveLength(2);
    expect(paths.some((url) => url.endsWith('/auth/session'))).toBe(true);
    expect(paths.some((url) => url.endsWith('/auth/options'))).toBe(true);
    expect(paths.some((url) => url.includes('/auth/login'))).toBe(false);
  });

  it('shows a uniform error and clears the password after a failed sign-in', async () => {
    renderLogin();
    fetchMock.mockResolvedValueOnce(json({ error: { status: 401, message: 'Invalid login.' } }, 401));
    fireEvent.change(screen.getByTestId('login-email'), { target: { value: 'a@b.example' } });
    fireEvent.change(screen.getByTestId('login-password'), { target: { value: 'secret-value-1' } });
    fireEvent.click(screen.getByTestId('login-submit'));
    expect(await screen.findByTestId('login-error')).toHaveTextContent('Sign-in failed');
    expect(screen.getByTestId('login-password')).toHaveValue('');
  });

  it('toggles password visibility', () => {
    renderLogin();
    const field = screen.getByTestId('login-password');
    expect(field).toHaveAttribute('type', 'password');
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }));
    expect(field).toHaveAttribute('type', 'text');
  });
});
