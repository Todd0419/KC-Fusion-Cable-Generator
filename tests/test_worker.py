"""Run with the geometry runtime. No Fusion document or company STEP is used."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
ENGINE=ROOT/'KCCableGeneratorFull/engine'
AVAILABLE=all(importlib.util.find_spec(p) is not None for p in ('numpy','OCP'))

@unittest.skipUnless(AVAILABLE,'NumPy and cadquery-ocp required')
class Worker(unittest.TestCase):
    def test_preview_protocol(self):
        straight=dict(side='tailR46',parts=[['straight',[[0,0,0],[0,3,0],[0,6,0],[0,9,0]]]])
        curved=dict(side='tailR46',parts=[['curve',[[0,0,0],[0,3,0],[3,6,0],[6,6,0]]]])
        request='\n'.join(map(json.dumps,[straight,curved,dict(side='tailR46',parts=[])]))+'\n'
        proc=subprocess.run([sys.executable,'-I','-B','-X','utf8',str(ENGINE/'preview_worker.py')],
                            input=request,capture_output=True,text=True,encoding='utf8',timeout=60)
        self.assertEqual(proc.returncode,0,proc.stderr)
        replies=list(map(json.loads,proc.stdout.splitlines()))
        self.assertEqual(len(replies),3)
        self.assertIsNone(replies[0]['radius'])
        self.assertGreater(replies[1]['radius'],0)
        self.assertIn('error',replies[2])
    def test_synthetic_step(self):
        sys.path.insert(0,str(ENGINE))
        try:
            import backend
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
            from OCP.STEPControl import STEPControl_Writer,STEPControl_AsIs
            with tempfile.TemporaryDirectory() as d:
                path=Path(d)/'synthetic.step'
                writer=STEPControl_Writer()
                writer.Transfer(BRepPrimAPI_MakeBox(1,2,3).Shape(),STEPControl_AsIs)
                writer.Write(str(path))
                shape=backend.read(path)
                backend.good(shape,1)
                self.assertEqual(len(backend.bbox(shape)),6)
        finally:
            sys.path.remove(str(ENGINE))

if __name__=='__main__':unittest.main()
