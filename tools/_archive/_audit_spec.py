# -*- coding: utf-8 -*-
import sys
sys.path.insert(0, "E:/\u9006\u5411rs/IcomRemote")
from app.core.models import ModelDatabase, bands_for
db = ModelDatabase()
spec = db.get("IC-7100")
print("found:", spec is not None)
print("name=%s civ_addr=%s baud=%s" % (spec.name, getattr(spec, "civ_addr", "?"), spec.default_baud()))
print("is_dual=%s is_split_only=%s" % (spec.is_dual, spec.is_split_only))
print("modes=%s" % (spec.supported_modes(),))
print("meters=%s" % (spec.meter_kinds(),))
print("scope_spans=%s" % (getattr(spec, "scope_spans", None),))
b = bands_for(spec)
print("bands(%d)=%s" % (len(b), b))
print("models_total=%d" % len(db.all()))
