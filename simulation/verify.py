"""Audit both projects and the delivered replay independently of screen labels."""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import re
from package_v5 import projects

HERE=Path(__file__).resolve().parent
def load(name):
    return json.loads((HERE/name).read_bytes())

for project, script in projects():
    assert json.loads(project.read_bytes())['textContent']==script
    compile(script,project.name,'exec')
    assert 'Ports.PORT5' in script and 'Motor29(' not in script

html=(HERE.parent/'Marble_Sorter_Simulator.html').read_text()
for tag, file in [('cad','model.json'),('retrofit','retrofit.json'),('recorded','brain-replay.json'),
                  ('path-diagram','path-map.html'),('test-report','report.md')]:
    block=re.search('<script id="'+tag+'"[^>]*>([^<]+)</script>',html)
    assert gzip.decompress(base64.b64decode(block[1]))==(HERE/file).read_bytes(),file

batch=load('brain-replay.json')
assert len(batch)==12
for i,item in enumerate(batch):
    final=item['frames'][-1]
    assert len(final['balls'])==i+1
    for j,ball in enumerate(final['balls']):
        x,y,z=ball['p']
        assert ball['id']==j+1
        if -6<x<6 and 66<y<92 and -176<z<-136:
            measured='Steel'
        else:
            assert 25<x<45 and -173<z<-134
            relative=y-final['angles']['tray']
            centers={'Clear':20.014398,'Wood':40.014398,'Opaque':60.014398}
            measured,=[name for name,c in centers.items() if abs(relative-c)<2.8]
        assert measured==batch[j]['cup']==batch[j]['expected']
        assert batch[j]['exit']==(0 if measured=='Steel' else 3)
print("Verified 12 catches and 66 retention checks in the embedded replay.")
assert [probe['bin'] for probe in load('selector-results.json')['wood_probes']]==[None,'Clear','Wood','Opaque']
report=load('v5-results.json')
source=hashlib.sha256((HERE.parent/"Assembly 69.step").read_bytes()).hexdigest()
assert all(run["step"] == source for run in report.values())
for name in ["clearance-results.json","current-paths.json"]:
    assert load(name)["source"]==source
assert load("downstream.json")["sha256"]==source
assert load("model.json")["sha256"]==source
cross=load("cross-runtime-results.json")["reboot"]
assert cross["step"]==source and cross["events"][-1][0]=="BATCH COMPLETE"
assert len(set(cross["loads"][-1]["allBins"]))==4
assert load("browser-results.json")["passed"]>=89
manual=report['Marble_Sorter_No_Funnel.v5python']
for run in [manual,manual['reboot']]:
    assert run['events'][-1][0]=='BATCH COMPLETE'
assert report['Marble_Sorter.v5python']['events'][-1][0]=='STOPPED'
print('Verified source, offline assets, calibration reload and expected hopper stop.')
