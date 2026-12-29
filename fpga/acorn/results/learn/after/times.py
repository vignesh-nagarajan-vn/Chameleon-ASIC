import sys,json,time,multiprocessing,random
sys.path.insert(0,'.'); import learn
from chameleon.learn import traffic
from chameleon.protogen import draw
K='97029c86a195cef7e6d942a32de0af68e97f4efb9c8abcf76cbbc6ea2c325ac9'
def burn():
    while True: sum(range(10000))
ps=[multiprocessing.Process(target=burn,daemon=True) for _ in range(3)]
[p.start() for p in ps]
b=learn.Acorn(); end=time.time()+float(sys.argv[1]); runs=edges_n=0; bads=[]
rnd=random.Random(int(sys.argv[2]))
try:
  while time.time()<end:
    i=rnd.choice([420,516,921,410,596,209]) if len(sys.argv)<4 else int(sys.argv[3])
    t,_=draw.draw(K,i); seed='%s/%d/learn'%(K,i); edges=traffic.traffic(t,seed)[1]
    takes,again=learn.patiently(lambda: learn.listen(b,edges)); runs+=1
    if isinstance(takes,dict): bads.append((i,'pi',takes['why'][:80])); continue
    c=[e for e,_ in edges][1:]; n=sum(len(x[2]) for x in takes)
    if n!=len(c): bads.append((i,'count',n,len(c),[len(x[2]) for x in takes])); continue
    k=0
    for m,x in enumerate(takes):
        tt=x[2]; s=c[k:k+len(tt)]; k+=len(tt); edges_n+=len(tt)
        o=[(a-u) for a,u in zip(tt,s)]; mid=sorted(o)[len(o)//2]
        w=[(j,len(tt),round(v-mid),hex(tt[j]&0xffffffff)) for j,v in enumerate(o) if abs(v-mid)>60]
        if w: bads.append((i,'time',m,len(w),w[:6]))
finally:
    b.clear(); b.close()
    import subprocess; subprocess.run('pinctrl set 14 a4 pn; pinctrl set 15 a4 pu',shell=True)
print(runs,'recordings',edges_n,'edges; bad',len(bads)); [print(' ',x) for x in bads[:12]]
