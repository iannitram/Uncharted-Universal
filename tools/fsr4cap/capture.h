// SPDX-License-Identifier: GPL-2.0-or-later
// Teaching guide — What it does: bbport: D3D12 call recorder for fsr4cap.exe (capture.c, rootsig.c).
// How it fits: Called by gpu/shim/window.cpp, tools/fsr4cap/capture.c; coordinates with stdio.h, d3d12.h.
// What to read next: tools/check_no_game_data.sh and build.sh.
// bbport: D3D12 call recorder for fsr4cap.exe (capture.c, rootsig.c).
#pragma once
#include <stdio.h>
#include <d3d12.h>

/// Hooks the vtables of `device` and `list` (all objects of their classes); writes to `directory`.
void CaptureInstall(ID3D12Device* device, ID3D12GraphicsCommandList* list, const char* directory);
/// A line in the trace (frame boundaries).
void CaptureMark(const char* text);
/// Names a resource in the trace (the inputs and output of the test).
void CaptureNoteResource(ID3D12Resource* resource, const char* name);
/// Writes the parameters of a serialized root signature.
void CaptureDescribeRootSignature(FILE* out, const void* blob, size_t size);
