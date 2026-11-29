import random
from .model import Graph, Node, Edge, Ref, quote

def generate(nodes, edges, depth=5, nested_ratio=.3, unasserted_ratio=.2, seed=42, profile='lnpg'):
    if nodes<1 or edges<0 or depth<0 or not 0<=nested_ratio<=1 or not 0<=unasserted_ratio<=1:
        raise ValueError('Invalid generator parameters')
    if profile not in ('lnpg','lpg'): raise ValueError('Unknown profile')
    rng=random.Random(seed)
    g=Graph({f'n{i}':Node({'Person'},{'rank':str(i)}) for i in range(nodes)})
    eligible=[]; depths={}
    def nr(): return Ref('N',f'n{rng.randrange(nodes)}')
    for i in range(edges):
        s,t=nr(),nr()
        if profile!='lpg' and eligible and rng.random()<nested_ratio:
            mode=rng.randrange(3)
            if mode in (0,2): s=Ref('E',rng.choice(eligible))
            if mode in (1,2): t=Ref('E',rng.choice(eligible))
        d=max([depths[r.id]+1 for r in (s,t) if r.kind=='E'] or [0]); eid=f'e{i}'
        g.edges[eid]=Edge(s,t,{f'p{i%8}'},{'weight':str(i%100)},profile=='lpg' or rng.random()>=unasserted_ratio)
        depths[eid]=d
        if d<depth: eligible.append(eid)
    return g.validate()
