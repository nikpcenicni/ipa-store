"""Publishing a signed version: shared by the admin Publish action and source automation."""
from sqlalchemy import select
from .. import models as m


def publish(db, v: m.AppVersion):
    """Publish a `signed` version; the app's previous published version becomes `superseded`."""
    for old in db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == v.app_id,
                                                      m.AppVersion.status == "published")):
        old.status = "superseded"
    v.status = "published"
    db.commit()
