"""Regression tests for independently verified loose-tail protection; no Fusion."""
import copy
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/'KCCableGeneratorFull'
sys.path[:0]=[str(ROOT/'engine'),str(ROOT)]
from tail_protection import preserves_protected_tails as guard, TailProtection


def part(name,x,y):
    return [name,[[x+i*(y-x)/3,0.,0.] for i in range(4)]]


def sample_job():
    parts=[part('A',0,20),part('middle',20,80),part('B',80,100)]
    ends=[dict(center=[0.,0.,0.],exit=[1.,0.,0.],row=[0.,1.,0.],count=6,source='Generic-C-rim-v1'),
          dict(center=[100.,0.,0.],exit=[-1.,0.,0.],row=[0.,1.,0.],count=6,source='Generic-C-rim-v1')]
    cfg=dict(a=20.,b=20.,total=0,bow=0,path_lock=parts,cable_type='28-3P',
             map_a=[1,2,3,4,5,6],map_b=[1,2,3,4,5,6],wire=.7,od=4.1,
             route_r='static-fit-v1',draft_route_r=True)
    return dict(ends=ends,cfg=cfg)


class TailProtectionPure(unittest.TestCase):
    def setUp(self):self.old=sample_job()['cfg']['path_lock']
    def test_middle_may_change_or_split(self):
        after=self.old[:1]+[part('m1',20,50),part('m2',50,80)]+self.old[-1:]
        self.assertTrue(guard(self.old,after,1,1))
    def test_each_protected_handle(self):
        for i in (0,-1):
            after=copy.deepcopy(self.old);after[i][1][1][2]=.000001
            self.assertFalse(guard(self.old,after,1,1))
    def test_removed_protected_span(self):
        self.assertFalse(guard(self.old,self.old[1:],1,1))
        self.assertFalse(guard(self.old,self.old[:-1],1,1))
    def test_bad_counts_and_shapes(self):
        for a,b in [(True,0),(-1,0),(2,2),(4,0),(0,1.0)]:
            self.assertFalse(guard(self.old,self.old,a,b))
        self.assertFalse(guard(None,self.old,1,1))
        self.assertFalse(guard(self.old,['bad']+self.old[1:],1,1))
    def test_nonfinite_and_boolean_coordinate(self):
        for value in (float('nan'),float('inf'),float('-inf'),True):
            after=copy.deepcopy(self.old);after[0][1][0][2]=value
            self.assertFalse(guard(self.old,after,1,1))
    def test_roles_exact_and_nonmutating(self):
        after=copy.deepcopy(self.old);after[0][0]='different'
        self.assertFalse(guard(self.old,after,1,1))
        self.assertTrue(guard(self.old,after,0,0))
        self.assertEqual(self.old,sample_job()['cfg']['path_lock'])


@unittest.skipUnless(importlib.util.find_spec('numpy') and importlib.util.find_spec('OCP'),'geometry runtime required')
class TailProtectionGeometry(unittest.TestCase):
    def test_actual_six_core_ends_and_middle_edit(self):
        job=sample_job()
        protector=TailProtection(job)
        self.assertEqual(protector.counts,{'A':1,'B':1})
        self.assertEqual(len(protector.accepted['A']),6)
        self.assertEqual(len(protector.accepted['B']),6)
        after=copy.deepcopy(job['cfg']['path_lock']);after[1][1][1][2]=.1
        self.assertTrue(protector.matches(after))
        after[0][1][1][1]=.01
        self.assertFalse(protector.matches(after))
    def test_failed_end_not_incorrectly_locked(self):
        job=sample_job()
        verify=TailProtection._verified_geometry
        def a_only(j,side,c):
            if side=='B':raise ValueError('B unverified')
            return verify(j,side,c)
        with patch.object(TailProtection,'_verified_geometry',side_effect=a_only):
            protector=TailProtection(job)
            self.assertEqual(protector.counts,{'A':1})
            after=copy.deepcopy(job['cfg']['path_lock']);after[-1][1][2][2]=.1
            self.assertTrue(protector.matches(after))
            # An unverified side may be repaired, but a partial draft cannot
            # prove that all its other previously good cores were preserved.
            self.assertFalse(protector.matches(after,require_all_loose=True))
            self.assertIsNone(protector.filter_options({'options':[{'parts':after,'partial':True}]}))
    def test_frame_drift_rejected_even_if_controls_identical(self):
        job=sample_job();protector=TailProtection(job)
        verify=TailProtection._verified_geometry
        def drift(j,side,curve):
            geo=verify(j,side,curve)
            key=next(iter(geo));k,c=geo[key]
            c=c.copy();c[0,0,2]+=.001
            geo[key]=(k,c)
            return geo
        with patch.object(TailProtection,'_verified_geometry',side_effect=drift):
            self.assertFalse(protector.matches(job['cfg']['path_lock']))
    def test_partial_guard_revalidates_accepted_end(self):
        from seam_guard56 import request
        job=sample_job();after=copy.deepcopy(job['cfg']['path_lock'])
        after[0][1][1][0]+=.1
        self.assertIn('已驗收散線',request(job,after))
