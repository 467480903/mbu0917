exec(open(__file__.replace('test_vision_reject.py','test_vision_geometry.py')).read())
from copy import deepcopy
for bad in ([samples[0]]*5,samples[:4]):
    try: G.solve(bad);raise AssertionError('accepted degenerate samples')
    except ValueError: pass
bad=deepcopy(samples);bad[2]['flange']=t(1,2,3)
try: G.solve(bad);raise AssertionError('accepted inconsistent targets')
except ValueError: pass
bad=deepcopy(samples[0]);bad['tags']['4']['transform']=t(2,2,2)
try: G.predict(model,bad);raise AssertionError('accepted changed layout')
except ValueError: pass
try: G.matrix(np.zeros((4,4)));raise AssertionError('accepted invalid transform')
except ValueError: pass
print('degeneracy, inconsistent targets, changed tags and invalid transforms rejected')
