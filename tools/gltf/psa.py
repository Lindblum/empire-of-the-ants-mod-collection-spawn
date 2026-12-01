"""Minimal ActorX .psa reader (ANIMHEAD/BONENAMES/ANIMINFO/ANIMKEYS)."""
import struct


def read_psa(path):
    b = open(path, 'rb').read()
    p = 0
    out = {}
    while p < len(b):
        cid = b[p:p + 20].split(b'\0')[0].decode()
        _, size, count = struct.unpack_from('<3i', b, p + 20)
        p += 32
        data = b[p:p + size * count]
        p += size * count
        if cid == 'BONENAMES':
            out['bones'] = [(data[i * size:i * size + 64].split(b'\0')[0].decode(),) + struct.unpack_from('<3i', data, i * size + 64)
                            for i in range(count)]
        elif cid == 'ANIMINFO':
            seqs = []
            for i in range(count):
                o = i * size
                name = data[o:o + 64].split(b'\0')[0].decode()
                grp = data[o + 64:o + 128].split(b'\0')[0].decode()
                total_bones, root, comp, keyq, keyr, track, rate, startbone, first, num = struct.unpack_from('<4i3f3i', data, o + 128)
                seqs.append(dict(name=name, group=grp, bones=total_bones, track_time=track, fps=rate, first=first, frames=num))
            out['seqs'] = seqs
        elif cid == 'ANIMKEYS':
            # position xyz, quaternion xyzw, time
            out['keys'] = [struct.unpack_from('<3f4ff', data, i * size) for i in range(count)]
    return out


if __name__ == '__main__':
    import sys
    d = read_psa(sys.argv[1])
    print(len(d['bones']), 'bones', d['seqs'], len(d['keys']), 'keys')
