"""Accessor reader for glb files (handles byteStride / missing offsets / normalized ints)."""
import numpy as np

CT = {5126: np.float32, 5121: np.uint8, 5123: np.uint16, 5125: np.uint32, 5120: np.int8, 5122: np.int16}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


def read_accessor(j, b, ai):
    a = j['accessors'][ai]
    v = j['bufferViews'][a['bufferView']]
    ct = CT[a['componentType']]
    n = NC[a['type']]
    isz = np.dtype(ct).itemsize
    st = v.get('byteStride', n * isz)
    base = v.get('byteOffset', 0) + a.get('byteOffset', 0)
    raw = np.frombuffer(bytes(b[base:base + st * (a['count'] - 1) + n * isz]), dtype=np.uint8)
    rows = np.lib.stride_tricks.as_strided(raw, shape=(a['count'], n * isz), strides=(st, 1)).copy()
    arr = rows.view(ct).reshape(a['count'], n).astype(np.float64)
    if a.get('normalized'):
        arr /= np.iinfo(ct).max
    return arr
