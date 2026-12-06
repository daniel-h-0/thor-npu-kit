package thornpu.app;

import android.opengl.GLES30;
import java.nio.Buffer;

/**
 * The demos' GPU side: small helpers and the shaders. Every picture the demos make lives in a texture in image order (texel row 0 is the
 * picture's top row), as the helper reads and writes its pictures, so a read-back needs no flip; only the shaders that draw on the screen turn
 * it over. Every pass is one triangle over its target.
 */
final class Gl {
    private Gl() {}

    static final String VERTEX = "#version 300 es\n"
            + "void main() { vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2)); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }\n";

    static final String HEAD = "#version 300 es\nprecision highp float;\nprecision highp int;\nprecision highp sampler2D;\nout vec4 color;\n";

    /** demo/scene.h's scene (selftest/frame.c's arithmetic) at time t, one fragment a pixel of a 1920x1080 target. */
    static final String SCENE = HEAD
            + "uniform float t;\n"
            + "float hash(int x, int y) { uint h = uint(x) * 374761393u + uint(y) * 668265263u; h = (h ^ (h >> 13u)) * 1274126177u;"
            + " return float((h ^ (h >> 16u)) & 0xffffu) / 65535.0; }\n"
            + "float noise(float x, float y) { float ix = floor(x), iy = floor(y); float fx = x - ix, fy = y - iy;"
            + " fx = fx * fx * (3.0 - 2.0 * fx); fy = fy * fy * (3.0 - 2.0 * fy); int X = int(ix), Y = int(iy);"
            + " float a = hash(X, Y), b = hash(X + 1, Y), c = hash(X, Y + 1), d = hash(X + 1, Y + 1);"
            + " return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy; }\n"
            + "vec3 over(vec3 c, float a, vec3 o) { return c + (o - c) * a; }\n"
            + "const float SPEED[3] = float[3](6.0, 13.0, 24.0), TOP[3] = float[3](430.0, 600.0, 800.0), TALL[3] = float[3](230.0, 190.0, 130.0),"
            + " WIDE[3] = float[3](260.0, 330.0, 420.0);\n"
            + "const vec3 COLOR[3] = vec3[3](vec3(0.36, 0.46, 0.62), vec3(0.22, 0.48, 0.3), vec3(0.44, 0.34, 0.22));\n"
            + "void main() {\n"
            + "  float fx = floor(gl_FragCoord.x), fy = floor(gl_FragCoord.y), k = fy / 620.0, v;\n"
            + "  vec3 c = vec3(0.32 + 0.5 * k, 0.55 + 0.3 * k, 0.9 - 0.1 * k);\n"
            + "  v = noise((fx + 3.0 * t) / 210.0, fy / 90.0); c = over(c, clamp((v - 0.55) * 3.0, 0.0, 1.0) * 0.8, vec3(1.0));\n"
            + "  for (int l = 0; l < 3; l++) {\n"
            + "    float fl = float(l), sx = fx + SPEED[l] * t, top = TOP[l] - TALL[l] * noise(sx / WIDE[l], 7.0 * fl + 1.0);\n"
            + "    v = 0.62 + 0.5 * noise(sx / (9.0 + 5.0 * fl), fy / (9.0 + 5.0 * fl)) + 0.25 * noise(sx / 47.0, fy / 47.0);\n"
            + "    c = over(c, clamp(fy - top + 0.5, 0.0, 1.0), COLOR[l] * v);\n"
            + "  }\n"
            + "  float bx = fx - 620.0 - 27.0 * t, by = fy - 470.0 + 11.0 * t, d = sqrt(bx * bx + by * by);\n"
            + "  bool check = ((int(floor((bx + 400.0) / 44.0)) + int(floor((by + 400.0) / 44.0))) & 1) == 1;\n"
            + "  k = 1.0 - 0.0035 * (d + 0.4 * (bx + by));\n"
            + "  c = over(c, clamp(150.5 - d, 0.0, 1.0), (check ? vec3(0.95, 0.9, 0.85) : vec3(0.85, 0.18, 0.12)) * k);\n"
            + "  float px = fx + 34.0 * t; px -= floor(px / 760.0) * 760.0;\n"
            + "  c = over(c, clamp(13.5 - abs(px - 300.0), 0.0, 1.0), vec3(0.14 + 0.006 * (px - 290.0), 0.14, 0.16));\n"
            + "  color = vec4(clamp(c, 0.0, 1.0), 1.0);\n"
            + "}\n";

