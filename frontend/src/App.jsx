import React, { useEffect, useState, Suspense } from 'react';
import { lazyRetry } from './utils/lazyRetry';
import ErrorBoundary from './components/Common/ErrorBoundary';

const StudentApp = lazyRetry(() => import('./components/Student/StudentApp'));
const FacultyView = lazyRetry(() => import('./components/Faculty/FacultyView'));
const UnlockPortal = lazyRetry(() => import('./components/Student/UnlockPortal'));
const PlatformAdminApp = lazyRetry(() => import('./components/PlatformAdmin/PlatformAdminApp'));
const PublicSiteApp = lazyRetry(() => import('./components/PublicSite/PublicSiteApp'));

const getHostMode = () => {
  if (typeof window === 'undefined') return 'tenant';
  const meta = document.querySelector('meta[name="ep-host-mode"]')?.getAttribute('content');
  if (meta === 'platform' || meta === 'public' || meta === 'tenant') return meta;
  if ((window.location.hostname || '').toLowerCase().startsWith('admin.')) return 'platform';
  return 'tenant';
};

const getRoute = () => {
  const mode = getHostMode();
  if (mode === 'platform') return 'platform';
  if (mode === 'public') return 'public';
  const path = window.location.pathname.toLowerCase();
  const hash = window.location.hash.toLowerCase();
  if (path.startsWith('/unlock')) return 'unlock';
  if (path.startsWith('/faculty')) return 'faculty';
  if (hash === '#unlock' || hash.startsWith('#/unlock')) return 'unlock';
  if (hash === '#faculty' || hash.startsWith('#/faculty')) return 'faculty';
  return 'student';
};

export default function App() {
  const [route, setRoute] = useState(getRoute);

  useEffect(() => {
    const handleNavigation = () => setRoute(getRoute());
    window.addEventListener('popstate', handleNavigation);
    window.addEventListener('hashchange', handleNavigation);
    return () => {
      window.removeEventListener('popstate', handleNavigation);
      window.removeEventListener('hashchange', handleNavigation);
    };
  }, []);

  return (
    <ErrorBoundary>
      <Suspense
        fallback={
          <div className="stu-center" style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', gap: 14 }}>
            <div className="spinner" style={{ width: 36, height: 36 }} />
            <div style={{ fontSize: '0.9rem', color: '#64748b', fontWeight: 600 }}>Loading portal...</div>
          </div>
        }
      >
        {route === 'platform' ? (
          <PlatformAdminApp />
        ) : route === 'public' ? (
          <PublicSiteApp />
        ) : route === 'unlock' ? (
          <UnlockPortal />
        ) : route === 'faculty' ? (
          <FacultyView />
        ) : (
          <StudentApp />
        )}
      </Suspense>
    </ErrorBoundary>
  );
}
