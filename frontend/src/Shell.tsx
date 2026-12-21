import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import { api, Me, Quota } from './api';
import { Icon } from './admin/ui';
import { latestAction, needsAction } from './admin/model';

interface Counts { pending: number; toSign: number; users: number; quota: Quota | null }
const CountsContext = createContext<{ counts: Counts; refresh: () => void }>({
  counts: { pending: 0, toSign: 0, users: 0, quota: null }, refresh: () => {},
});
/** Admin pages call refresh() after changing devices or versions so the sidebar badges stay right. */
export const useAdminCounts = () => useContext(CountsContext);

function useCounts(admin: boolean) {
  const [counts, setCounts] = useState<Counts>({ pending: 0, toSign: 0, users: 0, quota: null });
  const refresh = useCallback(() => {
    if (!admin) return;
    Promise.all([api.adminDevices(), api.adminApps(), api.users()]).then(([d, apps, users]) => setCounts({
      pending: d.devices.filter((x) => x.status === 'pending').length,
      toSign: apps.filter((a) => needsAction(latestAction(a.versions))).length,
      users: users.length, quota: d.quota,
    })).catch(() => { /* badges are best effort */ });
  }, [admin]);
  useEffect(() => { refresh(); }, [refresh]);
  return { counts, refresh };
}

export default function Shell({ me, children }: { me: Me; children: ReactNode }) {
  const value = useCounts(me.is_admin);
  const { counts } = value;
  const link = ({ isActive }: { isActive: boolean }) => `navlink${isActive ? ' active' : ''}`;
  return (
    <CountsContext.Provider value={value}>
      <div className="shell">
        <aside className="side">
          <NavLink to="/apps" className="brand">
            <span className="brand-mark" aria-hidden="true">IS</span>
            <span><span className="brand-name">IPA Store</span><br /><span className="xs muted">Ad Hoc</span></span>
          </NavLink>
          <nav className="groups" aria-label="Main">
            <div className="side-label">Store</div>
            <NavLink to="/apps" className={link}><Icon name="apps" />Apps</NavLink>
            <NavLink to="/register" className={link}><Icon name="phone" />My devices</NavLink>
            {me.is_admin && <>
              <div className="side-label">Admin</div>
              <NavLink to="/admin/users" className={link}><Icon name="people" />People
                {counts.users > 0 && <span className="count muted">{counts.users}</span>}</NavLink>
              <NavLink to="/admin/devices" className={link}><Icon name="devices" />Devices
                {counts.pending > 0 && <span className="count warn">{counts.pending} pending</span>}</NavLink>
              <NavLink to="/admin/sources" className={link}><Icon name="folder" />Sources
                {counts.toSign > 0 && <span className="count new">{counts.toSign} to do</span>}</NavLink>
              <NavLink to="/admin/jobs" className={link}><Icon name="jobs" />Jobs</NavLink>
            </>}
          </nav>
          <div className="side-foot">
            <span className="who">{me.email || me.name} · </span>
            <button type="button" className="link" onClick={() => {
              api.logout().finally(() => { window.location.href = '/'; });
            }}>Log out</button>
          </div>
        </aside>
        <main className="content">{children}</main>
      </div>
    </CountsContext.Provider>
  );
}

export function QuotaCard({ quota }: { quota: Quota | null }) {
  if (!quota) return null;
  const pct = Math.min(100, (quota.counted / Math.max(1, quota.limit)) * 100);
  return (
    <div className="quota" role="group" aria-label="Device quota">
      <div className="row"><span className="grow">Device quota (approved + disabled)</span><strong>{quota.counted} / {quota.limit}</strong></div>
      <div className="bar"><div className={`fill ${quota.blocked ? 'red' : quota.warning ? 'yellow' : ''}`} style={{ width: `${pct}%` }} /></div>
      <div>{quota.blocked ? 'Limit reached: approvals are blocked' : `Warning at ${quota.warn_at} · approvals blocked at ${quota.limit}`}</div>
    </div>
  );
}
