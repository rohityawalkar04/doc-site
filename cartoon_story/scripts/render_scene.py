"""Procedural Blender scene for the first 3D cartoon feasibility pilot."""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def arguments():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--language", choices=("en", "hi"), required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--story", required=True)
    return p.parse_args(argv)


def material(name, color, roughness=0.72):
    m = bpy.data.materials.new(name)
    m.diffuse_color = (*color, 1)
    m.use_nodes = True
    m.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*color, 1)
    m.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = roughness
    return m


def uv_sphere(name, location, scale, mat):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return obj


def cylinder(name, location, radius, depth, mat, rotation=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=radius, depth=depth,
                                        location=location, rotation=rotation)
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    bpy.ops.object.shade_smooth()
    return obj


def make_character(prefix, x, clothes, skin, hair, scale=1.0):
    body = uv_sphere(prefix + "_body", (x, 0, 1.25 * scale), (0.48*scale, 0.34*scale, 0.68*scale), clothes)
    head = uv_sphere(prefix + "_head", (x, -0.02, 2.18 * scale), (0.43*scale, 0.4*scale, 0.46*scale), skin)
    uv_sphere(prefix + "_hair", (x, 0.0, 2.48 * scale), (0.44*scale, 0.4*scale, 0.22*scale), hair)
    for dx in (-0.15, 0.15):
        uv_sphere(prefix + "_eye", (x+dx*scale, -0.39*scale, 2.22*scale), (0.045*scale, 0.035*scale, 0.065*scale), material("eye_white", (0.98,0.98,0.95)))
        uv_sphere(prefix + "_pupil", (x+dx*scale, -0.423*scale, 2.22*scale), (0.018*scale, 0.015*scale, 0.03*scale), material("eye_dark", (0.08,0.06,0.05)))
    for dx in (-0.25, 0.25):
        cylinder(prefix + "_leg", (x+dx*scale, 0, 0.42*scale), 0.11*scale, 0.72*scale, clothes)
    return body, head


def key(obj, frame, location=None, rotation=None, scale=None):
    if location is not None:
        obj.location = location
        obj.keyframe_insert(data_path="location", frame=frame)
    if rotation is not None:
        obj.rotation_euler = rotation
        obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    if scale is not None:
        obj.scale = scale
        obj.keyframe_insert(data_path="scale", frame=frame)


def main():
    args = arguments()
    config = json.loads(Path(args.story).read_text(encoding="utf-8"))
    fps = int(config["fps"])
    frames = int(config["duration_seconds"] * fps)
    width, height = int(config["width"]), int(config["height"])

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    scene = bpy.context.scene
    # Ubuntu runners may ship Blender versions before EEVEE Next was introduced.
    available_engines = {item.identifier for item in scene.render.bl_rna.properties["engine"].enum_items}
    if "BLENDER_EEVEE_NEXT" in available_engines:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    elif "BLENDER_EEVEE" in available_engines:
        scene.render.engine = "BLENDER_EEVEE"
    else:
        raise RuntimeError(f"No supported Eevee render engine found: {sorted(available_engines)}")
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    # Render only a small set of high-quality story keyframes; FFmpeg animates them.
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 8
    scene.render.fps = fps
    scene.frame_end = frames
    # Blender 5 removed the legacy FFMPEG image-output mode. Render a PNG
    # image sequence instead; FFmpeg assembles it into the final MP4.
    frames_dir = Path(args.output).resolve().parent / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.filepath = str(frames_dir / "frame_")

    blue = material("Aarav_blue", (0.12, 0.36, 0.78))
    warm = material("Elder_warm", (0.78, 0.43, 0.22))
    skin = material("skin", (0.78, 0.52, 0.34))
    hair = material("hair", (0.09, 0.055, 0.035))
    ground = material("ground", (0.18, 0.42, 0.28))
    kite_mat = material("kite_red", (0.88, 0.16, 0.12))

    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.03))
    bpy.context.object.data.materials.append(ground)
    aarav, aarav_head = make_character("Aarav", -0.72, blue, skin, hair, 0.9)
    elder, elder_head = make_character("Elder", 0.78, warm, skin, hair, 1.0)
    kite = uv_sphere("Kite", (0.95, 0.1, 3.15), (0.3, 0.035, 0.42), kite_mat)
    kite.rotation_euler[1] = math.radians(25)

    # Gentle idle motion and simple gestures across the story beats.
    for frame in range(1, frames + 1, 24):
        phase = frame / fps
        key(aarav_head, frame, rotation=(0, 0, math.sin(phase*1.1)*0.08))
        key(elder_head, frame, rotation=(0, 0, math.sin(phase*0.8)*0.06))
        key(kite, frame, location=(0.95, 0.1, 3.0 + 0.18*math.sin(phase*1.7)))
    key(aarav, 1, location=(-1.25, 0, 1.12))
    key(aarav, frames//3, location=(-0.72, 0, 1.12))
    key(aarav, frames//2, rotation=(0, 0, math.radians(-12)))
    key(aarav, frames, location=(-0.55, 0, 1.12))
    key(elder, 1, location=(0.95, 0, 1.12))
    key(elder, frames//2, rotation=(0, 0, math.radians(10)))
    key(elder, frames, location=(0.72, 0, 1.12))
    for frame in range(1, frames + 1, 48):
        key(kite, frame, rotation=(0, math.sin(frame/fps)*0.18, math.radians(25)))
    # Keep Blender's default keyframe interpolation. Blender 5 uses layered
    # Actions and no longer exposes the legacy Action.fcurves collection.

    bpy.ops.object.camera_add(location=(0, -11.5, 2.4))
    camera = bpy.context.object
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 6.4
    camera.rotation_euler = (Vector((0, 0, 1.65)) - camera.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = camera
    bpy.ops.object.light_add(type="AREA", location=(-3.5, -4.5, 7))
    light = bpy.context.object
    light.data.energy = 850
    light.data.shape = "DISK"
    light.data.size = 5
    bpy.ops.object.light_add(type="AREA", location=(4, 1.5, 5))
    fill = bpy.context.object
    fill.data.energy = 450
    fill.data.size = 4

    world = scene.world or bpy.data.worlds.new("CartoonWorld")
    scene.world = world
    world.color = (0.12, 0.16, 0.24)
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "Medium High Contrast"
    # Eight representative story moments replace hundreds of expensive full frames.
    shot_count = 8
    for shot in range(shot_count):
        frame = max(1, min(frames, round((shot + 0.5) * frames / shot_count)))
        scene.frame_set(frame)
        # Subtle reframing makes the stills feel like separate camera shots.
        camera.location.x = (-0.22, 0.12, -0.08, 0.18, -0.16, 0.10, -0.10, 0.0)[shot]
        camera.data.ortho_scale = (6.2, 6.0, 6.3, 5.9, 6.1, 5.8, 6.2, 5.9)[shot]
        scene.render.filepath = str(frames_dir / f"frame_{shot + 1:04d}.png")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
