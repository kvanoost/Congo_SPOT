// Congo SPOT private archive viewer -- paste into Earth Engine Code Editor.
// Stored R/G/B are display channels, NOT original spectral bands.
// Patrick Meyfroidt / Philippe Rufin: normalized R+G, NIR+R, B+G,
// each averaged, clipped to [0,1], scaled to 255 and cast to uint8.
// No inverse RGB/NIR reconstruction is possible. Display only; no exports.
var collection = ee.ImageCollection('projects/tropsedslu/assets/SPOT');
var bands = ['R','G','B'];
var modes = {
  'Natural-like (visible mixtures)': {bands:bands,min:15,max:190,gamma:1.15},
  'Natural-like (vegetation tint)': {bands:bands,min:15,max:190,gamma:1.15},
  'Visible grayscale': {bands:['R'],min:15,max:190},
  'Original SPOT composite': {bands:bands,min:0,max:255},
  'Contrast enhanced composite': {bands:bands,min:15,max:210,gamma:1.15},
  'Band 1: red + green': {bands:['R'],min:0,max:255},
  'Band 2: NIR + red': {bands:['G'],min:0,max:255},
  'Band 3: blue + green': {bands:['B'],min:0,max:255}
};
var map = ui.Map();
map.setOptions('SATELLITE');
map.setCenter(23,0,5);
var panel = ui.Panel({style:{width:'350px',padding:'8px'}});
panel.add(ui.Label('Congo SPOT | 1.5 m', {fontSize:'22px',fontWeight:'bold'}));
panel.add(ui.Label('NIR-enhanced display composite, not true RGB. Natural-like modes are approximate display transforms, not recovered RGB. Original assets unchanged.'));
panel.add(ui.Label('Stored channels: R = normalized red + green; G = normalized NIR + red; B = normalized blue + green (each averaged).'));
var year=ui.Select({items:['All','2018','2022'],value:'All',onChange:refresh});
var mode=ui.Select({items:Object.keys(modes),value:'Natural-like (vegetation tint)',onChange:refresh});
var imageSelect=ui.Select({placeholder:'Click an image footprint on the map',onChange:showImage});
var info=ui.Label('Click inside a footprint to list acquisitions.');
var status=ui.Label('');
panel.add(ui.Label('Archive reference year (not capture year)'));panel.add(year);
panel.add(ui.Label('Display mode'));panel.add(mode);
panel.add(ui.Label('Available acquisitions at clicked location'));panel.add(imageSelect);
panel.add(info);panel.add(status);
var selected=null, clickSerial=0;
function filtered(){
  return year.getValue()==='All'?collection:collection.filter(ee.Filter.eq('reference_year',Number(year.getValue())));
}
function footprints(c){
  return ee.FeatureCollection(c.toList(c.size()).map(function(x){
    var im=ee.Image(x);return ee.Feature(im.geometry(),{id:im.get('system:index')});
  })).style({color:'ffff00',fillColor:'00000000',width:1});
}
// A display-only heuristic: visible mixtures supply red/blue and a neutral
// green baseline. A bounded positive NIR-related excess adds vegetation tint.
// No claim of recovered spectral RGB; parameters are adjustable.
function displayImage(im, name){
  var a=im.select('R').toFloat(), n=im.select('G').toFloat(), b=im.select('B').toFloat();
  var base=a.add(b).multiply(0.5);
  var green=base;
  if(name==='Natural-like (vegetation tint)'){
    green=base.add(n.subtract(base).max(0).min(60).multiply(0.55));
  }
  if(name.indexOf('Natural-like')===0){
    return ee.Image.cat([a,green,b]).rename(bands).clamp(0,255);
  }
  if(name==='Visible grayscale')return base.rename('R');
  return im;
}
function refresh(){
  map.layers().reset([ui.Map.Layer(footprints(filtered()),{},'SPOT footprints')]);
  if(selected) map.layers().add(ui.Map.Layer(displayImage(selected,mode.getValue()),modes[mode.getValue()],'Selected SPOT'));
}
function showImage(id){
  if(!id)return;
  selected=ee.Image(collection.filter(ee.Filter.eq('system:index',id)).first());
  refresh();
  map.centerObject(selected,15);
  selected.toDictionary(['source_path','reference_year','system:time_start']).evaluate(function(p,e){
    if(e||!p){info.setValue('Metadata unavailable: '+e);return;}
    var date=p['system:time_start']===undefined?'unknown':new Date(p['system:time_start']).toISOString().slice(0,10);
    info.setValue('Recorded acquisition: '+date+' | archive year: '+p.reference_year+' | '+p.source_path+' | mosaic date may not apply to all pixels.');
  });
}
year.onChange(function(){clickSerial++;selected=null;imageSelect.items().reset([]);info.setValue('Click inside a footprint.');refresh();});
map.onClick(function(coords){
  var token=++clickSerial;
  var c=filtered().filterBounds(ee.Geometry.Point([coords.lon,coords.lat])).sort('system:time_start');
  status.setValue('Finding acquisitions...');
  c.aggregate_array('system:index').evaluate(function(ids,e){
    if(token!==clickSerial)return;
    if(e){status.setValue(String(e));return;}
    imageSelect.items().reset(ids||[]);
    status.setValue((ids||[]).length+' acquisitions at clicked point');
    if(ids&&ids.length)imageSelect.setValue(ids[0],true);
    else {selected=null;refresh();info.setValue('No image at this point.');}
  });
});
ui.root.widgets().reset([ui.SplitPanel(panel,map)]);
refresh();
collection.size().evaluate(function(n,e){status.setValue(e?String(e):n+' images in private collection.');});
