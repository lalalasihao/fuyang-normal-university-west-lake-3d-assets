"""Run in Blender Python after opening COPY of V3. Creates draft shot cameras; does not render or save. Adjust coordinates to actual scene, test collisions. 
blender -b V3_copy.blend --python create_camera_rig.py -- /absolute/path/02_相机分镜参数.json
"""
import bpy, sys, json, math
from mathutils import Vector
from pathlib import Path
path=Path(sys.argv[sys.argv.index("--")+1]) if "--" in sys.argv else Path(__file__).resolve().parents[1]/"02_相机分镜参数.json"
data=json.loads(path.read_text(encoding="utf-8"))
scene=bpy.context.scene
# Remove only existing camera-bound markers in the open COPY, so old V3 cuts cannot override V4.
for marker in list(scene.timeline_markers):
    if marker.camera is not None: scene.timeline_markers.remove(marker)
scene.render.fps=30; scene.render.fps_base=1; scene.frame_start=1; scene.frame_end=3600
scene.render.resolution_x=3840; scene.render.resolution_y=2160; scene.render.resolution_percentage=100
col=bpy.data.collections.new("V4_DRAFT_CAMERA_RIG"); scene.collection.children.link(col)
def interpolate(points,t):
    if len(points)==1:return Vector(points[0])
    j=min(len(points)-2,int(t*(len(points)-1))); u=t*(len(points)-1)-j
    # Linear position with continuous eased knot transitions for draft; replace with arc-length spline for final.
    return Vector(points[j]).lerp(Vector(points[j+1]),u)
def make_cam(name,shots):
    cam=bpy.data.objects.new(name,bpy.data.cameras.new(name))
    col.objects.link(cam); cam.data.sensor_width=36; cam.data.lens=shots[0]["lens_mm"]; cam.data.clip_end=3000
    previous=None
    cam.rotation_mode="QUATERNION"
    for shot in shots:
        first,end=shot["start_frame"],shot["end_frame"]
        for frame in range(first,end+1):
            t=(frame-first)/max(1,end-first)
            # S11/S12 share position at cut, no ease-to-stop. Final refine continuous derivative across joint.
            if len(shots)==1:t=t*t*(3-2*t)
            loc=interpolate(shot["camera_waypoints_m"],t)
            target=interpolate(shot["target_waypoints_m"],t)
            q=(target-loc).to_track_quat('-Z','Y')
            if previous and q.dot(previous)<0:q.negate()
            previous=q.copy();cam.location=loc;cam.rotation_quaternion=q
            cam.keyframe_insert(data_path="location",frame=frame)
            cam.keyframe_insert(data_path="rotation_quaternion",frame=frame)
    return cam
shots=data["shots"]; i=0
while i<len(shots):
    s=shots[i]
    pair=shots[i:i+2] if s["id"]=="S11" else [s]
    cam=make_cam("V4_"+s["id"],pair)
    marker=scene.timeline_markers.new("V4_"+s["id"],frame=s["start_frame"]);marker.camera=cam
    if len(pair)==2: scene.timeline_markers.new("V4_S12_WEATHER_CONTINUOUS",frame=pair[1]["start_frame"])
    if i==0:scene.camera=cam
    i+=len(pair)
# Store weather keyframe properties on an empty as a binding target for World/Geometry Nodes drivers. No effect until connected.
ctrl=bpy.data.objects.new("V4_WEATHER_CONTROL",None);col.objects.link(ctrl)
for row in data["weather"]:
    for key,v in row.items():
        if key in ("frame","seconds"):continue
        ctrl[key]=v;ctrl.keyframe_insert(data_path='["'+key+'"]',frame=row["frame"])
scene.frame_set(1)
print("Draft rigs added only. Connect weather control drivers, refine velocity, collision-check, save as NEW file.")
