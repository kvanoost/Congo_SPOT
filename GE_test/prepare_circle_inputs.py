"""Extract one NB02 circle and its all canonical state and trajectory observations from the local Drive mount."""
import argparse
from pathlib import Path
import xml.etree.ElementTree as ET
import geopandas as gpd
import pandas as pd

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--site',required=True)
p.add_argument('--screening',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
p.add_argument('--buffer-m',type=float,default=500)
p.add_argument('--observations',type=Path,help='Canonical Phase_03/01_observations folder; default inferred from Drive layout')
a=p.parse_args()
g=gpd.read_file(a.screening/'circles.geojson').to_crs(4326)
g=g[g.circle_id.eq(a.site)]
assert len(g)==1, 'Expected one unambiguous original circle'
core=g.geometry.iloc[0]
assert core.geom_type=='Polygon' and core.is_valid
utm=g.estimate_utm_crs()
metric=g.to_crs(utm).geometry.iloc[0]
buffered=gpd.GeoSeries([metric.buffer(a.buffer_m)],crs=utm).to_crs(4326).iloc[0]
obs=a.observations or a.screening.resolve().parents[2]/'PanAfrica_LU'/'Phase_03'/'01_observations'
lab=pd.read_csv(obs/'unified_label_table.csv',dtype={'unit_id':str,'label_id':str},low_memory=False)
reg=pd.read_csv(obs/'point_registry.csv',dtype={'unit_id':str,'point_id':str})
assert reg.unit_id.is_unique and lab.label_id.is_unique
ref=lab.drop(columns=['point_id','latitude','longitude'],errors='ignore').merge(reg[['unit_id','point_id','latitude','longitude']],on='unit_id',how='left',validate='many_to_one')
ref['month']=pd.to_datetime(dict(year=ref.target_year,month=ref.target_month,day=1),errors='coerce')
ref=ref[ref.land_cover_main5.isin(['cropland','forest','savannah','water','built_up']) & ref.month.notna() & ref.latitude.between(-90,90) & ref.longitude.between(-180,180) & ref.point_id.notna()].copy()
pts=gpd.GeoDataFrame(ref,geometry=gpd.points_from_xy(ref.longitude,ref.latitude),crs=4326)
ref=pts[pts.geometry.intersects(core)].drop(columns='geometry').copy()
ref['circle_id']=a.site
assert len(ref)>0
assert {'target_year','target_month','label_source','land_cover_main5','longitude','latitude','unit_id','point_id'}.issubset(ref.columns)
a.out.mkdir(parents=True,exist_ok=True)
ns='http://www.opengis.net/kml/2.2'
ET.register_namespace('',ns)
def tag(x):return '{'+ns+'}'+x
def save(poly,name):
    root=ET.Element(tag('kml')); pm=ET.SubElement(root,tag('Placemark'))
    ET.SubElement(pm,tag('name')).text=name
    pg=ET.SubElement(pm,tag('Polygon'))
    ring=ET.SubElement(ET.SubElement(pg,tag('outerBoundaryIs')),tag('LinearRing'))
    ET.SubElement(ring,tag('coordinates')).text=' '.join(f'{x:.10f},{y:.10f},0' for x,y in poly.exterior.coords)
    ET.ElementTree(root).write(a.out/f'{name}.kml',encoding='utf-8',xml_declaration=True)
save(core,a.site);save(buffered,f'{a.site}_buffer{a.buffer_m:g}m')
ref.to_csv(a.out/'site_reference_observations.csv',index=False)
print('Site:',a.site,'UTM:',utm,'core km2:',metric.area/1e6,'all labels:',len(ref),'unique points:',ref.point_id.nunique())
print(ref.groupby('label_source').agg(labels=('label_id','size'),units=('unit_id','nunique')))
print('Reference months:',ref.month.nunique())
print('Local inputs:',a.out)
