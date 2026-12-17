import json, struct, hashlib, math, sys, shutil, pathlib
from itertools import islice
P=pathlib.Path
root=P('18_CC0动态人物模型')
root.mkdir(exist_ok=True)
records=[]
def check(p):
    data=p.read_bytes()
    assert 20 < len(data) < 95_000_000
    magic,version,length=struct.unpack_from('<4sII',data)
    assert (magic,version,length)==(b'glTF',2,len(data))
    size,typ=struct.unpack_from('<II',data,12)
    assert typ==0x4E4F534A
    j=json.loads(data[20:20+size])
    off=20+size
    sz,typ=struct.unpack_from('<II',data,off)
    assert typ==0x004E4942
    b=memoryview(data)[off+8:off+8+sz]
    assert len(b)==sz and not j.get('extensionsRequired')
    nodes=j['nodes']; skins=j['skins']; meshes=j['meshes']; acc=j['accessors']; views=j['bufferViews']
    def array(aidx):
        a=acc[aidx]; v=views[a['bufferView']]
        assert 'sparse' not in a
        tp={5120:'b',5121:'B',5122:'h',5123:'H',5125:'I',5126:'f'}[a['componentType']]
        n={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}[a['type']]
        st=struct.Struct('<'+tp*n); off=v.get('byteOffset',0)+a.get('byteOffset',0)
        stride=v.get('byteStride',st.size)
        assert off+(a['count']-1)*stride+st.size <= len(b)
        for i in range(a['count']):
            row=st.unpack_from(b,off+i*stride)
            yield row
    allj=set()
    for skin in skins:
        assert len(skin['joints']) >= 12
        allj.update(skin['joints'])
        m=acc[skin['inverseBindMatrices']]
        assert m['count']==len(skin['joints']) and m['type']=='MAT4'
        assert all(all(math.isfinite(i) for i in row) for row in array(skin['inverseBindMatrices']))
    weighted=0; tris=0
    joint_range=max(len(s['joints']) for s in skins)
    for node in nodes:
        if 'skin' not in node or 'mesh' not in node: continue
        for pr in meshes[node['mesh']]['primitives']:
            a=pr['attributes']
            assert 'JOINTS_0' in a and 'WEIGHTS_0' in a
            joints=a['JOINTS_0']; weights=a['WEIGHTS_0']
            assert acc[joints]['count']==acc[weights]['count']==acc[a['POSITION']]['count']
            div={5121:255,5123:65535}.get(acc[weights]['componentType'],1)
            for jj,ww in zip(array(joints),array(weights)):
                assert all(0<=k<len(skins[node['skin']]['joints']) for k in jj)
                assert all(math.isfinite(w) and w>=0 for w in ww)
                assert abs(sum(ww)/div-1)<0.04
                weighted+=1
            tris+=acc[pr['indices']]['count']//3 if 'indices' in pr else acc[a['POSITION']]['count']//3
    assert weighted>1000 and tris>500
    walks=[]
    for a in j.get('animations',[]):
        if 'walk' not in a.get('name','').lower(): continue
        moving=set(); seconds=0.
        for ch in a['channels']:
            target=ch['target']; sampler=a['samplers'][ch['sampler']]
            if target.get('node') not in allj or target['path'] not in ('rotation','translation'):continue
            times=list(array(sampler['input']))
            if len(times)<3:continue
            assert all(math.isfinite(t[0]) for t in times)
            assert all(times[i][0]<times[i+1][0] for i in range(len(times)-1))
            seconds=max(seconds,times[-1][0]-times[0][0])
            values=list(array(sampler['output']))
            assert all(all(math.isfinite(x) for x in v) for v in values)
            if any(any(abs(x-y)>0.003 for x,y in zip(values[0],v)) for v in values[1:]):
                moving.add(target['node'])
        if len(moving)>=4 and seconds>0.5: walks.append({'clip':a['name'],'duration_seconds':round(seconds,3),'moving_joints':len(moving)})
    assert walks,'no valid walk animation'
    images=j.get('images',[])
    for img in images:
        assert 'bufferView' in img or img.get('uri','').startswith('data:')
        if 'bufferView' in img:
            v=views[img['bufferView']]; i=v.get('byteOffset',0); raw=bytes(b[i:i+min(v['byteLength'],12)])
            assert raw.startswith(b'\x89PNG\r\n\x1a\n') or raw.startswith(b'\xff\xd8\xff') or raw[:4]==b'RIFF'
    if p.name.startswith('A'): assert len(images)>0 and len(allj)>=50
    return dict(file=p.name,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),joints=len(allj),weighted_vertices=weighted,triangles=tris,embedded_images=len(images),animations=[a.get('name','') for a in j['animations']],walks=walks)
