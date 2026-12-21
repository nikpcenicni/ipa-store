import { FormEvent, useEffect, useRef, useState } from 'react';
import { AdminApp, api, GithubPreview, Source } from '../api';
import { errMsg } from '../util';
import { fmtSize, notNewer, shortDate } from './model';
import { Icon } from './ui';

/** Link a GitHub repository to an existing app (docs/api-contract.md › Linking a repository to an existing app):
 *  check the releases first, then create the source with app_id and run the first sync. */
export default function LinkGithubDialog({ app, onClose, onLinked }: {
  app: AdminApp; onClose: () => void; onLinked: (s: Source, note: string) => void;
}) {
  const [repo, setRepo] = useState('');
  const [pattern, setPattern] = useState('*.ipa');
  const [pre, setPre] = useState(false);
  const [preview, setPreview] = useState<GithubPreview | null>(null);
  const [checking, setChecking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const first = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [onClose]);
  useEffect(() => { first.current?.focus(); }, []);
  useEffect(() => { setPreview(null); }, [repo, pattern, pre]);

  async function check() {
    setChecking(true); setErr(null);
    try { setPreview(await api.githubPreview(repo.trim(), pattern.trim() || '*.ipa', pre)); }
    catch (e) { setErr(errMsg(e)); } finally { setChecking(false); }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!preview) { await check(); return; }
    setBusy(true); setErr(null);
    try {
      const s = await api.linkGithub(app.id, repo.trim(), pattern.trim() || '*.ipa', pre);
      let note: string;
      try {
        const r = await api.syncSource(s.id);
        note = ` First sync: ${r.new_versions} version${r.new_versions === 1 ? '' : 's'} found.`;
      } catch (e2) { note = ` The first sync failed: ${errMsg(e2)}`; }
      onLinked(s, note);
    } catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
  }

  const newest = preview?.items[0];
  const older = newest ? notNewer(newest.version, app.versions) : null;
  return (
    <div className="backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form className="dialog" role="dialog" aria-modal="true" aria-labelledby="link-title" onSubmit={submit}>
        <div className="dialog-head">
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <h2 id="link-title">Link GitHub repo</h2>
          <button type="submit" className="btn primary" disabled={!repo.trim() || busy || checking || (preview !== null && preview.matching === 0)}>
            {busy ? 'Linking…' : preview ? 'Link' : checking ? 'Checking…' : 'Check'}
          </button>
        </div>
        <div className="dialog-body">
          <p className="small" style={{ margin: 0 }}>
            New releases of the repository become versions of <strong>{app.name}</strong>. Its existing versions stay as they are.
          </p>
          <div className="row" style={{ alignItems: 'flex-end' }}>
            <label className="field grow">Repository
              <input ref={first} type="text" value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="owner/repo or https://github.com/owner/repo" autoCapitalize="off" autoCorrect="off" spellCheck={false} />
            </label>
            <button type="button" className="btn" disabled={!repo.trim() || checking} onClick={check}>{checking ? 'Checking…' : 'Check'}</button>
          </div>
          <div className="row wrap" style={{ alignItems: 'flex-end' }}>
            <label className="field grow">Asset name pattern
              <input type="text" value={pattern} onChange={(e) => setPattern(e.target.value)} className="mono" spellCheck={false} />
            </label>
            <label className="check grow"><input type="checkbox" checked={pre} onChange={(e) => setPre(e.target.checked)} />Include pre-releases</label>
          </div>
          {preview && (
            <div className="card flush">
              <div className="row small" style={{ padding: '10px 14px', borderBottom: '1px solid var(--line)' }}>
                <span style={{ color: preview.matching ? 'var(--ok)' : 'var(--warn)' }}><Icon name="check" /></span>
                <span><strong>{preview.repo}</strong> · {preview.releases} release{preview.releases === 1 ? '' : 's'}, {preview.matching} with a matching file</span>
              </div>
              <div className="list">
                {preview.items.map((r) => (
                  <div className="item small" key={r.tag}>
                    <strong>{r.tag}</strong>
                    <span className="mono grow">{r.asset}</span>
                    {r.prerelease && <span className="badge b-pending">Pre-release</span>}
                    <span className="muted">{fmtSize(r.size)} · {shortDate(r.published_at)}</span>
                  </div>
                ))}
                {preview.items.length === 0 && <div className="item small muted">No release has a file matching <code>{pattern}</code>, so there is nothing to link.</div>}
              </div>
            </div>
          )}
          {newest && older && (
            <div className="banner warn small">
              The newest release ({newest.version}) is not newer than {app.name} {older.version}. Linking still works; only
              releases after it will update the app.
            </div>
          )}
          <p className="xs muted" style={{ margin: 0 }}>
            Each release’s IPA must have the bundle ID <code>{app.bundle_id}</code>. A release with another bundle ID is marked
            failed when it is signed and never touches this app; a release identical to a version already here is not signed
            again. Deleting the source later unlinks it and keeps every version. <code>api.github.com</code>, <code>github.com</code>,
            <code> objects.githubusercontent.com</code> and <code>release-assets.githubusercontent.com</code> must be in
            <code> SOURCE_ALLOWED_HOSTS</code>.
          </p>
          {err && <div className="banner err">{err}</div>}
        </div>
      </form>
    </div>
  );
}
