// Copyright (c) 2026 eirros. All rights reserved.
#pragma once
#include <windows.h>

namespace AradPixelPresentation
{
    // Shader model 1.4 tokens. The annotated assembly is reproducible without
    // a runtime compiler on the player PC.
    // Read the center, the two neighbors facing the current corner and the two
    // opposite neighbors. Use the adjacent color only on a coherent diagonal.
    static constexpr DWORD edgePixelShader[] = {
        0xffff0104,  // ps_1_4
        0x00000051, 0xa00f0000, 0x3b000000, 0x00000000, 0x00000000, 0x00000000,  // def c0, 0.001953125, 0, 0, 0
        0x00000051, 0xa00f0001, 0x00000000, 0x3b800000, 0x00000000, 0x00000000,  // def c1, 0, 0.00390625, 0, 0
        0x00000051, 0xa00f0002, 0x00000000, 0xbb800000, 0x00000000, 0x00000000,  // def c2, 0, -0.00390625, 0, 0
        0x00000051, 0xa00f0003, 0xbb000000, 0x00000000, 0x00000000, 0x00000000,  // def c3, -0.001953125, 0, 0, 0
        0x00000051, 0xa00f0004, 0x3e800000, 0xbb449ba6, 0x00000000, 0x00000000,  // def c4, 0.25, -0.003, 0, 0
        0x00000040, 0x80070000, 0xb0e40000,  // texcrd r0.rgb, t0
        0x00000040, 0x80070001, 0xb0e40002,  // texcrd r1.rgb, t2
        0x00000040, 0x80070002, 0xb0e40003,  // texcrd r2.rgb, t3
        0x00000040, 0x80070003, 0xb0e40004,  // texcrd r3.rgb, t4
        0x00000040, 0x80070004, 0xb0e40005,  // texcrd r4.rgb, t5
        0x00000042, 0x800f0005, 0xb0e40001,  // texld r5, t1
        0x00000004, 0x80070001, 0x80000005, 0xa0e40000, 0x80e40001,  // mad r1.rgb, r5.r, c0, r1
        0x00000004, 0x80070002, 0x80550005, 0xa0e40001, 0x80e40002,  // mad r2.rgb, r5.g, c1, r2
        0x00000004, 0x80070003, 0x80550005, 0xa0e40002, 0x80e40003,  // mad r3.rgb, r5.g, c2, r3
        0x00000004, 0x80070004, 0x80000005, 0xa0e40003, 0x80e40004,  // mad r4.rgb, r5.r, c3, r4
        0x0000fffd,  // phase
        0x00000042, 0x800f0000, 0x80e40000,  // texld r0, r0
        0x00000042, 0x800f0001, 0x80e40001,  // texld r1, r1
        0x00000042, 0x800f0002, 0x80e40002,  // texld r2, r2
        0x00000042, 0x800f0003, 0x80e40003,  // texld r3, r3
        0x00000042, 0x800f0004, 0x80e40004,  // texld r4, r4
        0x00000003, 0x80070005, 0x80e40001, 0x80e40002,  // sub r5.rgb, r1, r2
        0x00000008, 0x80010005, 0x80e40005, 0x80e40005,  // dp3 r5.r, r5, r5
        0x00000003, 0x80070003, 0x80e40001, 0x80e40003,  // sub r3.rgb, r1, r3
        0x00000003, 0x80070004, 0x80e40002, 0x80e40004,  // sub r4.rgb, r2, r4
        0x00000008, 0x80010003, 0x80e40003, 0x80e40004,  // dp3 r3.r, r3, r4
        0x00000004, 0x80010005, 0x80000003, 0xa0000004, 0x81000005,  // mad r5.r, r3.r, c4.r, -r5.r
        0x00000002, 0x80010005, 0x80000005, 0xa0550004,  // add r5.r, r5.r, c4.g
        0x00000058, 0x80070000, 0x80000005, 0x80e40001, 0x80e40000,  // cmp r0.rgb, r5.r, r1, r0
        0x0000ffff
    };

}