for p in sorted(P('incoming').rglob('*.glb')):
    try:
        assert p.name.startswith(('A01_','A02_','A03_','A04_','A05_','A06_','B01_','B02_','B03_','B04_'))
        r=check(p)
        folder='01_MakeHuman写实人物' if p.name.startswith('A') else '02_低面数远景人物'
        dest=root/folder/p.name; dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(p,dest)
        r['path']=str(dest.relative_to(root))
        r['source']='MakeHuman CC0 / Ara 3D Gen (MIT)' if p.name.startswith('A') else 'Quaternius / CodePawl CC0 GLB dataset'
        records.append(r)
        print('VERIFIED',json.dumps(r,ensure_ascii=False))
    except Exception as e:
        print('REJECTED',p.name,repr(e))
assert records,'no verified models'
(root/'模型验证报告.json').write_text(json.dumps(records,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
(root/'SHA256SUMS').write_text(''.join(r['sha256']+'  '+r['path']+'\n' for r in records),encoding='utf8')
lines=['# 动态人物资源（含实际骨架、蒙皮和行走动画）','','实际入库的 GLB 已解析二进制并检查真实骨骼、权重、逆绑定矩阵、行走关键帧和非静态骨骼变化。不是占位符。','', '| 文件 | 骨骼 | 三角面 | 内嵌图片 | 动作 | 大小 |','|---|---:|---:|---:|---|---:|']
for r in records:
    lines.append(f"| [{r['file']}]({r['path']}) | {r['joints']} | {r['triangles']} | {r['embedded_images']} | {', '.join(w['clip'] for w in r['walks'])} 等 {len(r['animations'])} 个 | {r['bytes']/1048576:.2f} MiB |")
lines.extend(['','## 来源、许可与适用范围','- A 系列：基于 MakeHuman 的 CC0 身体、皮肤、服装、骨架资产，Ara 3D Gen (MIT) 生成的虚构成人校园人群。非真人扫描；为写实比例，不保证摄影级近景。动作是程序生成的循环，不是实拍动捕。','- A 系列行走为原地循环，可结合位移路径实现走路。','- [MakeHuman CC0 来源说明](https://github.com/TuriaArt/3d-gen-TU/blob/3d78dcad462feeeb64db7fe667a7c34105a10a45/scripts/ASSETS_LICENSE.txt) · [生成器 MIT 许可证](https://github.com/TuriaArt/3d-gen-TU/blob/3d78dcad462feeeb64db7fe667a7c34105a10a45/LICENSE)','- B 系列：Quaternius CC0 低面数动画人物，适合超远景/人群；不建议近景。来源：[Animated Men Pack](https://quaternius.com/packs/animatedmen.html)、[Animated Women Pack](https://quaternius.com/packs/animatedwomen.html)、[CodePawl GLB dataset](https://huggingface.co/datasets/codepawl/quaternius-glb)。','- [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/)','- 校验仅证明 GLB 结构与行走动画数据有效；未做 Blender 全帧视觉验收。','', '详细动作与 SHA256 见 [模型验证报告.json](模型验证报告.json) 和 [SHA256SUMS](SHA256SUMS)。'])
(root/'README.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
readme=P('README.md')
s=readme.read_text(encoding='utf8')
header='## 动态人物模型（骨骼与步行动画）'
if header not in s:
    pos=s.find('\n## ')
    block='\n'+header+'\n\n[浏览经骨骼、蒙皮与走路动画数据校验的实际模型](18_CC0动态人物模型/) · [验证报告](18_CC0动态人物模型/模型验证报告.json)。\n\n'
    s=s[:pos]+block+s[pos:] if pos!=-1 else s+block
    readme.write_text(s,encoding='utf8')
