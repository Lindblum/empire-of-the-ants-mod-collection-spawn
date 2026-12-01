"""CPU-skin a glb at an animation time and report triangles that stretch, with the bones they're weighted to."""
import sys
import numpy as np
sys.path.insert(0, __import__('os').path.dirname(__file__))
from build_spider_glb import load_glb
from gltf_read import read_accessor as R


def qmat(q):
    x, y, z, w = q
    return np.array([[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]])


def trs(t, q, s):
    m = np.eye(4); m[:3, :3] = qmat(q) * s; m[:3, 3] = t; return m


def run(path, anim, frame):
    j, b = load_glb(path)
    nodes = j['nodes']
    local = {i: [np.array(n.get('translation', [0, 0, 0]), float), np.array(n.get('rotation', [0, 0, 0, 1]), float), np.array(n.get('scale', [1, 1, 1]), float)] for i, n in enumerate(nodes)}
    if anim:
        a = next(x for x in j['animations'] if x['name'] == anim)
        for ch in a['channels']:
            s = a['samplers'][ch['sampler']]
            out = R(j, b, s['output'])
            local[ch['target']['node']][{'translation': 0, 'rotation': 1, 'scale': 2}[ch['target']['path']]] = out[min(frame, len(out) - 1)]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get('children', [])}
    G = {}
    def glob_(i):
        if i not in G:
            m = trs(*local[i]); G[i] = glob_(parent[i]) @ m if i in parent else m
        return G[i]
    sk = j['skins'][0]
    ibm = R(j, b, sk['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
    jm = np.array([glob_(ji) @ ibm[k] for k, ji in enumerate(sk['joints'])])
    names = [nodes[ji].get('name') for ji in sk['joints']]
    for p in j['meshes'][0]['primitives']:
        P = R(j, b, p['attributes']['POSITION']); W = R(j, b, p['attributes']['WEIGHTS_0']); J = R(j, b, p['attributes']['JOINTS_0']).astype(int)
        I = R(j, b, p['indices']).astype(int).reshape(-1, 3)
        Ph = np.c_[P, np.ones(len(P))]
        S = np.zeros((len(P), 3))
        for k in range(4):
            S += W[:, k:k+1] * np.einsum('nij,nj->ni', jm[J[:, k]], Ph)[:, :3]
        def edges(X): return np.linalg.norm(X[I[:, [1, 2, 0]]] - X[I], axis=2).max(1)
        e0, e1 = edges(P), edges(S)
        ratio = e1 / np.maximum(e0, 1e-6)
        bad = np.where(ratio > 4)[0]
        print(f'material {p.get("material")}: {len(bad)} / {len(I)} triangles stretched >4x (max {ratio.max():.1f}x)')
        if len(bad):
            vs = np.unique(I[bad])
            cnt = {}
            for k in range(4):
                for ji in J[vs, k][W[vs, k] > 0.01]:
                    cnt[names[ji]] = cnt.get(names[ji], 0) + 1
            print('   bones on stretched verts:', sorted(cnt.items(), key=lambda x: -x[1])[:8])
            print('   sample weights:', [(list(J[v]), list(np.round(W[v], 2))) for v in vs[:3]])


if __name__ == '__main__':
    run(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] != '-' else None, int(sys.argv[3]) if len(sys.argv) > 3 else 0)
