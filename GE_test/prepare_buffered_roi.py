"""Prepare a metric buffer and assess cached acquisition footprints locally."""
import argparse,json
from pathlib import Path
import xml.etree.ElementTree as ET
import geopandas as gpd
from shapely.geometry import Polygon
from shapely.ops import unary_union
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--roi',type=Path,required=True)
p.add_argument('--inventory',type=Path,required=True)
p.add_argument('--date',default='2024-09-11')
p.add_argument('--buffer-m',type=float,default=500)
p.add_argument('--out',type=Path,required=True)
a=p.parse_args()
assert a.buffer_m>=0
rings=ET.parse(a.roi).getroot().findall('.//{*}Polygon/{*}outerBoundaryIs/{*}LinearRing/{*}coordinates')
assert len(rings)==1
poly=Polygon([tuple(map(float,v.split(',')[:2])) for v in rings[0].text.split()])
assert poly.is_valid
s=gpd.GeoSeries([poly],crs=4326); crs=s.estimate_utm_crs()
core=s.to_crs(crs).iloc[0]; buffered=core.buffer(a.buffer_m)
a.out.mkdir(parents=True,exist_ok=True)
geo=gpd.GeoSeries([buffered],crs=crs).to_crs(4326).iloc[0]
ns='http://www.opengis.net/kml/2.2'
ET.register_namespace('',ns)
def tag(name):return '{'+ns+'}'+name
root=ET.Element(tag('kml')); pm=ET.SubElement(root,tag('Placemark'))
ET.SubElement(pm,tag('name')).text=a.roi.stem+f'_buffer{a.buffer_m:g}m'
pg=ET.SubElement(pm,tag('Polygon'))
ring=ET.SubElement(ET.SubElement(pg,tag('outerBoundaryIs')),tag('LinearRing'))
ET.SubElement(ring,tag('coordinates')).text=' '.join(f'{x:.10f},{y:.10f},0' for x,y in geo.exterior.coords)
target=a.out/f'{a.roi.stem}_buffer{a.buffer_m:g}m.kml'
ET.ElementTree(root).write(target,encoding='utf-8',xml_declaration=True)
raw=json.loads(a.inventory.read_text(encoding='utf-8-sig'))
g=gpd.GeoDataFrame.from_features(raw['features'],crs=4326).to_crs(crs)
g=g[g.image_date.astype(str).str[:10]==a.date]
assert len(g), 'Date not in cached inventory'
footprint=unary_union(g.geometry)
report=dict(date=a.date,buffer_m=a.buffer_m,crs=str(crs),core_km2=core.area/1e6,buffered_km2=buffered.area/1e6,core_coverage=footprint.intersection(core).area/core.area,known_buffered_coverage_lower_bound=footprint.intersection(buffered).area/buffered.area,buffered_coverage_status='unknown beyond original inventory ROI; requires separately authorized buffered metadata inventory')
(a.out/'buffer_pilot.json').write_text(json.dumps(report,indent=2))
print(json.dumps(report,indent=2))
print('Buffered KML:',target)
print('Local geometry test only; no provider requests or imagery downloads.')
