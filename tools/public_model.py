"""Create a separate path-clean public T3 revision. Run on a working copy in Blender."""
import bpy,sys,re,json
from pathlib import Path
src=Path(bpy.data.filepath).resolve()
dest=Path(sys.argv[sys.argv.index('--')+1]).resolve()
assert src != dest and not dest.exists() and 'UAP Source' in bpy.data.scenes
# File metadata is copied to both scenes when the appendable asset is assembled.
def portable(value):
    if isinstance(value,dict):
        return {k:portable(v) for k,v in value.items()}
    if isinstance(value,list):
        return [portable(v) for v in value]
    if isinstance(value,str) and re.match(r'^(?:[a-zA-Z]:[\\/]|/(?:Users|home|Volumes|private|tmp)/)',value):
        return value.replace('\\','/').rstrip('/').rsplit('/',1)[-1]
    return value
for group in [bpy.data.objects,bpy.data.materials,bpy.data.scenes,bpy.data.meshes,bpy.data.collections,bpy.data.images]:
    for block in group:
        for k,v in list(block.items()):
            if not isinstance(v,str):
                continue
            if k.endswith('_json') or v.startswith(('{','[')):
                try:
                    obj=json.loads(v)
                except ValueError:
                    obj=None
                if obj is not None and obj!=portable(obj):
                    block[k]=json.dumps(portable(obj),ensure_ascii=False)
                    continue
            if v != portable(v):
                block[k]=portable(v)
for s in bpy.data.scenes:
    s.render.filepath='//renders/'
    s.render.use_stamp=False
bpy.data.scenes['UAP Source']['uap_public_revision']='0.4.3'
guide=bpy.data.texts['UAP T3 - Guide.txt']
body=guide.as_string()
guide.clear()
guide.write(body.replace('UAP 0.4.1','UAP 0.4.3').replace('UAP 0.4.2','UAP 0.4.3'))
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=False, compress=True,copy=True)
print('Public model saved',dest.name)