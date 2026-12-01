"""Convert an uncompressed, unversioned usmap v4 (ExplicitEnumValues, written by UE4SS) to v3 for older CUE4Parse.
Enum entries become positional; gaps in values are filled with placeholder names so value==index still holds."""
import struct,sys
src,dst=sys.argv[1],sys.argv[2]
b=open(src,'rb').read()
magic,ver=struct.unpack_from('<HB',b,0); assert magic==0x30C4 and ver==4, (hex(magic),ver)
hasver=struct.unpack_from('<i',b,3)[0]; assert hasver==0
comp=b[7]; assert comp==0, 'compressed usmap not supported'
p=16; n=struct.unpack_from('<I',b,p)[0]; p+=4; names=[]
for _ in range(n):
    l=struct.unpack_from('<H',b,p)[0]; p+=2; names.append(b[p:p+l]); p+=l
ne=struct.unpack_from('<I',b,p)[0]; p+=4
enums=[]
for _ in range(ne):
    ni,cnt=struct.unpack_from('<IH',b,p); p+=6
    ents=[struct.unpack_from('<qI',b,p+12*k) for k in range(cnt)]; p+=12*cnt
    enums.append((ni,ents))
rest=b[p:]
gap=len(names); names.append(b'__UNUSED_ENUM_VALUE')
out_enums=bytearray(struct.pack('<I',ne)); padded=0; nonpos=0
for ni,ents in enums:
    vals=[v for v,_ in ents]
    if ents and min(vals)>=0 and max(vals)<4096 and len(set(vals))==len(vals):
        m={v:x for v,x in ents}; lst=[m.get(i,gap) for i in range(max(vals)+1)]
        if len(lst)!=len(ents): padded+=1
    else:
        lst=[x for _,x in ents]
        if vals!=list(range(len(vals))): nonpos+=1
    out_enums+=struct.pack('<IH',ni,len(lst))+b''.join(struct.pack('<I',x) for x in lst)
payload=bytearray(struct.pack('<I',len(names)))
for nm in names: payload+=struct.pack('<H',len(nm))+nm
payload+=out_enums+rest
hdr=struct.pack('<HBiBII',0x30C4,3,0,0,len(payload),len(payload))
open(dst,'wb').write(hdr+payload)
print(f'enums={ne} padded={padded} non-positional(kept order)={nonpos} -> {dst}')
