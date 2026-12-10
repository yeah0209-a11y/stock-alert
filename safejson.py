# -*- coding: utf-8 -*-
"""存 JSON 前把 NaN / 無限大 換成 null(瀏覽器讀到 NaN 會整份資料讀不進來)"""
import json
import math


def clean(o):
    if isinstance(o, float):
        return None if (math.isnan(o) or math.isinf(o)) else o
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if hasattr(o, "item") and not isinstance(o, (str, bytes)):   # numpy 數字
        try:
            return clean(o.item())
        except (ValueError, AttributeError):
            return o
    return o


def dumps(o, **kw):
    return json.dumps(clean(o), allow_nan=False, **kw)
