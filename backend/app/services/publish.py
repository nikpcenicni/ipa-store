"""Publishing a signed version (shared by the admin Publish action and source automation), and taking one back."""
import os
from sqlalchemy import select
from .. import models as m
from . import signer


def publish(db, v: m.AppVersion):
    """Publish a `signed` version; the app's previous published version becomes `superseded`."""
    for old in db.scalars(select(m.AppVersion).where(m.AppVersion.app_id == v.app_id,
                                                      m.AppVersion.status == "published")):
        old.status = "superseded"
    v.status = "published"
    db.commit()


def unpublish(db, v: m.AppVersion):
    """Withdraw a version: nobody can install it any more. It can be signed again."""
    v.status = "unpublished"
    db.commit()
    try:
        os.unlink(signer.signed_path(v.id))
    except FileNotFoundError:
        pass
