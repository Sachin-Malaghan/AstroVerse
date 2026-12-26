// Pixel colour of a catalogue star (see StarPoint.hlsl): a small Gaussian with a faint skirt, in the
// colour of a black body at its apparent (Doppler-shifted) temperature. Returns cd/m^2.
//
// Inputs:
//   Corner   float2  -1..1 across the quad
//   Star     float3  brightness (x white), temperature K, pixel half-size
//   White    float   luminance of display white at the current exposure
//   ScreenUV float2  viewport UV;  Depth float  scene depth
//   Saturation float  colour strength: 1 = black body as is; >1 as long exposures show it
// This pass runs after temporal AA and has no depth test of its own: anything drawn hides the star
// (reverse Z: nothing drawn = 0). Depth itself is only wired in so the material binds scene depth.
if (LookupDeviceZ(ViewportUVToBufferUV(ScreenUV)) > 0.0 && Depth > 0.0)
{
    return float3(0, 0, 0);
}
float px = length(Corner) * Star.z;
float edge = saturate(1.0 - dot(Corner, Corner));
float sigma = 0.36 + 0.17 * Star.z; // bright stars are a little bigger, as eyes and lenses show them
float core = exp(-px * px / (2.0 * sigma * sigma));
float skirt = exp(-px * 0.9) * 0.08;
float t = clamp(Star.y, 800.0, 40000.0) / 100.0;
// Black-body colour (Tanner Helland's fit), then linearised.
float3 c;
c.r = t <= 66.0 ? 1.0 : saturate(1.2929 * pow(t - 60.0, -0.1332));
c.g = t <= 66.0 ? saturate(0.39008 * log(t) - 0.63184) : saturate(1.1299 * pow(t - 60.0, -0.0755));
c.b = t >= 66.0 ? 1.0 : t <= 19.0 ? 0.0 : saturate(0.54321 * log(t - 10.0) - 1.19625);
c = pow(c, 2.2);
float l = dot(c, float3(0.2126, 0.7152, 0.0722));
c = max(lerp(l.xxx, c, Saturation), 0.0) / max(l, 1e-3);
return c * (core + skirt) * edge * Star.x * White;
