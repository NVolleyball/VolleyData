"""检查正式十回合 HTTP/Range/逐帧解码，在临时审批副本中执行 Chrome 检查。"""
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

import cv2

from net_ab_review import HERE, read, write
from net_ab_review_verify import SERVER, probe

REPORT = "vnl-net-occlusion-gen"


def register(registry, slug, root):
    subprocess.run([sys.executable,str(SERVER),"--registry",str(registry),"register",slug,"--root",str(root),
                    "--title","VNL 网前遮挡 · 十回合核查","--approval","review/approval.json"],check=True)


def inspect(root, base, slug, production=True):
    checks=[]
    def expect(path, status=200, method="GET", headers=None):
        code,data,head=probe(base+path,method,headers)
        assert code==status,(path,code,status)
        checks.append(dict(path=path,status=code,method=method,range=(headers or {}).get("Range")))
        return data,head
    prefix="/r/"+slug+"/"; review=root/"review"
    for path in sorted(review.rglob("*")):
        if path.is_file():
            data,head=expect(prefix+path.relative_to(root).as_posix())
            assert len(data)==path.stat().st_size
            if path.suffix==".json":json.loads(data)
            if path.suffix in (".jpg",".png"):
                # 本地检查像素存储、HTTP 检查实际返回长度。视频另逐帧解码。
                assert cv2.imread(str(path),cv2.IMREAD_UNCHANGED) is not None,path
    names=["plan.json","windows.json"]
    if production:names+=["inputs.json","results.json","review/visual_audit/findings.json"]
    for name in names:
        data,_=expect(prefix+name);json.loads(data)
    index=read(review/"index.json");counts={}
    for c in index["clips"]:
        cid=c["id"];video=root/"clips"/cid/"input.mp4";size=video.stat().st_size
        rurl=prefix+f"clips/{cid}/result.json"
        _,head=expect(rurl,method="HEAD");assert int(head["Content-Length"])==(video.parent/"result.json").stat().st_size
        vurl=prefix+video.relative_to(root).as_posix()
        _,head=expect(vurl,method="HEAD");assert int(head["Content-Length"])==size and head["Accept-Ranges"]=="bytes"
        slices=[("bytes=0-63",0,63),(f"bytes={size//2}-{size//2+31}",size//2,size//2+31),("bytes=-32",size-32,size-1)]
        with video.open("rb") as f:
            for expr,a,b in slices:
                data,head=expect(vurl,206,headers={"Range":expr});f.seek(a)
                assert data==f.read(b-a+1) and head["Content-Range"]==f"bytes {a}-{b}/{size}"
        expect(vurl,416,headers={"Range":f"bytes={size}-"})
        cap=cv2.VideoCapture(str(video));n=0
        while cap.grab():
            ok,img=cap.retrieve()
            assert ok and img.shape[0]>0,(cid,n)
            n+=1
        cap.release();assert n==c["frames"],(cid,n,c["frames"]);counts[cid]=n
    data,_=expect("/api/"+slug+"/approval");assert json.loads(data)["document"]["status"]=="pending"
    return dict(checks=checks,http_count=len(checks),decoded_frames=counts,decoded_total=sum(counts.values()))


def isolated(root, browser, playwright):
    out=root/"browser-test";out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=os.environ["VOLLEY_TMP_ROOT"],prefix="netgen-browser-") as directory:
        work=Path(directory);report=work/"report";rv=report/"review";rv.mkdir(parents=True)
        for f in (root/"review").iterdir():
            if f.name=="approval.json":shutil.copyfile(f,rv/f.name)
            else:(rv/f.name).symlink_to(f)
        for name in ("clips","results.json","plan.json","windows.json","inputs.json"):
            if (root/name).exists():(report/name).symlink_to(root/name)
        isolated_registry=work/"registry.json";slug=REPORT+"-test";register(isolated_registry,slug,report)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));port=sock.getsockname()[1]
        with (out/"server.log").open("w") as log:
            proc=subprocess.Popen([sys.executable,str(SERVER),"--registry",str(isolated_registry),"serve","--port",str(port)],
                                  stdout=log,stderr=log)
            try:
                base="http://127.0.0.1:"+str(port)
                for _ in range(100):
                    if proc.poll() is not None:raise RuntimeError("隔离服务器启动失败")
                    try:
                        if probe(base+"/health")[0]==200:break
                    except OSError:pass
                    time.sleep(.1)
                ids=[c["id"] for c in read(root/"plan.json")["clips"]]
                args=["node",str(HERE/"net_gen_review_browser.cjs"),str(playwright),str(browser),
                      base+"/r/"+slug+"/review/index.html",str(out),str(work/"profile"),",".join(ids)]
                subprocess.run(args,check=True,env={**os.environ,"TMPDIR":str(work)})
                document=read(rv/"approval.json")
                assert sum(item.get("decision")=="needs_changes" for item in document["items"].values())==1
            finally:
                proc.terminate();proc.wait()


def validate(root,registry,url,browser,playwright,smoke):
    approval=root/"review/approval.json";before=approval.read_bytes()
    assert json.loads(before)["status"]=="pending"
    if not smoke:
        assert len(read(root/"review/index.json")["clips"])==10
        old=read(registry);register(registry,REPORT,root);new=read(registry)
        assert all(new[k]==v for k,v in old.items() if k!=REPORT)
        result=inspect(root,url,REPORT);result["prior_registrations_preserved"]=True
        write(root/"http-validation.json",result)
        print("HTTP",result["http_count"],"解码",result["decoded_total"],flush=True)
    isolated(root,browser,playwright)
    assert approval.read_bytes()==before
    write(root/"browser-test/formal-readonly.json",dict(status="pending",unchanged=True,isolated_registry=True))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--experiment",required=True,type=Path)
    p.add_argument("--registry",type=Path,default=HERE.parents[1]/"review_tools/.runtime/reports.json")
    p.add_argument("--url",default="http://127.0.0.1:18765")
    p.add_argument("--smoke",action="store_true",help="在给定测试实验的隔离服务上单独运行浏览器检查")
    p.add_argument("--browser",required=True,type=Path);p.add_argument("--playwright",required=True,type=Path)
    a=p.parse_args();validate(a.experiment.resolve(),a.registry,a.url,a.browser,a.playwright,a.smoke)
