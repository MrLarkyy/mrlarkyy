// Small path tracer for a field of axis-aligned blocks on a ground plane.
// Usage: pt scene.txt out.ppm W H spp threads
// scene.txt lines:
//   C px py pz tx ty tz vfov aperture fx fy fz     camera (focus point)
//   S dx dy dz radius er eg eb                      sun: direction to sun, cone radius (rad), irradiance rgb
//   K zr zg zb hr hg hb                             sky radiance: zenith rgb, horizon rgb
//   G r g b                                         ground albedo (sRGB 0..1)
//   N nx nz                                         grid size
//   B cx cz x0 y0 z0 x1 y1 z1 r g b mat             box (cx<0: not in grid)
//   P name x y z                                    point to project (printed to stdout)
#include <stdio.h>
#include <stdlib.h>
#include <math.h>
#include <string.h>
#include <stdint.h>
#include <omp.h>

typedef struct { double x, y, z; } V;
static inline V v(double x, double y, double z) { V r = {x, y, z}; return r; }
static inline V add(V a, V b) { return v(a.x + b.x, a.y + b.y, a.z + b.z); }
static inline V sub(V a, V b) { return v(a.x - b.x, a.y - b.y, a.z - b.z); }
static inline V mul(V a, double s) { return v(a.x * s, a.y * s, a.z * s); }
static inline V mulv(V a, V b) { return v(a.x * b.x, a.y * b.y, a.z * b.z); }
static inline double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V cross(V a, V b) { return v(a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x); }
static inline V norm(V a) { return mul(a, 1.0 / sqrt(dot(a, a))); }

typedef struct { V lo, hi, alb; int mat; } Box;
static Box *boxes; static int nboxes;
static int NX = 1, NZ = 1; static int *cellStart, *cellCount, *cellIdx;
static int *loose; static int nloose;
static double gridTop = 0;
static V camP, camT, focusP, sunD, sunE, skyZ, skyH, groundAlb;
static double vfov = 20, aperture = 0, sunR = 0.03;
static V pageLin, unoccMean; static int catcher = 0; static double reflF0 = 0, reflRough = 0.04, reflFade = 1e9, exposure = 1, whiteP = 3;

static inline double lin(double c) { return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4); }
static inline double enc(double c) { c = c < 0 ? 0 : (c > 1 ? 1 : c); return c <= 0.0031308 ? 12.92 * c : 1.055 * pow(c, 1 / 2.4) - 0.055; }

typedef struct { uint64_t s; } Rng;
static inline double rnd(Rng *r) { r->s ^= r->s << 13; r->s ^= r->s >> 7; r->s ^= r->s << 17; return (r->s >> 11) * (1.0 / 9007199254740992.0); }

typedef struct { double t; V n; V alb; int mat; } Hit;

static inline int hitBox(const Box *b, V o, V inv, V d, double tmax, double *tout, V *n) {
  double t1 = (b->lo.x - o.x) * inv.x, t2 = (b->hi.x - o.x) * inv.x; int ax = 0; double sgn = -1;
  double tn = fmin(t1, t2), tf = fmax(t1, t2);
  double a1 = (b->lo.y - o.y) * inv.y, a2 = (b->hi.y - o.y) * inv.y;
  double an = fmin(a1, a2), af = fmax(a1, a2);
  if (an > tn) { tn = an; ax = 1; } if (af < tf) tf = af;
  a1 = (b->lo.z - o.z) * inv.z; a2 = (b->hi.z - o.z) * inv.z; an = fmin(a1, a2); af = fmax(a1, a2);
  if (an > tn) { tn = an; ax = 2; } if (af < tf) tf = af;
  if (tn > tf || tn < 1e-6 || tn >= tmax) return 0;
  *tout = tn; (void)sgn;
  if (ax == 0) *n = v(d.x > 0 ? -1 : 1, 0, 0); else if (ax == 1) *n = v(0, d.y > 0 ? -1 : 1, 0); else *n = v(0, 0, d.z > 0 ? -1 : 1);
  return 1;
}

