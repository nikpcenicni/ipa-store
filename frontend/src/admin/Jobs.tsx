import JobsPanel from '../JobsPanel';
import { PageHead } from './ui';

export default function Jobs() {
  return (
    <div className="stack" style={{ maxWidth: 900 }}>
      <PageHead title="Jobs" sub="Signing, re-signing and Apple sync jobs. The list refreshes while a job runs." />
      <JobsPanel />
    </div>
  );
}
