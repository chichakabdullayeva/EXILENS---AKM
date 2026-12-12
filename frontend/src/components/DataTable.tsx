import { ChevronLeft, ChevronRight } from 'lucide-react';
import type { ReactNode } from 'react';
import { useI18n } from '../i18n/I18nProvider';

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  className?: string;
  hideBelow?: 'sm' | 'md' | 'lg' | 'xl';
}

const HIDE = { sm: 'hidden sm:table-cell', md: 'hidden md:table-cell', lg: 'hidden lg:table-cell', xl: 'hidden xl:table-cell' };

export function DataTable<T>({ columns, rows, rowKey, onRowClick, caption, empty, testId }: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  onRowClick?: (row: T) => void;
  caption: string;
  empty?: ReactNode;
  testId?: string;
}) {
  if (!rows.length && empty) return <>{empty}</>;
  return (
    <div className="-mx-1 overflow-x-auto px-1">
      <table className="ex-table w-full border-collapse" data-testid={testId}>
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-ink-700">
            {columns.map((column) => (
              <th key={column.key} scope="col" className={`${column.hideBelow ? HIDE[column.hideBelow] : ''} ${column.className ?? ''}`}>
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={rowKey(row)}
              className={`border-b border-ink-700/60 last:border-0 ${onRowClick ? 'cursor-pointer hover:bg-white/[0.025] focus-within:bg-white/[0.025]' : ''}`}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
              onKeyDown={onRowClick ? (event) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault();
                  onRowClick(row);
                }
              } : undefined}
              tabIndex={onRowClick ? 0 : undefined}
            >
              {columns.map((column) => (
                <td key={column.key} className={`${column.hideBelow ? HIDE[column.hideBelow] : ''} ${column.className ?? ''}`}>
                  {column.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pagination({ page, pageSize, total, onPage }: {
  page: number; pageSize: number; total: number; onPage: (page: number) => void;
}) {
  const { t } = useI18n();
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total ? (page - 1) * pageSize + 1 : 0;
  const to = Math.min(page * pageSize, total);
  return (
    <nav className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm text-zinc-400" aria-label={t('Pagination')}>
      <span>{t('{from}–{to} of {total}', { from, to, total })}</span>
      <div className="flex items-center gap-2">
        <button type="button" className="ex-btn-secondary px-2.5" onClick={() => onPage(page - 1)} disabled={page <= 1}
          aria-label={t('Previous page')}>
          <ChevronLeft className="h-4 w-4" aria-hidden="true" />
        </button>
        <span className="tabular-nums text-zinc-300">{t('Page {page} of {pages}', { page, pages })}</span>
        <button type="button" className="ex-btn-secondary px-2.5" onClick={() => onPage(page + 1)} disabled={page >= pages}
          aria-label={t('Next page')}>
          <ChevronRight className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </nav>
  );
}
