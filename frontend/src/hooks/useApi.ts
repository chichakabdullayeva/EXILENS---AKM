import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';

export interface ApiState<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/** Load data whenever `deps` change; responses from superseded requests are ignored. */
export function useApi<T>(loader: () => Promise<T>, deps: unknown[]): ApiState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  const sequence = useRef(0);

  useEffect(() => {
    const id = ++sequence.current;
    setLoading(true);
    setError(null);
    loader()
      .then((result) => {
        if (id === sequence.current) setData(result);
      })
      .catch((err: unknown) => {
        if (id !== sequence.current) return;
        setError(err instanceof ApiError ? err : new ApiError(0, 'Something went wrong. Try again.'));
      })
      .finally(() => {
        if (id === sequence.current) setLoading(false);
      });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const reload = useCallback(() => setTick((value) => value + 1), []);
  return { data, error, loading, reload };
}

export function useDebounced<T>(value: T, delay = 250): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

/** Run a mutation with pending state; errors are returned for display, never thrown to React. */
export function useAction() {
  const [pending, setPending] = useState(false);
  const run = useCallback(async <T,>(action: () => Promise<T>): Promise<{ ok: true; value: T } | { ok: false; error: ApiError }> => {
    setPending(true);
    try {
      return { ok: true, value: await action() };
    } catch (err) {
      return { ok: false, error: err instanceof ApiError ? err : new ApiError(0, 'Something went wrong. Try again.') };
    } finally {
      setPending(false);
    }
  }, []);
  return { pending, run };
}
