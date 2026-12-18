"""Build proposed lower parts from the verified original STEP in mm."""
from mesh_from_step import *
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse, BRepAlgoAPI_Common
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
from OCP.gp import gp_Ax2
from OCP.IFSelect import IFSelect_RetDone
import sys
HERE = Path(__file__).resolve().parent
source = Path(sys.argv[1])
assert hashlib.sha256(source.read_bytes()).hexdigest() == EXPECTED_SHA
reader=STEPControl_Reader()
assert reader.ReadFile(str(source)) == IFSelect_RetDone
reader.TransferRoots()
original = list(solids(reader.OneShape()))
assert len(original)==109
x, y, _ = STATIONS['drop']

def box(a,b,c,d,e,f):
    return BRepPrimAPI_MakeBox(gp_Pnt(a,b,c),gp_Pnt(d,e,f)).Shape()
def tube(r,lo,hi):
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x,y,lo),gp_Dir(0,0,1)),r,hi-lo).Shape()
def cut(shape,tool):
    return BRepAlgoAPI_Cut(shape,tool).Shape()
def single(shape):
    items=list(solids(shape))
    assert len(items)==1 and BRepCheck_Analyzer(items[0]).IsValid(),len(items)
    return items[0]

# One extra through bore on the DROP axis. Guide lip nests on the lower plate.
plate=single(cut(original[64],tube(7.6,-129,-107)))
guide=single(cut(tube(8.65,-124.271189,-107.4),tube(7.6,-125,-106)))
base=single(cut(original[83],box(14.65,-29.6,-181.66,55.6,95.6,-109)))
# Close the steel retrieval window while collecting a batch.
cover=box(-9.95,95.64,-181.55,9.95,97.85,-150.05)
assert not list(solids(BRepAlgoAPI_Common(base,cover).Shape()))
# 20 mm pitch. The outside walls and both dividers are 2 mm thick.
tray=box(17,y-31,-180.8,53,y+31,-128.6)
for offset in [-20,0,20]:
    tray=cut(tray,box(19,y+offset-9,-178.8,51,y+offset+9,-127))
tray=single(tray)
parts={'outlet_plate':plate,'bin_base':base,'drop_guide':guide,'tray':tray,'rear_cover':cover}
sweep=box(17,y-51,-180.8,53,y+51,-128.6)
for key,part in list(parts.items())+[(k,original[i]) for i,(k,*_) in PARTS.items() if i in (75,77,78,79,97)]:
    if key!='tray':
        assert not list(solids(BRepAlgoAPI_Common(sweep,part).Shape())),key
assert not list(solids(BRepAlgoAPI_Common(plate,guide).Shape()))
assert not list(solids(BRepAlgoAPI_Common(original[77],guide).Shape()))
meshes=[]
writer=STEPControl_Writer()
for key,shape in parts.items():
    assert writer.Transfer(shape,STEPControl_AsIs)==IFSelect_RetDone
    verts,indices,_=tessellate(shape,0.015)
    meshes.append(dict(key=key if key not in ('outlet_plate','bin_base') else key+'_new',
                       collision=True,group='tray' if key=='tray' else 'base',vertices=verts,indices=indices))
assert writer.Write(str(HERE.parent/'Lower_Tray_Concept.step'))==IFSelect_RetDone
(HERE/'retrofit.json').write_text(json.dumps(meshes,separators=(',',':')))
for px,py in [*OUTLETS,(x,y)]:
    print((px,py),[(i,vertical_hits(original[i],px,py)) for i in (77,64)],'new',vertical_hits(plate,px,py))
from check_clearance import measure
report=dict(source=EXPECTED_SHA,units='mm',**measure(original))
(HERE/'clearance-results.json').write_text(json.dumps(report,indent=2)+'\n')
