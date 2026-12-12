import { FormEvent, useState } from 'react';
import { api } from '../api';
import JobsPanel from '../JobsPanel';
import { Badge, errMsg, fmtDate, NotAuthorized, useLoad } from '../util';

const TABS = ['new', 'signed', 'published', 'failed', 'all'];

export default function AdminSources() {
  const sources = useLoad(api.sources);
  const [tab, setTab] = useState('new');
  const [name, setName] = useState('');
  const [url, setUrl] = useState('');
  const [formErr, setFormErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  // versions are keyed by tab so switching reloads
  const versions = useLoad(() => api.versions(tab), tab);

  if (sources.forbidden || versions.forbidden) return <NotAuthorized />;

  const wrap = async (fn: () => Promise<string | void>) => {
    setErr(null); setNote(null);
    try { const m = await fn(); if (m) setNote(m); } catch (e) { setErr(errMsg(e)); }
  };

  async function add(e: FormEvent) {
    e.preventDefault(); setFormErr(null);
    try { await api.addSource(name.trim(), url.trim()); setName(''); setUrl(''); sources.reload(); }
    catch (e2) { setFormErr(errMsg(e2)); }
  }

  const upload = (e: FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setUploading(true);
    wrap(async () => {
      try {
        const v = await api.upload(file);
        setFile(null); (e.target as HTMLFormElement).reset(); versions.reload();
        return `Uploaded ${v.app_name || 'app'} ${v.version} (status ${v.status}).`;
      } finally { setUploading(false); }
    });
  };

  return (
    <>
      <h1>Sources &amp; versions</h1>
      <p className="muted small">You must hold the redistribution rights for anything you sync or upload. See docs/ip-responsibility.md in the repository.</p>
      {err && <div className="banner err">{err}</div>}
      {note && <div className="banner ok">{note}</div>}

      <h2>Sources</h2>
      {sources.error && <div className="banner err">{sources.error}</div>}
      {sources.data?.map((s) => (
        <div className="card" key={s.id}>
          <div className="row"><strong className="grow">{s.name}</strong>{s.last_status && <Badge status={s.last_status} />}</div>
          <div className="small mono wrap-any">{s.url}</div>
          <div className="small muted">Last synced: {fmtDate(s.last_synced_at)}</div>
          <div className="row wrap">
            <button className="btn" onClick={() => wrap(async () => {
              const r = await api.syncSource(s.id);
              sources.reload(); versions.reload();
              return r.not_modified ? `${s.name}: not modified.` : `${s.name}: ${r.new_versions} new version(s).`;
            })}>Sync now</button>
            <button className="btn danger" onClick={() => { if (confirm(`Delete source "${s.name}"?`)) wrap(async () => { await api.deleteSource(s.id); sources.reload(); }); }}>Delete</button>
          </div>
        </div>
      ))}
      {sources.data?.length === 0 && <p className="muted">No sources configured.</p>}
      <form className="card" onSubmit={add}>
        <strong>Add source</strong>
        <input placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <input placeholder="https://example.com/source.json" type="url" value={url} onChange={(e) => setUrl(e.target.value)} required />
        {formErr && <div className="banner err">{formErr}</div>}
        <button className="btn primary" type="submit">Add</button>
      </form>

      <h2>Upload IPA</h2>
      <form className="card" onSubmit={upload}>
        <input type="file" accept=".ipa" onChange={(e) => setFile(e.target.files?.[0] ?? null)} required />
        <button className="btn primary" type="submit" disabled={!file || uploading}>{uploading ? 'Uploading…' : 'Upload'}</button>
      </form>

      <h2>Versions</h2>
      <div className="tabs">
        {TABS.map((t) => <button key={t} className={`tab ${t === tab ? 'active' : ''}`} onClick={() => setTab(t)}>{t}</button>)}
      </div>
      {versions.error && <div className="banner err">{versions.error}</div>}
      {versions.data?.length === 0 && <p className="muted">No versions in “{tab}”.</p>}
      {versions.data?.map((v) => (
        <div className="card" key={v.id}>
          <div className="row"><strong className="grow">{v.app_name || `App ${v.app_id}`} {v.version}</strong><Badge status={v.status} /></div>
          <div className="small muted">{v.size ? `${(v.size / 1048576).toFixed(1)} MB · ` : ''}created {fmtDate(v.created_at)}</div>
          {v.error && <div className="small err-text">{v.error}</div>}
          <div className="row wrap">
            {(v.status === 'new' || v.status === 'failed' || v.status === 'signed') && (
              <button className="btn" onClick={() => wrap(async () => {
                const r = await api.signVersion(v.id); setTick((t) => t + 1); versions.reload(); return `Sign job #${r.job_id} queued.`;
              })}>{v.status === 'signed' ? 'Re-sign' : 'Sign'}</button>
            )}
            {v.status === 'signed' && (
              <button className="btn primary" onClick={() => wrap(async () => { await api.publishVersion(v.id); versions.reload(); return `Published ${v.version}.`; })}>Publish</button>
            )}
          </div>
        </div>
      ))}
      <JobsPanel refreshKey={tick} />
    </>
  );
}