static int trace(V o, V d, Hit *h, int any) {
  double best = 1e30; int found = 0; V n; double t;
  V inv = v(1.0 / (fabs(d.x) < 1e-12 ? 1e-12 : d.x), 1.0 / (fabs(d.y) < 1e-12 ? 1e-12 : d.y), 1.0 / (fabs(d.z) < 1e-12 ? 1e-12 : d.z));
  // ground
  if (d.y < 0) { t = -o.y / d.y; if (t > 1e-6 && t < best) { best = t; h->n = v(0, 1, 0); h->alb = groundAlb; h->mat = 2; found = 1; if (any) { h->t = best; return 1; } } }
  for (int i = 0; i < nloose; i++) { const Box *b = &boxes[loose[i]]; if (hitBox(b, o, inv, d, best, &t, &n)) { best = t; h->n = n; h->alb = b->alb; h->mat = b->mat; found = 1; if (any) { h->t = best; return 1; } } }
  // grid DDA in xz
  double t0 = 0, t1 = best;
  double tx1 = (0 - o.x) * inv.x, tx2 = (NX - o.x) * inv.x; t0 = fmax(t0, fmin(tx1, tx2)); t1 = fmin(t1, fmax(tx1, tx2));
  double tz1 = (0 - o.z) * inv.z, tz2 = (NZ - o.z) * inv.z; t0 = fmax(t0, fmin(tz1, tz2)); t1 = fmin(t1, fmax(tz1, tz2));
  double ty1 = (0 - o.y) * inv.y, ty2 = (gridTop - o.y) * inv.y; t0 = fmax(t0, fmin(ty1, ty2)); t1 = fmin(t1, fmax(ty1, ty2));
  if (t0 < t1) {
    V p = add(o, mul(d, t0 + 1e-9));
    int ix = (int)floor(p.x), iz = (int)floor(p.z);
    if (ix < 0) ix = 0; if (ix >= NX) ix = NX - 1; if (iz < 0) iz = 0; if (iz >= NZ) iz = NZ - 1;
    int sx = d.x > 0 ? 1 : -1, sz = d.z > 0 ? 1 : -1;
    double tMaxX = ((d.x > 0 ? ix + 1 : ix) - o.x) * inv.x, tMaxZ = ((d.z > 0 ? iz + 1 : iz) - o.z) * inv.z;
    double tDX = fabs(inv.x), tDZ = fabs(inv.z);
    for (;;) {
      int c = ix * NZ + iz; int hitHere = 0;
      for (int k = 0; k < cellCount[c]; k++) { const Box *b = &boxes[cellIdx[cellStart[c] + k]]; if (hitBox(b, o, inv, d, best, &t, &n)) { best = t; h->n = n; h->alb = b->alb; h->mat = b->mat; found = 1; hitHere = 1; if (any) { h->t = best; return 1; } } }
      if (hitHere) break;
      double tn = fmin(tMaxX, tMaxZ);
      if (tn > t1 || tn > best) break;
      if (tMaxX < tMaxZ) { ix += sx; tMaxX += tDX; if (ix < 0 || ix >= NX) break; } else { iz += sz; tMaxZ += tDZ; if (iz < 0 || iz >= NZ) break; }
    }
  }
  h->t = best; return found;
}

static void basis(V n, V *a, V *b) { V h = fabs(n.x) > 0.9 ? v(0, 1, 0) : v(1, 0, 0); *a = norm(cross(h, n)); *b = cross(n, *a); }

static V sky(V d) { double k = d.y < 0 ? 0 : d.y; k = pow(k, 0.6); return add(mul(skyH, 1 - k), mul(skyZ, k)); }

