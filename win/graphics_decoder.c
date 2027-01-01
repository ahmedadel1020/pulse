// Lets the decoder of Windows use the graphics card for videos that Pulse draws itself, and brings the
// decoded frames to normal memory. Without it, 4K video keeps many processor cores busy, and a jump waits
// for every frame since the last full picture.
#include "kineto_internal.h"
#include <d3d11.h>
#include <d3d11_4.h>
#include <dxgi1_6.h>
#include <emmintrin.h>

#define RELEASE(p) do { if (p) { IUnknown_Release((IUnknown *)(p)); (p) = NULL; } } while (0)

static ID3D11Device *device;
static IMFDXGIDeviceManager *manager;
static int cannot; // This computer has no graphics card that decodes.

// The fastest graphics card, or NULL. Laptops often drive the screen with a slower one.
IDXGIAdapter *kw_fast_adapter(void) {
    IDXGIFactory6 *factory = NULL;
    IDXGIAdapter *adapter = NULL;
    if (SUCCEEDED(CreateDXGIFactory1(&IID_IDXGIFactory6, (void **)&factory))) {
        IDXGIFactory6_EnumAdapterByGpuPreference(factory, 0, DXGI_GPU_PREFERENCE_HIGH_PERFORMANCE, &IID_IDXGIAdapter, (void **)&adapter);
        IDXGIFactory6_Release(factory);
    }
    return adapter;
}

void kw_stop_graphics_decoder(void) {
    RELEASE(manager);
    RELEASE(device);
}

// Not for two threads at once.
void kw_prepare_graphics_decoder(void) {
    if (device && ID3D11Device_GetDeviceRemovedReason(device) != S_OK) kw_stop_graphics_decoder();
    if (manager || cannot) return;
    IDXGIAdapter *adapter = kw_fast_adapter();
    const D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_11_0;
    HRESULT hr = D3D11CreateDevice(adapter, adapter ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE, NULL,
        D3D11_CREATE_DEVICE_VIDEO_SUPPORT, &level, 1, D3D11_SDK_VERSION, &device, NULL, NULL);
    RELEASE(adapter);
    ID3D11Multithread *threads = NULL;
    if (SUCCEEDED(hr)) hr = ID3D11Device_QueryInterface(device, &IID_ID3D11Multithread, (void **)&threads);
    if (SUCCEEDED(hr)) {
        ID3D11Multithread_SetMultithreadProtected(threads, TRUE);
        ID3D11Multithread_Release(threads);
        UINT token = 0;
        hr = MFCreateDXGIDeviceManager(&token, &manager);
        if (SUCCEEDED(hr)) hr = IMFDXGIDeviceManager_ResetDevice(manager, (IUnknown *)device, token);
    }
    if (FAILED(hr)) {
        kw_stop_graphics_decoder();
        cannot = 1;
    }
}

// The decoder takes the graphics card only before its formats are set, so they are set once more. A card
// may offer another one than the processor did, so `next`, which takes the frames, hears of it too.
static int set_again(IMFTransform *decoder, IMFTransform *next, IMFMediaType *in) {
    if (FAILED(IMFTransform_SetInputType(decoder, 0, in, 0))) return 0;
    IMFMediaType *type = NULL;
    for (DWORD i = 0; SUCCEEDED(IMFTransform_GetOutputAvailableType(decoder, 0, i, &type)); i++) {
        GUID subtype = {0};
        IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, &subtype);
        int ok = (IsEqualGUID(&subtype, &MFVideoFormat_NV12) || IsEqualGUID(&subtype, &MFVideoFormat_P010))
            && SUCCEEDED(IMFTransform_SetInputType(next, 0, type, 0)) && SUCCEEDED(IMFTransform_SetOutputType(decoder, 0, type, 0));
        IMFMediaType_Release(type);
        if (ok) return 1;
    }
    return 0;
}

