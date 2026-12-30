// SPDX-License-Identifier: GPL-2.0-or-later

#version 450

layout(location = 0) in vec2 uv;

layout(binding = 0) uniform sampler2D colorTex;
layout(binding = 1) uniform sampler2D depthTex;
layout(binding = 2) uniform sampler2D hudlessTex;

layout(location = 0) out vec4 outLeft;
layout(location = 1) out vec4 outRight;

layout(push_constant) uniform StereoParams {
    float depth_strength;
    float convergence;
    float depth_to_z_x;
    float depth_to_z_y;
    uint flags; // bit 0: has_metric_depth_to_z, bit 1: has_hudless
    uint pad0;
    uint pad1;
    uint pad2;
} sp;

float LinearizeDepthFast(float depth, bool has_metric) {
    if (isnan(depth) || isinf(depth)) {
        return 250.0;
    }
    if (has_metric) {
        const float denom = depth - sp.depth_to_z_x;
        if (abs(denom) < 1e-5) {
            return 250.0;
        }
        return clamp(abs(sp.depth_to_z_y / denom), 0.15, 250.0);
    }
    // Uncharted uses standard [0, 1] depth (0.0 = near plane, 1.0 = sky/far plane).
    return clamp(0.25 / max(1.0 - depth, 0.001), 0.15, 250.0);
}

float ComputeDisparityFast(float view_z, float strength, float conv, float max_near) {
    const float z = clamp(view_z, 0.15, 250.0);
    return clamp(strength * (1.0 - conv / z), -max_near, strength);
}

// Smooth floating-stereo-window taper at left/right screen edges: keeps proj_x strictly monotonic
// (d(proj_x)/d(sx) >= 0.25 > 0) with proj_x(0) = 0 and proj_x(1) = 1 so screen borders never
// suffer black bars, 1D clamped edge streaks, or bezel window violations, while leaving the
// central >90% of the view at 100% full stereo disparity.
float BorderWeightFast(float sx, float margin) {
    return smoothstep(0.0, margin, sx) * smoothstep(0.0, margin, 1.0 - sx);
}

float SampleDepthZ(float sx, bool has_metric) {
    return LinearizeDepthFast(texture(depthTex, vec2(clamp(sx, 0.0, 1.0), uv.y)).r, has_metric);
}

struct EyeSearch {
    bool has_hit;
    float best_hit_z;
    float best_hit_sx;
    bool has_bg;
    float bg_z;
    float bg_dist;
    float bg_sx;
};

