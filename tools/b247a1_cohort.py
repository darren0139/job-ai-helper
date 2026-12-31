"""B2.47a.1: additive cohort assembly and reference checkpoint validation."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
try:
    from tools import b247a_cross_profile_benchmark as b
except ImportError:
    import b247a_cross_profile_benchmark as b

ALLOWED = {'tools/b247a_cross_profile_benchmark.py','tests/test_b247a_cross_profile_benchmark.py','docs/b247a_cross_profile_benchmark.md','tools/b247a1_cohort.py','tests/test_b247a1_cohort.py','docs/b247a1_cohort.md'}
FOUR = set(b.REQUIRED)-{'darren162_best'}

def merge(packets,target,repo,partial=False):
    target=b.outside(target,repo)
    b.require(not target.exists(),'Packet target already exists')
    cases=[]; seen=set()
    for packet in packets:
        m,loaded=b.packet_cases(packet)
        for c,_,_ in loaded:
            b.require(c['case_id'] not in seen,'Duplicate case: '+c['case_id']);seen.add(c['case_id'])
            spec={k:c[k] for k in ('case_id','profile','application_id','generation_id','protected_claims','protected_skills')}
            spec.update({k:str((Path(packet)/v['path']).resolve()) for k,v in c['files'].items()});cases.append(spec)
    b.require(seen==set(b.REQUIRED) or (partial and seen==FOUR),'Require exact four-case development cohort or full five cases')
    # freeze revalidates every source and cross-profile identity; no original packet writes.
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/'spec.json';b.emit(p,{'version':b.VERSION,'cases':sorted(cases,key=lambda c:c['case_id'])})
        return b.freeze(p,target,repo,partial)

def checkpoint(repo,code):
    b.require(code['tracked_clean'] and code['tracked_diff_sha256']==b.sha(b''),'Reference tracked changes')
    head=code['head'];b.require(len(head)==40 and all(c in '0123456789abcdef' for c in head),'Invalid commit')
    b.require(subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',b.REFERENCE_HEAD,head],capture_output=True).returncode==0,'Reference is not descended from pinned checkpoint')
    changed=set(b.git(repo,'diff','--name-only','--no-renames',b.REFERENCE_HEAD,head,'--').splitlines())
    b.require(changed<=ALLOWED,'Reference contains non-benchmark changes: '+str(sorted(changed-ALLOWED)))
    hashes=code.get('untracked_code_hashes',{})
    b.require(set(hashes)<=ALLOWED,'Reference has unreviewed untracked code')
    for name,digest in hashes.items():
        p=Path(repo)/name
        # Match recorded bytes to current file or reviewed committed blob.
        b.require(p.is_file() and b.file_sha(p)==digest,'Reference benchmark bytes unavailable: '+name)
    return True

def compare(repo,reference,candidate,partial=False):
    b.unseal(reference);b.unseal(candidate)
    checkpoint(repo,reference['code'])
    ids=set(reference['cases']);b.require(ids==set(candidate['cases']),'Different case sets')
    b.require(ids==set(b.REQUIRED) or (partial and ids==FOUR),'Incomplete cohort; explicit four-case development mode required')
    b.require(reference['complete_packet']==candidate['complete_packet']==(ids==set(b.REQUIRED)),'Invalid completeness flag')
    r=b.compare(reference,candidate);r=b.unseal(r)
    r['issues']=[i for i in r['issues'] if i!='reference_not_clean_c4ec2a45_checkpoint' and not (partial and ids==FOUR and i=='incomplete_required_cohort') and i!='reference_has_unreviewed_untracked_code']
    r['status']='REVIEW_REQUIRED' if r['issues'] else ('PASS_DEVELOPMENT_FOUR_CASES_ONLY' if ids==FOUR else 'PASS_FIXED_DOCUMENT_AND_SCREENING_ONLY')
    r['missing_cases']=sorted(set(b.REQUIRED)-ids);r['reference_checkpoint_verified']=True
    return b.seal(r)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',type=Path,default=Path.cwd());s=p.add_subparsers(dest='cmd',required=True)
    m=s.add_parser('merge');m.add_argument('--packet',action='append',required=True,type=Path);m.add_argument('--output',required=True,type=Path);m.add_argument('--development',action='store_true')
    r=s.add_parser('reference');r.add_argument('--packet',required=True,type=Path);r.add_argument('--output',required=True,type=Path)
    c=s.add_parser('compare');c.add_argument('--reference',required=True,type=Path);c.add_argument('--candidate',required=True,type=Path);c.add_argument('--output',required=True,type=Path);c.add_argument('--development',action='store_true')
    a=p.parse_args();repo=a.repo.resolve()
    try:
        if a.cmd=='merge':result=merge(a.packet,a.output,repo,a.development)
        elif a.cmd=='reference':
            checkpoint(repo,b.code_identity(repo));result=b.run(a.packet,a.output,repo,True)
        else:
            out=b.outside(a.output,repo);result=compare(repo,b.load(a.reference),b.load(a.candidate),a.development);b.emit(out,result);result={'status':result['status'],'issues':result['issues'],'missing_cases':result['missing_cases'],'output':str(out),'release_gate':result['release_gate']}
        print(json.dumps(result,indent=2));return 2 if result['status'] in {'REVIEW_REQUIRED','INCOMPLETE_OR_BLOCKED'} else 0
    except (ValueError,OSError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print('BLOCKED: '+str(e),file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
