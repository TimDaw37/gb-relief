# The last British-Irish Ice Sheet at 23 ka (greatest ice volume), from the BRITICE-CHRONO model reconstruction,
# on the 23 ka palaeotopography, as a flat map and a red-cyan anaglyph.
# python3 render_23ka.py WIDTH
import numpy as np, sys, math, rasterio, geopandas as gpd
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import from_origin
S='src/'; M=S+'Data S4 BRITICE CHRONO model reconstruction GIS data/'; PTF=S+'Data S5 BRITICE CHRONO palaeotopographies and coastlines GIS data/23_PT_500m.tif'
P='+proj=laea +lat_0=55 +lon_0=-3 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs'
X0,Y0,X1,Y1=-720000,760000,620000,-700000
W=int(sys.argv[1]); res=(X1-X0)/W; H=round((Y0-Y1)/res)
xs=X0+(np.arange(W)+0.5)*res; ys=Y0-(np.arange(H)+0.5)*res
XX,YY=np.meshgrid(xs,ys); E,N=Transformer.from_crs(P,27700,always_xy=True).transform(XX,YY); del XX,YY
def grid(fn,band=1,bad=None):
  r=rasterio.open(fn); a=r.read(band).astype(np.float32); t=r.transform
  if bad is not None: a[bad(a)]=np.nan
  return a,(E-t.c)/t.a-0.5,(N-t.f)/t.e-0.5
def samp(a,c,r,order=1):       # NaN-aware bilinear (or nearest)
  ok=np.isfinite(a); v=ndimage.map_coordinates(np.where(ok,a,0),[r,c],order=order,cval=0)
  k=ndimage.map_coordinates(ok.astype(np.float32),[r,c],order=order,cval=0)
  return np.where(k>0.25,v/np.maximum(k,1e-6),np.nan).astype(np.float32)
def fill(a):
  bad=~np.isfinite(a)
  if bad.any(): i=ndimage.distance_transform_edt(bad,return_distances=False,return_indices=True); a=a[i[0],i[1]]
  return a
# palaeotopography at 23 ka (GIA model; elevation relative to the sea level of the time)
pt,c,r=grid(PTF,bad=lambda a:a>30000); PT=fill(samp(pt,c,r))
# model ice: mask 2 grounded, 3 floating; surface elevation and thickness
mk,c,r=grid(M+'final_mask_23ka.tif'); mk[~np.isfinite(mk)]=0
gr=ndimage.map_coordinates((mk==2).astype(np.float32),[r,c],order=1,cval=0); fl=ndimage.map_coordinates((mk==3).astype(np.float32),[r,c],order=1,cval=0)
sig=1.2*2548/res; gr=ndimage.gaussian_filter(gr,sig); fl=ndimage.gaussian_filter(fl,sig)
ice=(gr+fl)>0.5; shelf=ice&(fl>gr)
us,c,r=grid(M+'final_usurf_23ka.tif',bad=lambda a:(a>1e30)|(a<-1e4))
us[~((mk==2)|(mk==3))]=np.nan; US=ndimage.gaussian_filter(fill(samp(us,c,r,1)),0.6*2548/res)
th,c,r=grid(M+'final_thk_23ka.tif',bad=lambda a:(a>1e30)|(a<0)); TH=fill(samp(th,c,r,1))
del E,N
# British-Irish figures only (model grid cells west of 650 km E on the British National Grid; Fennoscandia lies further east)
_r=rasterio.open(M+'final_usurf_23ka.tif'); _u=_r.read(1).astype(np.float64); _t=rasterio.open(M+'final_thk_23ka.tif').read(1).astype(np.float64)
_E=_r.transform.c+(np.arange(_r.width)+0.5)*_r.transform.a; _sel=(mk==2)&(_E[None,:]<650000)&(_u<1e30)
BI_US=float(_u[_sel].max()); BI_TH=float(_t[_sel&(_t<1e30)].max())
land=(PT>0)
Z=np.where(ice,np.maximum(US,0),PT).astype(np.float32)          # the surface seen: ice where there is ice
# present coastline
ne=gpd.read_file(S+'ne_10m_land.geojson').explode(index_parts=False).cx[-25:20,44:68].to_crs(P)
T=from_origin(X0,Y0,res,res)
modern=rasterize(((g,1) for g in ne.geometry if g is not None),out_shape=(H,W),transform=T,fill=0,dtype='uint8').astype(bool)
# shading
def shade(Zs,ex):
  gy,gx=np.gradient(Zs); p=gx/res*ex; q=-gy/res*ex; sl=np.arctan(np.hypot(p,q)); asp=np.arctan2(q,-p)
  def hs(az,alt):
    az=math.radians(360-az+90); alt=math.radians(alt)
    return np.clip(np.sin(alt)*np.cos(sl)+np.cos(alt)*np.sin(sl)*np.cos(az-asp),0,1).astype(np.float32)
  return (0.5*hs(315,40)+0.2*hs(270,40)+0.2*hs(0,40)+0.1*hs(225,40))[...,None]
