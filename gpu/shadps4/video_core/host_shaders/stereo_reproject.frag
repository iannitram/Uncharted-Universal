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

float LinearizeDepth(float depth) {
    if (isnan(depth) || isinf(depth)) {
        return 250.0;
    }
    const bool has_metric = (sp.flags & 1u) != 0u &&
                            !isnan(sp.depth_to_z_x) && !isinf(sp.depth_to_z_x) &&
                            !isnan(sp.depth_to_z_y) && !isinf(sp.depth_to_z_y) &&
                            abs(sp.depth_to_z_y) > 1e-6;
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

float ComputeDisparity(float view_z) {
    const float strength = (isnan(sp.depth_strength) || isinf(sp.depth_strength))
                               ? 0.0
                               : clamp(sp.depth_strength, 0.0, 0.05);
    if (strength <= 0.0) {
        return 0.0;
    }
    const float conv = (isnan(sp.convergence) || isinf(sp.convergence))
                           ? 3.5
                           : clamp(sp.convergence, 0.5, 12.0);
    const float z = (isnan(view_z) || isinf(view_z)) ? conv : clamp(view_z, 0.15, 250.0);
    const float raw = strength * (1.0 - conv / z);
    return clamp(raw, -strength * 1.35, strength);
}

// Smooth floating-stereo-window taper at left/right screen edges: keeps proj_x strictly monotonic
// (d(proj_x)/d(sx) >= 0.25 > 0) with proj_x(0) = 0 and proj_x(1) = 1 so screen borders never
// suffer black bars, 1D clamped edge streaks, or bezel window violations, while leaving the
// central >90% of the view at 100% full stereo disparity.
float BorderWeight(float sx, float max_near) {
    const float margin = max(max_near * 2.0, 1e-4);
    return smoothstep(0.0, margin, sx) * smoothstep(0.0, margin, 1.0 - sx);
}

float SampleDepthZ(float sx) {
    return LinearizeDepth(texture(depthTex, vec2(clamp(sx, 0.0, 1.0), uv.y)).r);
}

float ProjectX(float sx, float z, float eye_sign, float max_near) {
    return sx + eye_sign * ComputeDisparity(z) * BorderWeight(sx, max_near);
}

vec4 ReprojectEye(float eye_sign) {
    if (isnan(sp.depth_strength) || isinf(sp.depth_strength) || sp.depth_strength <= 1e-5) {
        return texture(colorTex, uv);
    }

    const float strength = clamp(sp.depth_strength, 0.0, 0.05);
    const float max_near = strength * 1.35;
    const float max_far = strength;
    const ivec2 depth_dims = textureSize(depthTex, 0);
    const float inv_tex_width = 1.0 / float(max(depth_dims.x, 1));

    // Scan source coordinates monotonically across the full disparity interval covering uv.x.
    // Using continuous interval-crossing detection eliminates discrete tap quantization ("combing")
    // around thin foreground silhouettes such as hands, weapons, and railings.
    const float sx_start = clamp(uv.x - (eye_sign > 0.0 ? max_far : max_near), 0.0, 1.0);
    const float sx_end = clamp(uv.x + (eye_sign > 0.0 ? max_near : max_far), 0.0, 1.0);
    const int kSteps = 36;
    const float step_sx = (sx_end - sx_start) / float(kSteps);

    bool has_hit = false;
    float best_hit_z = 1e9;
    float best_hit_sx = uv.x;

    // Track nearest foreground depth seen in the window and the closest strictly-background pixel
    // so true disocclusion gaps behind foreground edges fill smoothly from the background without
    // foreground bleeding or discrete-step echoes.
    float min_z_seen = 1e9;
    float prev_sx = sx_start;
    float prev_z = SampleDepthZ(prev_sx);
    float prev_proj = ProjectX(prev_sx, prev_z, eye_sign, max_near);
    min_z_seen = min(min_z_seen, prev_z);

    // Closest background-side tap where the surface lies strictly behind any occluder.
    bool has_bg = false;
    float bg_z = 0.0;
    float bg_dist = 1e9;
    float bg_sx = uv.x;
    float farthest_z = prev_z;
    float farthest_sx = prev_sx;

    for (int i = 1; i <= kSteps; ++i) {
        const float curr_sx = (i == kSteps) ? sx_end : (sx_start + step_sx * float(i));
        const float curr_z = SampleDepthZ(curr_sx);
        const float curr_proj = ProjectX(curr_sx, curr_z, eye_sign, max_near);
        min_z_seen = min(min_z_seen, curr_z);

        if (curr_z > farthest_z) {
            farthest_z = curr_z;
            farthest_sx = curr_sx;
        }

        const float d0 = prev_proj - uv.x;
        const float d1 = curr_proj - uv.x;
        const float z_min_pair = min(prev_z, curr_z);
        const bool continuous = abs(prev_z - curr_z) <= 0.14 * z_min_pair;

        // 1. Continuous surface segment crossing uv.x (smooth interpolation, zero stair-stepping).
        if (continuous && ((d0 <= 0.0 && d1 >= 0.0) || (d0 >= 0.0 && d1 <= 0.0))) {
            const float denom = d1 - d0;
            const float alpha = abs(denom) > 1e-6 ? clamp(-d0 / denom, 0.0, 1.0) : 0.5;
            const float hit_sx = mix(prev_sx, curr_sx, alpha);
            const float hit_z = mix(prev_z, curr_z, alpha);
            // Verify the interpolated point isn't stepping across a thin sub-step silhouette.
            const float verify_z = SampleDepthZ(hit_sx);
            const float verify_proj = ProjectX(hit_sx, verify_z, eye_sign, max_near);
            if (abs(verify_proj - uv.x) <= max(step_sx * 0.9, inv_tex_width * 1.25)) {
                // One Newton/fixed-point step on the verified continuous depth for sub-pixel accuracy.
                const float refined_sx =
                    clamp(uv.x - eye_sign * ComputeDisparity(verify_z) *
                                     BorderWeight(hit_sx, max_near),
                          0.0, 1.0);
                const float final_z = SampleDepthZ(refined_sx);
                const float final_proj = ProjectX(refined_sx, final_z, eye_sign, max_near);
                const float chosen_z =
                    abs(final_proj - uv.x) <= abs(verify_proj - uv.x) ? final_z : verify_z;
                const float chosen_s =
                    abs(final_proj - uv.x) <= abs(verify_proj - uv.x) ? refined_sx : hit_sx;
                if (chosen_z < best_hit_z) {
                    has_hit = true;
                    best_hit_z = chosen_z;
                    best_hit_sx = chosen_s;
                }
            } else if (hit_z < best_hit_z) {
                has_hit = true;
                best_hit_z = hit_z;
                best_hit_sx = hit_sx;
            }
        } else if (!continuous) {
            // Silhouette discontinuity between prev and curr: project the foreground depth back
            // to its exact sub-pixel source coordinate and verify it still lies on the foreground
            // surface. This preserves thin wires/cables/antennas continuously without dotted breaks.
            const bool prev_is_fg = prev_z < curr_z;
            const float fg_sx = prev_is_fg ? prev_sx : curr_sx;
            const float fg_z = prev_is_fg ? prev_z : curr_z;
            const float fg_err = prev_is_fg ? abs(d0) : abs(d1);
            if (fg_err <= max(step_sx * 1.1, inv_tex_width * 1.5) && fg_z < best_hit_z) {
                const float fg_cand =
                    clamp(uv.x - eye_sign * ComputeDisparity(fg_z) *
                                     BorderWeight(fg_sx, max_near),
                          0.0, 1.0);
                const float fg_verify_z = SampleDepthZ(fg_cand);
                if (abs(fg_verify_z - fg_z) <= 0.14 * min(fg_verify_z, fg_z)) {
                    const float fg_verify_proj = ProjectX(fg_cand, fg_verify_z, eye_sign, max_near);
                    if (abs(fg_verify_proj - uv.x) <= max(step_sx * 0.75, inv_tex_width * 1.25) &&
                        fg_verify_z < best_hit_z) {
                        has_hit = true;
                        best_hit_z = fg_verify_z;
                        best_hit_sx = fg_cand;
                    }
                }
            }
        }

        // Record background-side candidate (samples outside foreground occluders).
        const float bg_err = abs(d1);
        if (!has_bg || (curr_z > bg_z * 1.15) ||
            (curr_z >= bg_z * 0.88 && bg_err < bg_dist)) {
            has_bg = true;
            bg_z = max(bg_z * 0.9, curr_z);
            bg_dist = bg_err;
            bg_sx = curr_sx;
        }

        prev_sx = curr_sx;
        prev_z = curr_z;
        prev_proj = curr_proj;
    }

    float chosen_sx = best_hit_sx;
    if (!has_hit) {
        // True disocclusion gap behind a foreground edge (e.g. next to Drake's hands/shoulders):
        // project smoothly onto the background plane at bg_z, and if that coordinate is still
        // occluded by the foreground object, step cleanly just past the silhouette into the
        // safe background (nudged 1.5 texels away from the foreground to prevent color bleed).
        const float ref_bg_z = has_bg ? bg_z : farthest_z;
        const float ref_bg_sx = has_bg ? bg_sx : farthest_sx;
        const float smooth_bg_sx =
            clamp(uv.x - eye_sign * ComputeDisparity(ref_bg_z) *
                             BorderWeight(uv.x, max_near),
                  0.0, 1.0);
        const float smooth_z = SampleDepthZ(smooth_bg_sx);
        if (smooth_z >= ref_bg_z * 0.82) {
            chosen_sx = smooth_bg_sx;
        } else {
            // Binary-search the exact silhouette boundary between occluded foreground
            // (smooth_bg_sx) and safe background (ref_bg_sx), then step 2 texels into the
            // background so bilinear color sampling never pulls foreground skin/jacket pixels
            // and never quantizes to the coarse search stride.
            float fg_s = smooth_bg_sx;
            float bg_s = ref_bg_sx;
            const float bg_thresh = ref_bg_z * 0.85;
            for (int b = 0; b < 4; ++b) {
                const float mid_s = 0.5 * (fg_s + bg_s);
                if (SampleDepthZ(mid_s) >= bg_thresh) {
                    bg_s = mid_s;
                } else {
                    fg_s = mid_s;
                }
            }
            const float nudge_dir = (bg_s >= fg_s) ? 1.0 : -1.0;
            const float nudged_sx = clamp(bg_s + nudge_dir * 2.0 * inv_tex_width, 0.0, 1.0);
            const float nudged_z = SampleDepthZ(nudged_sx);
            chosen_sx = (nudged_z >= bg_thresh) ? nudged_sx : bg_s;
        }
    }

    const bool has_hudless = (sp.flags & 2u) != 0u;
    const vec4 reproj_scene = has_hudless
                                  ? texture(hudlessTex, vec2(chosen_sx, uv.y))
                                  : texture(colorTex, vec2(chosen_sx, uv.y));

    if (has_hudless) {
        const vec4 final_c = texture(colorTex, uv);
        const vec4 hudless_c = texture(hudlessTex, uv);
        const float diff = max(max(abs(final_c.r - hudless_c.r),
                                   abs(final_c.g - hudless_c.g)),
                               abs(final_c.b - hudless_c.b));
        const float hud_mask = smoothstep(0.006, 0.032, diff);
        return mix(reproj_scene, final_c, hud_mask);
    }

    return reproj_scene;
}

void main() {
    outLeft = ReprojectEye(-1.0);
    outRight = ReprojectEye(1.0);
}