// Call before the session starts. When the card cannot decode this video, the processor does.
void kw_decode_on_graphics_card(IMFTransform *decoder, IMFTransform *next) {
    IMFAttributes *about = NULL;
    UINT32 aware = 0;
    if (!manager || FAILED(IMFTransform_GetAttributes(decoder, &about)) || !about) return;
    IMFAttributes_GetUINT32(about, &MF_SA_D3D11_AWARE, &aware);
    IMFAttributes_Release(about);
    IMFMediaType *in = NULL, *out = NULL;
    if (aware && SUCCEEDED(IMFTransform_GetInputCurrentType(decoder, 0, &in)) && SUCCEEDED(IMFTransform_GetOutputCurrentType(decoder, 0, &out))) {
        // The session has made it ready to stream, and it changes nothing while it is.
        IMFTransform_ProcessMessage(decoder, MFT_MESSAGE_COMMAND_FLUSH, 0);
        IMFTransform_ProcessMessage(decoder, MFT_MESSAGE_NOTIFY_END_STREAMING, 0);
        if (SUCCEEDED(IMFTransform_ProcessMessage(decoder, MFT_MESSAGE_SET_D3D_MANAGER, (ULONG_PTR)manager)) && !set_again(decoder, next, in)) {
            IMFTransform_ProcessMessage(decoder, MFT_MESSAGE_SET_D3D_MANAGER, 0);
            IMFTransform_SetInputType(decoder, 0, in, 0);
            IMFTransform_SetOutputType(decoder, 0, out, 0);
            IMFTransform_SetInputType(next, 0, out, 0);
        }
        IMFTransform_ProcessMessage(decoder, MFT_MESSAGE_NOTIFY_BEGIN_STREAMING, 0);
    }
    RELEASE(in);
    RELEASE(out);
}

// The upper eight bits of each ten, rounded.
static void narrow_row(uint8_t *to, const uint16_t *from, int count) {
    const __m128i half = _mm_set1_epi16(0x80);
    int i = 0;
    for (; i + 16 <= count; i += 16) {
        __m128i a = _mm_srli_epi16(_mm_adds_epu16(_mm_loadu_si128((const __m128i *)(from + i)), half), 8);
        __m128i b = _mm_srli_epi16(_mm_adds_epu16(_mm_loadu_si128((const __m128i *)(from + i + 8)), half), 8);
        _mm_storeu_si128((__m128i *)(to + i), _mm_packus_epi16(a, b));
    }
    for (; i < count; i++) to[i] = (uint8_t)(from[i] > 0xFF7F ? 0xFF : (from[i] + 0x80) >> 8);
}

// Copies `rows` rows of brightness and then half as many of color to `to`, without gaps.
static void copy_planes(uint8_t *to, const uint8_t *from, size_t pitch, int from_rows, int w, int rows, int ten_bits) {
    const uint8_t *color = from + pitch * (size_t)from_rows;
    for (int y = 0; y < rows + (rows + 1) / 2; y++) {
        const uint8_t *row = y < rows ? from + pitch * (size_t)y : color + pitch * (size_t)(y - rows);
        if (ten_bits) narrow_row(to, (const uint16_t *)row, w);
        else memcpy(to, row, (size_t)w);
        to += w;
    }
}

static int read_texture(IMFDXGIBuffer *buffer, ID3D11Texture2D **staging, uint8_t *to, int w, int h) {
    ID3D11Texture2D *texture = NULL;
    ID3D11Device *owner = NULL;
    ID3D11DeviceContext *ctx = NULL;
    UINT slice = 0;
    int ok = 0;
    if (FAILED(IMFDXGIBuffer_GetResource(buffer, &IID_ID3D11Texture2D, (void **)&texture))) return 0;
    IMFDXGIBuffer_GetSubresourceIndex(buffer, &slice);
    ID3D11Texture2D_GetDevice(texture, &owner);
    ID3D11Device_GetImmediateContext(owner, &ctx);
    D3D11_TEXTURE2D_DESC td = {0}, have = {0};
    ID3D11Texture2D_GetDesc(texture, &td);
    if (*staging) ID3D11Texture2D_GetDesc(*staging, &have);
    if (have.Width != td.Width || have.Height != td.Height || have.Format != td.Format) {
        RELEASE(*staging);
        D3D11_TEXTURE2D_DESC sd = { td.Width, td.Height, 1, 1, td.Format, { 1, 0 }, D3D11_USAGE_STAGING, 0, D3D11_CPU_ACCESS_READ, 0 };
        if (FAILED(ID3D11Device_CreateTexture2D(owner, &sd, NULL, staging))) *staging = NULL;
    }
    int ten_bits = td.Format == DXGI_FORMAT_P010;
    if (*staging && (ten_bits || td.Format == DXGI_FORMAT_NV12) && td.Width >= (UINT)w && td.Height >= (UINT)h) {
        D3D11_MAPPED_SUBRESOURCE map;
        ID3D11DeviceContext_CopySubresourceRegion(ctx, (ID3D11Resource *)*staging, 0, 0, 0, 0, (ID3D11Resource *)texture, slice, NULL);
        if (SUCCEEDED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource *)*staging, 0, D3D11_MAP_READ, 0, &map))) {
            copy_planes(to, (const uint8_t *)map.pData, map.RowPitch, (int)td.Height, w, h, ten_bits);
            ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource *)*staging, 0);
            ok = 1;
        }
    }
    RELEASE(ctx);
    RELEASE(owner);
    RELEASE(texture);
    return ok;
}