    /**
     * Brightness, four pixels of src a texel of a (src width / 4) x height target: the integer formula on the 8-bit values,
     * (r * w.r + g * w.g + b * w.b + 128) >> 8, as the self-test (77, 150, 29) and the upscaler's scene (54, 183, 19) compute it.
     */
    static final String LUMA4 = HEAD
            + "uniform sampler2D src; uniform ivec3 w;\n"
            + "float y(ivec2 p) { ivec3 c = ivec3(texelFetch(src, p, 0).rgb * 255.0 + 0.5); return float((c.r * w.r + c.g * w.g + c.b * w.b + 128) >> 8) / 255.0; }\n"
            + "void main() { ivec2 p = ivec2(gl_FragCoord.xy); p.x *= 4;"
            + " color = vec4(y(p), y(p + ivec2(1, 0)), y(p + ivec2(2, 0)), y(p + ivec2(3, 0))); }\n";

    /** The network's input: the brightness (54, 183, 19) in the first channel, zeros in the other three, one texel a pixel of src. */
    static final String IN8 = HEAD
            + "uniform sampler2D src;\n"
            + "void main() { ivec3 c = ivec3(texelFetch(src, ivec2(gl_FragCoord.xy), 0).rgb * 255.0 + 0.5);"
            + " color = vec4(float((c.r * 54 + c.g * 183 + c.b * 19 + 128) >> 8) / 255.0, 0.0, 0.0, 0.0); }\n";

    /** Half the size, each pixel the rounded mean of four (demo/scene.h's scene_half): a game drawn smaller with its own antialiasing. */
    static final String HALF = HEAD
            + "uniform sampler2D src;\n"
            + "void main() { ivec2 p = ivec2(gl_FragCoord.xy) * 2;"
            + " ivec4 s = ivec4(texelFetch(src, p, 0) * 255.0 + 0.5) + ivec4(texelFetch(src, p + ivec2(1, 0), 0) * 255.0 + 0.5)"
            + " + ivec4(texelFetch(src, p + ivec2(0, 1), 0) * 255.0 + 0.5) + ivec4(texelFetch(src, p + ivec2(1, 1), 0) * 255.0 + 0.5);"
            + " color = vec4((s + 2) / 4) / 255.0; }\n";

    /** The screen's rectangle for the picture (x, y, w, h in the window's pixels, y from the bottom) to the picture's own 0..1 (top row first). */
    private static final String VIEW = "uniform vec4 view;\n"
            + "vec2 place() { vec2 q = (gl_FragCoord.xy - view.xy) / view.zw; return vec2(q.x, 1.0 - q.y); }\n"
            + "bool outside(vec2 q) { return q.x < 0.0 || q.y < 0.0 || q.x > 1.0 || q.y > 1.0; }\n";

    /** A picture on the screen; mark: a small square in the top right corner (a generated frame, when asked). */
    static final String SHOW = HEAD + VIEW
            + "uniform sampler2D img; uniform int mark;\n"
            + "void main() { vec2 q = place(); if (outside(q)) { color = vec4(0.0, 0.0, 0.0, 1.0); return; }"
            + " color = texture(img, q);"
            + " if (mark == 1 && q.x > 0.965 && q.y < 0.05) color = vec4(1.0, 0.75, 0.1, 1.0); }\n";

