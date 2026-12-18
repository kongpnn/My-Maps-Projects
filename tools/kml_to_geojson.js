#!/usr/bin/env node
// Converts every Maps/*.kml into Maps/geojson/<name>.geojson.
//
// The page reads the GeoJSON file when there is one (it opens faster: no KML
// to parse on the phone) and falls back to the KML file when there is not.
// It uses togeojson 0.13.0, the same converter the page used for KML, so the
// pins, names and popup fields come out exactly the same.
//
// GitHub runs this by itself whenever a .kml in Maps changes
// (.github/workflows/kml-to-geojson.yml). By hand:
//     npm install --no-save togeojson@0.13.0 @xmldom/xmldom@0.8.10
//     node tools/kml_to_geojson.js
const fs = require('fs');
const path = require('path');
const { DOMParser } = require('@xmldom/xmldom');
const toGeoJSON = require('togeojson');

const mapsDir = path.join(__dirname, '..', 'Maps');
const outDir = path.join(mapsDir, 'geojson');
fs.mkdirSync(outDir, { recursive: true });

const kmlNames = fs.readdirSync(mapsDir).filter(f => /\.kml$/i.test(f));
const wanted = new Set();

kmlNames.forEach(file => {
    const name = file.replace(/\.kml$/i, '');
    const text = fs.readFileSync(path.join(mapsDir, file), 'utf8');
    const doc = new DOMParser({ errorHandler: { warning() {}, error() {} } }).parseFromString(text, 'text/xml');
    const geo = toGeoJSON.kml(doc);
    const outName = name + '.geojson';
    wanted.add(outName);
    fs.writeFileSync(path.join(outDir, outName), JSON.stringify(geo));
    const kb = n => (n / 1024).toFixed(0) + ' KB';
    console.log(`${file}: ${geo.features.length} pins, ${kb(text.length)} -> ${kb(fs.statSync(path.join(outDir, outName)).size)}`);
});

// a KML that was deleted takes its GeoJSON with it
fs.readdirSync(outDir).filter(f => /\.geojson$/i.test(f) && !wanted.has(f)).forEach(f => {
    fs.unlinkSync(path.join(outDir, f));
    console.log('removed', f);
});
