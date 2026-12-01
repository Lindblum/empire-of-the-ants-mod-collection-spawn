"""Headless check: blender -b --factory-startup -P blender_check.py -- <model.glb> <out_dir>
Imports the glb, reports meshes/bones/actions/images, and renders preview PNGs (rest pose + mid-frame of each action)."""
import math
import os
import sys

import bpy
from mathutils import Vector

glb, out = sys.argv[sys.argv.index('--') + 1:][:2]
os.makedirs(out, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.gltf(filepath=glb)

meshes = [o for o in bpy.data.objects if o.type == 'MESH' and o.users_scene and not o.name.startswith('Icosphere')]
arms = [o for o in bpy.data.objects if o.type == 'ARMATURE']
print('REPORT meshes', [(m.name, len(m.data.vertices), [s.material.name for s in m.material_slots if s.material]) for m in meshes])
print('REPORT armatures', [(a.name, len(a.data.bones)) for a in arms])
print('REPORT actions', [(a.name, tuple(round(x) for x in a.frame_range)) for a in bpy.data.actions])
print('REPORT images', [(i.name, tuple(i.size)) for i in bpy.data.images])

scene = bpy.context.scene
scene.render.engine = 'BLENDER_EEVEE_NEXT'
scene.render.resolution_x, scene.render.resolution_y = 900, 600
scene.render.film_transparent = False
world = bpy.data.worlds.new('w'); scene.world = world
world.use_nodes = True
world.node_tree.nodes['Background'].inputs[0].default_value = (0.8, 0.8, 0.82, 1)
world.node_tree.nodes['Background'].inputs[1].default_value = 1.0
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
sun.data.energy = 4
sun.rotation_euler = (math.radians(50), 0, math.radians(30))
scene.collection.objects.link(sun)


def bbox():
    pts = [m.matrix_world @ Vector(c) for m in meshes for c in m.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


lo, hi = bbox()
center, size = (lo + hi) / 2, (hi - lo).length
print('REPORT bbox', tuple(round(v, 3) for v in lo), tuple(round(v, 3) for v in hi))
cam = bpy.data.objects.new('cam', bpy.data.cameras.new('cam'))
scene.collection.objects.link(cam)
scene.camera = cam
cam.location = center + Vector((size * 0.9, -size * 1.1, size * 0.7))
cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler()

name = os.path.splitext(os.path.basename(glb))[0]
scene.render.filepath = os.path.join(out, f'{name}_rest.png')
if arms and arms[0].animation_data:
    arms[0].animation_data.action = None
    for pb in arms[0].pose.bones:
        pb.matrix_basis.identity()
bpy.ops.render.render(write_still=True)
if arms:
    arm = arms[0]
    arm.animation_data_create()
    for act in bpy.data.actions:
        arm.animation_data.action = act
        s, e = act.frame_range
        scene.frame_set(int((s + e) / 2))
        scene.render.filepath = os.path.join(out, f'{name}_{act.name}.png')
        bpy.ops.render.render(write_still=True)
print('REPORT done')
