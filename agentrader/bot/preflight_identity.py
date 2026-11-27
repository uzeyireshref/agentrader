"""Identity of the reviewed executable order, separate from changing market valuation.

All fresh compilers must still enforce the approved plan, drift and risk limits.
For SINGLE, a changing mark valuation alone is not a changed order. Grid compiled
digests and ceilings retain their existing stricter comparison.
"""
import hashlib
import json
from decimal import Decimal


class PreflightChanged(ValueError):
    """Raised only before reservation/claim/POST when reviewed order terms changed."""


def preflight_fingerprint(compiled):
    keys = ('plan_digest', 'quantity', 'entry', 'targets', 'protections', 'stop',
            'slots', 'seed_quantity', 'notional_ceiling', 'exposures', 'compiled_digest')
    if 'entry' in compiled and 'quantity' in compiled:
        keys = tuple(k for k in keys if k not in ('notional_ceiling', 'exposures'))
    data = {k: compiled[k] for k in keys if k in compiled}
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'),
                                    allow_nan=False,default=lambda v:str(v) if isinstance(v,Decimal)
                                    else (_ for _ in ()).throw(ValueError('Invalid fingerprint value'))).encode()).hexdigest()
