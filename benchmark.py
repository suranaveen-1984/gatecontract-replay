"""Reproducible synthetic workload, measured locally; not a production benchmark."""
import argparse
import json
import platform
import statistics
import time
from pathlib import Path
from policy_diff import diff, patch_policy, load_sources, run_suite

ROOT=Path(__file__).resolve().parent

def benchmark(root=ROOT,repeats=5,scales=(1,10,40)):
    if repeats<2 or not scales or any(x<1 for x in scales): raise ValueError('invalid benchmark configuration')
    src=load_sources(root); suite=json.loads((root/'examples/policy-diff-suite.json').read_text())
    corpus=run_suite(suite,src)
    if corpus['summary']['mismatches'] or corpus['summary']['baseline_mismatches']:raise RuntimeError('fixture labels failed')
    base=src['policy']; work=[(patch_policy(base,v['patch']),c['windows']) for v in suite['variants'] for c in src['scenarios']]
    def one(scale):
        hit=0;count=0
        t=time.perf_counter()
        for _ in range(scale):
            for p,w in work:
                x=diff(base,p,w)
                hit+=int(x['final_state_changed'] or x['masked_decision_change'])
                count+=1
        return time.perf_counter()-t,count,hit
    one(1) # warm up; exclude from measurements
    performance=[]
    for scale in scales:
        trials=[one(scale) for _ in range(repeats)]
        durations=[t[0] for t in trials]
        n=trials[0][1]; hits=trials[0][2]
        assert all(x[1:]==(n,hits) for x in trials)
        assert hits==scale*(corpus['summary']['final_state_changes']+corpus['summary']['masked_decision_changes'])
        performance.append({'scale':scale,'comparisons_per_trial':n,'trials_seconds':[round(t,6) for t in durations],
            'median_seconds':round(statistics.median(durations),6),'min_seconds':round(min(durations),6),'max_seconds':round(max(durations),6),
            'median_comparisons_per_second':round(n/statistics.median(durations),2),'trajectory_or_state_changes_per_trial':hits})
    s=corpus['summary']; detail=s['final_state_changes']+s['masked_decision_changes']; coarse=s['aggregate_outcome_changes']
    return {'scope':'fixed synthetic fixtures repeated; detailed in-memory comparison, excludes network and disk report serialization; no production or external benchmark',
            'environment':{'python':platform.python_version(),'platform':platform.platform(),'processor':platform.machine()},
            'fixture_sha256':corpus['fixture_sha256'],'policy_suite_sha256':corpus['comparison_suite_sha256'],
            'behavioral_comparison':{'total_pairs':s['comparisons'],'aggregate_only_detected':coarse,
            'lifecycle_or_trajectory_detected':detail,'additional_differences':detail-coarse,
            'labeled_pairs':s['labeled_comparisons'],'assertions':s['assertions'],'mismatches':s['mismatches']},
            'performance':performance}
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--repeats',type=int,default=5);parser.add_argument('--scales',type=int,nargs='+',default=[1,10,40])
    a=parser.parse_args()
    print(json.dumps(benchmark(repeats=a.repeats,scales=tuple(a.scales)),indent=2))