exL=max(2.0,6.0*res/558); shL=shade(PT,exL); shI=shade(US,exL*1.6)
LAND=[(-5,(120,150,110)),(0,(132,165,118)),(50,(160,185,130)),(150,(205,205,150)),(300,(215,190,140)),(500,(190,155,115)),(800,(165,135,115)),(1100,(215,210,205)),(1400,(250,250,250))]
BATHY=[(-2000,(38,66,112)),(-1000,(52,88,140)),(-500,(70,114,166)),(-200,(92,140,186)),(-100,(116,162,200)),(-60,(138,180,212)),(-30,(162,198,222)),(-10,(184,212,228)),(0,(200,222,232))]
def ramp(h,st): return np.stack([np.interp(h,[s[0] for s in st],[s[1][c] for s in st]).astype(np.float32) for c in range(3)],-1)
SAND=np.array([226,214,176],np.float32)
img=ramp(np.maximum(PT,0),LAND)*(0.35+0.85*shL)
exp_=land&~modern; img[exp_]=(ramp(np.maximum(PT,0),LAND)*0.55+SAND*0.45)[exp_]*(0.45+0.65*shL[exp_])
sea=~land; img[sea]=(ramp(np.minimum(PT,0),BATHY)*(0.62+0.45*shL))[sea]
# ice: white to pale blue with height, shaded on its own surface
ICE=[(0,(214,226,236)),(1000,(232,239,245)),(2000,(244,248,251)),(3000,(252,253,255))]
ic=ramp(US,ICE)*(0.72+0.36*shI)
img[ice]=ic[ice]; img[shelf]=(ramp(np.zeros_like(US),ICE)*0.92+np.array([170,195,215],np.float32)*0.08)[shelf]
# ice-surface contours every 500 m
lev=np.floor(np.where(ice,US,-1)/500)
cn=ice&((lev!=np.roll(lev,1,0))|(lev!=np.roll(lev,1,1)))&(np.roll(ice,1,0)&np.roll(ice,1,1))&(US>=400)
img[cn]=img[cn]*0.55+np.array([90,120,150],np.float32)*0.45
# coastlines: present (thin dark), 23 ka shoreline (brown) outside the ice
ce=modern&~ndimage.binary_erosion(modern); img[ce&~ice]=img[ce&~ice]*0.45+np.array([40,50,60],np.float32)*0.55
img[ce&ice]=img[ce&ice]*0.62+np.array([95,115,135],np.float32)*0.38   # present coast faintly under the ice
pe=sea&ndimage.binary_dilation(land)&~ice; img[pe]=img[pe]*0.6+np.array([150,120,70],np.float32)*0.4
ie=ice&~ndimage.binary_erosion(ice); img[ie]=img[ie]*0.5+np.array([70,95,120],np.float32)*0.5
img=np.clip(img,0,255)
flat=img.copy()

# red-cyan anaglyph (LiDAR Lens method): sideways shift by the height of the surface seen, Dubois (2001) matrices.
DL=np.array([0.4561,-0.0400822,-0.0152161,0.500484,-0.0378246,-0.0205971,0.176381,-0.0157589,-0.00546856],np.float32).reshape(3,3)
DR=np.array([-0.0434706,0.378476,-0.0721527,-0.0879388,0.73364,-0.112961,-0.00155529,-0.0184503,1.2264],np.float32).reshape(3,3)
Dmax=0.022*W
Zs=ndimage.gaussian_filter(Z,1.0)
d=np.where(Zs>0,Dmax*np.tanh(Zs/1800.0),0.45*Dmax*np.tanh(Zs/2000.0)).astype(np.float32)
half=0.5*d
for x in range(1,W): half[:,x]=np.clip(half[:,x],half[:,x-1]-0.75,half[:,x-1]+0.75)
for x in range(W-2,-1,-1): half[:,x]=np.clip(half[:,x],half[:,x+1]-0.75,half[:,x+1]+0.75)
yy,xx=np.mgrid[0:H,0:W].astype(np.float32)
xl=xx-half; xr=xx+half; out_=(xl<0)|(xl>W-1)|(xr<0)|(xr>W-1); xl[out_]=xx[out_]; xr[out_]=xx[out_]   # no shift where an eye would look past the edge
src=img/255.0; Lc=np.empty_like(src); Rc=np.empty_like(src)
for k in range(3):
  Lc[...,k]=ndimage.map_coordinates(src[...,k],[yy,xl],order=1,mode='nearest')
  Rc[...,k]=ndimage.map_coordinates(src[...,k],[yy,xr],order=1,mode='nearest')
