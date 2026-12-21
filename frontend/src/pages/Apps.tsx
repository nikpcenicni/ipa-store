import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api';
import { AppIcon, PageHead, SearchBox } from '../admin/ui';
import { useLoad } from '../util';

export default function Apps() {
  const { data, error } = useLoad(api.apps);
  const [q, setQ] = useState('');
  const needle = q.trim().toLowerCase();
  const list = (data ?? []).filter((a) => !needle || `${a.name} ${a.developer ?? ''} ${a.description ?? ''}`.toLowerCase().includes(needle));
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <PageHead title="Apps" sub="Apps signed for your registered devices. Open one on your iPhone or iPad to install it." />
      {data && data.length > 6 && <SearchBox value={q} onChange={setQ} label="Search apps" />}
      {error && <div className="banner err">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.length === 0 && (
        <div className="card center stack tight">
          <strong>No apps yet</strong>
          <span className="muted">An admin hasn’t published any apps. Meanwhile, make sure your device is <Link to="/register">registered</Link>.</span>
        </div>
      )}
      {data && data.length > 0 && (
        <div className="card flush list">
          {list.map((a) => (
            <div className="item split-row" key={a.id}>
              <Link to={`/install/${a.id}`} className="row-link">
                <AppIcon id={a.id} name={a.name} url={a.icon_url} />
                <span className="grow">
                  <span className="t">{a.name}</span>
                  <span className="s">{a.published_version?.version}{a.developer ? ` • ${a.developer}` : ''}</span>
                  {a.description && <span className="s xs">{a.description}</span>}
                </span>
              </Link>
              <Link to={`/install/${a.id}`} className="pill go" style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', textDecoration: 'none' }}
                aria-label={`Get ${a.name}`}>Get</Link>
            </div>
          ))}
          {list.length === 0 && <div className="item muted">No apps match.</div>}
        </div>
      )}
    </div>
  );
}
