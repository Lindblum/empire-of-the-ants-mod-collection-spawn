import json,sys
src,dst=sys.argv[1],sys.argv[2]
lines=open(src,encoding='utf-8-sig').read().split('\n')
langs=lines[0].split()
d={}; i=2
while i < len(lines):
    if not lines[i].strip(): i+=1; continue
    key=lines[i].strip(); vals=lines[i+1:i+1+len(langs)]
    d[key]=vals[0].rstrip('\r') if vals else ''
    i+=1+len(langs)
json.dump(d,open(dst,'w',encoding='utf-8'),ensure_ascii=False,indent=0)
print(len(d),'keys')
