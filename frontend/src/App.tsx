import { createContext, useContext, useEffect, useState } from 'react';
import { Navigate, NavLink, Route, Routes } from 'react-router-dom';
import { api, Me } from './api';
import Register from './pages/Register';
import Apps from './pages/Apps';
import Install from './pages/Install';
import AdminDevices from './pages/AdminDevices';
import AdminSources from './pages/AdminSources';

const MeContext = createContext<Me | null>(null);
export const useMe = () => useContext(MeContext);

export default function App() {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => { api.me().then(setMe).catch(() => { /* 401 redirects */ }); }, []);
  if (!me) return <div className="center muted">Loading…</div>;
  return (
    <MeContext.Provider value={me}>
      <header className="nav">
        <strong className="brand">IPA Store</strong>
        <nav>
          <NavLink to="/apps">Apps</NavLink>
          <NavLink to="/register">Register device</NavLink>
          {me.is_admin && <NavLink to="/admin/devices">Devices</NavLink>}
          {me.is_admin && <NavLink to="/admin/sources">Sources</NavLink>}
        </nav>
        <span className="who">
          {me.email || me.name} ·{' '}
          <button type="button" className="link" onClick={() => {
            api.logout().finally(() => { window.location.href = '/'; });
          }}>Log out</button>
        </span>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Apps />} />
          <Route path="/apps" element={<Apps />} />
          <Route path="/install/:appId" element={<Install />} />
          <Route path="/register" element={<Register />} />
          <Route path="/admin/devices" element={<AdminDevices />} />
          <Route path="/admin/sources" element={<AdminSources />} />
          <Route path="*" element={<Navigate to="/apps" replace />} />
        </Routes>
      </main>
    </MeContext.Provider>
  );
}
