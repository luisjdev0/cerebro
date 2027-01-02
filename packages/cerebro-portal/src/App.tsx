import { Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { ConnectReturn } from './components/ConnectReturn';
import { Shell } from './components/Shell';
import { useAuth } from './lib/auth';
import { RETURN_PATH } from './lib/calendarSync';
import { PANEL_PATHS } from './lib/shell';
import { Login } from './pages/Login';

// The session is required here; which screens it may open (admin only, its modules) is up to Shell.
function SignedIn() {
  const { session } = useAuth();
  const location = useLocation();
  // Remember where the person was so signing back in lands there, not on the home page.
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Shell key={session.name} />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path={RETURN_PATH} element={<ConnectReturn />} />
      {/* The shell draws the screens itself, as tabs: the routes only say which URLs exist. */}
      <Route element={<SignedIn />}>
        <Route index element={null} />
        {Object.values(PANEL_PATHS).map((path) => (
          <Route key={path} path={path} element={null} />
        ))}
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
