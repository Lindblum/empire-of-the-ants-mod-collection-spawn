"""Combine a CUE4Parse glTF mesh + ActorX .psa animations + PNG textures into one self-contained .glb.

Axis conversion (verified against the skeleton reference pose):
  PSA pos  (x,y,z)   -> glTF (x, z, -y) * 0.01
  PSA quat (x,y,z,w) -> glTF (x, z, -y, w); the root bone's quaternion is conjugated.

Usage: python build_spider_glb.py <config.json>   (paths in the config are relative to the project root)
"""
import glob
import io
import json
import os
import struct
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from psa import read_psa  # noqa: E402


def load_glb(p):
    b = open(p, 'rb').read()
    jl = struct.unpack_from('<I', b, 12)[0]
    j = json.loads(b[20:20 + jl])
    o = 20 + jl
    bl = struct.unpack_from('<I', b, o)[0]
    return j, bytearray(b[o + 8:o + 8 + bl])


def save_glb(p, j, bin_):
    while len(bin_) % 4:
        bin_.append(0)
    j['buffers'] = [{'byteLength': len(bin_)}]
    js = json.dumps(j, separators=(',', ':')).encode()
    while len(js) % 4:
        js += b' '
    total = 12 + 8 + len(js) + 8 + len(bin_)
    with open(p, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, total))
        f.write(struct.pack('<II', len(js), 0x4E4F534A) + js)
        f.write(struct.pack('<II', len(bin_), 0x004E4942) + bytes(bin_))


class G:
    def __init__(s, j, bin_):
        s.j, s.bin = j, bin_

    def view(s, data):
        while len(s.bin) % 4:
            s.bin.append(0)
        off = len(s.bin)
        s.bin += data
        s.j.setdefault('bufferViews', []).append({'buffer': 0, 'byteOffset': off, 'byteLength': len(data)})
        return len(s.j['bufferViews']) - 1

    def acc(s, arr, typ, minmax=False):
        arr = np.ascontiguousarray(arr, dtype=np.float32)
        a = {'bufferView': s.view(arr.tobytes()), 'componentType': 5126, 'count': int(arr.shape[0]), 'type': typ}
        if minmax:
            a['min'] = [float(x) for x in np.atleast_1d(arr.min(0))]
            a['max'] = [float(x) for x in np.atleast_1d(arr.max(0))]
        s.j.setdefault('accessors', []).append(a)
        return len(s.j['accessors']) - 1

    def image(s, name, img):
        bio = io.BytesIO()
        img.save(bio, 'PNG')
        s.j.setdefault('images', []).append({'name': name, 'mimeType': 'image/png', 'bufferView': s.view(bio.getvalue())})
        s.j.setdefault('samplers', [{'magFilter': 9729, 'minFilter': 9987, 'wrapS': 10497, 'wrapT': 10497}])
        s.j.setdefault('textures', []).append({'sampler': 0, 'source': len(s.j['images']) - 1})
        return len(s.j['textures']) - 1


def tex(path, maxsize):
    im = Image.open(path)
    if max(im.size) > maxsize:
        im = im.resize((maxsize, maxsize), Image.LANCZOS)
    return im


def normal_gl(path, maxsize):
    a = np.array(tex(path, maxsize).convert('RGB')).astype(np.float32) / 255 * 2 - 1
    a[..., 1] *= -1  # DirectX (UE) -> OpenGL (glTF) green channel
    a[..., 2] = np.sqrt(np.clip(1 - a[..., 0] ** 2 - a[..., 1] ** 2, 0, 1))  # rebuild Z (BC5 normals)
    return Image.fromarray(((a * 0.5 + 0.5) * 255).round().astype(np.uint8), 'RGB')


def metal_rough(path, maxsize):
    r = tex(path, maxsize).convert('RGBA').split()[0]
    return Image.merge('RGB', (Image.new('L', r.size, 255), r, Image.new('L', r.size, 0)))


def fix_skeleton(j, g):
    """CUE4Parse 1.2.x converts UE->glTF by swapping Y/Z (a mirror) but keeps bone quaternions as (x,z,y,w);
    under a mirror the correct quaternion is (-x,-z,-y,w), so every bone rotation comes out inverted.
    The bind matrices are built from the same wrong pose, so the rest pose still looks right, but the joints sit in
    the wrong places and any animation tears the mesh. Fix the node rotations and rebuild the inverse bind matrices."""
    from skin_debug import trs
    nodes = j['nodes']
    skin = j['skins'][0]
    for ji in skin['joints']:
        if 'rotation' in nodes[ji]:
            x, y, z, w = nodes[ji]['rotation']
            nodes[ji]['rotation'] = [-x, -y, -z, w]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get('children', [])}
    G = {}

    def glob_(i):
        if i not in G:
            n = nodes[i]
            m = trs(np.array(n.get('translation', [0, 0, 0]), float), np.array(n.get('rotation', [0, 0, 0, 1]), float), np.array(n.get('scale', [1, 1, 1]), float))
            G[i] = glob_(parent[i]) @ m if i in parent else m
        return G[i]
    ibm = np.array([np.linalg.inv(glob_(ji)).T.reshape(16) for ji in skin['joints']])  # column-major
    skin['inverseBindMatrices'] = g.acc(ibm, 'MAT4')


