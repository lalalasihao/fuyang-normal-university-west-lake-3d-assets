import argparse,json,pathlib,csv
P=pathlib.Path(__file__).resolve().parents[1]
R=P.parent
args=argparse.ArgumentParser()
args.add_argument("--require-media",action="store_true")
args=args.parse_args()
data=json.loads((P/"02_相机分镜参数.json").read_text(encoding="utf-8"))
assert data["fps"]==30 and data["frame_count"]==3600 and len(data["shots"])==26
last=0
for s in data["shots"]:
    assert s["start_frame"]==last+1 and s["end_frame"]-s["start_frame"]+1==s["duration_s"]*30
    assert s["end_s"]-s["start_s"]==s["duration_s"]
    last=s["end_frame"]
    for path in s["campus_reference_paths"]:
        assert (R/path).is_file(),path
assert last==3600
s11,s12=data["shots"][10:12]
assert s11["camera_waypoints_m"][-1]==s12["camera_waypoints_m"][0]
assert s11["target_waypoints_m"][-1]==s12["target_waypoints_m"][0]
assert s11["lens_mm"]==s12["lens_mm"]
for k in ("roof_cover","grass_cover","shrub_cover","paving_cover","road_cover"):
    vals=[x[k] for x in data["weather"]]
    assert vals==sorted(vals) and all(0<=v<=1 for v in vals)
if args.require_media:
    import hashlib
    results=json.loads((P/"媒体导入结果.json").read_text(encoding="utf-8"))
    assert len(results)==9
    for row in results:
        assert row["status"]=="verified",row
        fp=P/row["path"]
        assert fp.is_file() and hashlib.sha256(fp.read_bytes()).hexdigest()==row["sha256"],row
print("Plan validated: 26 shots; 3600 frames; 120s; references exist; weather accumulation monotonic. Actual camera collision and rendering must be checked separately.")