    /**
     * Frame generation's last step on the GPU, as LSFG's generate pass computes it at the generated frame's timestamp T (at T = 1/2 this is
     * selftest/frame.c's blend). Four candidates: each of the two motions back into the frame before (its xy, times 2T) and on into the frame
     * after (its zw, times 2(1 - T)); each weighted by exp of its weight from the third region, sampled where it lands, times 1 - T (before) or
     * T (after); their mean. The motion is in pixels of the 1920x1080 picture.
     */
    static final String GENERATE = HEAD + VIEW
            + "uniform sampler2D before, after, m0, m1, m2; uniform float T; uniform int mark;\n"
            + "void main() { vec2 q = place(); if (outside(q)) { color = vec4(0.0, 0.0, 0.0, 1.0); return; }\n"
            + "  vec4 a = texture(m0, q), b = texture(m1, q); vec2 px = vec2(1.0 / 1920.0, 1.0 / 1080.0);\n"
            + "  vec2 d[4] = vec2[4](a.xy * (2.0 * T), a.zw * (2.0 * (1.0 - T)), b.xy * (2.0 * T), b.zw * (2.0 * (1.0 - T)));\n"
            + "  vec3 sum = vec3(0.0); float wsum = 1e-8;\n"
            + "  for (int k = 0; k < 4; k++) { vec2 p = q + d[k] * px; float w = exp(texture(m2, p)[k]) * ((k & 1) == 1 ? T : 1.0 - T);"
            + " sum += w * ((k & 1) == 1 ? texture(after, p).rgb : texture(before, p).rgb); wsum += w; }\n"
            + "  color = vec4(sum / wsum, 1.0);"
            + "  if (mark == 1 && q.x > 0.965 && q.y < 0.05) color = vec4(1.0, 0.75, 0.1, 1.0); }\n";

    /**
     * The upscaler's picture, one screen pixel a picture pixel (zoom 1) or four (zoom 2), from pan (the picture pixel at the top left):
     * mode 0 the NPU's brightness with the bilinear picture's colour, 1 bilinear, 2 the picture drawn at 1920x1080, 3 split (left NPU, right
     * bilinear). The NPU's answer has the four pixels of each 2x2 block in its four channels (channel = row * 2 + column).
     */
    static final String UPSCALED = HEAD
            + "uniform vec4 view; uniform sampler2D answer, small, native; uniform int mode, zoom; uniform vec2 pan;\n"
            + "const vec3 Y = vec3(54.0, 183.0, 19.0) / 256.0;\n"
            + "vec3 neural(ivec2 p, vec3 bil) { vec4 a = texelFetch(answer, p / 2, 0); int c = (p.y & 1) * 2 + (p.x & 1); return clamp(bil + (a[c] - dot(bil, Y)), 0.0, 1.0); }\n"
            + "void main() { vec2 s = gl_FragCoord.xy - view.xy; ivec2 p = ivec2(floor(pan + vec2(s.x, view.w - s.y) / float(zoom)));\n"
            + "  if (s.x < 0.0 || s.y < 0.0 || s.x >= view.z || s.y >= view.w || p.x < 0 || p.y < 0 || p.x >= 1920 || p.y >= 1080) { color = vec4(0.07, 0.075, 0.09, 1.0); return; }\n"
            + "  vec3 bil = texture(small, (vec2(p) + 0.5) / vec2(1920.0, 1080.0)).rgb;\n"
            + "  int m = mode; if (m == 3) { if (abs(s.x - view.z * 0.5) < 1.0) { color = vec4(1.0); return; } m = s.x < view.z * 0.5 ? 0 : 1; }\n"
            + "  color = vec4(m == 0 ? neural(p, bil) : m == 1 ? bil : texelFetch(native, p, 0).rgb, 1.0); }\n";

    static int program(String fragment) {
        int p = GLES30.glCreateProgram();
        GLES30.glAttachShader(p, shader(GLES30.GL_VERTEX_SHADER, VERTEX));
        GLES30.glAttachShader(p, shader(GLES30.GL_FRAGMENT_SHADER, fragment));
        GLES30.glLinkProgram(p);
        int[] ok = new int[1];
        GLES30.glGetProgramiv(p, GLES30.GL_LINK_STATUS, ok, 0);
        if (ok[0] == 0) {
            throw new IllegalStateException("a demo shader did not link: " + GLES30.glGetProgramInfoLog(p));
        }
        return p;
    }

