"""Replace the five rejected vehicle assets with exact source-matching textured GLBs.
Download to memory and validate every replacement before writing model files.
Diagnostic previews are generated from actual vertex/index/UV and texture data.
"""
import csv, hashlib, io, json, pathlib, struct, time, urllib.request, concurrent.futures as cf
import numpy as np
from PIL import Image, ImageDraw
ROOT=pathlib.Path(__file__).resolve().parents[1]
REPO=ROOT.parent
SPEC=json.loads((ROOT/"车辆修复清单.json").read_text(encoding="utf-8"))
UA="CampusAssetImporter/2.0 (https://github.com/lalalasihao/fuyang-normal-university-west-lake-3d-assets)"
def download(s):
    for attempt in range(4):
        try:
            req=urllib.request.Request(s["download"],headers={"User-Agent":UA,"Accept":"*/*"})
            with urllib.request.urlopen(req,timeout=90) as res:
                d=res.read(25_000_001)
            assert len(d)==s["expected_bytes"],f"{s['id']}: {len(d)} != expected {s['expected_bytes']}"
            return d
        except Exception:
            if attempt==3:raise
            time.sleep(4*(attempt+1))
def validate(s,data):
    assert len(data)==s["expected_bytes"] and data[:4]==b"glTF"
    magic,ver,total=struct.unpack_from("<4sII",data,0)
    assert ver==2 and total==len(data)
    chunks={}; cursor=12
    while cursor<len(data):
        length,ctype=struct.unpack_from("<I4s",data,cursor)
        assert cursor+8+length<=len(data)
        chunks[ctype]=data[cursor+8:cursor+8+length]
        cursor+=8+length
    assert cursor==len(data)
    doc=json.loads(chunks[b"JSON"]); blob=chunks[b"BIN\0"]
    assert len(doc["buffers"])==1 and not doc["buffers"][0].get("uri")
    assert doc["buffers"][0]["byteLength"]<=len(blob)
    views=doc["bufferViews"]; acc=doc["accessors"]
    def view(idx):
        v=views[idx]; start=v.get("byteOffset",0); length=v["byteLength"]
        assert v["buffer"]==0 and 0<=start<=start+length<=len(blob)
        return memoryview(blob)[start:start+length]
    for idx in range(len(views)):view(idx)
    dtypes={5120:"i1",5121:"u1",5122:"<i2",5123:"<u2",5125:"<u4",5126:"<f4"}
    ncomps={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}
    def array(i):
        a=acc[i]
        assert not a.get("sparse"),"unexpected sparse accessor"
        v=views[a["bufferView"]]; dt=np.dtype(dtypes[a["componentType"]]); count=a["count"]
        n=ncomps[a["type"]]; off=a.get("byteOffset",0); stride=v.get("byteStride",dt.itemsize*n)
        b=view(a["bufferView"]);assert count>0 and off>=0 and off+(count-1)*stride+n*dt.itemsize<=len(b)
        return np.ndarray((count,n),dtype=dt,buffer=b,offset=off,strides=(stride,dt.itemsize)).copy()
    images=[]; imfacts=[]
    for im in doc["images"]:
        assert "bufferView" in im and not im.get("uri")
        raw=bytes(view(im["bufferView"]))
        pic=Image.open(io.BytesIO(raw));pic.load()
        assert pic.width>=64 and pic.height>=64 and pic.format in ("PNG","JPEG","WEBP")
        images.append(pic.convert("RGB"))
        imfacts.append({"width":pic.width,"height":pic.height,"format":pic.format,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
    assert len(doc["textures"])==len(images)==s["expected_textures"]
    meshes=doc["meshes"]; assert meshes and doc["nodes"] and doc["materials"]
    allpos=[]; alltri=[]; allcolor=[]; total_triangles=0; nondegenerate=0
    for mesh in meshes:
        for p in mesh["primitives"]:
            assert p.get("mode",4)==4 and "POSITION" in p["attributes"] and "TEXCOORD_0" in p["attributes"],"missing mesh positions/UV"
            pos=array(p["attributes"]["POSITION"]).astype(float)
            uv=array(p["attributes"]["TEXCOORD_0"]).astype(float)
            idx=(array(p["indices"]).reshape(-1) if "indices" in p else np.arange(len(pos))).astype(np.int64)
            assert len(idx)%3==0 and idx.min()>=0 and idx.max()<len(pos) and len(uv)==len(pos)
            assert np.isfinite(pos).all() and np.isfinite(uv).all()
            tri=idx.reshape(-1,3)
            total_triangles+=len(tri)
            corners=pos[tri]
            normals=np.cross(corners[:,1]-corners[:,0],corners[:,2]-corners[:,0])
            nondegenerate+=int((np.linalg.norm(normals,axis=1)>1e-12).sum())
            mat=doc["materials"][p["material"]]["pbrMetallicRoughness"]
            tid=mat["baseColorTexture"]["index"]
            tx=doc["textures"][tid]; img=images[tx["source"]]
            assert any(high-low>8 for low,high in img.getextrema()),"uniform color texture"
            t=np.array(img)
            uvs=np.mod(uv[tri].mean(axis=1),1)
            xs=np.minimum((uvs[:,0]*img.width).astype(int),img.width-1)
            ys=np.minimum((uvs[:,1]*img.height).astype(int),img.height-1)
            colors=t[ys,xs].astype(float)
            factor=np.array(mat.get("baseColorFactor",[1,1,1,1])[:3])
            colors*=factor
            allpos.append(pos); alltri.append(tri+sum(len(z) for z in allpos[:-1])); allcolor.append(colors)
    assert total_triangles==s["expected_triangles"],f"{s['id']}: triangle count {total_triangles}"
    assert nondegenerate>total_triangles*.9
    pos=np.concatenate(allpos); tri=np.concatenate(alltri); color=np.concatenate(allcolor)
    assert len(np.unique(pos,axis=0))>1000 and np.all(np.ptp(pos,axis=0)>0)
    sha=hashlib.sha256(data).hexdigest(); assert sha!=s["previous_sha256"],"old placeholder"
    # Approximate orthographic, texture-sampled diagnostics, not final Blender render.
    preview=Image.new("RGB",(1200,440),(239,241,244))
    draw=ImageDraw.Draw(preview)
    pos=pos-(pos.min(axis=0)+pos.max(axis=0))/2
    nr=np.cross(pos[tri[:,1]]-pos[tri[:,0]],pos[tri[:,2]]-pos[tri[:,0]])
    nlen=np.maximum(np.linalg.norm(nr,axis=1,keepdims=True),1e-12)
    nr=nr/nlen
    light=np.array([.6,.8,.5]);light/=np.linalg.norm(light)
    shade=.68+.32*np.abs(nr@light)
    c=np.clip(color*shade[:,None],0,255).astype("uint8")
    for panel,angle in enumerate([35,90,145]):
        a=np.radians(angle)
        forward=np.array([np.sin(a),.38,np.cos(a)]);forward/=np.linalg.norm(forward)
        right=np.cross(np.array([0.,1.,0.]),forward);right/=np.linalg.norm(right)
        up=np.cross(forward,right);up/=np.linalg.norm(up)
        xy=np.column_stack([pos@right,pos@up]); xy-= (xy.min(axis=0)+xy.max(axis=0))/2
        scale=min(355/max(np.ptp(xy[:,0]),1e-9),335/max(np.ptp(xy[:,1]),1e-9))
        xy[:,0]=xy[:,0]*scale+panel*400+200;xy[:,1]=-xy[:,1]*scale+220
        z=pos@forward
        order=np.argsort(z[tri].mean(axis=1))
        for i in order:
            pts=[tuple(map(float,v)) for v in xy[tri[i]]]
            draw.polygon(pts,fill=tuple(int(v) for v in c[i]))
        draw.text((panel*400+16,12),f"{s['id']} | view {panel+1}",fill=(30,39,52))
    draw.text((16,415),f"Actual embedded mesh and texture diagnostic | {total_triangles:,} triangles | {len(images)} decoded textures | not a Blender beauty render",fill=(30,39,52))
    buf=io.BytesIO();preview.save(buf,format="PNG")
    rec={**s,"glb_version":2,"triangles":total_triangles,"meshes":len(meshes),"nodes":len(doc["nodes"]),"materials":len(doc["materials"]),"textures":len(doc["textures"]),"embedded_images":len(images),"decoded_images":imfacts,"vertices":len(pos),"nondegenerate_triangles":nondegenerate,"skins":len(doc.get("skins",[])),"animations":len(doc.get("animations",[])),"animation_names":[x.get("name","") for x in doc.get("animations",[])],"bytes":len(data),"sha256":sha,"status":"verified","source_size_matches":True,"source_triangle_count_matches":True,"preview_path":"05_车辆实物核验预览/"+s["id"]+"_actual_mesh.png"}
    return rec,buf.getvalue()
def job(s):
    data=download(s); rec,preview=validate(s,data); return (rec,data,preview)
with cf.ThreadPoolExecutor(max_workers=2) as pool:
    results=list(pool.map(job,SPEC))
# All five must pass before any modification.
assert len(results)==5
records={r[0]["id"]:r[0] for r in results}
old=json.loads((ROOT/"导入核验结果.json").read_text(encoding="utf-8"))
(ROOT/"车辆修复前核验记录.json").write_text(json.dumps([r for r in old if r["id"] in records],ensure_ascii=False,indent=2),encoding="utf-8")
for rec,data,png in results:
    (ROOT/rec["path"]).write_bytes(data)
    pp=ROOT/rec["preview_path"];pp.parent.mkdir(exist_ok=True);pp.write_bytes(png)
    print(rec["id"],rec["bytes"],rec["triangles"],rec["textures"],rec["sha256"],flush=True)
updated=[records.get(r["id"],r) for r in old]
assert len(updated)==20 and len({r["sha256"] for r in updated})==20
for r in updated:
    file=ROOT/r["path"]
    assert file.is_file() and file.stat().st_size==r["bytes"] and hashlib.sha256(file.read_bytes()).hexdigest()==r["sha256"],r["id"]
(ROOT/"导入核验结果.json").write_text(json.dumps(updated,ensure_ascii=False,indent=2),encoding="utf-8")
src=json.loads((ROOT/"素材清单.json").read_text(encoding="utf-8"))
specs={s["id"]:s for s in SPEC}
src=[specs.get(r["id"],r) for r in src]
(ROOT/"素材清单.json").write_text(json.dumps(src,ensure_ascii=False,indent=2),encoding="utf-8")
fields=["id","name","path","provider","source","download","license","license_url","use","status","bytes","sha256","triangles","meshes","nodes","materials","textures","embedded_images","skins","animations","source_size_matches","source_triangle_count_matches","preview_path","error"]
with (ROOT/"素材来源与实际用途.csv").open("w",encoding="utf-8-sig",newline="") as f:
    w=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore");w.writeheader();w.writerows(updated)
motion=json.loads((ROOT/"动作库核验结果.json").read_text(encoding="utf-8"))
checksum=[r["sha256"]+"  "+r["path"] for r in updated]
mfile=ROOT/motion["path"];assert hashlib.sha256(mfile.read_bytes()).hexdigest()==motion["sha256"]
checksum.append(motion["sha256"]+"  "+motion["path"])
for r,_,png in results:
    checksum.append(hashlib.sha256(png).hexdigest()+"  "+r["preview_path"])
(ROOT/"SHA256SUMS").write_text("\n".join(checksum)+"\n",encoding="utf-8")
(ROOT/"车辆修复验收.json").write_text(json.dumps([r[0] for r in results],ensure_ascii=False,indent=2),encoding="utf-8")
# Correct descriptions only after binary verification.
readme=ROOT/"README.md"
p=readme.read_text(encoding="utf-8")
p=p.replace("5个简化车辆仅作为极远景备用","5个简化车辆已在本次修复中全部替换")
p=p.replace("优先C10–C15贴图车辆；C01/C02/C03/C06/C09为简单远景备用。","C01/C02/C03/C06/C09已替换为真正的带贴图GLB，与C10–C15合计11个贴图车辆。五个旧编号和路径保留以避免脚本失效。C01实际为灰色车，C06为通用公交而非精确12米车型，按实际尺寸校核。")
p+="\n## 五个车辆占位模型修复\n\n[修复验收](车辆修复验收.json) · [实际网格及贴图诊断预览](05_车辆实物核验预览/) · [修复前核验记录](车辆修复前核验记录.json)。每个新GLB与源站标注的字节数、三角面数、3张内嵌贴图完全匹配；检查所有贴图可解码、网格顶点、索引、UV及SHA256。诊断图由实际GLB生成，非Blender最终效果。C01、C06的旧文件名为兼容保留。仍需在Blender实际测试导入、尺寸及轮胎分离。\n"
readme.write_text(p,encoding="utf-8")
prompt=ROOT/"Duet_人物车辆优化提示词.md"
p=prompt.read_text(encoding="utf-8").replace("C10–C15为写实贴图汽车优先测试，C01–C03/C06/C09为简单远景备选。","C01/C02/C03/C06/C09已原路径修复，与C10–C15合计11个真实带贴图GLB。务必重新git pull，删除/重导入工程中已缓存的旧简化几何，核验车辆修复验收.json及SHA256SUMS。C01实际灰色，C06通用公交，旧文件名保留；按尺寸校核，不因旧名直接认定为12米。")
prompt.write_text(p,encoding="utf-8")
readme=REPO/"README.md"
p=readme.read_text(encoding="utf-8").replace("6 个约1.9万三角面的贴图车辆，5 个仅供极远景使用的简化车辆","11 个约1.8–2.0万三角面的带贴图车辆（C01/C02/C03/C06/C09原占位模型已替换并完成字节数、三角面和贴图核验）").replace("优先使用 P10–P18、C10–C15；第一轮未通过的动画模型未上传，记录见17目录。","优先使用 P10–P18 及全部11个车辆模型；C01/C02/C03/C06/C09已修复原文件，见[车辆修复验收](17_CC0人物与车辆模型/车辆修复验收.json)和[实际网格核验预览](17_CC0人物与车辆模型/05_车辆实物核验预览/)。第一轮未通过的动画模型未上传，记录见17目录。")
readme.write_text(p,encoding="utf-8")
print("All 20 existing/replaced GLBs + action pack checksum verified. New diagnostic previews generated.")
