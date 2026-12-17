import csv, hashlib, json, pathlib, subprocess, tempfile, time, urllib.parse, urllib.request, concurrent.futures
ROOT=pathlib.Path(__file__).resolve().parents[1]
SOURCES=json.loads((ROOT/"参考媒体来源.json").read_text(encoding="utf-8"))
UA="CampusStoryReference/1.0 (https://github.com/lalalasihao/fuyang-normal-university-west-lake-3d-assets)"
def run(*a):
    return subprocess.check_output(a,stderr=subprocess.STDOUT).decode("utf-8",errors="replace")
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
def probe(path):
    return json.loads(run("ffprobe","-v","error","-show_format","-show_streams","-of","json",str(path)))
def work(s):
    title=s["title"].replace(" ","_")
    h=hashlib.md5(title.encode()).hexdigest()
    url="https://upload.wikimedia.org/wikipedia/commons/"+h[0]+"/"+h[:2]+"/"+urllib.parse.quote(title,safe="")
    dest=ROOT/s["path"]
    dest.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        raw=pathlib.Path(td)/title
        download(url,raw)
        info=probe(raw)
        sha=hashlib.sha256(raw.read_bytes()).hexdigest()
        if s["id"].startswith("V"):
            run("ffmpeg","-v","error","-y","-i",str(raw),"-map","0:v:0","-vf","scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2","-c:v","libx264","-preset","fast","-crf","24","-pix_fmt","yuv420p","-an","-movflags","+faststart",str(dest))
            duration=float(probe(dest)["format"]["duration"])
            frames=ROOT/"05_参考视频抽帧"/s["id"]; frames.mkdir(parents=True,exist_ok=True)
            for i,fraction in enumerate([.08,.25,.45,.65,.85,.95],1):
                run("ffmpeg","-v","error","-y","-ss",str(duration*fraction),"-i",str(dest),"-frames:v","1","-vf","scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2","-q:v","3",str(frames/f"{s['id']}_frame_{i:02d}.jpg"))
            assert sum(p.stat().st_size>1024 for p in frames.glob("*.jpg"))==6
            modification="转码为无声 MP4（≤720p）；抽取6张JPEG（时间点8/25/45/65/85/95%），维持原许可"
        else:
            dest.write_bytes(raw.read_bytes())
            modification="原始OGG，无修改"
    duration=float(probe(dest)["format"]["duration"])
    assert 0<dest.stat().st_size<99_000_000 and duration>0
    print(s["id"],dest.stat().st_size,duration,flush=True)
    return {**s,"download_url":url,"duration_seconds":round(duration,3),"bytes":dest.stat().st_size,"original_sha256":sha,"sha256":hashlib.sha256(dest.read_bytes()).hexdigest(),"modification":modification,"status":"verified"}
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
    tasks={ex.submit(work,s):s for s in SOURCES}
    results=[]
    for future in concurrent.futures.as_completed(tasks):
        s=tasks[future]
        try: results.append(future.result())
        except Exception as e: 
            print(s["id"],str(e)[:2000],flush=True)
            results.append({**s,"status":"FAILED","error":str(e)[:1000]})
results.sort(key=lambda x:x["id"])
(ROOT/"媒体导入结果.json").write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding="utf-8")
keys=["id","path","title","author","license","license_url","source","use","duration_seconds","bytes","sha256","modification","status","error"]
with (ROOT/"参考媒体版权与来源.csv").open("w",encoding="utf-8-sig",newline="") as f:
    w=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore"); w.writeheader(); w.writerows(results)
with (ROOT/"参考媒体_SHA256SUMS").open("w",encoding="utf-8") as f:
    for folder in ["04_运镜与天气参考视频","05_参考视频抽帧","06_音乐与环境声"]:
        for path in sorted((ROOT/folder).rglob("*")):
            if path.is_file(): f.write(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.relative_to(ROOT).as_posix()+"\n")
print("Verified",sum(x["status"]=="verified" for x in results),"/",len(results))