void StepEye(inout EyeSearch eye, float eye_sign,
             float prev_sx, float prev_z, float prev_proj,
             float curr_sx, float curr_z, float curr_proj,
             float step_sx, float inv_tex_width,
             float strength, float conv, float max_near, float margin, bool has_metric,
             bool continuous, float z_min_pair) {
    const float d0 = prev_proj - uv.x;
    const float d1 = curr_proj - uv.x;

    // 1. Continuous surface segment crossing uv.x (smooth interpolation, zero stair-stepping).
    if (continuous && ((d0 <= 0.0 && d1 >= 0.0) || (d0 >= 0.0 && d1 <= 0.0))) {
        const float denom = d1 - d0;
        const float alpha = abs(denom) > 1e-6 ? clamp(-d0 / denom, 0.0, 1.0) : 0.5;
        const float hit_sx = mix(prev_sx, curr_sx, alpha);
        const float hit_z = mix(prev_z, curr_z, alpha);
        // Verify the interpolated point isn't stepping across a thin sub-step silhouette.
        const float verify_z = SampleDepthZ(hit_sx, has_metric);
        const float verify_disp =
            ComputeDisparityFast(verify_z, strength, conv, max_near) * BorderWeightFast(hit_sx, margin);
        const float verify_proj = hit_sx + eye_sign * verify_disp;
        if (abs(verify_proj - uv.x) <= max(step_sx * 0.9, inv_tex_width * 1.25)) {
            // One Newton/fixed-point step on the verified continuous depth for sub-pixel accuracy.
            const float refined_sx = clamp(uv.x - eye_sign * verify_disp, 0.0, 1.0);
            const float final_z = SampleDepthZ(refined_sx, has_metric);
            const float final_proj =
                refined_sx + eye_sign * ComputeDisparityFast(final_z, strength, conv, max_near) *
                                 BorderWeightFast(refined_sx, margin);
            const bool pick_refined = abs(final_proj - uv.x) <= abs(verify_proj - uv.x);
            const float chosen_z = pick_refined ? final_z : verify_z;
            const float chosen_s = pick_refined ? refined_sx : hit_sx;
            if (chosen_z < eye.best_hit_z) {
                eye.has_hit = true;
                eye.best_hit_z = chosen_z;
                eye.best_hit_sx = chosen_s;
            }
        } else if (hit_z < eye.best_hit_z) {
            eye.has_hit = true;
            eye.best_hit_z = hit_z;
            eye.best_hit_sx = hit_sx;
        }
    } else if (!continuous) {
        // Silhouette discontinuity between prev and curr: project the foreground depth back
        // to its exact sub-pixel source coordinate and verify it still lies on the foreground
        // surface. This preserves thin wires/cables/antennas continuously without dotted breaks.
        const bool prev_is_fg = prev_z < curr_z;
        const float fg_sx = prev_is_fg ? prev_sx : curr_sx;
        const float fg_z = prev_is_fg ? prev_z : curr_z;
        const float fg_err = prev_is_fg ? abs(d0) : abs(d1);
        if (fg_err <= max(step_sx * 1.1, inv_tex_width * 1.5) && fg_z < eye.best_hit_z) {
            const float fg_cand =
                clamp(uv.x - eye_sign * ComputeDisparityFast(fg_z, strength, conv, max_near) *
                                 BorderWeightFast(fg_sx, margin),
                      0.0, 1.0);
            const float fg_verify_z = SampleDepthZ(fg_cand, has_metric);
            if (abs(fg_verify_z - fg_z) <= 0.14 * min(fg_verify_z, fg_z)) {
                const float fg_verify_proj =
                    fg_cand + eye_sign * ComputeDisparityFast(fg_verify_z, strength, conv, max_near) *
                                  BorderWeightFast(fg_cand, margin);
                if (abs(fg_verify_proj - uv.x) <= max(step_sx * 0.75, inv_tex_width * 1.25) &&
                    fg_verify_z < eye.best_hit_z) {
                    eye.has_hit = true;
                    eye.best_hit_z = fg_verify_z;
                    eye.best_hit_sx = fg_cand;
                }
            }
        }
    }

    // Record background-side candidate (samples outside foreground occluders).
    const float bg_err = abs(d1);
    if (!eye.has_bg || (curr_z > eye.bg_z * 1.15) ||
        (curr_z >= eye.bg_z * 0.88 && bg_err < eye.bg_dist)) {
        eye.has_bg = true;
        eye.bg_z = max(eye.bg_z * 0.9, curr_z);
        eye.bg_dist = bg_err;
        eye.bg_sx = curr_sx;
    }
}

