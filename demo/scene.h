// SPDX-License-Identifier: GPL-3.0-or-later
// The demo's picture: the self-test's moving scene (selftest/frame.c, the same arithmetic), drawn at 1920x1080, and what the upscaler gets
// from it: the same picture at 960x540 (each pixel the mean of four, as a game drawn smaller with its own antialiasing) and its brightness.
// The app draws this scene on the GPU (SceneShader.java); this copy gives the command-line check a picture and a known 1080p truth.
#pragma once
#include <math.h>
#include <stdint.h>
#include <string.h>

enum { SCENE_W = 1920, SCENE_H = 1080 };

static float scene_hash(int x, int y) { uint32_t h = (uint32_t)x * 374761393u + (uint32_t)y * 668265263u; h = (h ^ (h >> 13)) * 1274126177u; return (float)((h ^ (h >> 16)) & 0xffff) / 65535.f; }
static float scene_noise(float x, float y)
{
    int ix = (int)floorf(x), iy = (int)floorf(y);
    float fx = x - (float)ix, fy = y - (float)iy;
    fx = fx * fx * (3.f - 2.f * fx); fy = fy * fy * (3.f - 2.f * fy);
    float a = scene_hash(ix, iy), b = scene_hash(ix + 1, iy), c = scene_hash(ix, iy + 1), d = scene_hash(ix + 1, iy + 1);
    return a + (b - a) * fx + (c - a) * fy + (a - b - c + d) * fx * fy;
}
static float scene_clamp01(float v) { return v < 0.f ? 0.f : v > 1.f ? 1.f : v; }
static void scene_over(float *rgb, float a, float r, float g, float b) { rgb[0] += (r - rgb[0]) * a; rgb[1] += (g - rgb[1]) * a; rgb[2] += (b - rgb[2]) * a; }
// RGB, 3 bytes a pixel, 1920x1080, at time t (game frames)
static void scene_draw(uint8_t *p, float t)
{
    for (int y = 0; y < SCENE_H; y++)
        for (int x = 0; x < SCENE_W; x++, p += 3) {
            float fx = (float)x, fy = (float)y, c[3], k, v;
            k = fy / 620.f; c[0] = .32f + .5f * k; c[1] = .55f + .3f * k; c[2] = .9f - .1f * k;
            v = scene_noise((fx + 3.f * t) / 210.f, fy / 90.f); scene_over(c, scene_clamp01((v - .55f) * 3.f) * .8f, 1.f, 1.f, 1.f);
            for (int l = 0; l < 3; l++) {
                static const float SPEED[3] = {6.f, 13.f, 24.f}, TOP[3] = {430.f, 600.f, 800.f}, TALL[3] = {230.f, 190.f, 130.f}, WIDE[3] = {260.f, 330.f, 420.f};
                static const float COLOR[3][3] = {{.36f, .46f, .62f}, {.22f, .48f, .3f}, {.44f, .34f, .22f}};
                float sx = fx + SPEED[l] * t, top = TOP[l] - TALL[l] * scene_noise(sx / WIDE[l], 7.f * (float)l + 1.f);
                v = .62f + .5f * scene_noise(sx / (9.f + 5.f * (float)l), fy / (9.f + 5.f * (float)l)) + .25f * scene_noise(sx / 47.f, fy / 47.f);
                scene_over(c, scene_clamp01(fy - top + .5f), COLOR[l][0] * v, COLOR[l][1] * v, COLOR[l][2] * v);
            }
            float bx = fx - 620.f - 27.f * t, by = fy - 470.f + 11.f * t, d = sqrtf(bx * bx + by * by);
            int check = ((int)floorf((bx + 400.f) / 44.f) + (int)floorf((by + 400.f) / 44.f)) & 1;
            k = 1.f - .0035f * (d + .4f * (bx + by));
            scene_over(c, scene_clamp01(150.5f - d), (check ? .95f : .85f) * k, (check ? .9f : .18f) * k, (check ? .85f : .12f) * k);
            float px = fx + 34.f * t; px -= floorf(px / 760.f) * 760.f;
            scene_over(c, scene_clamp01(13.5f - fabsf(px - 300.f)), .14f + .006f * (px - 290.f), .14f, .16f);
            for (int i = 0; i < 3; i++) p[i] = (uint8_t)(scene_clamp01(c[i]) * 255.f + .5f);
        }
}
// Brightness (BT.709 weights, 8 bits), the same in SceneShader.java
static inline uint8_t scene_luma(const uint8_t *rgb) { return (uint8_t)((rgb[0] * 54 + rgb[1] * 183 + rgb[2] * 19 + 128) >> 8); }
// 1920x1080 RGB -> 960x540 RGB, each pixel the rounded mean of four
static void scene_half(const uint8_t *big, uint8_t *small)
{
    for (int y = 0; y < SCENE_H / 2; y++)
        for (int x = 0; x < SCENE_W / 2; x++)
            for (int i = 0; i < 3; i++) {
                const uint8_t *q = big + 3 * ((size_t)2 * y * SCENE_W + 2 * x) + i;
                small[3 * ((size_t)y * (SCENE_W / 2) + x) + i] = (uint8_t)((q[0] + q[3] + q[3 * SCENE_W] + q[3 * SCENE_W + 3] + 2) >> 2);
            }
}
