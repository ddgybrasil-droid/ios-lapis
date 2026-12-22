#version 300 es
precision highp float;
uniform highp sampler2D source;
uniform int mode;
in vec2 uv;
out vec4 color;

// Catmull-Rom weights for taps -1, 0, 1, 2.
vec4 weights(float f) {
    float f2 = f*f, f3 = f2*f;
    return vec4(-0.5*f + f2 - 0.5*f3, 1. - 2.5*f2 + 1.5*f3,
                0.5*f + 2.*f2 - 1.5*f3, 0.5*(f3 - f2));
}

void main() {
    if (mode == 0 || (mode == 2 && uv.x < 0.5)) {
        color = textureLod(source, uv, 0.);
        return;
    }
    ivec2 size = textureSize(source, 0);
    vec2 pos = uv * vec2(size) - 0.5;
    ivec2 base = ivec2(floor(pos));
    vec4 wx = weights(fract(pos.x)), wy = weights(fract(pos.y));
    vec3 sum = vec3(0.), lo = vec3(1.), hi = vec3(0.);
    for (int y = 0; y < 4; y++) {
        for (int x = 0; x < 4; x++) {
            ivec2 ij = clamp(base + ivec2(x,y) - 1, ivec2(0), size - 1);
            vec3 tap = texelFetch(source, ij, 0).rgb;
            sum += tap * wx[x] * wy[y];
            if (x >= 1 && x <= 2 && y >= 1 && y <= 2) {
                lo = min(lo, tap);
                hi = max(hi, tap);
            }
        }
    }
    // Limit ringing at high-contrast edges to the central neighbourhood.
    color = vec4(clamp(sum, lo, hi), 1.);
}