float ResolveEyeSourceX(EyeSearch eye, float eye_sign, float farthest_z, float farthest_sx,
                        float inv_tex_width, float strength, float conv, float max_near,
                        float margin, bool has_metric) {
    if (eye.has_hit) {
        return eye.best_hit_sx;
    }
    // True disocclusion gap behind a foreground edge (e.g. next to Drake's hands/shoulders):
    // project smoothly onto the background plane at bg_z, and if that coordinate is still
    // occluded by the foreground object, step cleanly just past the silhouette into the
    // safe background (nudged 2 texels away from the foreground to prevent color bleed).
    const float ref_bg_z = eye.has_bg ? eye.bg_z : farthest_z;
    const float ref_bg_sx = eye.has_bg ? eye.bg_sx : farthest_sx;
    const float smooth_bg_sx =
        clamp(uv.x - eye_sign * ComputeDisparityFast(ref_bg_z, strength, conv, max_near) *
                         BorderWeightFast(uv.x, margin),
              0.0, 1.0);
    const float smooth_z = SampleDepthZ(smooth_bg_sx, has_metric);
    if (smooth_z >= ref_bg_z * 0.82) {
        return smooth_bg_sx;
    }
    // Binary-search the exact silhouette boundary between occluded foreground
    // (smooth_bg_sx) and safe background (ref_bg_sx), then step 2 texels into the
    // background so bilinear color sampling never pulls foreground skin/jacket pixels
    // and never quantizes to the coarse search stride.
    float fg_s = smooth_bg_sx;
    float bg_s = ref_bg_sx;
    const float bg_thresh = ref_bg_z * 0.85;
    for (int b = 0; b < 4; ++b) {
        const float mid_s = 0.5 * (fg_s + bg_s);
        if (SampleDepthZ(mid_s, has_metric) >= bg_thresh) {
            bg_s = mid_s;
        } else {
            fg_s = mid_s;
        }
    }
    const float nudge_dir = (bg_s >= fg_s) ? 1.0 : -1.0;
    // Step 3.5 texels past the silhouette to clear FXAA/FSR/bloom edge bleed, plus a gentle
    // gap-proportional offset into verified background so wide disocclusions show natural
    // background texture instead of a flat 1D horizontal pixel stretch.
    const float gap_span = abs(bg_s - smooth_bg_sx);
    const float fill_sx =
        clamp(bg_s + nudge_dir * (3.5 * inv_tex_width + 0.35 * gap_span), 0.0, 1.0);
    if (SampleDepthZ(fill_sx, has_metric) >= bg_thresh) {
        return fill_sx;
    }
    const float nudged_sx = clamp(bg_s + nudge_dir * 3.5 * inv_tex_width, 0.0, 1.0);
    return (SampleDepthZ(nudged_sx, has_metric) >= bg_thresh) ? nudged_sx : bg_s;
}