def build(cfg):
    def T(n):
        hits = glob.glob(os.path.join(cfg['raw'], '**', n + '.png'), recursive=True)
        if not hits:
            raise FileNotFoundError(n)
        return hits[0]

    j, bin_ = load_glb(cfg['mesh'])
    g = G(j, bin_)
    ms = cfg.get('max_tex', 2048)
    # UE vertex colours are material masks, not tints; viewers would multiply them into the base colour.
    for mesh in j['meshes']:
        for prim in mesh['primitives']:
            if 'COLOR_0' in prim['attributes']:
                prim['attributes']['_UE_VERTEXCOLOR'] = prim['attributes'].pop('COLOR_0')
    if j.get('skins'):
        fix_skeleton(j, g)
    for m in j.get('materials', []):
        spec = cfg['materials'].get(m['name'])
        if not spec:
            continue
        pbr = m.setdefault('pbrMetallicRoughness', {})
        pbr['metallicFactor'] = 0.0
        pbr['roughnessFactor'] = 1.0
        if 'base' in spec or 'opacity' in spec:
            base = tex(T(spec['base']), ms).convert('RGB') if 'base' in spec else None
            if 'opacity' in spec:
                op = tex(T(spec['opacity']), ms).convert('RGBA')
                a = op.split()[3] if op.getextrema()[3][0] < 255 else op.split()[0]
                if base is None:
                    base = Image.new('RGB', a.size, tuple(spec.get('color', [60, 45, 35])))
                if base.size != a.size:
                    a = a.resize(base.size)
                base = base.copy()
                base.putalpha(a)
                m['alphaMode'] = 'MASK'
                m['alphaCutoff'] = 0.33
                m['doubleSided'] = True
            pbr['baseColorTexture'] = {'index': g.image(spec.get('base', m['name'] + '_color'), base)}
        elif 'color' in spec:
            pbr['baseColorFactor'] = [c / 255 for c in spec['color']] + [1]
        if 'normal' in spec:
            m['normalTexture'] = {'index': g.image(spec['normal'] + '_GL', normal_gl(T(spec['normal']), ms))}
        if 'orm' in spec:
            t = g.image(spec['orm'], tex(T(spec['orm']), ms).convert('RGB'))
            pbr['metallicRoughnessTexture'] = {'index': t}
            m['occlusionTexture'] = {'index': t}
            pbr['metallicFactor'] = 1.0
        elif 'rough' in spec:
            pbr['metallicRoughnessTexture'] = {'index': g.image(spec['rough'] + '_MR', metal_rough(T(spec['rough']), ms))}

    nodes = {n.get('name'): i for i, n in enumerate(j['nodes'])}
    anims = []
    for pf in sorted(glob.glob(os.path.join(cfg.get('anims', '-'), '*.psa'))):
        d = read_psa(pf)
        nb = len(d['bones'])
        seq = d['seqs'][0]
        nf = seq['frames'] or len(d['keys']) // nb
        fps = seq['fps'] or 30.0
        k = np.array(d['keys'], dtype=np.float64)[:nf * nb].reshape(nf, nb, 8)
        # CUE4Parse writes AnimRate = frames / duration, so the clip spans frames/fps seconds
        times = g.acc(np.linspace(0, nf / fps, nf), 'SCALAR', True)
        samplers, channels = [], []
        for bi, (bn, _, _, _parent) in enumerate(d['bones']):
            if bn not in nodes:
                continue
            pos, q = k[:, bi, 0:3], k[:, bi, 3:7]
            gp = np.stack([pos[:, 0], pos[:, 2], -pos[:, 1]], 1) * 0.01
            gq = np.stack([q[:, 0], q[:, 2], -q[:, 1], q[:, 3]], 1)
            # the mapping above reproduces CUE4Parse's (inverted) rest pose; negate the axis to get the true
            # mirrored rotation that matches fix_skeleton(). The root bone is stored conjugated in the PSA.
            if bi != 0:
                gq[:, :3] *= -1
            gq /= np.linalg.norm(gq, axis=1, keepdims=True)
            # keep consecutive keys in the same hemisphere (q and -q are the same rotation, but
            # component-wise interpolation between them collapses through ~0 and distorts the mesh)
            for t in range(1, nf):
                if np.dot(gq[t], gq[t - 1]) < 0:
                    gq[t] *= -1
            for path, data, typ in (('translation', gp, 'VEC3'), ('rotation', gq, 'VEC4')):
                samplers.append({'input': times, 'output': g.acc(data, typ), 'interpolation': 'LINEAR'})
                channels.append({'sampler': len(samplers) - 1, 'target': {'node': nodes[bn], 'path': path}})
        name = os.path.basename(pf)[:-4].replace(cfg.get('strip', ''), '')
        anims.append({'name': name, 'samplers': samplers, 'channels': channels})
        print(f'  anim {name}: {nf} frames @ {fps:g} fps, {len(channels) // 2}/{nb} bones matched')
    if anims:
        j['animations'] = anims
    j.setdefault('asset', {})['generator'] = 'EotA spider exporter (CUE4Parse + PSA merge)'
    os.makedirs(os.path.dirname(cfg['out']), exist_ok=True)
    save_glb(cfg['out'], j, g.bin)
    print('  ->', cfg['out'], os.path.getsize(cfg['out']) // 1024, 'KB')


if __name__ == '__main__':
    for c in json.load(open(sys.argv[1])):
        print(c['out'])
        build(c)
