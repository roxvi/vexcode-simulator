"""Exercise the release interlock and verify catches without using label data."""
from test_v5 import Bridge, projects, start, physical_result
from types import SimpleNamespace
import json
from pathlib import Path

def main():
    with Bridge() as bridge:
        _, source = list(projects())[1]
        ns = start(bridge, source)
        machine = ns['Machine']()
        machine.start()
        machine.tray_zero = 0
        machine.stations = [0,-54.54,-109.09,-163.63]
        bridge.call('disk',station='optical')
        bridge.call('stall',axis='outlet')
        previous=bridge.call('position',axis='disk')
        for label, message in [('Spare','alignment'), ('Opaque','stalled')]:
            try:
                machine.deliver(label)
                raise AssertionError('unexpected release')
            except ns['Fault'] as error:
                assert message in str(error),error
                assert previous==bridge.call('position',axis='disk')
        # Reject an ambiguous sample in the actual sorting loop.
        ui = SimpleNamespace(select=lambda *args: 'LOADED')
        fake = SimpleNamespace(ui=ui, brain=machine.brain, load_result=lambda:'HELD',
            scan=lambda:None, deliver=lambda label: (_ for _ in ()).throw(AssertionError(label)))
        sorter=ns['Sorter'](fake)
        sorter.check_empty=lambda:None
        sorter.training=(None,None,None,SimpleNamespace(predict=lambda pair:'Spare'))
        try:
            sorter.sort()
            raise AssertionError('no halt')
        except ns['Fault'] as error:
            assert 'Uncertain' in str(error) and sum(sorter.counts.values())==0
        # Changing the tray alignment alone must change the observed result
        # for three identical Wood inputs. Reuse the entire disk transit.
        results=[]
        for retrofit, deg in ((False,0),(True,100),(True,0),(True,-100)):
            start(bridge,source,{'retrofit':retrofit})
            bridge.call('place',material='Wood',hopper=False)
            bridge.call('tick',ms=1100)
            assert physical_result(bridge.call('live'))=='held'
            bridge.call('move',axis='outlet',target=deg,speed=10)
            bridge.call('move',axis='disk',target=-3*ns['QUARTER'],speed=10)
            bridge.call('tick',ms=3000)
            result=bridge.call('live')
            point=result['positions'][0]
            results.append(dict(retrofit=retrofit,degrees=deg,position=point['position'],crossing=point['exit'],bin=point['bin']))
        print(results)
        assert [r['bin'] for r in results]==[None,'Clear','Wood','Opaque']
        out={'stalled_tray':'disk stayed at optical','unknown':'halted without count','wood_probes':results}
        Path(__file__).with_name('selector-results.json').write_text(json.dumps(out,indent=2)+'\n')
if __name__=='__main__':
    main()
