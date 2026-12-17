import csv, hashlib, json, pathlib, subprocess, tempfile, time, urllib.parse, urllib.request, concurrent.futures, shutil, re
ROOT=pathlib.Path(__file__).resolve().parents[1]
SOURCES=json.loads((ROOT/"参考媒体来源.json").read_text(encoding="utf-8"))
UA="CampusVideoReference/1.0 (https://github.com/lalalasihao/fuyang-normal-university-west-lake-3d-assets)"
FF=shutil.which("ffmpeg")
if not FF:
    try:
        import imageio_ffmpeg
        FF=imageio_ffmpeg.get_ffmpeg_exe()
    except Exception: pass
def download(url, file):
    for attempt in range(3):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":UA})
            with urllib.request.urlopen(req,timeout=90) as res, file.open("wb") as f:
                while True:
                    data=res.read(1024*1024)
                    if not data: break
                    f.write(data)
            if file.stat().st_size<1024: raise ValueError("unexpected small payload")
            return
        except Exception:
            if attempt==2: raise
            time.sleep(3*(attempt+1))
def work(s):
    title=s["title"].replace(" ","_")
    h=hashlib.md5(title.encode()).hexdigest()
    url="https://upload.wikimedia.org/wikipedia/commons/"+h[0]+"/"+h[:2]+"/"+urllib.parse.quote(title,safe="")
    dest=ROOT/s["path"]
    dest.parent.mkdir(exist_ok=True)
    download(url,dest)
    signature=dest.open("rb").read(4)
    assert signature==(b"\x1a\x45\xdf\xa3" if s["id"].startswith("V") else b"OggS")
    assert 1024<dest.stat().st_size<99_000_000
    sha=hashlib.sha256(dest.read_bytes()).hexdigest()
    duration=None; count=0; frame_error=""
    if FF and s["id"].startswith("V"):
        try:
            details=subprocess.run([FF,"-hide_banner","-i",str(dest)],capture_output=True,text=True).stderr
            m=re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)",details)
            assert m, details[:1200]
            duration=float(m[1])*3600+float(m[2])*60+float(m[3])
            frames=ROOT/"05_参考视频抽帧"/s["id"]; frames.mkdir(parents=True,exist_ok=True)
            for i,fraction in enumerate([.08,.25,.45,.65,.85,.95],1):
                path=frames/f"{s['id']}_frame_{i:02d}.jpg"
                subprocess.run([FF,"-v","error","-y","-ss",str(duration*fraction),"-i",str(dest),"-frames:v","1","-vf","scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2","-q:v","3",str(path)],check=True)
            count=sum(p.stat().st_size>1024 for p in frames.glob("*.jpg"))
        except Exception as e: frame_error=str(e)[:1000]
    print(s["id"],dest.stat().st_size,duration,count,flush=True)
    return {**s,"download_url":url,"duration_seconds":duration,"bytes":dest.stat().st_size,"sha256":sha,"modification":"原始媒体未修改；如有JPEG抽帧则为同许可衍生参考","frame_count":count,"frame_error":frame_error,"status":"verified"}
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:
    tasks={ex.submit(work,s):s for s in SOURCES}
    results=[]
    for future in concurrent.futures.as_completed(tasks):
        s=tasks[future]
        try: results.append(future.result())
        except Exception as e:
            print(s["id"],str(e)[:2000],flush=True)
            dest=ROOT/s["path"]
            if dest.exists(): dest.unlink()
            results.append({**s,"status":"FAILED","error":str(e)[:1000]})
results.sort(key=lambda x:x["id"])
(ROOT/"媒体导入结果.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
keys=["id","path","title","author","license","license_url","source","use","duration_seconds","bytes","sha256","modification","frame_count","frame_error","status","error"]
with (ROOT/"参考媒体版权与来源.csv").open("w",encoding="utf-8-sig",newline="") as f:
    w=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore"); w.writeheader(); w.writerows(results)
with (ROOT/"参考媒体_SHA256SUMS").open("w",encoding="utf-8") as f:
    for folder in ["04_运镜与天气参考视频","05_参考视频抽帧","06_音乐与环境声"]:
        for path in sorted((ROOT/folder).rglob("*")):
            if path.is_file(): f.write(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.relative_to(ROOT).as_posix()+"\n")
print("Verified",sum(x["status"]=="verified" for x in results),"/",len(results))
