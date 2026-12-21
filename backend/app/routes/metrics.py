import hmac
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from prometheus_client import CollectorRegistry, generate_latest, CONTENT_TYPE_LATEST
from prometheus_client.core import GaugeMetricFamily, CounterMetricFamily
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from .. import models as m
from ..services import stats

router = APIRouter()
DEVICE_STATUSES = ("pending", "approved", "rejected", "disabled")


class _Collector:
    def __init__(self, db):
        self.db = db

    def collect(self):
        db = self.db
        info = GaugeMetricFamily("ipa_store_build_info", "Running version", labels=["version"])
        info.add_metric([settings.app_version], 1)
        yield info
        dev = dict(db.execute(select(m.Device.status, func.count()).group_by(m.Device.status)).all())
        g = GaugeMetricFamily("ipa_store_devices", "Devices by status", labels=["status"])
        for s in DEVICE_STATUSES:
            g.add_metric([s], dev.get(s, 0))
        yield g
        yield GaugeMetricFamily("ipa_store_device_quota_used", "Devices counted against Apple quota",
                                value=dev.get("approved", 0) + dev.get("disabled", 0))
        pub = db.scalar(select(func.count(func.distinct(m.AppVersion.app_id)))
                        .where(m.AppVersion.status == "published")) or 0
        yield GaugeMetricFamily("ipa_store_apps_published", "Apps with a published version", value=pub)
        jobs = db.execute(select(m.SignJob.kind, m.SignJob.status, func.count())
                          .group_by(m.SignJob.kind, m.SignJob.status)).all()
        c = GaugeMetricFamily("ipa_store_sign_jobs_total", "Sign jobs by kind and status",
                              labels=["kind", "status"])
        seen = {(k, s): n for k, s, n in jobs}
        for k in ("sign", "resign_all"):
            for s in ("queued", "running", "succeeded", "failed"):
                c.add_metric([k, s], seen.get((k, s), 0))
        yield c
        sc = CounterMetricFamily("ipa_store_source_sync", "Source syncs by result", labels=["result"])
        for r in ("ok", "not_modified", "error"):
            sc.add_metric([r], stats.source_sync.get(r, 0))
        yield sc
        yield CounterMetricFamily("ipa_store_installs", "Manifest hits", value=stats.installs)
        rl = CounterMetricFamily("ipa_store_rate_limited", "Requests refused by the rate limit", labels=["route"])
        for r in ("auth", "register"):
            rl.add_metric([r], stats.rate_limited.get(r, 0))
        yield rl


@router.get("/metrics")
def metrics(request: Request, db: Session = Depends(get_db)):
    tok = settings.metrics_token
    if tok:
        auth = request.headers.get("authorization", "")
        if not hmac.compare_digest(auth, f"Bearer {tok}"):
            raise HTTPException(401, "metrics token required")
    reg = CollectorRegistry()
    reg.register(_Collector(db))
    return Response(generate_latest(reg), media_type=CONTENT_TYPE_LATEST)
