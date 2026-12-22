// Run with Node + Playwright. Use the same GLSL ES sources as the APK.
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");
const source = name => fs.readFileSync(path.join(__dirname, "assets", name), "utf8");

async function test() {
    const browser = await chromium.launch({
        channel: process.env.CHROMIUM_CHANNEL || undefined,
        args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"]
    });
    try {
        const page = await browser.newPage();
        console.log(await page.evaluate(([vertex, scene, scale]) => {
            const canvas = document.createElement("canvas");
            canvas.width = 320;
            canvas.height = 200;
            const gl = canvas.getContext("webgl2", {antialias: false});
            if (!gl) throw Error("WebGL 2 unavailable");
            function program(fragment) {
                const id = gl.createProgram();
                for (const [type, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
                    const shader = gl.createShader(type);
                    gl.shaderSource(shader, text);
                    gl.compileShader(shader);
                    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
                    gl.attachShader(id, shader);
                }
                gl.linkProgram(id);
                if (!gl.getProgramParameter(id, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(id));
                return id;
            }
            const draw = program(scene), filter = program(scale);
            const texture = gl.createTexture(), fb = gl.createFramebuffer();
            gl.bindTexture(gl.TEXTURE_2D, texture);
            gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
            for (const axis of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
                gl.texParameteri(gl.TEXTURE_2D, axis, gl.CLAMP_TO_EDGE);
            gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
            gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
            const results = [];
            for (const percent of [50, 65, 78, 100]) {
                const w = Math.floor(3.2 * percent), h = 2 * percent;
                gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
                gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
                gl.viewport(0, 0, w, h);
                gl.useProgram(draw);
                gl.uniform1f(gl.getUniformLocation(draw, "aspect"), 1.6);
                gl.drawArrays(gl.TRIANGLES, 0, 3);
                gl.bindFramebuffer(gl.FRAMEBUFFER, null);
                gl.viewport(0, 0, 320, 200);
                gl.useProgram(filter);
                const [linear, lapis, split] = [0, 1, 2].map(mode => {
                    const pixels = new Uint8Array(320 * 200 * 4);
                    gl.uniform1i(gl.getUniformLocation(filter, "mode"), mode);
                    gl.drawArrays(gl.TRIANGLES, 0, 3);
                    gl.readPixels(0, 0, 320, 200, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
                    if (gl.getError() !== gl.NO_ERROR) throw Error("GL error");
                    return pixels;
                });
                let changed = 0;
                for (let i = 0; i < split.length; i++) {
                    const expected = i % 1280 < 640 ? linear[i] : lapis[i];
                    if (Math.abs(split[i] - expected) > 1) throw Error("split mismatch");
                    if (Math.abs(linear[i] - lapis[i]) > 1) changed++;
                }
                if (percent === 100 ? changed !== 0 : changed < 100) throw Error(`unexpected difference ${changed}`);
                results.push({percent, changed});
            }
            return results;
        }, ["screen.vert", "scene.frag", "scale.frag"].map(source)));
    } finally {
        await browser.close();
    }
}
test().catch(error => { console.error(error); process.exitCode = 1; });
