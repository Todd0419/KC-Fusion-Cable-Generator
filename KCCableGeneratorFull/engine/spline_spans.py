"""Shared by the lightweight preview and STEP read-back."""
import numpy as np

def spans_from_controls(knots,control):
    # Evaluate joins of the cubic B-spline with double interior knots.
    handles = control[1:-1].reshape(-1,2,3,3)
    dt = np.diff(knots)
    k = (dt[:-1]/(dt[:-1]+dt[1:]))[:,None,None]
    joins = (1-k)*handles[:-1,1]+k*handles[1:,0]
    ends = np.concatenate([control[:1],joins,control[-1:]])
    return np.concatenate((ends[:-1,None],handles,ends[1:,None]),axis=1)
