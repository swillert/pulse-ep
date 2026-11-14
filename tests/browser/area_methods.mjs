// Run from the checkout root: node --experimental-vm-modules tests/browser/area_methods.mjs
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { createContext, SourceTextModule, SyntheticModule } from 'node:vm';

const widgets = new Map();
function element(id) {
    if (!widgets.has(id)) {
        const listeners = new Map();
        widgets.set(id, {
            value: '', validity: {valid: true}, textContent: '',
            get valueAsNumber() { return Number(this.value); },
            addEventListener(event, callback) { listeners.set(event, callback); },
            change(event, value) {
                this.value = value;
                listeners.get(event)({target: this});
            },
        });
    }
    return widgets.get(id);
}

let body;
let omitMethod = false;
let radiusMode = 'echo';
const context = createContext({
    console, URLSearchParams, document: {getElementById: element},
    localStorage: {getItem: () => 'synthetic'},
    fetch: async (url, options) => {
        assert.equal(url, '/calculate_areas_for_intervals');
        body = JSON.parse(options.body);
        const data = {areas: [0.5]};
        if (radiusMode === 'echo') data.distance_threshold_mm = body.distance;
        if (radiusMode === 'zero') data.distance_threshold_mm = 0;
        if (!omitMethod) data.method = body.method;
        return {ok: true, json: async () => data};
    },
});
const sources = '../../src/pulse_ep/server/static/js/';
async function loadModule(file) {
    const path = new URL(sources + file, import.meta.url);
    return new SourceTextModule(await readFile(path, 'utf8'), {context});
}

const events = await loadModule('eventEmitter.js');
const colors = await loadModule('colormapWidget.js');
const meshes = await loadModule('meshHelper.js');
const three = new SyntheticModule(['Vector3'], function () {
    this.setExport('Vector3', class {});
}, {context});
await events.link(() => {});
await three.link(() => {});
await colors.link(() => events);
await meshes.link(() => three);
await Promise.all([colors.evaluate(), meshes.evaluate()]);

const emitter = new events.namespace.EventEmitter();
const selector = new colors.namespace.default(emitter);
selector.loadColormaps = () => {};
selector.initialize();
const mesh = new meshes.namespace.MeshHelper(null, null, null, emitter);
assert.equal(selector.areaMethod, 'piecewise_linear');
assert.equal(mesh.areaMethod, 'piecewise_linear');
const changes = [];
emitter.on('colormapChanged', (...args) => {
    changes.push(args.at(-1));
    mesh.areaMethod = args.at(-1);
    mesh.currentDistance = args[4];
});
element('area-method-select').change('change', 'openep');
assert.equal(selector.currentDistance, null);
await mesh.calculateAreasForIntervals(1, [[0, 0.5]], mesh.meshRequestNumber);
assert.equal(body.method, 'openep');
assert.equal(body.distance, null);
assert.match(element('overlay-text').textContent, /openep/i);
element('distance-input').change('change', '0');
assert.equal(mesh.currentDistance, 0);
element('distance-input').change('change', '');
assert.equal(mesh.currentDistance, null);
element('area-method-select').change('change', 'triangle_mean');
assert.equal(mesh.currentDistance, 5);
assert.equal(changes.at(-1), 'triangle_mean');

element('area-method-select').change('change', 'piecewise_linear');
omitMethod = true;
await mesh.calculateAreasForIntervals(1, [[0, 0.5]], mesh.meshRequestNumber);
assert.doesNotMatch(element('overlay-text').textContent, /0\.5.*cm/);
assert.match(element('overlay-text').textContent, /unavailable|error|unsupported|confirm|method|server/i);

// Current services must confirm both the method and support radius, including null.
element('area-method-select').change('change', 'openep');
omitMethod = false;
for (radiusMode of ['missing', 'zero']) {
    await mesh.calculateAreasForIntervals(1, [[0, 0.5]]);
    assert.match(element('overlay-text').textContent, /unavailable.*radius/);
}
radiusMode = 'echo';
await mesh.calculateAreasForIntervals(1, [[0, 0.5]]);
assert.match(element('overlay-text').textContent, /no distance cutoff/);
element('distance-input').change('change', '0');
await mesh.calculateAreasForIntervals(1, [[0, 0.5]], mesh.meshRequestNumber, 'bipolar', 'mV');
assert.match(element('overlay-text').textContent, /distance ≤ 0 mm/);
assert.match(element('overlay-text').textContent, /bipolar \(mV\)/);

// A legacy service returned only areas.
element('area-method-select').change('change', 'triangle_mean');
omitMethod = true;
radiusMode = 'missing';
await mesh.calculateAreasForIntervals(1, [[0, 0.5]]);
assert.match(element('overlay-text').textContent, /triangle_mean/);

const plain = value => JSON.parse(JSON.stringify(value));
mesh.isRelative = true;
assert.deepEqual(plain(mesh.areaIntervals([0, 0.25, 1], -5, 15)), [[-5, 0], [0, 15]]);
assert.deepEqual(plain(mesh.areaIntervals([0, 1], 2, 2)), []);
mesh.isRelative = false;
assert.deepEqual(plain(mesh.areaIntervals([0, 0.25, 1], -5, 15)), [[0, 0.25], [0.25, 1]]);

// Independent scalar requests can resolve in the opposite order to the map clicks.
const scalarElement = element('datatype-select');
scalarElement.children = [];
Object.defineProperty(scalarElement, 'innerHTML', {set() { this.children = []; }});
scalarElement.appendChild = option => scalarElement.children.push(option);
context.document.createElement = () => ({});
let finishOlder;
context.fetch = url => (
    url.includes('/1/')
        ? new Promise(resolve => { finishOlder = resolve; })
        : Promise.resolve({ok: true, json: async () => ({scalars: [{name: 'bipolar', unit: 'mV'}], primary: 'bipolar'})})
);
const loadingOlder = selector.loadScalarsForMap(1);
await selector.loadScalarsForMap(2);
finishOlder({ok: true, json: async () => ({scalars: [{name: 'act', unit: 'ms'}], primary: 'act'})});
await loadingOlder;
assert.equal(selector.currentDatatype, 'bipolar');
assert.deepEqual(scalarElement.children.map(o => o.value), ['bipolar']);

// A previous map's delayed area response must leave the current overlay intact.
context.fetch = () => new Promise(resolve => { finishOlder = resolve; });
const oldArea = mesh.calculateAreasForIntervals(1, [[0, 1]]);
mesh.meshRequestNumber++;
element('overlay-text').textContent = 'current map';
finishOlder({ok: true, json: async () => ({areas: [123], method: 'triangle_mean', distance_threshold_mm: 0})});
await oldArea;
assert.equal(element('overlay-text').textContent, 'current map');
console.log('Browser interval-area methods, radius, relative scale and stale responses passed');
