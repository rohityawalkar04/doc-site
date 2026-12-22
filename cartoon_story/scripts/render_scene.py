"""Animated 3D procrastination story for the isolated cartoon reel pipeline."""
import argparse, json, math, sys, time
from pathlib import Path
import bpy
from mathutils import Vector

def get_args():
    argv=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    p=argparse.ArgumentParser(); p.add_argument("--story",required=True); p.add_argument("--output",required=True); p.add_argument("--preview-seconds",type=int,default=0)
    return p.parse_args(argv)

def material(name,color,rough=.8,metal=0):
    m=bpy.data.materials.new(name); m.diffuse_color=(*color,1); m.use_nodes=True
    bs=m.node_tree.nodes.get("Principled BSDF"); bs.inputs["Base Color"].default_value=(*color,1)
    bs.inputs["Roughness"].default_value=rough; bs.inputs["Metallic"].default_value=metal
    return m

def ball(name,loc,scale,mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16,ring_count=12,location=loc)
    o=bpy.context.object; o.name=name; o.scale=scale; o.data.materials.append(mat); bpy.ops.object.shade_smooth(); return o

def block(name,loc,scale,mat,bevel=.04):
    bpy.ops.mesh.primitive_cube_add(size=1,location=loc); o=bpy.context.object; o.name=name
    o.dimensions=scale; bpy.ops.object.transform_apply(location=False,rotation=False,scale=True); o.data.materials.append(mat)
    if bevel:
        b=o.modifiers.new("Soft edges","BEVEL"); b.width=bevel; b.segments=2
        o.modifiers.new("Weighted normals","WEIGHTED_NORMAL")
    return o

def key(o,f,loc=None,rot=None,scale=None):
    if loc is not None: o.location=loc; o.keyframe_insert(data_path="location",frame=f)
    if rot is not None: o.rotation_euler=rot; o.keyframe_insert(data_path="rotation_euler",frame=f)
    if scale is not None: o.scale=scale; o.keyframe_insert(data_path="scale",frame=f)

