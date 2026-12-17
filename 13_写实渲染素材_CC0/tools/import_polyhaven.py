"""One-time, reproducible import of explicitly CC0 Poly Haven assets.
Keeps previous building maps; downloads only missing paths; validates source MD5.
No credentials are needed for the asset downloads. Run from repository root.
"""
import csv, hashlib, json, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ASSETS=[
("01_建筑墙面","01_浅灰混凝土","concrete_wall_008"),
("01_建筑墙面","02_浅灰石材拼缝","concrete_tile_facade"),
("01_建筑墙面","03_白色抹灰","white_plaster_02"),
("01_建筑墙面","04_矩形外墙砖","rectangular_facade_tiles"),
("01_建筑墙面","05_花岗岩石材","granite_tile_03"),
("02_道路广场","01_灰色步道铺装","pavement_01"),
("02_道路广场","02_红褐色砂岩铺装","red_sandstone_pavement"),
("02_道路广场","03_清洁沥青","clean_asphalt"),
("02_道路广场","04_旧沥青","asphalt_02"),
("02_道路广场","05_塑胶跑道","rubberized_track"),
("03_绿化与树皮","01_草地地表","grass_ground"),
("03_绿化与树皮","02_落叶草地","leafy_grass"),
("03_绿化与树皮","03_冬季枯草","withered_grass"),
("03_绿化与树皮","04_香樟树皮","japanese_camphor_bark"),
("03_绿化与树皮","05_三角枫树皮","trident_maple_bark"),
("04_雪景","01_新雪与足迹","snow_01"),
("04_雪景","02_松软积雪","snow_02"),
("04_雪景","03_车辙泥雪","snow_05"),
("04_雪景","04_积雪沥青","asphalt_snow")]
SKIES=[("01_晴天散云","kloofendal_38d_partly_cloudy_puresky"),("02_雪天阴云","kloofendal_overcast_puresky")]
MODELS=[("01_木质长椅","painted_wooden_bench"),("02_路灯","street_lamp_01"),("03_草丛","grass_medium_01")]
FOLIAGE=[("06_阔叶枝叶素材","tree_small_02",["leaves_diff","leaves_alpha","leaves_nor_gl","branch_diff"]),("07_松树针叶素材","pine_tree_01",["twig_diff","twig_alpha","twig_nor_gl"])]
def http(url):
    for attempt in range(4):
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"FuyangCampusAssets/1.0 (public CC0 project)"})
            with urllib.request.urlopen(req,timeout=90) as response:
                return response.read()
        except Exception as ex:
            if attempt==3:raise
            time.sleep(2**attempt)
def metadata(k):
    return json.loads(http("https://api.polyhaven.com/files/"+k))
def run():
    ids=list(dict.fromkeys([x[2] for x in ASSETS]+[x[1] for x in SKIES+MODELS]+[x[1] for x in FOLIAGE]))
    with ThreadPoolExecutor(max_workers=6) as ex: meta=dict(zip(ids,ex.map(metadata,ids)))
    jobs=[]
    names={"Diffuse":"BaseColor_颜色","nor_gl":"NormalGL_法线","Rough":"Roughness_粗糙度","Displacement":"Height_高度"}
    for cat,label,k in ASSETS:
        for ch,name in names.items():
            res="2k" if ch=="Diffuse" and k in {"concrete_wall_008","concrete_tile_facade","granite_tile_03","pavement_01","snow_02"} else "1k"
            rel=f"{cat}/{label}_{k}/{name}_{res}.jpg"
            jobs.append((k,rel,meta[k][ch][res]["jpg"]))
    for label,k in SKIES:
        res="2k"
        jobs.append((k,f"05_HDRI天空/{label}_{k}_{res}.hdr",meta[k]["hdri"][res]["hdr"]))
    for label,k in MODELS:
        d=meta[k]["gltf"]["1k"]["gltf"]
        prefix=f"06_可导入3D资产/{label}_{k}/"
        jobs.append((k,prefix+k+"_1k.gltf",d))
        for rel,info in d.get("include",{}).items():
            jobs.append((k,prefix+rel,info))
    for label,k,channels in FOLIAGE:
        for ch in channels:
            fmts=meta[k][ch]["1k"];fmt="png" if ch.endswith("alpha") and "png" in fmts else "jpg" if "jpg" in fmts else next(iter(fmts))
            jobs.append((k,f"03_绿化与树皮/{label}_{k}/{ch}_1k.{fmt}",fmts[fmt]))
    def download(job):
        k,rel,info=job; p=ROOT/rel; p.parent.mkdir(parents=True,exist_ok=True)
        existing=p.is_file() and p.stat().st_size>0
        if not existing:
            data=http(info["url"])
            if len(data)!=info["size"]:raise ValueError(f"size mismatch: {rel}")
            if info.get("md5") and hashlib.md5(data).hexdigest()!=info["md5"]:raise ValueError(f"MD5 mismatch: {rel}")
            if p.suffix==".jpg" and not data.startswith(b"\xff\xd8"):raise ValueError(f"not JPEG: {rel}")
            if p.suffix==".png" and not data.startswith(b"\x89PNG"):raise ValueError(f"not PNG: {rel}")
            if p.suffix==".hdr" and not data.startswith(b"#?"):raise ValueError(f"not HDR: {rel}")
            p.write_bytes(data)
        data=p.read_bytes()
        status="已有贴图保留（可能已重新编码）" if existing else "官方原始下载（MD5已验证）"
        print(f"OK {rel} {len(data)}",flush=True)
        return [rel,k,"https://polyhaven.com/a/"+k,info["url"],"CC0-1.0",status,len(data),hashlib.sha256(data).hexdigest()]
    with ThreadPoolExecutor(max_workers=8) as ex: rows=list(ex.map(download,jobs))
    for p in ROOT.glob("06_可导入3D资产/*/*.gltf"):
        d=json.loads(p.read_text())
        for item in d.get("buffers",[])+d.get("images",[]):
            uri=item.get("uri")
            if uri and not uri.startswith("data:") and not (p.parent/uri).is_file():raise FileNotFoundError(uri)
    with (ROOT/"素材来源和用途.csv").open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["本地路径","素材ID","素材介绍页","原始下载网址","许可","处理状态","字节数","SHA256"]);w.writerows(sorted(rows))
    (ROOT/"SHA256SUMS").write_text("".join(row[7]+"  "+row[0]+"\n" for row in sorted(rows)),encoding="utf-8")
    (ROOT/"导入结果.json").write_text(json.dumps({"verified_asset_files":len(rows),"pbr_sets":len(ASSETS),"hdris":len(SKIES),"gltf_models":len(MODELS),"total_bytes":sum(row[6] for row in rows)},ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"SUCCESS {len(rows)} asset files",flush=True)
if __name__=="__main__":run()
