"""检查正式入口全部资源和 Range；用独立服务、独立审批副本验证真实 Chrome。"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib import error, request

HERE=Path(__file__).resolve().parent
SERVER=HERE.parents[1]/"review_tools/serve.py"
REPORT="vnl-net-occlusion-ab"


def probe(url,method="GET",headers=None):
    req=request.Request(url,method=method,headers=headers or {})
    try:
        with request.urlopen(req,timeout=25) as r:
            return r.status,r.read(),r.headers
    except error.HTTPError as e:
        return e.code,e.read(),e.headers


def register(registry,report_id,root):
    subprocess.run([sys.executable,str(SERVER),"--registry",str(registry),"register",report_id,
                    "--root",str(root),"--title","VNL 网前遮挡身份核查","--approval","review/approval.json"],check=True)


def http(root,base):
    review=root/"review";checks=[]
    def expect(relative,expected=200,method="GET",headers=None):
        code,data,head=probe(base+relative,method,headers);assert code==expected,(relative,code)
        checks.append(dict(path=relative,method=method,status=code,range=(headers or {}).get("Range"),bytes=len(data)))
        return data,head
    for p in sorted(review.rglob("*")):
        if p.is_file():
            data,head=expect("/"+p.relative_to(root).as_posix())
            assert len(data)==p.stat().st_size
    for name in ("plan.json","inputs.json","results.json","reference-regression.json","windows.json","sam/decisions.json","parts/decisions.json"):
        data,_=expect("/"+name);json.loads(data)
    for video in sorted((root/"clips").glob("*/input.mp4")):
        data,_=expect("/"+(video.parent/"result.json").relative_to(root).as_posix());json.loads(data)
        url="/"+video.relative_to(root).as_posix();size=video.stat().st_size
        _,head=expect(url,method="HEAD");assert int(head["Content-Length"])==size and head["Accept-Ranges"]=="bytes"
        tests=[("bytes=0-63",0,63),(f"bytes={size//2}-{size//2+31}",size//2,size//2+31),("bytes=-32",size-32,size-1)]
        with video.open("rb") as source:
            for expr,a,b in tests:
                data,head=expect(url,206,headers={"Range":expr});source.seek(a)
                assert data==source.read(b-a+1) and head["Content-Range"]==f"bytes {a}-{b}/{size}"
        expect(url,416,headers={"Range":f"bytes={size}-"})
    approval_url=base.split("/r/")[0]+"/api/"+REPORT+"/approval";code,data,_=probe(approval_url)
    assert code==200 and json.loads(data)["document"]["status"]=="pending"
    checks.append(dict(path=approval_url,method="GET",status=code))
    return checks


def decode(root):
    import cv2
    checks={}
    for c in json.loads((root/"plan.json").read_text())["clips"]:
        video=root/"clips"/c["id"]/"input.mp4";cap=cv2.VideoCapture(str(video));n=0
        while cap.grab():
            ok,img=cap.retrieve()
            assert ok and img.shape[0]>0
            n+=1
        cap.release();assert n==c["frames"];checks[c["id"]]=n
    return checks


def validate(root,registry,url,browser,playwright):
    test=root/"browser-test";test.mkdir(exist_ok=True)
    before=(root/"review/approval.json").read_bytes()
    assert json.loads(before)["status"]=="pending"
    old=json.loads(registry.read_text());register(registry,REPORT,root);new=json.loads(registry.read_text())
    assert all(new[k]==v for k,v in old.items() if k!=REPORT)
    checks=http(root,url+"/r/"+REPORT)
    result=dict(http=checks,decoded=decode(root),prior_registrations_preserved=True)
    (root/"http-validation.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
    temp=Path(os.environ["VOLLEY_TMP_ROOT"])
    with tempfile.TemporaryDirectory(dir=temp,prefix="netab-") as work:
        work=Path(work);report=work/"report";review=report/"review";review.mkdir(parents=True)
        for f in (root/"review").iterdir():
            if f.name=="approval.json":shutil.copyfile(f,review/f.name)
            else:(review/f.name).symlink_to(f)
        for name in ("clips","sam","parts","results.json","plan.json","reference-regression.json"):
            (report/name).symlink_to(root/name)
        isolated=work/"registry.json";register(isolated,REPORT+"-test",report)
        with socket.socket() as sock:sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        with (test/"server.log").open("w") as log:
            proc=subprocess.Popen([sys.executable,str(SERVER),"--registry",str(isolated),"serve","--port",str(port)],stdout=log,stderr=log)
            try:
                base="http://127.0.0.1:"+str(port)
                for _ in range(50):
                    try:
                        if probe(base+"/health")[0]==200:break
                    except OSError:pass
                    time.sleep(.1)
                args=["node",str(HERE/"net_ab_review_browser.cjs"),str(playwright),str(browser),base+"/r/"+REPORT+"-test/review/index.html",str(test),str(work/"profile")]
                subprocess.run(args,check=True,env={**os.environ,"TMPDIR":str(work)})
            finally:
                proc.terminate();proc.wait()
    assert (root/"review/approval.json").read_bytes()==before
    (test/"formal-readonly.json").write_text(json.dumps(dict(status="pending",unchanged=True,isolated_registry=True)))
    print("HTTP",len(checks),"完整解码",result["decoded"],"正式审批 pending")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--experiment",required=True,type=Path)
    p.add_argument("--registry",type=Path,default=HERE.parents[1]/"review_tools/.runtime/reports.json")
    p.add_argument("--url",default="http://127.0.0.1:18765")
    p.add_argument("--browser",required=True,type=Path);p.add_argument("--playwright",required=True,type=Path)
    a=p.parse_args();validate(a.experiment.resolve(),a.registry,a.url,a.browser,a.playwright)
