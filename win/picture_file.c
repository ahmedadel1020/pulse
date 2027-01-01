// Reads picture files, such as JPEG, PNG, and on most computers WebP, with the decoders of Windows.
#include "kineto_internal.h"
#include <wincodec.h>

#define RELEASE(p) do { if (p) { IUnknown_Release((IUnknown *)(p)); (p) = NULL; } } while (0)

// RGBA, stretched to `w` x `h`. Returns 0 when the file cannot be read.
int32_t kineto_picture_load(const uint8_t *path_ptr, size_t path_len, int32_t w, int32_t h, uint8_t *out_ptr, size_t out_cap) {
    wchar_t path[1024];
    IWICImagingFactory *factory = NULL;
    IWICBitmapDecoder *decoder = NULL;
    IWICBitmapFrameDecode *frame = NULL;
    IWICBitmapSource *plain = NULL;
    IWICBitmapScaler *scaler = NULL;
    if (w <= 0 || h <= 0 || out_cap < (size_t)w * (size_t)h * 4 || !kw_utf8_to_wide(path_ptr, path_len, path, 1024)) return 0;
    HRESULT hr = CoCreateInstance(&CLSID_WICImagingFactory, NULL, CLSCTX_INPROC_SERVER, &IID_IWICImagingFactory, (void **)&factory);
    if (SUCCEEDED(hr)) hr = IWICImagingFactory_CreateDecoderFromFilename(factory, path, NULL, GENERIC_READ, WICDecodeMetadataCacheOnDemand, &decoder);
    if (SUCCEEDED(hr)) hr = IWICBitmapDecoder_GetFrame(decoder, 0, &frame);
    // Asked for RGBA, Windows swaps red and blue of WebP pictures.
    if (SUCCEEDED(hr)) hr = WICConvertBitmapSource(&GUID_WICPixelFormat32bppBGRA, (IWICBitmapSource *)frame, &plain);
    if (SUCCEEDED(hr)) hr = IWICImagingFactory_CreateBitmapScaler(factory, &scaler);
    if (SUCCEEDED(hr)) hr = IWICBitmapScaler_Initialize(scaler, plain, (UINT)w, (UINT)h, WICBitmapInterpolationModeFant);
    if (SUCCEEDED(hr)) hr = IWICBitmapScaler_CopyPixels(scaler, NULL, (UINT)w * 4, (UINT)w * (UINT)h * 4, out_ptr);
    for (size_t i = 0; SUCCEEDED(hr) && i < (size_t)w * (size_t)h; i++) {
        uint8_t blue = out_ptr[i * 4];
        out_ptr[i * 4] = out_ptr[i * 4 + 2];
        out_ptr[i * 4 + 2] = blue;
    }
    RELEASE(scaler);
    RELEASE(plain);
    RELEASE(frame);
    RELEASE(decoder);
    RELEASE(factory);
    return SUCCEEDED(hr);
}
