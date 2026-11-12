# Test için sahte osmnx: sadece erisim.py'nin kullandığı fonksiyon
import types, math
def _nearest(G, X, Y):
    if not hasattr(X, '__iter__'):
        return _nearest(G, [X], [Y])[0]
    out=[]
    for x,y in zip(X,Y):
        out.append(min(G.nodes, key=lambda n:(G.nodes[n]['x']-x)**2+(G.nodes[n]['y']-y)**2))
    return out
distance = types.SimpleNamespace(nearest_nodes=_nearest)


def _nearest_edge(G, X, Y):
    def mesafe(e):
        u, v, _ = e
        mx = (G.nodes[u]['x'] + G.nodes[v]['x']) / 2
        my = (G.nodes[u]['y'] + G.nodes[v]['y']) / 2
        return (mx - X) ** 2 + (my - Y) ** 2
    return min(G.edges(keys=True), key=mesafe)


distance.nearest_edges = _nearest_edge
