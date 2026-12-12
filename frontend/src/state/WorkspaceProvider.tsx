import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api } from '../api/endpoints';
import type { WorkspaceInfo } from '../api/types';
import { useFilters } from './FiltersProvider';

interface WorkspaceValue {
  workspace: WorkspaceInfo | null;
  isOwner: boolean;
  version: number;
  /** Ask every page and the shell to reload after a change. */
  bump: () => void;
}

const WorkspaceContext = createContext<WorkspaceValue | null>(null);

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { filters } = useFilters();
  const [workspace, setWorkspace] = useState<WorkspaceInfo | null>(null);
  const [version, setVersion] = useState(0);

  const refresh = useCallback(() => {
    api.workspace(filters.include_demo).then(setWorkspace).catch(() => undefined);
  }, [filters.include_demo]);

  useEffect(() => {
    refresh();
  }, [refresh, version]);

  const value = useMemo<WorkspaceValue>(() => ({
    workspace,
    isOwner: workspace?.role === 'Owner',
    version,
    bump: () => setVersion((v) => v + 1),
  }), [workspace, version]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}

export function useWorkspace(): WorkspaceValue {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error('useWorkspace must be used inside WorkspaceProvider');
  return value;
}

/** For components also used outside a workspace (the admin console): null when there is no WorkspaceProvider. */
export function useOptionalWorkspace(): WorkspaceValue | null {
  return useContext(WorkspaceContext);
}
