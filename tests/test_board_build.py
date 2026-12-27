import pathlib,sys,tempfile,json
base=pathlib.Path(__file__).resolve().parents[1]/"KCCableGeneratorFull"
sys.path.insert(0,str(base))
import ports
ends=[dict(part="Generic-6-contact",count=6,center=[0,0,0],row=[0,1,0],exit=[1,0,0],source="Generic-C-rim-v1"),dict(part="Generic-6-contact",count=6,center=[160,0,0],row=[0,1,0],exit=[-1,0,0],source="Generic-C-rim-v1")]
base=dict(total=0,a=30,b=30,bow=0,map_a=list(range(1,7)),map_b=list(range(1,7)),cable_type="28-3P",od=4.1,wire=.7,min_r=10,flex=6,via=[])
for title,cfg in (("board_straight",base),("board_edited_via_and_breakout",dict(base,a=35,via=[[80,8,0]]))):
    req=dict(ends=ends,cfg=cfg)
    with tempfile.TemporaryDirectory() as d:
        report,step=ports.prepare(pathlib.Path(d),req)
        assert report["qa"]["valid_solids"]==15 and report["qa"]["min_gap_lower_mm"]>=0
        print(title,report["total"],report["qa"]["valid_solids"], "PASS")