void main() {
    if (isnan(sp.depth_strength) || isinf(sp.depth_strength) || sp.depth_strength <= 1e-5) {
        const vec4 c = texture(colorTex, uv);
        outLeft = c;
        outRight = c;
        return;
    }

    const bool has_hudless = (sp.flags & 2u) != 0u;
    vec4 final_c = vec4(0.0);
    float hud_mask = 0.0;
    if (has_hudless) {
        final_c = texture(colorTex, uv);
        const vec4 hudless_c = texture(hudlessTex, uv);
        const float diff = max(max(abs(final_c.r - hudless_c.r),
                                   abs(final_c.g - hudless_c.g)),
                               abs(final_c.b - hudless_c.b));
        // Reject tiny 8-bit quantization / dither / sub-pixel post-FX noise while keeping
        // subtitles, crosshairs, prompts, and menus opaque at screen plane (0 disparity).
        hud_mask = smoothstep(0.015, 0.055, diff);
        if (hud_mask >= 0.999) {
            outLeft = final_c;
            outRight = final_c;
            return;
        }
    }

    const float strength = clamp(sp.depth_strength, 0.0, 0.05);
    const float conv = (isnan(sp.convergence) || isinf(sp.convergence))
                           ? 3.5
                           : clamp(sp.convergence, 0.5, 12.0);
    const float max_near = strength * 1.35;
    const float max_far = strength;
    const float margin = max(max_near * 2.0, 1e-4);
    const bool has_metric = (sp.flags & 1u) != 0u &&
                            !isnan(sp.depth_to_z_x) && !isinf(sp.depth_to_z_x) &&
                            !isnan(sp.depth_to_z_y) && !isinf(sp.depth_to_z_y) &&
                            abs(sp.depth_to_z_y) > 1e-6;
    const ivec2 depth_dims = textureSize(depthTex, 0);
    const float inv_tex_width = 1.0 / float(max(depth_dims.x, 1));

    // Unified single-pass dual-eye epipolar scan: both left and right eyes share the same
    // source depth fetches, linearization, disparity, and border taper (~2x fewer texture taps),
    // while each eye strictly restricts hit/background tracking to its own disparity window.
    const float sx_start = clamp(uv.x - max_near, 0.0, 1.0);
    const float sx_end = clamp(uv.x + max_near, 0.0, 1.0);
    const float l_max_sx = clamp(uv.x + max_far, 0.0, 1.0);
    const float r_min_sx = clamp(uv.x - max_far, 0.0, 1.0);
    const int kSteps = 36;
    const float step_sx = (sx_end - sx_start) / float(kSteps);

    EyeSearch eye_l = EyeSearch(false, 1e9, uv.x, false, 0.0, 1e9, uv.x);
    EyeSearch eye_r = EyeSearch(false, 1e9, uv.x, false, 0.0, 1e9, uv.x);

    float prev_sx = sx_start;
    float prev_z = SampleDepthZ(prev_sx, has_metric);
    float prev_disp =
        ComputeDisparityFast(prev_z, strength, conv, max_near) * BorderWeightFast(prev_sx, margin);
    float prev_proj_l = prev_sx - prev_disp;
    float prev_proj_r = prev_sx + prev_disp;
    float farthest_z_l = prev_z;
    float farthest_sx_l = prev_sx;
    float farthest_z_r = -1.0;
    float farthest_sx_r = uv.x;
    if (prev_sx >= r_min_sx - step_sx) {
        farthest_z_r = prev_z;
        farthest_sx_r = prev_sx;
    }

    for (int i = 1; i <= kSteps; ++i) {
        const float curr_sx = (i == kSteps) ? sx_end : (sx_start + step_sx * float(i));
        const float curr_z = SampleDepthZ(curr_sx, has_metric);
        const float curr_disp =
            ComputeDisparityFast(curr_z, strength, conv, max_near) * BorderWeightFast(curr_sx, margin);
        const float curr_proj_l = curr_sx - curr_disp;
        const float curr_proj_r = curr_sx + curr_disp;

        const float z_min_pair = min(prev_z, curr_z);
        const bool continuous = abs(prev_z - curr_z) <= 0.14 * z_min_pair;

        if (prev_sx <= l_max_sx + step_sx) {
            if (curr_z > farthest_z_l) {
                farthest_z_l = curr_z;
                farthest_sx_l = curr_sx;
            }
            StepEye(eye_l, -1.0, prev_sx, prev_z, prev_proj_l, curr_sx, curr_z, curr_proj_l,
                    step_sx, inv_tex_width, strength, conv, max_near, margin, has_metric,
                    continuous, z_min_pair);
        }
        if (curr_sx >= r_min_sx - step_sx) {
            if (curr_z > farthest_z_r) {
                farthest_z_r = curr_z;
                farthest_sx_r = curr_sx;
            }
            StepEye(eye_r, 1.0, prev_sx, prev_z, prev_proj_r, curr_sx, curr_z, curr_proj_r,
                    step_sx, inv_tex_width, strength, conv, max_near, margin, has_metric,
                    continuous, z_min_pair);
        }

        prev_sx = curr_sx;
        prev_z = curr_z;
        prev_proj_l = curr_proj_l;
        prev_proj_r = curr_proj_r;
    }

    const float chosen_l = ResolveEyeSourceX(eye_l, -1.0, farthest_z_l, farthest_sx_l, inv_tex_width,
                                             strength, conv, max_near, margin, has_metric);
    const float chosen_r = ResolveEyeSourceX(eye_r, 1.0, farthest_z_r, farthest_sx_r, inv_tex_width,
                                             strength, conv, max_near, margin, has_metric);

    const vec4 reproj_l = has_hudless ? texture(hudlessTex, vec2(chosen_l, uv.y))
                                      : texture(colorTex, vec2(chosen_l, uv.y));
    const vec4 reproj_r = has_hudless ? texture(hudlessTex, vec2(chosen_r, uv.y))
                                      : texture(colorTex, vec2(chosen_r, uv.y));

    if (has_hudless) {
        outLeft = mix(reproj_l, final_c, hud_mask);
        outRight = mix(reproj_r, final_c, hud_mask);
    } else {
        outLeft = reproj_l;
        outRight = reproj_r;
    }
}
