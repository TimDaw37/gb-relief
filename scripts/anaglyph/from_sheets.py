# Rebuild the 100 m BNG grids that render3.py reads, from the published viewer sheets (gb-relief/data).
import json, numpy as np
from PIL import Image
D='/home/claude/gb-relief/data/'; M=json.load(open(D+'meta.json')); L=M['levels']['100']; SW,SH=M['sheetW'],M['sheetH']; HO=M['hoff']
H=np.full((L['h'],L['w']),np.nan,np.float32); C=np.zeros((L['h'],L['w']),np.uint8)
for i,j in L['sheets']:
    a=np.asarray(Image.open(f'{D}L100_{i}_{j}.webp').convert('RGB'))[1:-1,1:-1]
    hh=(a[...,0].astype(np.uint32)<<8|a[...,1]).astype(np.float32)/4-HO
    H[j*SH:(j+1)*SH,i*SW:(i+1)*SW]=hh; C[j*SH:(j+1)*SH,i*SW:(i+1)*SW]=a[...,2]
land=(C>=10)|(C==2)
np.save('bng_100m.npy',np.where(land,H,np.nan).astype(np.float32))
np.save('bng_sea_100m.npy',np.where((C==0)|(C==1),H,np.nan).astype(np.float32))
np.savez_compressed('masks_100m.npz',land=land,water=(C==2),fore=(C==1))
print(H.shape, np.nanmin(H), np.nanmax(H), np.bincount(C.ravel())[:20])
