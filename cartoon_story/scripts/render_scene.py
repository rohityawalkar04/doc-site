"""Scene-based 3D cartoon renderer for the isolated kindness-story pilot."""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--story", required=True)
    p.add_argument("--output", required=True)
    return p.parse_args(argv)


def mat(name, color, rough=0.78, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    return m


def sphere(name, loc, scale, material, segments=20):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=14, location=loc)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    o.data.materials.append(material)
    bpy.ops.object.shade_smooth()
    return o


def cube(name, loc, scale, material, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    o = bpy.context.object
    o.name = name
    o.dimensions = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(material)
    if bevel:
        mod = o.modifiers.new("Soft rounded edges", "BEVEL")
        mod.width = bevel
        mod.segments = 3
        o.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
    return o


def key(o, frame, loc=None, rot=None, scale=None):
    if loc is not None:
        o.location = loc
        o.keyframe_insert(data_path="location", frame=frame)
    if rot is not None:
        o.rotation_euler = rot
        o.keyframe_insert(data_path="rotation_euler", frame=frame)
    if scale is not None:
        o.scale = scale
        o.keyframe_insert(data_path="scale", frame=frame)


def character(name, x, coat, skin, hair, trousers, shoes, height=1.0):
    parts = {}
    z = lambda v: v * height
    parts["torso"] = sphere(name+"_coat", (x, 0, z(1.25)), (0.39, .27, z(.57)), coat)
    parts["head"] = sphere(name+"_head", (x, -.015, z(2.08)), (.34, .32, z(.38)), skin)
    parts["hair"] = sphere(name+"_hair", (x, .015, z(2.34)), (.35, .33, z(.19)), hair)
    # Hair fringe and ears give the silhouettes more character.
    sphere(name+"_fringe", (x, -.285, z(2.28)), (.24, .075, z(.12)), hair)
    for side in (-1, 1):
        sphere(name+"_ear", (x+side*.34, -.01, z(2.08)), (.075,.08,.105), skin)
        sphere(name+"_eye_white", (x+side*.125, -.305, z(2.12)), (.07,.035,.09), mat(name+"_eye_white",(.98,.98,.94)))
        sphere(name+"_pupil", (x+side*.125, -.337, z(2.12)), (.032,.018,.05), mat(name+"_pupil",(.035,.025,.02)))
        sphere(name+"_brow", (x+side*.125, -.305, z(2.245)), (.085,.025,.025), hair)
        leg = sphere(name+f"_leg_{side}", (x+side*.16, 0, z(.48)), (.13,.15,z(.42)), trousers)
        foot = sphere(name+f"_shoe_{side}", (x+side*.16,-.09,z(.13)), (.17,.25,.11), shoes)
        parts[f"leg{side}"] = leg
        parts[f"foot{side}"] = foot
        arm = sphere(name+f"_arm_{side}", (x+side*.47,-.01,z(1.32)), (.14,.16,z(.39)), coat)
        hand = sphere(name+f"_hand_{side}", (x+side*.49,-.06,z(.98)), (.12,.12,.12), skin)
        parts[f"arm{side}"] = arm
        parts[f"hand{side}"] = hand
    # Nose and a curved-looking smile made from a small flattened sphere.
    sphere(name+"_nose", (x,-.36,z(2.04)), (.055,.06,.065), skin)
    parts["mouth"] = sphere(name+"_smile", (x,-.323,z(1.94)), (.095,.025,.035), mat(name+"_mouth",(.35,.07,.08)))
    return parts


def animate_character(p, x, height, start, end, walk=False, gesture=False, kneel=False):
    mid = (start + end)//2
    for side in (-1, 1):
        arm = p[f"arm{side}"]
        hand = p[f"hand{side}"]
        leg = p[f"leg{side}"]
        # Character arm rotations create visible waving/repair gestures.
        base = 0.0
        raised = -0.85 if side == 1 else 0.35
        key(arm,start,rot=(base,0,0))
        key(hand,start,rot=(base,0,0))
        key(arm,mid,rot=(raised if gesture else base,0,0))
        key(arm,end,rot=(base,0,0))
        if walk:
            for f in range(start,end,8):
                phase=(f-start)/8
                key(leg,f,rot=(0,0,math.sin(phase*math.pi)*.28*(1 if side==1 else -1)))
    if kneel:
        key(p["torso"],mid,loc=(x,0,height*1.0),rot=(math.radians(-12),0,0))
        key(p["head"],mid,loc=(x,-.04,height*1.8),rot=(math.radians(18),0,0))
        key(p["torso"],end,loc=(x,0,height*1.25),rot=(0,0,0))
        key(p["head"],end,loc=(x,-.015,height*2.08),rot=(0,0,0))


def main():
    a=args()
    cfg=json.loads(Path(a.story).read_text(encoding="utf-8"))
    fps=int(cfg["render_fps"])
    duration=int(cfg["duration_seconds"])
    total=duration*fps
    scene=bpy.context.scene
    bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    engines={e.identifier for e in scene.render.bl_rna.properties["engine"].enum_items}
    scene.render.engine="BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    scene.render.resolution_x=480; scene.render.resolution_y=854; scene.render.resolution_percentage=100
    scene.render.fps=fps; scene.frame_start=1; scene.frame_end=total
    scene.render.image_settings.file_format="PNG"; scene.render.image_settings.color_mode="RGB"
    scene.render.image_settings.color_depth="8"
    scene.render.film_transparent=False
    if hasattr(scene,"eevee") and hasattr(scene.eevee,"taa_render_samples"):
        scene.eevee.taa_render_samples=8
    scene.render.image_settings.color_mode="RGB"
    scene.view_settings.view_transform="Standard"
    scene.view_settings.look="Medium High Contrast"
    scene.render.filepath=str(Path(a.output).resolve().parent/"frames"/"frame_")
    Path(scene.render.filepath).parent.mkdir(parents=True,exist_ok=True)
    # Story palette and softly layered environment.
    grass=mat("Meadow green",(.19,.43,.28)); path=mat("Warm path",(.72,.57,.39))
    sky=mat("Sky blue",(.34,.63,.84)); blue=mat("Aarav jacket",(.08,.28,.72))
    ochre=mat("Grandfather cardigan",(.73,.32,.12)); skin=mat("Warm skin",(.72,.43,.27))
    hair=mat("Dark hair",(.055,.035,.025)); pants=mat("Navy trousers",(.07,.11,.2))
    shoes=mat("Brown shoes",(.12,.055,.025)); red=mat("Kite red",(.85,.12,.12))
    cream=mat("Kite cream",(.98,.78,.4)); bench=mat("Bench wood",(.34,.14,.065))
    cube("Ground",(0,1,-.22),(14,8,.35),grass)
    cube("Path",(0,-.8,-.025),(14,2.1,.12),path)
    cube("Sky backdrop",(0,4,4),(18,.2,12),sky)
    # Park bench, trees and simple flowers establish an actual location.
    for tx in (-4.7,4.7):
        cube("Tree trunk",(tx,1,1.2),(.34,.4,2.5),bench)
        sphere("Tree crown",(tx,1,2.8),(1.0,.65,1.05),grass)
    for bx in (-.8,.8):
        cube("Bench seat",(bx,0,.68),(.9,.45,.16),bench,.06)
        cube("Bench back",(bx,.2,1.12),(.9,.14,.9),bench,.05)
    # Character scale and positions.
    aarav=character("Aarav",-1.9,blue,skin,hair,pants,shoes,.92)
    elder=character("Grandfather",1.1,ochre,skin,mat("Silver hair",(.48,.46,.42)),pants,shoes,1.0)
    # Kite has a diamond silhouette, visible string and ribbon tail.
    kite=sphere("Kite",(1.55,-.2,3.25),(.34,.045,.48),red)
    kite.rotation_euler[1]=math.radians(25)
    cube("Kite crossbar",(1.55,-.27,3.25),(.035,.05,.82),cream)
    string=cube("Kite string",(1.25,-.28,2.2),(.018,.018,1.7),cream)
    ribbon=sphere("Kite tail",(1.6,-.2,2.65),(.055,.05,.28),cream)
    # Camera: cuts are simulated by purposeful camera reframing across story beats.
    bpy.ops.object.camera_add(location=(0,-11,2.45)); cam=bpy.context.object
    cam.data.type="ORTHO"; cam.data.ortho_scale=7.4
    scene.camera=cam
    target=Vector((0,0,1.65))
    cam.rotation_euler=(target-cam.location).to_track_quat("-Z","Y").to_euler()
    bpy.ops.object.light_add(type="AREA",location=(-3,-5,7)); keylight=bpy.context.object
    keylight.data.energy=950; keylight.data.shape="DISK"; keylight.data.size=5
    bpy.ops.object.light_add(type="AREA",location=(4,1,5)); fill=bpy.context.object
    fill.data.energy=500; fill.data.size=4
    world=scene.world or bpy.data.worlds.new("Story world"); scene.world=world
    world.color=(.28,.38,.5)
    # Eight timed beats: each has a distinct action, camera framing and emotional pose.
    beat=total//8
    for i in range(8):
        s=1+i*beat; e=min(total,s+beat-1); m=(s+e)//2
        # Camera cuts between wide, medium and close framing.
        zoom=(7.4,6.6,5.7,5.5,6.0,5.2,6.4,5.6)[i]
        cam.data.ortho_scale=zoom; cam.data.keyframe_insert(data_path="ortho_scale",frame=s)
        cam.data.ortho_scale=zoom; cam.data.keyframe_insert(data_path="ortho_scale",frame=e)
        cam.location.x=(-.45,-.2,.15,.1,.35,.5,-.25,0)[i]
        cam.keyframe_insert(data_path="location",frame=s)
        # Aarav approaches, notices, kneels, repairs, celebrates, then heads off.
        if i==0:
            key(aarav["torso"],s,loc=(-2.3,0,1.15)); key(aarav["torso"],e,loc=(-.95,0,1.15))
            animate_character(aarav,-.95,.92,s,e,walk=True)
        elif i==1:
            key(aarav["head"],s,rot=(0,0,0)); key(aarav["head"],e,rot=(.12,0,.18))
            key(elder["head"],s,rot=(.15,0,0)); key(elder["head"],e,rot=(0,0,-.1))
        elif i==2:
            animate_character(aarav,-.95,.92,s,e,gesture=True,kneel=True)
            key(kite,s,loc=(1.45,-.2,2.75)); key(kite,e,loc=(1.45,-.2,2.9))
        elif i==3:
            animate_character(aarav,-.95,.92,s,e,gesture=True)
            key(aarav["arm1"],s,rot=(0,0,0)); key(aarav["arm1"],m,rot=(-1.0,0,0)); key(aarav["arm1"],e,rot=(-.5,0,0))
            key(elder["arm-1"],s,rot=(0,0,0)); key(elder["arm-1"],m,rot=(-.7,0,0)); key(elder["arm-1"],e,rot=(-.25,0,0))
        elif i==4:
            key(kite,s,loc=(1.45,-.2,2.9)); key(kite,e,loc=(1.6,-.2,4.6))
            key(ribbon,s,loc=(1.6,-.2,2.5)); key(ribbon,e,loc=(1.8,-.2,4.0))
        elif i==5:
            key(aarav["head"],s,rot=(0,0,0)); key(aarav["head"],e,rot=(-.08,0,.08))
            key(elder["head"],s,rot=(0,0,0)); key(elder["head"],e,rot=(-.12,0,-.08))
            key(aarav["arm1"],m,rot=(-.9,0,0)); key(elder["arm-1"],m,rot=(-.9,0,0))
        elif i==6:
            key(aarav["torso"],s,loc=(-.9,0,1.15)); key(aarav["torso"],e,loc=(-2.5,0,1.15))
            animate_character(aarav,-2.5,.92,s,e,walk=True)
        else:
            key(kite,s,loc=(1.6,-.2,4.6)); key(kite,e,loc=(1.6,-.2,5.1))
            key(aarav["head"],s,rot=(0,0,0)); key(aarav["head"],e,rot=(0,0,.18))
    # Keep all animation interpolation smooth and render the complete timeline.
    for obj in scene.objects:
        if obj.animation_data and obj.animation_data.action:
            for fc in obj.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation="BEZIER"
    for frame in range(1,total+1):
        scene.frame_set(frame)
        scene.render.filepath=str(Path(a.output).resolve().parent/"frames"/f"frame_{frame:04d}.png")
        bpy.ops.render.render(write_still=True)


if __name__=="__main__":
    main()
