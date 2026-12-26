// Catalogue stars (AAstroStarSkyActor), evaluated per vertex: each star is a quad whose four vertices
// all sit at the star's real position in parsecs. From the observer's position and velocity this
// gives what they see - parallax, aberration (stars crowd forward), Doppler shift - and places the quad on a far
// sphere at a constant pixel size. Same formulas as AstroCore Relativity.cpp.
// Returns float3: Mode 0 = world position offset, Mode 1 = (brightness, apparent temperature, pixel half-size).
// See CLAUDE.md "Interstellar".
//
// Inputs:
//   StarPc       float3  local position: parsecs, J2000 ecliptic, heliocentric (1 unit = 1 pc)
//   CamRelPos    float3  this vertex's camera-relative world position before offset
//   Corner       float2  -1..1
//   Props        float2  absolute magnitude V, temperature / 1000 K
//   ObserverPc   float3
//   EclX / EclY / EclZ  float3  ecliptic axes in engine world space
//   Beta         float3  observer velocity / c, ecliptic axes
//   LimitMag     float   faintest visible magnitude (goes deeper through the telescope)
//   PixelAngle   float   radians per pixel
//   HidePc       float3  position of the star we're at (drawn as a body); HideRadius pc, 0 = none
//   HideRadius   float
//   Mode         float
const float Far = 3.0e12; // cm: beyond every scaled-space body
float3 rel = StarPc - ObserverPc;
float dist = max(length(rel), 1e-7);
float3 u = rel / dist;
if (HideRadius > 0.0 && distance(StarPc, HidePc) < HideRadius)
{
    return Mode < 0.5 ? -CamRelPos : float3(0, 0, 0);
}
float T = max(Props.y * 1000.0, 1000.0);
float shift = 0.0, seenT = T;
float b = length(Beta);
if (b > 1e-5)
{
    float3 n = Beta / b;
    float c0 = dot(u, n);
    float D = (1.0 + b * c0) / sqrt(max(1.0 - b * b, 1e-7));
    float c1 = clamp((c0 + b) / (1.0 + b * c0), -1.0, 1.0);
    float3 perp = u - n * c0;
    float pl = length(perp);
    u = pl > 1e-6 ? n * c1 + perp * (sqrt(1.0 - c1 * c1) / pl) : u;
    seenT = T * D;
    // V-band Planck ratio at the shifted temperature; the solid angle shrinks by D^2.
    float x0 = 26160.0 / T, x1 = 26160.0 / max(seenT, 50.0);
    float lnRatio = (x0 + log(1.0 - exp(-x0))) - (x1 + log(max(1.0 - exp(-x1), 1e-6))) - 2.0 * log(D);
    shift = -1.0857 * lnRatio;
}
float mag = Props.x + 2.17147 * log(dist * 0.1) + shift;
float above = LimitMag - mag; // magnitudes brighter than the limit
if (above < 0.0)
{
    return Mode < 0.5 ? -CamRelPos : float3(0, 0, 0);
}
// Compressed response (the eye's, roughly): each magnitude is ~1.6x on screen, not 2.5x, and the
// brightest stars also grow a little.
float brightness = min(0.10 * pow(10.0, 0.20 * above) * saturate(above * 2.0), 8.0);
float halfPx = clamp(2.2 + 0.45 * above, 2.2, 9.0);
if (Mode > 0.5)
{
    return float3(brightness, seenT, halfPx);
}
float3 dir = EclX * u.x + EclY * u.y + EclZ * u.z;
float3 right = ResolvedView.ViewRight, up = ResolvedView.ViewUp;
return (dir + (right * Corner.x + up * Corner.y) * (halfPx * PixelAngle)) * Far - CamRelPos;
