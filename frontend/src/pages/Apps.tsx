import { Link } from 'react-router-dom';
import { api } from '../api';
import { useLoad } from '../util';

export default function Apps() {
  const { data, error } = useLoad(api.apps);
  return (
    <>
      <h1>Apps</h1>
      {error && <div className="banner err">{error}</div>}
      {!data && !error && <p className="muted">Loading…</p>}
      {data && data.length === 0 && <p className="muted">No apps have been published yet.</p>}
      <div className="grid">
        {data?.map((a) => (
          <div className="card app" key={a.id}>
            {a.icon_url ? <img src={a.icon_url} alt="" className="icon" /> : <div className="icon ph">{a.name.slice(0, 1)}</div>}
            <div className="grow">
              <div className="title">{a.name}</div>
              <div className="muted small">{a.published_version ? `v${a.published_version.version}` : ''}{a.developer ? ` · ${a.developer}` : ''}</div>
            </div>
            <Link className="btn" to={`/install/${a.id}`}>Install</Link>
          </div>
        ))}
      </div>
    </>
  );
}
