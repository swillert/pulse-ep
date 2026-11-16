function median(values) {
  const s = Array.from(values).sort((a, b) => a - b);
  const k = Math.floor(s.length / 2);
  return s.length % 2 ? s[k] : (s[k - 1] + s[k]) / 2;
}

function quantile(values, probability) {
  const s = Array.from(values).sort((a, b) => a - b);
  const k = probability * (s.length - 1);
  const i = Math.floor(k);
  return s[i] + (k - i) * (s[Math.ceil(k)] - s[i]);
}

// Clip one triangle at voltage t, interpolating linearly along its edges.
// The planar shoelace formula gives the area of the clipped polygon in mm².
function areaBelow(triangle, t) {
  const polygon = [];
  for (let i = 0; i < 3; i++) {
    const a = triangle[i], b = triangle[(i + 1) % 3];
    if (a[2] <= t) polygon.push(a);
    if ((a[2] <= t) !== (b[2] <= t)) {
      const u = (t - a[2]) / (b[2] - a[2]);
      polygon.push([a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1])]);
    }
  }
  let twiceArea = 0;
  for (let i = 0; i < polygon.length; i++) {
    const a = polygon[i], b = polygon[(i + 1) % polygon.length];
    twiceArea += a[0] * b[1] - a[1] * b[0];
  }
  return Math.abs(twiceArea) / 2;
}

function areaStudy() {
  const rows = [];
  for (const h of [0.5, 1, 2, 4, 8]) {
    for (const field of ["ramp", "radial"]) {
      for (let i = 0; i < 16; i++) {
        const offset = (i + 0.5) / 16;
        const boundary = 12 + 6 * offset, r = 9.3;
        const cx = 18 + 4 * offset, cy = 18 + 4 * ((i * 7 % 16 + 0.5) / 16);
        const voltage = field === "ramp"
          ? (x, y) => 0.5 + 0.025 * (x - boundary)
          : (x, y) => 0.1 + 0.4 * ((x - cx)**2 + (y - cy)**2) / r**2;
        const trueArea = field === "ramp" ? 40 * boundary : Math.PI * r**2;
        let meanArea = 0, contourArea = 0;
        for (let y = 0; y < 40; y += h) {
          for (let x = 0; x < 40; x += h) {
            const corners = [[x,y], [x+h,y], [x,y+h], [x+h,y+h]]
              .map(([u,v]) => [u, v, voltage(u,v)]);
            for (const indices of [[0,1,3], [0,3,2]]) {
              const tri = indices.map(j => corners[j]);
              const mean = tri.reduce((s, v) => s + v[2], 0) / 3;
              if (mean <= 0.5) meanArea += h*h/2;
              contourArea += areaBelow(tri, 0.5);
            }
          }
        }
        rows.push({spacing: h, field, phase: i, truth_cm2: trueArea / 100,
                   mean_cm2: meanArea / 100, contour_cm2: contourArea / 100,
                   mean_pct: 100*(meanArea / trueArea - 1),
                   contour_pct: 100*(contourArea / trueArea - 1)});
      }
    }
  }
  return rows;
}

function registrationStudy() {
  const voltage = (x,y) => 1 + 0.4*Math.sin(Math.PI*x/10) + 0.25*Math.cos(Math.PI*y/10);
  const rows = [];
  for (const h of [1, 2, 4, 8]) {
    const dx = h === 1 ? 0 : 0.137, dy = h === 1 ? 0 : 0.083;
    for (const shift of [0, 1, 2, 4, 6]) {
      const errors = [];
      for (let y = 8; y <= 32; y++) {
        for (let x = 8; x <= 32; x++) {
          // Exact nearest point on a regular rectangular grid within the common interior.
          const ix = Math.round((x - shift - dx) / h);
          const iy = Math.round((y - dy) / h);
          const sample = voltage(ix*h + dx, iy*h + dy);
          errors.push(voltage(x,y) - sample);
        }
      }
      const mse = errors.reduce((s,v) => s + v*v, 0) / errors.length;
      rows.push({spacing: h, shift, n: errors.length,
                 rmse_mV: Math.sqrt(mse), p95_mV: quantile(errors.map(Math.abs), 0.95)});
    }
  }
  return rows;
}

const areas = areaStudy(), registration = registrationStudy();
const areaSummary = [];
for (const h of [0.5, 1, 2, 4, 8]) {
  for (const field of ["ramp", "radial"]) {
    const subset = areas.filter(x => x.spacing === h && x.field === field);
    areaSummary.push({spacing: h, field,
      mean_error_pct: median(subset.map(x => Math.abs(x.mean_pct))),
      contour_error_pct: median(subset.map(x => Math.abs(x.contour_pct))),
      median_difference_cm2: median(subset.map(x => Math.abs(x.mean_cm2 - x.contour_cm2)))});
  }
}

console.log(JSON.stringify({areas, areaSummary, registration}, null, 2));
