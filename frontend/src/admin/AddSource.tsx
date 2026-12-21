import { FormEvent, useEffect, useRef, useState } from 'react';
import { api, GithubPreview, Source } from '../api';
import { errMsg } from '../util';
import { fmtSize, shortDate } from './model';
import { Icon } from './ui';

type Mode = 'altstore' | 'github' | 'list';

/** Add an AltStore source, a GitHub repository's releases, or a pasted list of either. */
export default function AddSourceDialog({ onClose, onAdded }: { onClose: () => void; onAdded: (s: Source, note: string) => void }) {
  const [mode, setMode] = useState<Mode>('altstore');
  const [url, setUrl] = useState('');
  const [name, setName] = useState('');
  const [repo, setRepo] = useState('');
  const [pattern, setPattern] = useState('*.ipa');
  const [pre, setPre] = useState(false);
  const [autoSign, setAutoSign] = useState(false);
  const [autoPublish, setAutoPublish] = useState(false);
  const [preview, setPreview] = useState<GithubPreview | null>(null);
  const [checking, setChecking] = useState(false);
  const [paste, setPaste] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [report, setReport] = useState<string[]>([]);
  const first = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [onClose]);
  useEffect(() => { first.current?.focus(); }, [mode]);
  useEffect(() => { setPreview(null); }, [repo, pattern, pre]);

  async function check() {
    setChecking(true); setErr(null);
    try { setPreview(await api.githubPreview(repo.trim(), pattern.trim() || '*.ipa', pre)); }
    catch (e) { setErr(errMsg(e)); } finally { setChecking(false); }
  }

  async function addAndSync(body: Parameters<typeof api.addSource>[0]) {
    const s = await api.addSource(body);
    try {
      const r = await api.syncSource(s.id);
      const queued = r.auto_sign_jobs?.length ? ` ${r.auto_sign_jobs.length} queued for automatic signing.` : '';
      return { s, note: ` First sync: ${r.new_versions} version${r.new_versions === 1 ? '' : 's'} found.${queued}` };
    } catch (e) { return { s, note: ` The first sync failed: ${errMsg(e)}` }; }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null); setReport([]);
    try {
      if (mode === 'list') {
        const lines = paste.split(/\s+/).map((x) => x.trim()).filter(Boolean);
        const out: string[] = [];
        let last: { s: Source; note: string } | null = null;
        for (const line of lines) {
          const gh = /^(https?:\/\/)?(www\.)?github\.com\//i.test(line);
          try {
            last = await addAndSync(gh ? { kind: 'github', url: line } : { kind: 'altstore', url: line });
            out.push(`Added ${last.s.name}.`);
          } catch (e2) { out.push(`${line}: ${errMsg(e2)}`); }
        }
        setReport(out);
        if (last && out.every((l) => l.startsWith('Added'))) onAdded(last.s, ` ${out.length} source${out.length === 1 ? '' : 's'} added.`);
        return;
      }
      const auto = { auto_sign: autoSign, auto_publish: autoSign && autoPublish };
      const r = mode === 'github'
        ? await addAndSync({ kind: 'github', url: repo.trim(), name: name.trim(), asset_pattern: pattern.trim() || '*.ipa', include_prereleases: pre, ...auto })
        : await addAndSync({ kind: 'altstore', url: url.trim(), name: name.trim(), ...auto });
      onAdded(r.s, r.note);
    } catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
  }

  const empty = mode === 'altstore' ? !url.trim() : mode === 'github' ? !repo.trim() : !paste.trim();
  return (
    <div className="backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form className="dialog" role="dialog" aria-modal="true" aria-labelledby="add-title" onSubmit={submit}>
        <div className="dialog-head">
          <button type="button" className="btn ghost" onClick={onClose}>Cancel</button>
          <h2 id="add-title">Add source</h2>
          <button type="submit" className="btn primary" disabled={empty || busy}>{busy ? 'Adding…' : 'Add'}</button>
        </div>
        <div className="dialog-body">
          <div className="seg full" role="tablist" aria-label="Source type">
            {([['altstore', 'AltStore source'], ['github', 'GitHub releases'], ['list', 'Paste a list']] as [Mode, string][]).map(([k, label]) => (
              <button key={k} type="button" role="tab" aria-selected={mode === k} onClick={() => { setMode(k); setErr(null); }}>{label}</button>
            ))}
          </div>

          {mode === 'altstore' && <>
            <label className="field">Source URL
              <input ref={first} type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/source.json" />
            </label>
            <label className="field">Name (optional)
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="Defaults to the URL" />
            </label>
            <p className="xs muted" style={{ margin: 0 }}>An AltStore-format source.json. Its host, and the hosts of every download in it, must be listed in <code>SOURCE_ALLOWED_HOSTS</code>.</p>
          </>}

          {mode === 'github' && <>
            <p className="small" style={{ margin: 0 }}>For apps published as GitHub release assets with no AltStore source. Each release with a matching file becomes a version, and its release notes become What’s new.</p>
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
            <label className="field">Name (optional)
              <input type="text" value={name} onChange={(e) => setName(e.target.value)} placeholder="Defaults to owner/repo" />
            </label>
            {preview && (
              <div className="card flush">
                <div className="row small" style={{ padding: '10px 14px', borderBottom: '1px solid var(--line)' }}>
                  <span style={{ color: 'var(--ok)' }}><Icon name="check" /></span>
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
                  {preview.items.length === 0 && <div className="item small muted">No release has a file matching <code>{pattern}</code>.</div>}
                </div>
              </div>
            )}
            <p className="xs muted" style={{ margin: 0 }}>
              There is no source.json, so the app’s name and bundle ID come from the IPA’s Info.plist when it is first signed.
              <code> api.github.com</code>, <code>github.com</code> and <code>objects.githubusercontent.com</code> must be in
              <code> SOURCE_ALLOWED_HOSTS</code>. GitHub allows 60 unauthenticated requests an hour; set <code>GITHUB_TOKEN</code> on the server to raise that.
            </p>
          </>}

          {mode === 'list' && <>
            <label className="field">Source URLs, one per line
              <textarea rows={5} value={paste} onChange={(e) => setPaste(e.target.value)} className="mono" spellCheck={false}
                placeholder={'https://example.com/source.json\nhttps://github.com/owner/repo'} />
            </label>
            <p className="xs muted" style={{ margin: 0 }}>AltStore URLs and GitHub repository URLs can be mixed. Each one is added and synced; failures are listed here.</p>
          </>}

          {mode !== 'list' && <>
            <label className="check"><input type="checkbox" checked={autoSign} onChange={(e) => setAutoSign(e.target.checked)} />Sign new versions automatically</label>
            <label className="check"><input type="checkbox" checked={autoSign && autoPublish} disabled={!autoSign} onChange={(e) => setAutoPublish(e.target.checked)} />Publish them once signed</label>
            <p className="xs muted" style={{ margin: 0 }}>After each sync, including the first, the newest new version of each app is signed and, with publishing on, goes live for every user. You can change this later on the source page.</p>
          </>}

          {err && <div className="banner err">{err}</div>}
          {report.length > 0 && <div className="banner warn small">{report.map((l) => <div key={l}>{l}</div>)}</div>}
        </div>
      </form>
    </div>
  );
}