def main():
    a=get_args(); cfg=json.loads(Path(a.story).read_text()); fps=int(cfg["render_fps"]); full_total=int(cfg["duration_seconds"])*fps; total=(a.preview_seconds*fps) if a.preview_seconds else full_total
    sc=bpy.context.scene; bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.delete(use_global=False)
    engines={e.identifier for e in sc.render.bl_rna.properties["engine"].enum_items}
    # GitHub-hosted runners do not expose a GPU. Eevee was falling back to a very
    # slow software path (~29 seconds per frame in CI). Workbench keeps the real
    # 3D geometry, materials, camera and keyframed character animation, but uses
    # a much lighter studio render path suitable for CPU-only CI.
    if "BLENDER_WORKBENCH" in engines:
        sc.render.engine="BLENDER_WORKBENCH"
        shading=sc.display.shading
        shading.light="STUDIO"
        shading.studio_light="paint.sl"
        shading.color_type="MATERIAL"
        shading.show_shadows=True
        shading.show_cavity=True
        shading.cavity_type="BOTH"
        shading.cavity_ridge_factor=1.15
        shading.cavity_valley_factor=1.0
    else:
        sc.render.engine="BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
        if hasattr(sc, "eevee") and hasattr(sc.eevee, "taa_render_samples"):
            sc.eevee.taa_render_samples=8
    # Render at 360x640 and upscale in FFmpeg to the final 720x1280 delivery size.
    sc.render.resolution_x=360; sc.render.resolution_y=640; sc.render.resolution_percentage=100
    sc.render.fps=fps; sc.frame_start=1; sc.frame_end=total; sc.render.image_settings.file_format="PNG"
    sc.render.image_settings.color_mode="RGB"; sc.view_settings.view_transform="Standard"
    sc.view_settings.look="Medium High Contrast"; sc.render.filepath=str(Path(a.output).resolve().parent/"frames"/"frame_")
    Path(sc.render.filepath).parent.mkdir(parents=True,exist_ok=True)
    # Warm bedroom / study set.
    wall=material("midnight teal wall",(.055,.12,.19)); floor=material("warm floor",(.22,.14,.11))
    wood=material("desk walnut",(.30,.16,.09)); blue=material("hoodie blue",(.07,.22,.52))
    skin=material("warm skin",(.68,.39,.25)); hair=material("dark hair",(.025,.018,.015))
    pants=material("charcoal pants",(.055,.07,.10)); white=material("paper",(.92,.89,.78))
    screen=material("phone glow",(.10,.45,.72),.25); black=material("phone",(.012,.016,.022),.2)
    gold=material("lamp gold",(.95,.55,.12),.35); red=material("alarm red",(.75,.06,.045))
    green=material("progress green",(.10,.55,.30))
    block("floor",(0,0,-.22),(12,12,.4),floor); block("back wall",(0,2.8,4),(12,.25,9),wall)
    # Desk, chair, lamp, books, clock and phone are separate objects for visible story actions.
    desk=block("study desk",(0,-.2,1.15),(4.7,1.35,.22),wood)
    for x in (-2,2): block("desk leg",(x,-.15,.55),(.16,.16,1.2),wood)
    block("window frame",(-3,2.62,3.5),(2.0,.12,2.1),gold)
    block("window night glass",(-3,2.53,3.5),(1.75,.05,1.85),wall)
    for i in range(4): ball("distant star",(-3.55+i*.36,2.45,3.9+(i%2)*.35),(.035,.025,.035),white)
    block("chair seat",(0,.75,.85),(1.3,1.0,.18),wood); block("chair back",(0,1.15,1.55),(1.3,.18,1.5),wood)
    # Student: rounded body, expressive head, eyes/brows, articulated arms and legs.
    torso=ball("Aarav hoodie",(0,.25,1.85),(.62,.42,.72),blue)
    head=ball("Aarav head",(0,.18,2.85),(.48,.43,.53),skin)
    haircap=ball("Aarav hair",(0,.2,3.22),(.49,.44,.27),hair)
    fringe=ball("hair fringe",(-.12,-.20,3.12),(.34,.22,.16),hair)
    eyes=[]; brows=[]
    for x in (-.17,.17):
        eyes.append(ball("eye",(x,-.225,2.91),(.075,.035,.09),white))
        ball("pupil",(x,-.26,2.91),(.032,.02,.05),black)
        brows.append(ball("eyebrow",(x,-.23,3.08),(.11,.035,.035),hair))
    mouth=ball("mouth",(0,-.265,2.68),(.12,.025,.035),red)
    arms=[]
    for x in (-.58,.58):
        arm=ball("hoodie arm",(x,.12,1.98),(.19,.22,.55),blue); arms.append(arm)
        ball("hand",(x,-.04,1.48),(.14,.13,.14),skin)
    for x in (-.24,.24):
        ball("leg",(x,.35,.75),(.23,.27,.52),pants)
    phone=block("phone",(1.15,-.78,1.43),(.34,.06,.58),black,.04)
    phone_screen=block("phone screen",(1.15,-.82,1.45),(.27,.025,.43),screen,.015)
    book=block("closed textbook",(-1.05,-.55,1.39),(.95,.65,.16),red,.03)
    pages=block("book pages",(-1.05,-.57,1.48),(.88,.59,.045),white,.01)
    notebook=block("open notebook",(-1.0,-.55,1.42),(.95,.68,.05),white,.01)
    clock=block("digital clock",(1.8,.0,1.55),(.55,.22,.34),black,.04)
    clockface=ball("clock red glow",(1.8,-.125,1.57),(.16,.025,.08),red)
    lampbase=ball("lamp base",(1.8,.15,1.35),(.35,.3,.08),gold)
    lampstem=block("lamp stem",(1.8,.15,1.8),(.08,.08,.85),gold)
    lampshade=ball("lamp shade",(1.8,.12,2.25),(.34,.28,.22),gold)
    # Wall calendar and backpack add college context.
    block("calendar",(3,2.62,3.2),(.9,.08,1.15),white)
    bag=ball("college backpack",(-2.5,.7,.7),(.48,.32,.65),blue)
    # Lighting and camera.
    bpy.ops.object.light_add(type="AREA",location=(-3,-4,7)); keylight=bpy.context.object; keylight.data.energy=900; keylight.data.size=5
    bpy.ops.object.light_add(type="AREA",location=(4,1,5)); fill=bpy.context.object; fill.data.energy=450; fill.data.size=4
    bpy.ops.object.camera_add(location=(0,-10,3.0)); cam=bpy.context.object; cam.data.type="ORTHO"; sc.camera=cam
    target=Vector((0,0,1.9)); cam.rotation_euler=(target-cam.location).to_track_quat("-Z","Y").to_euler()
    # Scene timing and camera direction come from the explicit storyboard quality plan.
    storyboard=cfg.get("storyboard", [])
    if len(storyboard) != 8:
        raise SystemExit(f"Expected 8 storyboard beats, got {len(storyboard)}.")
    for i, scene in enumerate(storyboard):
        s=max(1,1+int(float(scene["start_seconds"])*fps)); e=min(total,1+int(float(scene["end_seconds"])*fps)); mid=(s+e)//2
        if s>total: continue
        zoom=float(scene["camera_scale"])
        cam.data.ortho_scale=zoom; cam.data.keyframe_insert(data_path="ortho_scale",frame=s)
        cam.location.x=float(scene["camera_x"]); cam.keyframe_insert(data_path="location",frame=s)
        print(f"[storyboard] scene={i+1} emotion={scene['emotion']} action={scene['action']} camera={scene['camera']}",flush=True)
        if i==0: # direct-to-problem hook; head drops toward phone
            key(head,s,rot=(.18,0,.12)); key(head,e,rot=(.32,0,.18)); key(phone,s,loc=(1.15,-.78,1.43)); key(phone,e,loc=(.65,-.78,1.48))
            key(arms[1],s,rot=(0,0,0)); key(arms[1],e,rot=(0,0,-.9))
        elif i==1: # endless scrolling; phone rises, clock ticks
            key(phone,s,loc=(.65,-.78,1.48)); key(phone,e,loc=(.65,-.78,1.7))
            key(head,s,rot=(.32,0,.18)); key(head,e,rot=(.38,0,.22))
            for f in (s,e): key(clockface,f,scale=(.16,.025,.08) if f==s else (.21,.025,.08))
        elif i==2: # panic at the clock
            key(head,s,rot=(.38,0,.22)); key(head,e,rot=(-.2,0,0))
            key(mouth,s,scale=(.12,.025,.035)); key(mouth,e,scale=(.16,.025,.08))
            key(brows[0],s,loc=(-.17,-.23,3.08)); key(brows[0],e,loc=(-.17,-.23,3.16))
            key(clockface,s,scale=(.16,.025,.08)); key(clockface,e,scale=(.23,.025,.1))
        elif i==3: # overwhelmed, closes laptop/phone, looks at books
            key(phone,s,loc=(.65,-.78,1.7)); key(phone,e,loc=(1.7,-.78,1.43))
            key(phone_screen,s,loc=(.65,-.82,1.72)); key(phone_screen,e,loc=(1.7,-.82,1.45))
            key(head,s,rot=(-.2,0,0)); key(head,e,rot=(.1,0,-.12))
            key(arms[0],s,rot=(0,0,0)); key(arms[0],e,rot=(0,0,.45))
        elif i==4: # chooses one page
            key(notebook,s,loc=(-1.0,-.55,1.42)); key(notebook,e,loc=(-.65,-.55,1.5))
            key(book,s,loc=(-1.05,-.55,1.39)); key(book,e,loc=(-1.45,-.55,1.39))
            key(head,s,rot=(.1,0,-.12)); key(head,e,rot=(0,0,0))
            key(arms[0],s,rot=(0,0,.45)); key(arms[0],e,rot=(0,0,-.35))
        elif i==5: # focused work: head up, arms writing, green lamp glow
            key(head,s,rot=(0,0,0)); key(head,e,rot=(-.08,0,0))
            key(arms[0],s,rot=(0,0,-.35)); key(arms[0],mid,rot=(0,0,-.65)); key(arms[0],e,rot=(0,0,-.35))
            key(lampshade,s,scale=(.34,.28,.22)); key(lampshade,e,scale=(.39,.32,.25))
        elif i==6: # morning: brighter light and backpack ready
            key(head,s,rot=(-.08,0,0)); key(head,e,rot=(0,0,.05))
            key(bag,s,loc=(-2.5,.7,.7)); key(bag,e,loc=(-1.9,.7,.8))
            key(torso,s,loc=(0,.25,1.85)); key(torso,e,loc=(0,.25,2.0))
        else: # confident, imperfect but prepared
            key(head,s,rot=(0,0,.05)); key(head,e,rot=(0,0,-.08))
            key(arms[1],s,rot=(0,0,-.9)); key(arms[1],e,rot=(0,0,-.25))
            key(bag,s,loc=(-1.9,.7,.8)); key(bag,e,loc=(-1.4,.7,.8))
    # Smooth motion curves; render every frame to actual PNGs (not a Ken Burns still).
    for obj in sc.objects:
        anim = obj.animation_data
        if not anim or not anim.action:
            continue
        action = anim.action
        # Blender 4.3+ (including 5.x) stores curves in layered channelbags;
        # Blender 4.2 and earlier expose action.fcurves directly.
        curves = list(action.fcurves) if hasattr(action, "fcurves") else []
        if not curves and hasattr(action, "layers"):
            slot = getattr(anim, "action_slot", None)
            for layer in action.layers:
                for strip in layer.strips:
                    bag = strip.channelbag(slot) if slot else None
                    if bag:
                        curves.extend(list(bag.fcurves))
        for fc in curves:
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
    render_started=time.perf_counter()
    for f in range(1,total+1):
        sc.frame_set(f); sc.render.filepath=str(Path(a.output).resolve().parent/"frames"/f"frame_{f:04d}.png")
        bpy.ops.render.render(write_still=True)
        if f % 8 == 0 or f == total:
            elapsed=time.perf_counter()-render_started
            print(f"[render-progress] frame={f}/{total} elapsed={elapsed:.1f}s avg_frame={elapsed/f:.2f}s",flush=True)
    print(f"[timing] BLENDER_RENDER_SECONDS={time.perf_counter()-render_started:.1f}",flush=True)

if __name__=="__main__": main()
