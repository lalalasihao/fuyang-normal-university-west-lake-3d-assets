import concurrent.futures as cf, hashlib, json, csv, pathlib, urllib.request, struct, time, os, re
ROOT=pathlib.Path(__file__).resolve().parents[1]
SOURCES=json.loads((ROOT/"素材清单.json").read_text(encoding="utf-8"))
UA="CampusAssetImporter/1.0 (https://github.com/lalalasihao/fuyang-normal-university-west-lake-3d-assets)"
def download(url):
    for k in range(3):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"*/*"})
            with urllib.request.urlopen(req,timeout=90) as resp:
                data=resp.read(99_000_001)
            if len(data)>99_000_000: raise ValueError("File exceeds GitHub safe limit")
            return data
        except Exception:
            if k==2: raise
            time.sleep(2*(k+1))
def validate(data):
    assert len(data)>1024 and data[:4]==b"glTF","not a binary glTF asset"
    _,ver,total=struct.unpack_from("<4sII",data,0)
    assert ver==2 and total==len(data),(ver,total,len(data))
    size,kind=struct.unpack_from("<I4s",data,12)
    assert kind==b"JSON"
    doc=json.loads(data[20:20+size])
    assert doc.get("meshes") and doc.get("nodes") and doc.get("materials"),"mesh/node/material missing"
    assert all(not x.get("uri") or x["uri"].startswith("data:") for x in doc.get("buffers",[])),"external buffer"
    assert all(not x.get("uri") or x["uri"].startswith("data:") for x in doc.get("images",[])),"external texture"
    tri=0; acc=doc.get("accessors",[])
    for mesh in doc["meshes"]:
        for p in mesh.get("primitives",[]):
            if p.get("mode",4)==4:
                ix=p.get("indices",p.get("attributes",{}).get("POSITION"))
                if ix is not None: tri+=int(acc[ix]["count"])//3
    return {"glb_version":ver,"triangles":tri,"meshes":len(doc["meshes"]),"nodes":len(doc["nodes"]),"materials":len(doc["materials"]),"textures":len(doc.get("textures",[])),"embedded_images":len(doc.get("images",[])),"skins":len(doc.get("skins",[])),"animations":len(doc.get("animations",[])),"animation_names":[x.get("name","") for x in doc.get("animations",[])]}
def work(s):
    path=ROOT/s["path"]
    path.parent.mkdir(exist_ok=True,parents=True)
    data=download(s["download"])
    info=validate(data)
    if s["animated_expected"]: assert info["skins"]>0 and info["animations"]>0,"missing claimed skeletal animation"
    if s["id"].startswith("P"): assert info["embedded_images"]>0,"person has no embedded texture"
    # No external files; original model binary preserved.
    path.write_bytes(data)
    print(s["id"],len(data),info,flush=True)
    return {**s,**info,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"status":"verified"}
with cf.ThreadPoolExecutor(max_workers=3) as executor:
    tasks={executor.submit(work,x):x for x in SOURCES}
    out=[]
    for f in cf.as_completed(tasks):
        s=tasks[f]
        try:out.append(f.result())
        except Exception as e:
            print(s["id"],"FAILED",str(e),flush=True)
            out.append({**s,"status":"FAILED","error":str(e)[:500]})
out.sort(key=lambda s:s["id"])
(ROOT/"导入核验结果.json").write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf-8")
with (ROOT/"素材来源与实际用途.csv").open("w",encoding="utf-8-sig",newline="") as f:
    fields=["id","name","path","provider","source","download","license","license_url","use","status","bytes","sha256","triangles","meshes","nodes","materials","textures","embedded_images","skins","animations","error"]
    w=csv.DictWriter(f,fields,extrasaction="ignore");w.writeheader();w.writerows(out)
(ROOT/"SHA256SUMS").write_text("".join(x["sha256"]+"  "+x["path"]+"\n" for x in out if x["status"]=="verified"),encoding="utf-8")
print("verified",sum(x["status"]=="verified" for x in out),"/",len(out))
