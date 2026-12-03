"""只读验证正式v3审阅HTTP；审批写入由隔离浏览器测试负责。"""
import argparse
import json
from pathlib import Path
import urllib.request


def check(root,url):
    evidence=[]
    def request(path,method='GET',headers=None):
        req=urllib.request.Request(url+'/'+path,method=method,headers=headers or {})
        with urllib.request.urlopen(req,timeout=30) as response:
            body=response.read();evidence.append({'path':path,'method':method,'request_headers':headers or {},'status':response.status,'bytes':len(body),'content_range':response.headers.get('Content-Range'),'content_type':response.headers.get('Content-Type')});return response.status,response.headers,body
    approval=root/'review/approval.json';before=approval.read_bytes()
    paths=['review/index.html','review/review-client.js','review/data.json','results.json','plan.json',
           'annotations.json','gate_checks.json','review/approval.json']
    v4=json.loads((root/'plan.json').read_text())['protocol']=='vnl_rally_human_linkage_v4'
    manifest_path='review/visual_audit/manifest.json' if v4 else 'visual_audit/manifest.json'
    paths.append(manifest_path)
    if v4:
        paths.extend(['decision_log.json','comparison.json','calibration.json','review/visual_audit/validation.json'])
        for c in json.loads((root/'inference-plan.json').read_text())['clips']:
            for name in ['result-v4_full.json','result-v4_structure_only.json','isolated.json']:
                paths.append(f"clips/{c['id']}/{name}")
    else:
        paths.extend(['annotation_diff.json','v2_vs_v3_comparison.json','clips/16121_r049/residual-diagnosis.json'])
    for path in paths:
        status,headers,body=request(path)
        assert status==200 and body
        if path.endswith('.json'):
            assert json.loads(body)==json.loads((root/path).read_text())
    manifest=json.loads((root/manifest_path).read_text())
    for image in manifest['images']:
        status,headers,body=request(image['path']);assert status==200 and body[:2]==b'\xff\xd8'
    data=json.loads((root/'review/data.json').read_text())
    for clip in data['clips']:
        cid=clip['clip']['id']
        for path in [f'clips/{cid}/input.mp4',f'review/{cid}/video.mp4']:
            status,headers,body=request(path,'HEAD');assert status==200 and not body
            length=int(headers['Content-Length'])
            for start in [0,length//2,max(0,length-4096)]:
                end=min(start+4095,length-1);status,headers,body=request(path,headers={'Range':f'bytes={start}-{end}'})
                assert status==206 and len(body)==end-start+1 and headers['Content-Range']==f'bytes {start}-{end}/{length}'
    api=url.split('/r/')[0]+'/api/'+url.rsplit('/',1)[1]+'/approval'
    with urllib.request.urlopen(api,timeout=30) as r:
        obj=json.load(r);evidence.append({'path':api,'method':'GET','status':r.status,'approval_read_only':True})
    assert before==approval.read_bytes() and obj['document']==json.loads(before)
    if v4:
        assert json.loads(before)['status']=='pending' and not json.loads(before)['quality_approved']
    result={'passed':True,'checks':len(evidence),'production_approval_unchanged':True,'approval_status':json.loads(before)['status'],'evidence':evidence}
    (root/'http-validation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='evidence'},ensure_ascii=False))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--experiment',type=Path,required=True);ap.add_argument('--url',required=True);args=ap.parse_args();check(args.experiment.resolve(),args.url.rstrip('/'))
