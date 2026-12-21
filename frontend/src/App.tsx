import { createContext, useContext, useEffect, useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { api, Me } from './api';
import Shell from './Shell';
import Register from './pages/Register';
import Apps from './pages/Apps';
import Install from './pages/Install';
import People from './admin/People';
import Devices from './admin/Devices';
import { AppDetail, SourceApps, SourcesList, VersionHistory } from './admin/Sources';
import Jobs from './admin/Jobs';
import Reports from './admin/Reports';
import Audit from './admin/Audit';

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext);

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => { api.me().then(setMe).catch(() => { /* 401 redirects */ }); }, []);
  if (!me) return <div className="center muted">Loading…</div>;
  return (
    <MeContext.Provider value={me}>
      <Shell me={me}>
        <Routes>
          <Route path="/" element={<Apps />} />
          <Route path="/apps" element={<Apps />} />
          <Route path="/install/:appId" element={<Install />} />
          <Route path="/register" element={<Register />} />
          <Route path="/admin" element={<Navigate to="/admin/users" replace />} />
          <Route path="/admin/users" element={<People />} />
          <Route path="/admin/devices" element={<Devices />} />
          <Route path="/admin/sources" element={<SourcesList />} />
          <Route path="/admin/sources/:sourceKey" element={<SourceApps />} />
          <Route path="/admin/sources/:sourceKey/apps/:appId" element={<AppDetail />} />
          <Route path="/admin/sources/:sourceKey/apps/:appId/history" element={<VersionHistory />} />
          <Route path="/admin/jobs" element={<Jobs />} />
          <Route path="/admin/reports" element={<Reports />} />
          <Route path="/admin/audit" element={<Audit />} />
          <Route path="*" element={<Navigate to="/apps" replace />} />
        </Routes>
      </Shell>
    </MeContext.Provider>
  );
}