    private static int shader(int type, String source) {
        int s = GLES30.glCreateShader(type);
        GLES30.glShaderSource(s, source);
        GLES30.glCompileShader(s);
        int[] ok = new int[1];
        GLES30.glGetShaderiv(s, GLES30.GL_COMPILE_STATUS, ok, 0);
        if (ok[0] == 0) {
            throw new IllegalStateException("a demo shader did not compile: " + GLES30.glGetShaderInfoLog(s));
        }
        return s;
    }

    /** A texture: RGBA8 (filter: linear or nearest) or RGBA16F (linear), edges held. */
    static int texture(int w, int h, boolean half, boolean linear) {
        int[] t = new int[1];
        GLES30.glGenTextures(1, t, 0);
        GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, t[0]);
        GLES30.glTexStorage2D(GLES30.GL_TEXTURE_2D, 1, half ? GLES30.GL_RGBA16F : GLES30.GL_RGBA8, w, h);
        int f = linear ? GLES30.GL_LINEAR : GLES30.GL_NEAREST;
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MIN_FILTER, f);
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_MAG_FILTER, f);
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_S, GLES30.GL_CLAMP_TO_EDGE);
        GLES30.glTexParameteri(GLES30.GL_TEXTURE_2D, GLES30.GL_TEXTURE_WRAP_T, GLES30.GL_CLAMP_TO_EDGE);
        return t[0];
    }

    /** A framebuffer drawing into the texture. */
    static int target(int texture) {
        int[] f = new int[1];
        GLES30.glGenFramebuffers(1, f, 0);
        GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, f[0]);
        GLES30.glFramebufferTexture2D(GLES30.GL_FRAMEBUFFER, GLES30.GL_COLOR_ATTACHMENT0, GLES30.GL_TEXTURE_2D, texture, 0);
        if (GLES30.glCheckFramebufferStatus(GLES30.GL_FRAMEBUFFER) != GLES30.GL_FRAMEBUFFER_COMPLETE) {
            throw new IllegalStateException("a demo framebuffer is incomplete");
        }
        GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, 0);
        return f[0];
    }

    /** One pass of program p into framebuffer fb (0: the screen) of w x h. */
    static void pass(int p, int fb, int w, int h) {
        GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fb);
        GLES30.glViewport(0, 0, w, h);
        GLES30.glUseProgram(p);
        GLES30.glDrawArrays(GLES30.GL_TRIANGLES, 0, 3);
    }

    static void sampler(int p, String name, int unit, int texture) {
        GLES30.glActiveTexture(GLES30.GL_TEXTURE0 + unit);
        GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, texture);
        GLES30.glUseProgram(p);
        GLES30.glUniform1i(GLES30.glGetUniformLocation(p, name), unit);
    }

    /** Reads framebuffer fb (w x h, RGBA8) into the buffer at its position. */
    static void read(int fb, int w, int h, Buffer into) {
        GLES30.glBindFramebuffer(GLES30.GL_FRAMEBUFFER, fb);
        GLES30.glPixelStorei(GLES30.GL_PACK_ALIGNMENT, 4);
        GLES30.glReadPixels(0, 0, w, h, GLES30.GL_RGBA, GLES30.GL_UNSIGNED_BYTE, into);
    }

    /** Uploads w x h texels (RGBA16F from half floats, or RGBA8) from the buffer at its position. */
    static void upload(int texture, int w, int h, boolean half, Buffer from) {
        GLES30.glBindTexture(GLES30.GL_TEXTURE_2D, texture);
        GLES30.glPixelStorei(GLES30.GL_UNPACK_ALIGNMENT, 4);
        GLES30.glTexSubImage2D(GLES30.GL_TEXTURE_2D, 0, 0, 0, w, h, GLES30.GL_RGBA, half ? GLES30.GL_HALF_FLOAT : GLES30.GL_UNSIGNED_BYTE, from);
    }
}
