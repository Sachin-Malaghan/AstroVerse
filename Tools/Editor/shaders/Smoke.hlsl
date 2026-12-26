// One puff of launch smoke or steam on a camera-facing quad (AAstroLaunchSmokeActor). Noise carves the
// billow and a fake sphere normal lights it from the star, with light leaking through the thin edges
// and the engines' glow on fresh smoke. Returns float4(cd/m^2, opacity). See CLAUDE.md "Missions".
//
// Inputs:
//   Corner   float2  0..1 quad UV
//   Puff     float4  opacity, seed 0..1, heat 0..1 (lit orange from the flame), whiteness (steam 1, soot ~0.5)
//   SunView  float3  direction to the star in view space (x right, y up, z toward the camera)
//   SunLux   float
//   SkyNits  float   ambient luminance from the sky
//   White    float   luminance of display white, for the flame glow
float2 p = Corner * 2.0 - 1.0;
float r = length(p);
struct FPuff
{
    float Hash(float2 q) { q = frac(q * float2(0.1031, 0.1030)); q += dot(q, q.yx + 33.33); return frac((q.x + q.y) * q.x); }
    float Noise(float2 q)
    {
        float2 i = floor(q), f = frac(q);
        f = f * f * (3.0 - 2.0 * f);
        return lerp(lerp(Hash(i), Hash(i + float2(1, 0)), f.x), lerp(Hash(i + float2(0, 1)), Hash(i + float2(1, 1)), f.x), f.y);
    }
    float Fbm(float2 q) { return Noise(q) * 0.55 + Noise(q * 2.1 + 7.3) * 0.28 + Noise(q * 4.3 + 3.1) * 0.17; }
} F;
float a = Puff.y * 6.2832;
float2 q = float2(p.x * cos(a) - p.y * sin(a), p.x * sin(a) + p.y * cos(a));
float2 offset = Puff.y * float2(37.0, 91.0);
float n = F.Fbm(q * 2.3 + offset);
float density = saturate((1.0 - r) * 1.7 - (1.0 - n) * 1.05 + 0.18);
float opacity = smoothstep(0.0, 0.55, density) * Puff.x;
// Lumpy sphere: the noise gradient tilts the normal so billows catch the light.
float e = 0.09;
float2 g = float2(F.Fbm((q + float2(e, 0)) * 2.3 + offset) - n, F.Fbm((q + float2(0, e)) * 2.3 + offset) - n) / e;
g = float2(g.x * cos(a) + g.y * sin(a), -g.x * sin(a) + g.y * cos(a));
float3 N = normalize(float3(p * 0.95 - g * 0.55, sqrt(saturate(1.0 - r * r)) + 0.25));
float3 L = normalize(SunView);
float wrap = saturate(dot(N, L) * 0.6 + 0.4);
// Forward scattering when the star is behind the smoke.
float through = pow(saturate(-L.z), 3.0) * (1.0 - density) * 0.7;
float3 albedo = lerp(float3(0.42, 0.38, 0.35), float3(0.93, 0.94, 0.95), Puff.w);
// Dense white smoke scatters light many times over: even its shaded side is bright.
float3 lit = albedo * ((lerp(0.24, 1.0, wrap * wrap) + through) * SunLux / 3.14159 + SkyNits * lerp(float3(0.55, 0.7, 1.0), 1.0, 0.4));
lit += float3(1.0, 0.42, 0.12) * (Puff.z * Puff.z * White * 1.6 * (0.4 + 0.6 * density));
return float4(lit, opacity);
