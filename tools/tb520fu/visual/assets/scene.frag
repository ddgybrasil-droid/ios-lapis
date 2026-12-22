#version 300 es
precision highp float;
in vec2 uv;
out vec4 color;
uniform float seconds;
uniform float aspect;

// Thin diagonals, moving silhouettes and a smooth sky expose aliasing and halos.
void main() {
    vec2 p = (uv - vec2(0.5, 0.4)) * vec2(aspect, 1.);
    float t = seconds * 0.18;
    float r = length(p - vec2(0.16, 0.23));
    vec3 sky = mix(vec3(0.99, 0.47, 0.34), vec3(0.075, 0.06, 0.22),
                   smoothstep(0., 0.61, p.y));
    sky += vec3(0.31, 0.11, 0.025) * exp(-6. * r);
    if (r < 0.139) sky = vec3(1., 0.91, 0.65);
    for (int i = 0; i < 4; i++) {
        float layer = float(i);
        float x = p.x * 6. + t * (layer + 1.) + layer * 12.;
        float ridge = 0.20 - layer * 0.052 + 0.064 * sin(x)
                    + 0.026 * sin(2.9*x) + 0.009 * sin(11.*x) + 0.004 * sin(27.*x);
        if (p.y < ridge) sky = mix(vec3(0.65,0.29,0.42), vec3(0.06,0.08,0.19), layer/3.);
    }
    vec2 q = vec2(p.x + 0.03 * sin(t), 0.55) / (0.032 - min(p.y, 0.));
    q.y += seconds * 0.9;
    vec2 footprint = max(fwidth(q), vec2(0.001));
    if (p.y < 0.) {
        vec2 distanceToLine = abs(fract(q) - 0.5) / footprint;
        float grid = 1. - smoothstep(0.1, 1.2, min(distanceToLine.x, distanceToLine.y));
        sky = vec3(0.025,0.045,0.12) + vec3(0.17,0.66,0.85) * grid * smoothstep(0.,0.22,-p.y);
    }
    color = vec4(sky, 1.);
}
