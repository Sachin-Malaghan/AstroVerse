// Engine exhaust raymarched inside a box (AAstroRocketActor, AAstroRingShipActor): turbulent, widening with
// thin air, with shock diamonds at sea level. Drawn on the box's back faces without a depth test, so it
// also works from inside; the scene's own depth ends the ray. Returns cd/m^2 (additive).
// See CLAUDE.md "Vehicles" (plumes).
//
// Inputs:
//   Cam, Pix  float3  camera and pixel, local units (-50..50 across the box; nozzle at +Z)
//   Face      float   two-sided sign
//   Behind    float   scene depth / pixel depth
//   Size      float3  box size in nozzle radii
//   Spread    float   widening per nozzle radius travelled
//   Diamonds  float   0..1 shock-diamond strength
//   Core, Outer  float3  luminance of the hot core and of the flame's edge
//   T         float   seconds
//   Rough     float   0 smooth plasma .. 1 boiling flame
if (Face > 0.0) return 0.0;
struct FPlumeNoise
{
    float Hash(float3 q) { q = frac(q * 0.1031); q += dot(q, q.zyx + 31.32); return frac((q.x + q.y) * q.z); }
    float At(float3 q)
    {
        float3 i = floor(q), f = frac(q);
        f = f * f * (3.0 - 2.0 * f);
        float4 a = float4(Hash(i), Hash(i + float3(1, 0, 0)), Hash(i + float3(0, 1, 0)), Hash(i + float3(1, 1, 0)));
        float4 b = float4(Hash(i + float3(0, 0, 1)), Hash(i + float3(1, 0, 1)), Hash(i + float3(0, 1, 1)), Hash(i + float3(1, 1, 1)));
        a = lerp(a, b, f.z);
        return lerp(lerp(a.x, a.y, f.x), lerp(a.z, a.w, f.x), f.y);
    }
} N;
float3 o = Cam * 0.01 * Size, e = Pix * 0.01 * Size;
float3 d = e - o;
float3 h = Size * 0.5;
float3 inv = 1.0 / (abs(d) < 1e-5 ? 1e-5 : d);
float3 a0 = (-h - o) * inv, a1 = (h - o) * inv;
float3 lo = min(a0, a1), hi = max(a0, a1);
float t0 = max(0.0, max(lo.x, max(lo.y, lo.z)));
float t1 = min(min(1.0, Behind), min(hi.x, min(hi.y, hi.z)));
if (t1 <= t0) return 0.0;
const int Steps = 22;
float dt = (t1 - t0) / Steps;
float stepLen = dt * length(d);
float jitter = frac(52.9829189 * frac(dot(Parameters.SvPosition.xy + 5.588238 * (View.StateFrameIndex % 64), float2(0.06711056, 0.00583715))));
float3 sum = 0.0;
for (int i = 0; i < Steps; ++i)
{
    float3 p = o + d * (t0 + dt * (i + jitter));
    float x = h.z - p.z;                    // distance behind the nozzle, in nozzle radii
    float along = x / Size.z;
    float w = 1.0 + Spread * x;
    float r = length(p.xy);
    if (r > w * 1.9) continue;
    float3 q = float3(p.xy / sqrt(w) * 1.1, x * 0.38 / sqrt(w) - T * 9.0);
    float n = N.At(q) * 0.65 + N.At(q * 2.3 + 11.7) * 0.35;
    float churn = Rough * saturate(x * 0.10);
    float edge = r / (w * (1.0 + (n - 0.45) * 1.5 * churn));
    float body = exp(-edge * edge * 2.6) * lerp(1.0, saturate(n * 1.9 - 0.15), churn * 0.7);
    float fade = (1.0 - along) * (1.0 - along) * exp(-1.6 * along) * saturate(x * 4.0 + 0.4);
    float cells = 1.0 + Diamonds * 3.2 * exp(-x * 0.09) * pow(0.5 + 0.5 * cos(6.2832 * (x - 1.5) / 3.1), 5.0) * exp(-r * r * 4.0);
    float hot = saturate(1.15 - edge * 1.05 - along * 1.1);
    sum += lerp(Outer, Core, hot * hot) * (body * fade * cells * stepLen / w / w);
}
return sum;