static int read_memory(IMFMediaBuffer *buffer, uint8_t *to, int w, int h, int ten_bits) {
    IMF2DBuffer *flat = NULL;
    BYTE *bytes = NULL;
    size_t lines = (size_t)h + (size_t)(h + 1) / 2, row = (size_t)w * (ten_bits ? 2 : 1);
    int ok = 0;
    if (SUCCEEDED(IMFMediaBuffer_QueryInterface(buffer, &IID_IMF2DBuffer, (void **)&flat))) {
        LONG pitch = 0;
        if (SUCCEEDED(IMF2DBuffer_Lock2D(flat, &bytes, &pitch))) {
            ok = pitch > 0 && (size_t)pitch >= row;
            if (ok) copy_planes(to, bytes, (size_t)pitch, h, w, h, ten_bits);
            IMF2DBuffer_Unlock2D(flat);
        }
        IMF2DBuffer_Release(flat);
        return ok;
    }
    DWORD size = 0;
    if (FAILED(IMFMediaBuffer_Lock(buffer, &bytes, NULL, &size))) return 0;
    ok = size >= lines * row;
    if (ok) copy_planes(to, bytes, size / lines & ~(size_t)1, h, w, h, ten_bits);
    IMFMediaBuffer_Unlock(buffer);
    return ok;
}

// A frame as NV12 in normal memory, which may be the same sample, or NULL. `staging` is kept between calls.
IMFSample *kw_plain_frame(IMFSample *sample, int w, int h, int ten_bits, ID3D11Texture2D **staging) {
    IMFMediaBuffer *from = NULL, *to = NULL;
    IMFDXGIBuffer *texture = NULL;
    IMFSample *out = NULL;
    if (FAILED(IMFSample_GetBufferByIndex(sample, 0, &from))) return NULL;
    IMFMediaBuffer_QueryInterface(from, &IID_IMFDXGIBuffer, (void **)&texture);
    if (!texture && !ten_bits) {
        IMFMediaBuffer_Release(from);
        IMFSample_AddRef(sample);
        return sample;
    }
    DWORD size = (DWORD)w * (DWORD)(h + (h + 1) / 2);
    BYTE *bytes = NULL;
    int ok = 0;
    if (w > 0 && h > 0 && SUCCEEDED(MFCreateMemoryBuffer(size, &to)) && SUCCEEDED(IMFMediaBuffer_Lock(to, &bytes, NULL, NULL))) {
        ok = texture ? read_texture(texture, staging, bytes, w, h) : read_memory(from, bytes, w, h, ten_bits);
        IMFMediaBuffer_Unlock(to);
        IMFMediaBuffer_SetCurrentLength(to, size);
    }
    if (ok && SUCCEEDED(MFCreateSample(&out))) {
        LONGLONG t = 0;
        IMFSample_AddBuffer(out, to);
        if (SUCCEEDED(IMFSample_GetSampleTime(sample, &t))) IMFSample_SetSampleTime(out, t);
        if (SUCCEEDED(IMFSample_GetSampleDuration(sample, &t))) IMFSample_SetSampleDuration(out, t);
    }
    RELEASE(to);
    RELEASE(texture);
    RELEASE(from);
    return out;
}
