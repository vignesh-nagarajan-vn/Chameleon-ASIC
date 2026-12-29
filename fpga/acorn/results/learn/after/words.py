import sys,random,time,multiprocessing
sys.path.insert(0,'.'); import learn
def burn():
    while True: sum(range(10000))
[multiprocessing.Process(target=burn,daemon=True).start() for _ in range(3)]
b=learn.Acorn(); r=random.Random(1); learn.prepare(b)
w=[r.getrandbits(32) for _ in range(1000)]; b.write(0,w)
end=time.time()+float(sys.argv[1]); n=0; bad=[]
while time.time()<end:
    g=learn.quick(b,0,1000); n+=1000
    bad+=[(n,i,hex(x&0xffffffff),hex(y)) for i,(x,y) in enumerate(zip(g,w)) if x&0xffffffff!=y]
m=0; bad2=0; end=time.time()+float(sys.argv[1])/3
while time.time()<end: g=b.read(0,200); m+=200; bad2+=sum(x&0xffffffff!=y for x,y in zip(g,w))
b.clear(); b.close(); print('fast',n,'bad',len(bad),bad[:5],'| slow',m,'bad',bad2)