static V radiance(V o, V d, Rng *r) {
  V L = v(0, 0, 0), thr = v(1, 1, 1);
  for (int depth = 0; depth < 5; depth++) {
    Hit h; if (!trace(o, d, &h, 0)) { L = add(L, mulv(thr, sky(d))); break; }
    V p = add(o, mul(d, h.t)); V n = h.n; p = add(p, mul(n, 1e-5));
    if (h.mat == 1) { // glazed: thin clear coat over diffuse
      double c = -dot(d, n); if (c < 0) c = 0; double F = 0.05 + 0.95 * pow(1 - c, 5);
      if (rnd(r) < F) { V rd = sub(d, mul(n, 2 * dot(d, n))); V a, b; basis(rd, &a, &b); double u1 = rnd(r), u2 = rnd(r), rr = 0.06 * sqrt(u1), ph = 6.2831853 * u2; d = norm(add(rd, add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph))))); if (dot(d, n) <= 0) break; o = p; continue; }
    }
    // sun
    { V a, b; basis(sunD, &a, &b); double u1 = rnd(r), u2 = rnd(r), rr = sunR * sqrt(u1), ph = 6.2831853 * u2; V l = norm(add(sunD, add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph))))); double nl = dot(n, l);
      if (nl > 0) { Hit s; if (!trace(p, l, &s, 1)) L = add(L, mulv(thr, mulv(h.alb, mul(sunE, nl / 3.14159265)))); } }
    thr = mulv(thr, h.alb);
    { V a, b; basis(n, &a, &b); double u1 = rnd(r), u2 = rnd(r), rr = sqrt(u1), ph = 6.2831853 * u2; d = norm(add(add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph))), mul(n, sqrt(1 - u1)))); }
    o = p;
  }
  return L;
}

static inline double tm1(double x) { x *= exposure; return x * (1 + x / (whiteP * whiteP)) / (1 + x); }
static V tm(V L) { return v(tm1(L.x), tm1(L.y), tm1(L.z)); }

// Ground as a shadow catcher: the page colour times (light with the model) / (light without it).
// Both estimates use the same directions, so open ground is exactly the page colour, without noise.
static V groundCatch(V o, V d, Hit *h, Rng *r) {
  V p = add(o, mul(d, h->t)); p.y = 1e-5; V n = v(0, 1, 0);
  V diff = v(0, 0, 0);
  { V a, b; basis(sunD, &a, &b); double u1 = rnd(r), u2 = rnd(r), rr = sunR * sqrt(u1), ph = 6.2831853 * u2; V l = norm(add(sunD, add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph)))));
    if (l.y > 0) { Hit s; if (trace(p, l, &s, 1)) diff = sub(diff, mul(sunE, l.y / 3.14159265)); } }
  { V a, b; basis(n, &a, &b); double u1 = rnd(r), u2 = rnd(r), rr = sqrt(u1), ph = 6.2831853 * u2; V dd = norm(add(add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph))), mul(n, sqrt(1 - u1))));
    Hit s; if (trace(p, dd, &s, 0)) { V Lb = radiance(p, dd, r); diff = add(diff, sub(v(fmin(Lb.x, 4), fmin(Lb.y, 4), fmin(Lb.z, 4)), sky(dd))); } }
  V ratio = v(1 + diff.x / unoccMean.x, 1 + diff.y / unoccMean.y, 1 + diff.z / unoccMean.z);
  if (ratio.x < 0) ratio.x = 0; if (ratio.y < 0) ratio.y = 0; if (ratio.z < 0) ratio.z = 0;
  V col = mulv(pageLin, ratio);
  if (reflF0 > 0) {
    double c = -d.y; if (c < 0) c = 0; double F = reflF0 + (1 - reflF0) * pow(1 - c, 5);
    V rd = v(d.x, -d.y, d.z); V a, b; basis(rd, &a, &b); double u1 = rnd(r), u2 = rnd(r), rr = reflRough * sqrt(u1), ph = 6.2831853 * u2;
    rd = norm(add(rd, add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph)))));
    Hit s; if (rd.y > 0 && trace(p, rd, &s, 0)) { V Lr = tm(radiance(p, rd, r)); col = add(col, mul(Lr, F * exp(-s.t / reflFade))); }
  }
  return col;
}

