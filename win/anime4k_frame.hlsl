// The passes around Anime4K: from the decoder's NV12 to RGB, plain copies, and the last scaling to the window.
cbuffer Frame : register(b1) {
    float2 used;       // Part of the decoded planes that holds the picture.
    float2 chroma;     // Shift to the chroma samples, which sit at the left of their pixels.
    float4 luma_range; // Scale and offset of luma, scale and offset of chroma.
    float4 matrix_yuv; // R from V, G from U, G from V, B from U.
    float2 from_size;
    float2 to_size;
};
Texture2D<float4> plane0 : register(t0);
Texture2D<float4> plane1 : register(t1);
SamplerState smooth : register(s0);

void vs(uint id : SV_VertexID, out float4 at : SV_Position, out float2 uv : TEXCOORD0) {
    uv = float2((id << 1) & 2, id & 2);
    at = float4(uv * float2(2, -2) + float2(-1, 1), 0, 1);
}

float4 from_nv12(float4 at : SV_Position, float2 uv : TEXCOORD0) : SV_Target {
    float y = plane0.Load(int3(at.xy, 0)).r * luma_range.x + luma_range.y;
    float2 c = plane1.SampleLevel(smooth, uv * used + chroma, 0).rg * luma_range.z + luma_range.w;
    return float4(saturate(float3(y + matrix_yuv.x * c.y, y + matrix_yuv.y * c.x + matrix_yuv.z * c.y, y + matrix_yuv.w * c.x)), 1);
}

float4 copy(float4 at : SV_Position, float2 uv : TEXCOORD0) : SV_Target {
    return plane0.SampleLevel(smooth, uv, 0);
}

float4 cubic(float t) {
    return float4(((-0.5 * t + 1) * t - 0.5) * t, (1.5 * t - 2.5) * t * t + 1, ((-1.5 * t + 2) * t + 0.5) * t, (0.5 * t - 0.5) * t * t);
}

float4 to_window(float4 at : SV_Position, float2 uv : TEXCOORD0) : SV_Target {
    float3 sum = 0;
    float2 ratio = from_size / to_size;
    if (ratio.x > 1.001 || ratio.y > 1.001) {
        // Smaller: the average of all that one pixel covers.
        for (int j = 0; j < 4; j++) {
            for (int i = 0; i < 4; i++) {
                sum += plane0.SampleLevel(smooth, uv + (float2(i, j) - 1.5) * 0.25 / to_size, 0).rgb;
            }
        }
        return float4(sum / 16, 1);
    }
    float2 p = uv * from_size - 0.5;
    float2 base = floor(p);
    float4 wx = cubic(p.x - base.x), wy = cubic(p.y - base.y);
    int2 last = int2(from_size) - 1;
    for (int y = 0; y < 4; y++) {
        for (int x = 0; x < 4; x++) {
            sum += plane0.Load(int3(clamp(int2(base) + int2(x - 1, y - 1), int2(0, 0), last), 0)).rgb * wx[x] * wy[y];
        }
    }
    return float4(sum, 1);
}
