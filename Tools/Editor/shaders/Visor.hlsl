// Helmet glass / gold visor: mirrors an analytic world - ground below the horizon, sky above, the Sun's disc.
// N, V world space; Up away from the ground; Ground, Sky radiance; Gold 1 = sun visor, 0 = clear bubble.
float3 n = normalize(N);
float3 R = reflect(-V, n);
float nv = saturate(abs(dot(n, V)));
float up = dot(R, normalize(Up.xyz));
float ground = smoothstep(0.03, -0.03, up);
float haze = exp(-abs(up) * 9.0);
float3 env = lerp(Sky.rgb * (0.45 + 0.75 * haze), Ground.rgb * (0.65 + 0.45 * saturate(-up)), ground);
float s = saturate(dot(R, normalize(Sun.xyz)));
float glint = (pow(s, 9000.0) * 30.0 + pow(s, 500.0) * 0.6 + pow(s, 30.0) * 0.05) * SunGlint;
float f = 0.04 + 0.96 * pow(1.0 - nv, 5.0);
float3 metal = lerp(float3(1.0, 0.62, 0.20), float3(1, 0.93, 0.8), pow(1.0 - nv, 4.0));
float3 clear = env * f + glint * 0.5;
return float4(lerp(clear, (env + glint) * metal * 0.85 + SunGlint * 0.004 * metal, Gold), saturate(f * 0.8 + 0.03));
