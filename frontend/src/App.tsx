import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { AppShell } from './components/Shell';
import { LoadingState } from './components/ui';
import { ForcedPasswordChangePage, LoginPage, RegisterPage } from './pages/AuthPages';
import { ConfirmEmailChangePage, ForgotPasswordPage, ResetPasswordPage, VerifyEmailPage, VerifyEmailPendingPage } from './pages/EmailPages';
import { AcceptInvitationPage, GoogleSignupPage, MfaRequiredPage } from './pages/TeamPages';
import { useAuth } from './state/AuthProvider';
import { FiltersProvider } from './state/FiltersProvider';
import { WorkspaceProvider } from './state/WorkspaceProvider';

const OverviewPage = lazy(() => import('./pages/OverviewPage'));
const FindingsPage = lazy(() => import('./pages/FindingsPage'));
const AssetsPage = lazy(() => import('./pages/AssetsPage'));
const AttackSurfacePage = lazy(() => import('./pages/AttackSurfacePage'));
const DarkWebPage = lazy(() => import('./pages/DarkWebPage'));
const SourcesPage = lazy(() => import('./pages/SourcesPage'));
const InvestigationsPage = lazy(() => import('./pages/InvestigationsPage'));
const ClustersPage = lazy(() => import('./pages/ClustersPage'));
const AlertsPage = lazy(() => import('./pages/AlertsPage'));
const AnalysisPage = lazy(() => import('./pages/AnalysisPage'));
const ReportsPage = lazy(() => import('./pages/ReportsPage'));
const SettingsPage = lazy(() => import('./pages/SettingsPage'));
const AdminConsole = lazy(() => import('./pages/AdminPage'));
const LegalPage = lazy(() => import('./pages/LegalPage'));
const LandingPage = lazy(() => import('./pages/LandingPage'));

function Workspace() {
  return (
    <FiltersProvider>
      <WorkspaceProvider>
        <AppShell>
          <Suspense fallback={<LoadingState />}>
            <Routes>
              <Route path="/overview" element={<OverviewPage />} />
              <Route path="/findings" element={<FindingsPage />} />
              <Route path="/assets" element={<AssetsPage />} />
              <Route path="/attack-surface" element={<AttackSurfacePage />} />
              <Route path="/dark-web" element={<DarkWebPage />} />
              <Route path="/sources" element={<SourcesPage />} />
              <Route path="/investigations" element={<InvestigationsPage />} />
              <Route path="/clusters" element={<ClustersPage />} />
              <Route path="/alerts" element={<AlertsPage />} />
              <Route path="/analysis" element={<AnalysisPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<Navigate to="/overview" replace />} />
            </Routes>
          </Suspense>
        </AppShell>
      </WorkspaceProvider>
    </FiltersProvider>
  );
}

export default function App() {
  const { status, mustChangePassword, emailVerified, mfaSetupRequired } = useAuth();
  const location = useLocation();
  if (status === 'loading') {
    return <div className="flex min-h-screen items-center justify-center bg-[var(--ex-page)]"><LoadingState /></div>;
  }
  if (location.pathname === '/') {
    // Public home page for everyone; its button opens the sign-in page or, when signed in, the platform.
    return (
      <Suspense fallback={<div className="flex min-h-screen items-center justify-center bg-[var(--ex-page)]"><LoadingState /></div>}>
        <LandingPage />
      </Suspense>
    );
  }
  if (location.pathname === '/terms' || location.pathname === '/privacy') {
    // Public pages: readable before registration and from inside the workspace.
    return (
      <Suspense fallback={<LoadingState />}>
        <LegalPage kind={location.pathname === '/terms' ? 'terms' : 'privacy'} />
      </Suspense>
    );
  }
  // Email links work signed in or out.
  if (location.pathname === '/verify-email') return <VerifyEmailPage />;
  if (location.pathname === '/reset-password') return <ResetPasswordPage />;
  if (location.pathname === '/confirm-email-change') return <ConfirmEmailChangePage />;
  if (location.pathname === '/accept-invite') return <AcceptInvitationPage />;
  if (location.pathname === '/register/google' && status === 'anonymous') return <GoogleSignupPage />;
  if (location.pathname === '/forgot-password' && status === 'anonymous') return <ForgotPasswordPage />;
  const admin = location.pathname === '/admin' || location.pathname.startsWith('/admin/');
  if (admin && status === 'anonymous') {
    // The admin console has its own sign-in page; every other admin address leads there.
    return location.pathname === '/admin/login' ? <LoginPage variant="admin" /> : <Navigate to="/admin/login" replace />;
  }
  if (status === 'anonymous') {
    return (
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/register" element={<RegisterPage />} />
        <Route path="*" element={<Navigate to="/login" replace state={{ from: location.pathname }} />} />
      </Routes>
    );
  }
  if (mustChangePassword) return <ForcedPasswordChangePage />;
  if (!emailVerified) return <VerifyEmailPendingPage />;
  if (mfaSetupRequired) return <MfaRequiredPage />;
  if (admin) {
    if (location.pathname === '/admin/login') return <Navigate to="/admin" replace />;
    return (
      <Suspense fallback={<div className="flex min-h-screen items-center justify-center bg-[var(--ex-page)]"><LoadingState /></div>}>
        <Routes><Route path="/admin/*" element={<AdminConsole />} /></Routes>
      </Suspense>
    );
  }
  if (location.pathname === '/login' || location.pathname === '/register') {
    return <Navigate to="/overview" replace />;
  }
  return <Workspace />;
}
