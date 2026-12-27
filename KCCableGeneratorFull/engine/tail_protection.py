"""Check exact preservation of already accepted loose-tail cubic spans."""

from math import isfinite


def _valid_part(part):
    """Return True if part is a list of [label, list of 4 points] with finite numeric coordinates."""
    if not isinstance(part, list) or len(part) != 2:
        return False
    label, points = part
    if not isinstance(label, str):
        return False
    if not isinstance(points, list) or len(points) != 4:
        return False
    for pt in points:
        if not isinstance(pt, list) or len(pt) != 3:
            return False
        for coord in pt:
            if type(coord) not in (int, float):
                return False
            if type(coord) is float and not isfinite(coord):
                return False
    return True


def _compare_parts(a, b):
    """Return True if two parts are identical in label and all coordinates."""
    if a[0] != b[0]:
        return False
    for pa, pb in zip(a[1], b[1]):
        if pa != pb:
            return False
    return True


def preserves_protected_tails(before, after, a_count=0, b_count=0):
    """Return True if the protected prefixes/suffixes of *before* and *after* match exactly.

    *before* and *after* are lists of parts in A→B order.  *a_count* specifies how many
    parts from the start are protected; *b_count* specifies how many from the end are
    protected.  A count of 0 means that side is unconstrained.

    The function performs strict checks: labels and all finite numeric coordinates must
    match exactly.  Any malformed part or invalid count results in False.
    """
    if not isinstance(before, list) or not isinstance(after, list):
        return False
    # Validate counts: must be exact ints, not bools
    if type(a_count) is not int or type(b_count) is not int:
        return False
    if a_count < 0 or b_count < 0:
        return False
    if a_count + b_count > len(before) or a_count + b_count > len(after):
        return False
    # Validate parts
    for part in before + after:
        if not _valid_part(part):
            return False
    # Compare protected prefixes
    if a_count > 0:
        for i in range(a_count):
            if not _compare_parts(before[i], after[i]):
                return False
    # Compare protected suffixes
    if b_count > 0:
        for i in range(1, b_count + 1):
            if not _compare_parts(before[-i], after[-i]):
                return False
    return True


class TailProtection:
    """Protect independently proven end geometry even if the jacket fails.

    Cubics intersecting the protected loose length are retained whole. This is
    intentionally conservative: a cut-straddling cubic is not silently edited.
    """
    def __init__(self, job, curve=None):
        from path_first import Curve
        import numpy as np
        from copy import deepcopy
        self.job = deepcopy(job)
        self.before = self.job['cfg']['path_lock']
        curve = curve if curve is not None else Curve(self.before)
        self.accepted = {}
        self.counts = {}
        for side in 'AB':
            cut = float(self.job['cfg'][side.lower()])
            if not 0 < cut <= curve.length:
                continue
            try:
                geo = self._verified_geometry(self.job, side, curve)
            except ValueError:
                # An unproven side is not marked accepted; the final candidate
                # still faces ordinary full-window or partial-draft checks.
                continue
            stations = np.asarray(curve.start)
            if side == 'B':
                stations = curve.length - stations[::-1]
            count = int(np.searchsorted(stations,cut,side='left'))
            self.counts[side] = min(count,len(self.before))
            self.accepted[side] = geo

    @staticmethod
    def _verified_geometry(job, side, curve):
        import numpy as np
        from bare import strands
        from clearance import preflight
        from ports import core_keys, need
        geometry,_ = strands(job,side,curve)
        expected = {side+'.'+key for key in core_keys(job['cfg'])}
        need(set(geometry)==expected,'散線芯別不完整。')
        need(all(np.isfinite(k).all() and np.isfinite(c).all() for k,c in geometry.values()),
             '散線幾何含無效數值。')
        preflight(geometry,job['ends'],job['cfg'].get('wire',.7)/2,True)
        return geometry

    def structural_match(self, after):
        a,b = (self.counts.get(s,0) for s in 'AB')
        if a+b>len(self.before):
            # Two tails share a cut-straddling cubic. Conservatively keep
            # the original whole path rather than permit an overlap edit.
            return after == self.before
        return preserves_protected_tails(self.before,after,a,b)

    def matches(self, after, curve=None, require_all_loose=False):
        import numpy as np
        from path_first import Curve
        if not self.structural_match(after):
            return False
        if not self.accepted and not require_all_loose:
            return True
        trial=dict(self.job,cfg=dict(self.job['cfg'],path_lock=after))
        try:
            candidate=curve if curve is not None else Curve(after)
            for side in ('AB' if require_all_loose else self.accepted):
                new=self._verified_geometry(trial,side,candidate)
                old=self.accepted.get(side)
                if old is None:
                    continue
                # The same centerline prefix can still change the fitted
                # strand frame. Compare actual per-core knots/control arrays,
                # with only sub-micron floating-point roundoff allowance.
                if set(new)!=set(old):
                    return False
                for key,(knots,ctrl) in old.items():
                    k,c=new[key]
                    if k.shape!=knots.shape or c.shape!=ctrl.shape:
                        return False
                    if not (np.allclose(k,knots,rtol=0,atol=1.e-7) and
                            np.allclose(c,ctrl,rtol=0,atol=1.e-7)):
                        return False
        except ValueError:
            return False
        return True

    def filter_options(self, answer):
        if not answer:
            return None
        options=[opt for opt in answer['options'] if self.matches(
            opt['parts'],require_all_loose=bool(opt.get('partial')))]
        return dict(answer,options=options) if options else None