int main(int argc, char **argv) {
  if (argc < 7) return 1;
  int W = atoi(argv[3]), H = atoi(argv[4]), spp = atoi(argv[5]), th = atoi(argv[6]);
  FILE *f = fopen(argv[1], "r"); char line[512]; int cap = 4096; boxes = malloc(cap * sizeof(Box)); int *bcx = malloc(cap * sizeof(int)), *bcz = malloc(cap * sizeof(int));
  char pn[256][48]; V pp[256]; int np = 0;
  while (fgets(line, sizeof line, f)) {
    if (line[0] == 'C') sscanf(line + 1, "%lf %lf %lf %lf %lf %lf %lf %lf %lf %lf %lf", &camP.x, &camP.y, &camP.z, &camT.x, &camT.y, &camT.z, &vfov, &aperture, &focusP.x, &focusP.y, &focusP.z);
    else if (line[0] == 'S') { sscanf(line + 1, "%lf %lf %lf %lf %lf %lf %lf", &sunD.x, &sunD.y, &sunD.z, &sunR, &sunE.x, &sunE.y, &sunE.z); sunD = norm(sunD); }
    else if (line[0] == 'K') sscanf(line + 1, "%lf %lf %lf %lf %lf %lf", &skyZ.x, &skyZ.y, &skyZ.z, &skyH.x, &skyH.y, &skyH.z);
    else if (line[0] == 'G') { sscanf(line + 1, "%lf %lf %lf", &groundAlb.x, &groundAlb.y, &groundAlb.z); groundAlb = v(lin(groundAlb.x), lin(groundAlb.y), lin(groundAlb.z)); }
    else if (line[0] == 'Q') { sscanf(line + 1, "%lf %lf %lf", &pageLin.x, &pageLin.y, &pageLin.z); pageLin = v(lin(pageLin.x), lin(pageLin.y), lin(pageLin.z)); catcher = 1; }
    else if (line[0] == 'R') sscanf(line + 1, "%lf %lf %lf", &reflF0, &reflRough, &reflFade);
    else if (line[0] == 'E') sscanf(line + 1, "%lf %lf", &exposure, &whiteP);
    else if (line[0] == 'N') sscanf(line + 1, "%d %d", &NX, &NZ);
    else if (line[0] == 'P') { sscanf(line + 1, "%47s %lf %lf %lf", pn[np], &pp[np].x, &pp[np].y, &pp[np].z); np++; }
    else if (line[0] == 'B') { if (nboxes == cap) { cap *= 2; boxes = realloc(boxes, cap * sizeof(Box)); bcx = realloc(bcx, cap * sizeof(int)); bcz = realloc(bcz, cap * sizeof(int)); }
      Box *b = &boxes[nboxes]; sscanf(line + 1, "%d %d %lf %lf %lf %lf %lf %lf %lf %lf %lf %d", &bcx[nboxes], &bcz[nboxes], &b->lo.x, &b->lo.y, &b->lo.z, &b->hi.x, &b->hi.y, &b->hi.z, &b->alb.x, &b->alb.y, &b->alb.z, &b->mat);
      b->alb = v(lin(b->alb.x), lin(b->alb.y), lin(b->alb.z)); nboxes++; }
  }
  fclose(f);
  cellStart = calloc(NX * NZ, sizeof(int)); cellCount = calloc(NX * NZ, sizeof(int)); cellIdx = malloc(nboxes * sizeof(int)); loose = malloc(nboxes * sizeof(int));
  for (int i = 0; i < nboxes; i++) { if (bcx[i] < 0) loose[nloose++] = i; else { cellCount[bcx[i] * NZ + bcz[i]]++; if (boxes[i].hi.y > gridTop) gridTop = boxes[i].hi.y; } }
  int acc = 0; for (int c = 0; c < NX * NZ; c++) { cellStart[c] = acc; acc += cellCount[c]; cellCount[c] = 0; }
  for (int i = 0; i < nboxes; i++) if (bcx[i] >= 0) { int c = bcx[i] * NZ + bcz[i]; cellIdx[cellStart[c] + cellCount[c]++] = i; }
  gridTop += 0.01;
  V fw = norm(sub(camT, camP)), rt = norm(cross(fw, v(0, 1, 0))), up = cross(rt, fw);
  double th2 = tan(vfov * 3.14159265 / 360.0), asp = (double)W / H, fd = dot(sub(focusP, camP), fw);
  for (int i = 0; i < np; i++) { V q = sub(pp[i], camP); double z = dot(q, fw); double sx = dot(q, rt) / z / (th2 * asp), sy = dot(q, up) / z / th2; printf("P %s %.1f %.1f\n", pn[i], (sx * 0.5 + 0.5) * W, (0.5 - sy * 0.5) * H); }
  { // mean radiance factor of open ground: sun + cosine-weighted sky
    Rng q; q.s = 0x1234567ULL; V acc = v(0, 0, 0); int N = 400000; V n = v(0, 1, 0), a, b; basis(n, &a, &b);
    for (int i = 0; i < N; i++) { double u1 = rnd(&q), u2 = rnd(&q), rr = sqrt(u1), ph = 6.2831853 * u2; V dd = norm(add(add(mul(a, rr * cos(ph)), mul(b, rr * sin(ph))), mul(n, sqrt(1 - u1)))); acc = add(acc, sky(dd)); }
    unoccMean = add(mul(acc, 1.0 / N), mul(sunE, sunD.y / 3.14159265)); }
  unsigned char *img = malloc(W * H * 3);
  omp_set_num_threads(th);
  #pragma omp parallel for schedule(dynamic, 4)
  for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
    Rng r; r.s = 0x9E3779B97F4A7C15ULL ^ ((uint64_t)(y * 7919 + 13) << 32) ^ (uint64_t)(x * 104729 + 71); for (int k = 0; k < 4; k++) rnd(&r);
    V c = v(0, 0, 0);
    for (int s = 0; s < spp; s++) {
      double u = ((x + rnd(&r)) / W * 2 - 1) * th2 * asp, w = (1 - (y + rnd(&r)) / H * 2) * th2;
      V dir = norm(add(fw, add(mul(rt, u), mul(up, w)))); V fp = add(camP, mul(dir, fd / dot(dir, fw)));
      double a = 6.2831853 * rnd(&r), rr = aperture * sqrt(rnd(&r)); V o = add(camP, add(mul(rt, rr * cos(a)), mul(up, rr * sin(a))));
      V d0 = norm(sub(fp, o)); V col;
      if (!catcher) { V L = radiance(o, d0, &r); col = v(fmin(L.x, 4), fmin(L.y, 4), fmin(L.z, 4)); }
      else { Hit h0; if (!trace(o, d0, &h0, 0)) col = pageLin; else if (h0.mat == 2) col = groundCatch(o, d0, &h0, &r);
        else { V L = radiance(o, d0, &r); col = tm(v(fmin(L.x, 6), fmin(L.y, 6), fmin(L.z, 6))); } }
      c = add(c, col);
    }
    c = mul(c, 1.0 / spp);
    img[(y * W + x) * 3] = (unsigned char)(enc(c.x) * 255 + 0.5); img[(y * W + x) * 3 + 1] = (unsigned char)(enc(c.y) * 255 + 0.5); img[(y * W + x) * 3 + 2] = (unsigned char)(enc(c.z) * 255 + 0.5);
  }
  FILE *o = fopen(argv[2], "wb"); fprintf(o, "P6\n%d %d\n255\n", W, H); fwrite(img, 1, W * H * 3, o); fclose(o);
  return 0;
}
