import { useEffect, useRef, useState } from 'react';
import { api, Job } from './api';
import { Badge, fmtDate } from './util';

/** Recent jobs; polls every 3s while any job is queued/running. `refreshKey` forces a reload. */
export default function JobsPanel({ refreshKey = 0 }: { refreshKey?: number }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    let dead = false;
    const load = async () => {
      let active = false;
      try {
        const j = await api.jobs(20);
        if (dead) return;
        setJobs(j); setErr(null);
        active = j.some((x) => x.status === 'queued' || x.status === 'running');
      } catch (e) { if (!dead) setErr(e instanceof Error ? e.message : String(e)); }
      if (!dead && active) timer.current = window.setTimeout(load, 3000);
    };
    load();
    return () => { dead = true; window.clearTimeout(timer.current); };
  }, [refreshKey]);

  return (
    <section>
      <h2 className="sr-only">Recent jobs</h2>
      {err && <div className="banner err">{err}</div>}
      {jobs.length === 0 && !err && <p className="muted">No jobs yet.</p>}
      {jobs.map((j) => (
        <details className="card job" key={j.id}>
          <summary>
            <span>#{j.id} {j.kind}{j.target_version_id ? ` (version ${j.target_version_id})` : ''}{j.auto ? ` · automatic${j.auto === 'publish' ? ' sign and publish' : ''}` : ''}</span>
            <Badge status={j.status} />
            <span className="muted small">{fmtDate(j.created_at)}</span>
          </summary>
          {j.error && <pre className="log err">{j.error}</pre>}
          <pre className="log">{j.log || '(no log)'}</pre>
        </details>
      ))}
    </section>
  );
}
