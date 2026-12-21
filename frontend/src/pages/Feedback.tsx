import { FormEvent, useEffect, useState } from 'react';
import { api, App, Report, ReportKind, Review } from '../api';
import { useMe } from '../App';
import { Stars, StarPicker } from '../admin/ui';
import { shortDate } from '../admin/model';
import { REPORT_KINDS } from '../catalog';
import { errMsg, useLoad } from '../util';

/** Ratings summary, your review, and everyone's reviews for one app. Text is always rendered as text. */
export function Reviews({ app, onChange }: { app: App; onChange: () => void }) {
  const me = useMe();
  const { data, error, reload } = useLoad(() => api.reviews(app.id), app.id);
  const [editing, setEditing] = useState(false);
  const [rating, setRating] = useState(0);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const mine = data?.mine ?? null;

  useEffect(() => { setRating(mine?.rating ?? 0); setText(mine?.text ?? ''); }, [mine?.id, mine?.rating, mine?.text]);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (!rating) { setErr('Pick a star rating.'); return; }
    setBusy(true); setErr(null);
    try { await api.putReview(app.id, rating, text); setEditing(false); await reload(); onChange(); }
    catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
  }
  async function remove() {
    if (!confirm('Delete your review?')) return;
    setBusy(true);
    try { await api.deleteReview(app.id); setEditing(false); await reload(); onChange(); }
    catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
  }
  async function moderate(r: Review) {
    if (!confirm(`Delete ${r.author}’s review? This can’t be undone.`)) return;
    try { await api.adminDeleteReview(r.id); await reload(); onChange(); } catch (e2) { setErr(errMsg(e2)); }
  }

  const s = data?.summary;
  const form = editing || !mine;
  return (
    <section className="reviews" aria-labelledby="reviews-h">
      <h2 id="reviews-h">Ratings &amp; reviews</h2>
      {error && <div className="banner err">{error}</div>}
      {s && (
        <div className="rating-summary">
          <div className="rating-big">
            <strong>{s.average != null ? s.average.toFixed(1) : '–'}</strong>
            <Stars value={s.average} size={16} />
            <span className="xs muted">{s.count} rating{s.count === 1 ? '' : 's'}</span>
          </div>
          <div className="histogram" aria-hidden="true">
            {(['5', '4', '3', '2', '1'] as const).map((k) => (
              <div key={k} className="hist-row">
                <span className="xs muted">{k}</span>
                <span className="bar"><span className="fill" style={{ width: `${s.count ? (s.histogram[k] / s.count) * 100 : 0}%` }} /></span>
              </div>
            ))}
          </div>
        </div>
      )}

      {data && form && (
        <form className="card review-form" onSubmit={save}>
          <strong>{mine ? 'Edit your review' : 'Rate this app'}</strong>
          <StarPicker value={rating} onChange={setRating} name={`rate-${app.id}`} />
          <label className="field">Review (optional)
            <textarea rows={3} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} placeholder="What do you like, or what could be better?" />
          </label>
          {err && <div className="banner err">{err}</div>}
          <div className="row wrap">
            <button type="submit" className="btn primary" disabled={busy}>{busy ? 'Saving…' : mine ? 'Save' : 'Post review'}</button>
            {mine && <button type="button" className="btn ghost" onClick={() => { setEditing(false); setErr(null); }}>Cancel</button>}
          </div>
          <span className="xs muted">Shown with your name to everyone who uses this store.</span>
        </form>
      )}

      {data && (
        <div className="review-list">
          {data.reviews.length === 0 && <p className="muted small">No reviews yet.</p>}
          {data.reviews.map((r) => (
            <article key={r.id} className={`review${r.mine ? ' mine' : ''}`}>
              <div className="row wrap review-head">
                <Stars value={r.rating} size={13} />
                <strong className="small">{r.mine ? 'You' : r.author}</strong>
                <span className="xs muted grow">{shortDate(r.updated_at)}{r.version ? ` · version ${r.version}` : ''}</span>
                {r.mine && !editing && <>
                  <button type="button" className="link small" onClick={() => setEditing(true)}>Edit</button>
                  <button type="button" className="link small danger-text" onClick={remove} disabled={busy}>Delete</button>
                </>}
                {!r.mine && me?.is_admin && <button type="button" className="link small danger-text" onClick={() => moderate(r)}>Remove</button>}
              </div>
              {r.text && <p className="pre-line small review-text">{r.text}</p>}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}

/** "Report a problem" dialog plus the reporter's own reports for this app and what the admin said. */
export function ReportProblem({ app }: { app: App }) {
  const [open, setOpen] = useState(false);
  const [kind, setKind] = useState<ReportKind>('wont-install');
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const { data: mine, reload } = useLoad(api.myReports);
  const forApp = (mine ?? []).filter((r: Report) => r.app_id === app.id);

  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [open]);

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const r = await api.report(app.id, kind, text);
      setOpen(false); setText(''); setDone(`Thanks. Report #${r.id} was sent to the admins.`); reload();
    } catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
  }

  return (
    <section className="reports" aria-labelledby="reports-h">
      <div className="row wrap">
        <h2 id="reports-h" className="grow">Problems</h2>
        <button type="button" className="btn" onClick={() => { setOpen(true); setDone(null); }}>Report a problem</button>
      </div>
      {done && <div className="banner ok" role="status">{done}</div>}
      {forApp.length > 0 && (
        <div className="card flush list">
          {forApp.map((r) => (
            <div key={r.id} className="item report-item">
              <div className="row wrap">
                <strong className="small grow">#{r.id} · {REPORT_KINDS[r.kind]}</strong>
                <span className={`badge ${r.status === 'open' ? 'b-pending' : 'b-approved'}`}>{r.status === 'open' ? 'Open' : 'Resolved'}</span>
              </div>
              <p className="pre-line small muted report-text">{r.text}</p>
              {r.admin_note && <p className="small report-note"><strong>Admin:</strong> {r.admin_note}</p>}
              <span className="xs muted">{shortDate(r.created_at)}{r.version ? ` · version ${r.version}` : ''}</span>
            </div>
          ))}
        </div>
      )}
      {open && (
        <div className="backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
          <form className="dialog" role="dialog" aria-modal="true" aria-labelledby="rp-title" onSubmit={send}>
            <div className="dialog-head">
              <button type="button" className="btn ghost" onClick={() => setOpen(false)}>Cancel</button>
              <h2 id="rp-title">Report a problem</h2>
              <button type="submit" className="btn primary" disabled={busy || text.trim().length < 10}>{busy ? 'Sending…' : 'Send'}</button>
            </div>
            <div className="dialog-body">
              <p className="small muted" style={{ margin: 0 }}>{app.name} {app.published_version?.version}. Only the store’s admins see this.</p>
              <fieldset className="kinds">
                <legend className="sr-only">What’s wrong?</legend>
                {(Object.keys(REPORT_KINDS) as ReportKind[]).map((k) => (
                  <label key={k} className="check"><input type="radio" name="kind" checked={kind === k} onChange={() => setKind(k)} />{REPORT_KINDS[k]}</label>
                ))}
              </fieldset>
              <label className="field">What happened?
                <textarea rows={4} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} autoFocus
                  placeholder="What did you do, what did you expect, and what happened instead? Include the iOS version if you know it." />
              </label>
              <span className="xs muted">At least 10 characters.</span>
              {err && <div className="banner err">{err}</div>}
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