ana=np.clip((Lc@DL+Rc@DR)*255,0,255); del Lc,Rc,src
print('max disparity %.1f px, ice surface max %.0f m, thickness max %.0f m'%(float(2*np.abs(half).max()),float(US[ice].max()),float(TH[ice].max())))

def finish(arr,anaglyph):
  im=Image.fromarray(arr.astype(np.uint8)).convert('RGBA'); d=ImageDraw.Draw(im); s=W/6700
  def to_px(x,y): return ((x-X0)/res,(Y0-y)/res)
  lim=gpd.read_file(S+'Data S3 BRITICE CHRONO empirical reconstruction GIS data/Optimum/23ka_opt_S2.shp').to_crs(P).clip((X0,Y1,X1,Y0))
  lw=max(1,round(3*s))
  for g in lim.geometry:
    for pg in (g.geoms if hasattr(g,'geoms') else [g]):
      for ring in ([pg.exterior]+list(pg.interiors)) if pg.geom_type=='Polygon' else []:
        if ring.length<20000: continue
        pts=[to_px(x,y) for x,y in ring.coords]
        for (x1,y1),(x2,y2) in zip(pts[:-1],pts[1:]):   # dotted, so the model margin stays readable
          L=math.hypot(x2-x1,y2-y1); n=max(1,int(L/max(3,10*s)))
          for i in range(0,n,2): d.line([(x1+(x2-x1)*i/n,y1+(y2-y1)*i/n),(x1+(x2-x1)*min(i+1,n)/n,y1+(y2-y1)*min(i+1,n)/n)],fill=(150,60,50,255),width=lw)
  F='/usr/share/fonts/truetype/dejavu/'; ink=(40,50,60)
  fT=ImageFont.truetype(F+'DejaVuSerif-Bold.ttf',max(18,int(118*s))); fS=ImageFont.truetype(F+'DejaVuSans.ttf',max(11,int(56*s))); fC=ImageFont.truetype(F+'DejaVuSans.ttf',max(10,int(44*s)))
  pad=max(8,int(40*s))
  bx,by=to_px(-690000,-655000); L=200000/res; bh=max(3,int(16*s))
  d.rectangle([bx-pad*0.5,by-pad*0.5,bx+L+pad*0.5+fC.size*2.5,by+bh+fC.size*1.9],fill=(246,248,249,215))
  for i in range(4): d.rectangle([bx+i*L/4,by,bx+(i+1)*L/4,by+bh],fill=ink if i%2==0 else (255,255,255),outline=ink,width=max(1,int(2*s)))
  for t,xx_ in [('0',bx),('100',bx+L/2),('200 km',bx+L)]: d.text((xx_,by+bh+fC.size*0.25),t,font=fC,fill=ink,anchor='ma' if t!='200 km' else 'la')
  x0,y0=to_px(-695000,-215000); x1=x0+max(250*s*2.6,W*0.33); tw=x1-x0-pad
  def wrap(t,font,width=tw):
    out=[];cur=''
    for wd in t.split():
      if d.textlength((cur+' '+wd).strip(),font=font)>width: out.append(cur); cur=wd
      else: cur=(cur+' '+wd).strip()
    return out+[cur]
  T=wrap('Last British–Irish Ice Sheet at 23 ka',fT)
  sub=('BRITICE-CHRONO model reconstruction at its greatest ice volume: an ice-sheet model nudged to fit the mapped ice limits (Clark et al. 2022). '
       f'The British–Irish ice surface rises to {BI_US/1000:.1f} km above the sea level of the time, over the western Highlands, and the ice is up to {BI_TH/1000:.1f} km thick; the Fennoscandian Ice Sheet at the right-hand edge rises higher.')
  if anaglyph: sub+=' Red–cyan 3D: red lens over the left eye. Sea level at the screen; ice surface and land come forward, heights compressed.'
  S_=wrap(sub,fS)
  items=[('ice','Grounded ice, contours of the ice surface every 500 m'),('shelf','Floating ice shelf'),('lim','Empirical 23 ka ice limit (optimum)'),('exp','Land exposed at 23 ka (palaeotopography, GIA model)'),('coast','Present coastline (fainter where under ice)')]
  def lay(dr):
    y=y0
    for l in T:
      if dr: dr.text((x0,y),l,font=fT,fill=ink)
      y+=fT.size*1.2
    y+=fS.size*0.3
    for l in S_:
      if dr: dr.text((x0,y),l,font=fS,fill=ink)
      y+=fS.size*1.3
    y+=fS.size*0.6; sw=fC.size*2.2
    for kind,txt in items:
      ls=wrap(txt,fC,tw-sw*1.35)
      if dr:
        if kind=='ice':
          dr.rectangle([x0,y,x0+sw,y+fC.size*1.1],fill=(240,244,248),outline=(70,95,120),width=max(1,round(3*s)))
          dr.line([(x0+sw*0.15,y+fC.size*0.75),(x0+sw*0.85,y+fC.size*0.35)],fill=(120,145,170),width=max(1,round(2*s)))
        elif kind=='shelf': dr.rectangle([x0,y,x0+sw,y+fC.size*1.1],fill=(210,222,232),outline=(70,95,120),width=1)
        elif kind=='lim':
          for k in range(4): dr.line([(x0+k*sw/4,y+fC.size*0.55),(x0+k*sw/4+sw/8,y+fC.size*0.55)],fill=(150,60,50),width=max(1,round(3*s)))
        elif kind=='exp': dr.rectangle([x0,y,x0+sw,y+fC.size*1.1],fill=(190,190,150),outline=ink,width=1)
        else: dr.line([(x0,y+fC.size*0.55),(x0+sw,y+fC.size*0.55)],fill=(40,50,60),width=max(1,round(2*s)))
        for i,l in enumerate(ls): dr.text((x0+sw*1.35,y+i*fC.size*1.25),l,font=fC,fill=ink)
      y+=max(len(ls),1)*fC.size*1.25+fC.size*0.5
    return y
  ye=lay(None); box=Image.new('RGBA',im.size,(0,0,0,0)); ImageDraw.Draw(box).rectangle([x0-pad,y0-pad,x1,ye+pad*0.4],fill=(246,248,249,228))
  im=Image.alpha_composite(im,box); lay(ImageDraw.Draw(im))
  cred=('Ice: BRITICE-CHRONO model reconstruction, 23 ka (ice mask, surface elevation and thickness, 2.5 km grid), and empirical 23 ka limit; palaeotopography at 23 ka from the glacio-isostatic adjustment model (500 m grid): '
        'Clark, C.D., Ely, J.C., Fabel, D. & Bradley, S.L. 2022, BRITICE-CHRONO maps and GIS data, PANGAEA, doi:10.1594/PANGAEA.945729, CC BY 4.0; Clark et al. 2022, Boreas 51, 699–758, doi:10.1111/bor.12594. '
        'Ice in the east is the western margin of the Fennoscandian Ice Sheet. Present coastline: Natural Earth. '
        + ('Red–cyan anaglyph by the method of LiDAR Lens, colour matrices of Dubois (2001). ' if anaglyph else '')
        + 'Lambert azimuthal equal-area, 55° N 3° W. Map: Tim Daw, sarsen.org, CC BY 4.0.')
  cl=wrap(cred,fC,W-2*pad); fh=int(pad*1.6+len(cl)*fC.size*1.3)
  cv=Image.new('RGBA',(W,H+fh),(246,248,249,255)); cv.paste(im,(0,0)); im=cv; dd=ImageDraw.Draw(im); y=H+pad*0.8
  for l in cl: dd.text((pad,y),l,font=fC,fill=ink); y+=fC.size*1.3
  im=im.convert('RGB'); out=f'out/bi-ice-sheet-23ka{"-red-cyan" if anaglyph else ""}-{W}px'
  im.save(out+'.png'); im.save(out+'.jpg',quality=90,subsampling=0); print(out,im.size,round(res))
import os; os.makedirs('out',exist_ok=True)
finish(flat,False); finish(ana,True)
