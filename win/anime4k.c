// Pulse's own video renderer, in place of the one of Windows: for Anime4K, which upscales with neural
// networks, and for changed colors, because graphics drivers may ignore those in the renderer of Windows.
//
// Media Foundation still decodes the file and keeps time. It hands each frame to `on_frame` when it is due,
// on a thread of its own. The newest one waits in `g.frame` until the render thread, which owns all
// Direct3D objects, has taken it. `g.lock` guards what the threads share.
#include "kineto_internal.h"
#include <d3d11.h>
#include <dxgi1_6.h>

#define A4K_MAX_INPUTS 16
#define A4K_MAX_TEXTURES 48

typedef struct {
    const uint32_t *code;
    size_t code_size;
    const char *inputs[A4K_MAX_INPUTS];
    int input_count;
    const char *output;
    const char *size_of; // The result is as large as this input,
    int scale;           // or twice as large.
    int at_end;          // Runs after all other shaders.
} A4kPass;

#include "anime4k_shaders.h"

#define COUNT(a) ((int)(sizeof(a) / sizeof((a)[0])))
#define RELEASE(p) do { if (p) { IUnknown_Release((IUnknown *)(p)); (p) = NULL; } } while (0)

typedef struct {
    int width, height;      // Of the picture.
    int left, top;          // Its place in the decoded frame.
    int stride, rows;
    int full_range;
    int bt601;
    float pixel_aspect;
} FrameFormat;

typedef struct {
    ID3D11Texture2D *texture;
    ID3D11ShaderResourceView *view;
    ID3D11RenderTargetView *target;
    int w, h;
    int in_use;
    int touched; // In the current frame.
} PoolTexture;

typedef struct {
    const char *name;
    int texture;
} NamedTexture;

typedef struct {
    float used[2], chroma[2], range[4], matrix[4], from_size[2], to_size[2];
} FrameConstants;

static struct {
    CRITICAL_SECTION lock;
    int lock_ready;
    HANDLE wake;
    HANDLE thread;
    HANDLE preparing; // Creates the device while the file opens. The render thread goes on when it is done.
    HWND hwnd;

    // Shared, under `lock`.
    int quit;
    int fit; // As `picture_fit` in kineto_internal.h.
    int shot_wanted;
    uint8_t *shot;
    int shot_w, shot_h;
    HANDLE shot_done;
    int mode; // 0 off, 1 to 3 for A to C.
    int high;
    uint8_t *frame;
    size_t frame_cap, frame_size;
    int frame_is_new;
    FrameFormat format;
    int arrived, skipped; // Frames since the last look, and those replaced before they were drawn.
    LONGLONG from_time;   // Frames that end before this one lead up to a jump and are not shown.
    int still;            // Show one frame and ignore the rest: a jump while paused.
    int still_done;
    float adjust[3];      // Brightness, contrast, and saturation.
    int broken;           // Direct3D gave up.
    int given_up;         // It did, and the settings that need it have not been chosen again.
    int ready;            // Draw every video here, so that Anime4K can be switched on without a break.

    // Used only by the thread that delivers frames, and before it starts.
    IMFTransform *decoder;
    IMFMediaType *source_type;
    size_t known_size;
    LONGLONG last_time;     // Of the previous frame, in the file and on the clock.
    ULONGLONG last_tick;
    FrameFormat known;

    // Used only by the render thread.
    ID3D11Device *device;
    ID3D11DeviceContext *ctx;
    IDXGISwapChain *swap;
    ID3D11VertexShader *vs;
    ID3D11PixelShader *from_nv12, *copy, *to_window;
    ID3D11SamplerState *sampler;
    ID3D11Buffer *sizes_cb, *frame_cb;
    ID3D11Texture2D *luma, *chroma;
    ID3D11ShaderResourceView *luma_view, *chroma_view;
    int plane_w, plane_h;
    PoolTexture pool[A4K_MAX_TEXTURES];
    NamedTexture names[A4K_MAX_TEXTURES];
    int name_count;
    struct { const uint32_t *code; ID3D11PixelShader *shader; } shaders[160];
    int shader_count;
    float drawn_adjust[3];
    int drawn_fit;
    int prepared; // Bits of the presets that have been drawn on this device.
} g;

// ---- Direct3D, on the render thread ----

static void release_device(void) {
    for (int i = 0; i < A4K_MAX_TEXTURES; i++) {
        RELEASE(g.pool[i].target);
        RELEASE(g.pool[i].view);
        RELEASE(g.pool[i].texture);
    }
    memset(g.pool, 0, sizeof(g.pool));
    for (int i = 0; i < g.shader_count; i++) RELEASE(g.shaders[i].shader);
    g.shader_count = 0;
    g.prepared = 0;
    RELEASE(g.luma_view);
    RELEASE(g.chroma_view);
    RELEASE(g.luma);
    RELEASE(g.chroma);
    g.plane_w = g.plane_h = 0;
    RELEASE(g.vs);
    RELEASE(g.from_nv12);
    RELEASE(g.copy);
    RELEASE(g.to_window);
    RELEASE(g.sampler);
    RELEASE(g.sizes_cb);
    RELEASE(g.frame_cb);
    RELEASE(g.swap);
    RELEASE(g.ctx);
    RELEASE(g.device);
}

static ID3D11Buffer *create_constants(UINT size) {
    D3D11_BUFFER_DESC bd = { size, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0 };
    ID3D11Buffer *out = NULL;
    ID3D11Device_CreateBuffer(g.device, &bd, NULL, &out);
    return out;
}

// Creates the device on the fastest graphics card.
static int create_device(void) {
    if (g.device) return 1;
    IDXGIAdapter *adapter = kw_fast_adapter();
    const D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_11_0;
    HRESULT hr = D3D11CreateDevice(adapter, adapter ? D3D_DRIVER_TYPE_UNKNOWN : D3D_DRIVER_TYPE_HARDWARE, NULL,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT, &level, 1, D3D11_SDK_VERSION, &g.device, NULL, &g.ctx);
    RELEASE(adapter);
    if (FAILED(hr)) return 0;
    ID3D11Device_CreateVertexShader(g.device, a4k_frame_vs, sizeof(a4k_frame_vs), NULL, &g.vs);
    ID3D11Device_CreatePixelShader(g.device, a4k_frame_from_nv12, sizeof(a4k_frame_from_nv12), NULL, &g.from_nv12);
    ID3D11Device_CreatePixelShader(g.device, a4k_frame_copy, sizeof(a4k_frame_copy), NULL, &g.copy);
    ID3D11Device_CreatePixelShader(g.device, a4k_frame_to_window, sizeof(a4k_frame_to_window), NULL, &g.to_window);
    D3D11_SAMPLER_DESC sd = {0};
    sd.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    sd.AddressU = sd.AddressV = sd.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    sd.MaxAnisotropy = 1;
    sd.ComparisonFunc = D3D11_COMPARISON_NEVER;
    ID3D11Device_CreateSamplerState(g.device, &sd, &g.sampler);
    g.sizes_cb = create_constants(A4K_MAX_INPUTS * 4 * sizeof(float));
    g.frame_cb = create_constants(sizeof(FrameConstants));
    if (g.vs && g.from_nv12 && g.copy && g.to_window && g.sampler && g.sizes_cb && g.frame_cb) return 1;
    release_device();
    return 0;
}

static ID3D11PixelShader *shader_for(const A4kPass *pass) {
    for (int i = 0; i < g.shader_count; i++) {
        if (g.shaders[i].code == pass->code) return g.shaders[i].shader;
    }
    if (g.shader_count == COUNT(g.shaders)) return NULL;
    ID3D11PixelShader *shader = NULL;
    if (FAILED(ID3D11Device_CreatePixelShader(g.device, pass->code, pass->code_size, NULL, &shader))) return NULL;
    g.shaders[g.shader_count].code = pass->code;
    g.shaders[g.shader_count++].shader = shader;
    return shader;
}

// A free texture of this size, or -1.
static int take_texture(int w, int h) {
    int empty = -1;
    for (int i = 0; i < A4K_MAX_TEXTURES; i++) {
        PoolTexture *t = &g.pool[i];
        if (t->texture && !t->in_use && t->w == w && t->h == h) {
            t->in_use = t->touched = 1;
            return i;
        }
        if (!t->texture && empty < 0) empty = i;
    }
    if (empty < 0) return -1;
    PoolTexture *t = &g.pool[empty];
    D3D11_TEXTURE2D_DESC td = { (UINT)w, (UINT)h, 1, 1, DXGI_FORMAT_R16G16B16A16_FLOAT, { 1, 0 }, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET, 0, 0 };
    if (FAILED(ID3D11Device_CreateTexture2D(g.device, &td, NULL, &t->texture)) ||
        FAILED(ID3D11Device_CreateShaderResourceView(g.device, (ID3D11Resource *)t->texture, NULL, &t->view)) ||
        FAILED(ID3D11Device_CreateRenderTargetView(g.device, (ID3D11Resource *)t->texture, NULL, &t->target))) {
        RELEASE(t->view);
        RELEASE(t->texture);
        return -1;
    }
    t->w = w;
    t->h = h;
    t->in_use = t->touched = 1;
    return empty;
}

static NamedTexture *find_name(const char *name) {
    for (int i = 0; i < g.name_count; i++) {
        if (strcmp(g.names[i].name, name) == 0) return &g.names[i];
    }
    return NULL;
}

// Gives `name` a new texture. The one it had becomes free.
static void set_name(const char *name, int texture) {
    NamedTexture *n = find_name(name);
    if (n) {
        g.pool[n->texture].in_use = 0;
        n->texture = texture;
    } else {
        g.names[g.name_count].name = name;
        g.names[g.name_count++].texture = texture;
    }
}

static void draw(ID3D11PixelShader *shader, ID3D11ShaderResourceView *const *inputs, int count, ID3D11RenderTargetView *target, float x, float y, float w, float h) {
    ID3D11ShaderResourceView *none[A4K_MAX_INPUTS] = {0};
    D3D11_VIEWPORT vp = { x, y, w, h, 0.0f, 1.0f };
    // The target may still be bound as an input.
    ID3D11DeviceContext_PSSetShaderResources(g.ctx, 0, A4K_MAX_INPUTS, none);
    ID3D11DeviceContext_OMSetRenderTargets(g.ctx, 1, &target, NULL);
    ID3D11DeviceContext_RSSetViewports(g.ctx, 1, &vp);
    ID3D11DeviceContext_PSSetShader(g.ctx, shader, NULL, 0);
    ID3D11DeviceContext_PSSetShaderResources(g.ctx, 0, (UINT)count, inputs);
    ID3D11DeviceContext_Draw(g.ctx, 3, 0);
}

static int run_pass(const A4kPass *pass) {
    ID3D11ShaderResourceView *views[A4K_MAX_INPUTS] = {0};
    float sizes[A4K_MAX_INPUTS][4] = {{0}};
    for (int i = 0; i < pass->input_count; i++) {
        NamedTexture *n = find_name(pass->inputs[i]);
        if (!n) return 0;
        const PoolTexture *t = &g.pool[n->texture];
        views[i] = t->view;
        sizes[i][0] = (float)t->w;
        sizes[i][1] = (float)t->h;
        sizes[i][2] = 1.0f / (float)t->w;
        sizes[i][3] = 1.0f / (float)t->h;
    }
    NamedTexture *like = find_name(pass->size_of);
    ID3D11PixelShader *shader = shader_for(pass);
    if (!like || !shader) return 0;
    int w = g.pool[like->texture].w * pass->scale;
    int h = g.pool[like->texture].h * pass->scale;
    int out = take_texture(w, h);
    if (out < 0) return 0;
    ID3D11DeviceContext_UpdateSubresource(g.ctx, (ID3D11Resource *)g.sizes_cb, 0, NULL, sizes, 0, 0);
    draw(shader, views, pass->input_count, g.pool[out].target, 0, 0, (float)w, (float)h);
    set_name(pass->output, out);
    return 1;
}

static int run_shader(const A4kPass *passes, int count, int at_end) {
    for (int i = 0; i < count; i++) {
        if (passes[i].at_end == at_end && !run_pass(&passes[i])) return 0;
    }
    // Only the picture and the limits for the end outlive a shader.
    int kept = 0;
    for (int i = 0; i < g.name_count; i++) {
        if (strcmp(g.names[i].name, "MAIN") == 0 || strcmp(g.names[i].name, "STATSMAX") == 0) {
            g.names[kept++] = g.names[i];
        } else {
            g.pool[g.names[i].texture].in_use = 0;
        }
    }
    g.name_count = kept;
    return 1;
}
#define RUN(passes) run_shader(passes, COUNT(passes), 0)

static const PoolTexture *picture(void) {
    return &g.pool[find_name("MAIN")->texture];
}

static int resize_picture(int w, int h) {
    int out = take_texture(w, h);
    if (out < 0) return 0;
    ID3D11ShaderResourceView *view = picture()->view;
    draw(g.copy, &view, 1, g.pool[out].target, 0, 0, (float)w, (float)h);
    set_name("MAIN", out);
    return 1;
}

static int worth_doubling(int out_w, int out_h) {
    return (float)out_w / (float)picture()->w > 1.2f && (float)out_h / (float)picture()->h > 1.2f;
}

// The presets of Anime4K, in the order of its instructions for mpv. A picture that is large enough is
// only restored.
static int run_preset(int mode, int high, int src_w, int src_h, int out_w, int out_h) {
    int ok = RUN(a4k_clamp);
    if (mode == 1) ok = ok && (high ? RUN(a4k_restore_vl) : RUN(a4k_restore_m));
    if (mode == 2) ok = ok && (high ? RUN(a4k_restore_soft_vl) : RUN(a4k_restore_soft_m));
    if (ok && worth_doubling(out_w, out_h)) {
        if (mode == 3) {
            ok = high ? RUN(a4k_upscale_denoise_vl) : RUN(a4k_upscale_denoise_m);
        } else {
            ok = high ? RUN(a4k_upscale_vl) : RUN(a4k_upscale_m);
        }
    }
    // Not larger than needed between the two steps.
    float rx = (float)out_w / (float)src_w, ry = (float)out_h / (float)src_h;
    if (ok && rx < 2.0f && ry < 2.0f && rx > 1.2f && ry > 1.2f) {
        ok = resize_picture(out_w, out_h);
    } else if (ok && rx < 4.0f && ry < 4.0f && rx > 2.4f && ry > 2.4f) {
        ok = resize_picture((out_w + 1) / 2, (out_h + 1) / 2);
    }
    if (ok && worth_doubling(out_w, out_h)) ok = high ? RUN(a4k_upscale_m) : RUN(a4k_upscale_s);
    return ok && run_shader(a4k_clamp, COUNT(a4k_clamp), 1);
}

static ID3D11ShaderResourceView *create_plane(DXGI_FORMAT format, int w, int h, ID3D11Texture2D **out) {
    D3D11_TEXTURE2D_DESC td = { (UINT)w, (UINT)h, 1, 1, format, { 1, 0 }, D3D11_USAGE_DEFAULT, D3D11_BIND_SHADER_RESOURCE, 0, 0 };
    ID3D11ShaderResourceView *view = NULL;
    if (SUCCEEDED(ID3D11Device_CreateTexture2D(g.device, &td, NULL, out))) {
        ID3D11Device_CreateShaderResourceView(g.device, (ID3D11Resource *)*out, NULL, &view);
    }
    return view;
}

// Copies the picture part of an NV12 frame to the graphics card.
static int upload(const uint8_t *nv12, const FrameFormat *f) {
    int cw = (f->width + 1) / 2, ch = (f->height + 1) / 2;
    if (g.plane_w != f->width || g.plane_h != f->height) {
        RELEASE(g.luma_view);
        RELEASE(g.chroma_view);
        RELEASE(g.luma);
        RELEASE(g.chroma);
        g.luma_view = create_plane(DXGI_FORMAT_R8_UNORM, f->width, f->height, &g.luma);
        g.chroma_view = create_plane(DXGI_FORMAT_R8G8_UNORM, cw, ch, &g.chroma);
        g.plane_w = f->width;
        g.plane_h = f->height;
    }
    if (!g.luma_view || !g.chroma_view) return 0;
    const uint8_t *y = nv12 + (size_t)f->top * f->stride + f->left;
    const uint8_t *c = nv12 + (size_t)f->rows * f->stride + (size_t)(f->top / 2) * f->stride + (f->left & ~1);
    ID3D11DeviceContext_UpdateSubresource(g.ctx, (ID3D11Resource *)g.luma, 0, NULL, y, (UINT)f->stride, 0);
    ID3D11DeviceContext_UpdateSubresource(g.ctx, (ID3D11Resource *)g.chroma, 0, NULL, c, (UINT)f->stride, 0);
    return 1;
}

static double shape_of(const FrameFormat *f) {
    return (double)f->width * f->pixel_aspect / (double)f->height;
}

// Draws the uploaded frame into `target`, which is `win_w` by `win_h`, with black around it.
static int render(const FrameFormat *f, int mode, int high, ID3D11RenderTargetView *target, int win_w, int win_h) {
    int out_w, out_h;
    kw_fit_picture(g.drawn_fit, shape_of(f), win_w, win_h, &out_w, &out_h);
    if (out_w < 1 || out_h < 1) return 1;

    for (int i = 0; i < A4K_MAX_TEXTURES; i++) g.pool[i].in_use = g.pool[i].touched = 0;
    g.name_count = 0;

    ID3D11DeviceContext_IASetPrimitiveTopology(g.ctx, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ID3D11DeviceContext_VSSetShader(g.ctx, g.vs, NULL, 0);
    ID3D11DeviceContext_PSSetSamplers(g.ctx, 0, 1, &g.sampler);
    ID3D11Buffer *cbs[2] = { g.sizes_cb, g.frame_cb };
    ID3D11DeviceContext_PSSetConstantBuffers(g.ctx, 0, 2, cbs);

    float kr = f->bt601 ? 0.299f : 0.2126f, kb = f->bt601 ? 0.114f : 0.0722f;
    float kg = 1.0f - kr - kb;
    float luma = f->full_range ? 1.0f : 255.0f / 219.0f;
    float color = f->full_range ? 1.0f : 255.0f / 224.0f;
    int cw = (f->width + 1) / 2, ch = (f->height + 1) / 2;
    // As video cards do it: brightness adds up to 100 steps of 8-bit luma.
    float contrast = g.drawn_adjust[1];
    float add = (g.drawn_adjust[0] - 1.0f) * 100.0f / 255.0f * luma;
    float dark = f->full_range ? 0.0f : -16.0f / 219.0f;
    luma *= contrast;
    color *= contrast * g.drawn_adjust[2];
    FrameConstants k = {
        { (float)f->width / (float)(cw * 2), (float)f->height / (float)(ch * 2) },
        { 0.25f / (float)cw, 0.0f },
        { luma, dark * contrast + add, color, -128.0f / 255.0f * color },
        { 2.0f * (1.0f - kr), -2.0f * kb * (1.0f - kb) / kg, -2.0f * kr * (1.0f - kr) / kg, 2.0f * (1.0f - kb) },
        { 0 }, { (float)out_w, (float)out_h },
    };
    ID3D11DeviceContext_UpdateSubresource(g.ctx, (ID3D11Resource *)g.frame_cb, 0, NULL, &k, 0, 0);
    int first = take_texture(f->width, f->height);
    if (first < 0) return 0;
    ID3D11ShaderResourceView *planes[2] = { g.luma_view, g.chroma_view };
    draw(g.from_nv12, planes, 2, g.pool[first].target, 0, 0, (float)f->width, (float)f->height);
    set_name("MAIN", first);

    if (mode > 0 && !run_preset(mode, high, f->width, f->height, out_w, out_h)) return 0;

    const PoolTexture *done = picture();
    k.from_size[0] = (float)done->w;
    k.from_size[1] = (float)done->h;
    ID3D11DeviceContext_UpdateSubresource(g.ctx, (ID3D11Resource *)g.frame_cb, 0, NULL, &k, 0, 0);
    const float black[4] = { 0, 0, 0, 1 };
    ID3D11DeviceContext_ClearRenderTargetView(g.ctx, target, black);
    draw(g.to_window, &done->view, 1, target, (float)((win_w - out_w) / 2), (float)((win_h - out_h) / 2), (float)out_w, (float)out_h);

    // Textures of an earlier window size or preset.
    for (int i = 0; i < A4K_MAX_TEXTURES; i++) {
        PoolTexture *t = &g.pool[i];
        if (!t->texture || t->touched) continue;
        RELEASE(t->target);
        RELEASE(t->view);
        RELEASE(t->texture);
    }
    return 1;
}

#ifndef A4K_NO_WINDOW

// Draws to the window. Returns 0 when Direct3D has failed.
static int present(const FrameFormat *f, int mode, int high) {
    RECT rc = {0};
    GetClientRect(g.hwnd, &rc);
    if (rc.right < 1 || rc.bottom < 1) return 1;
    if (!g.swap) {
        IDXGIDevice1 *dxgi = NULL;
        IDXGIAdapter *adapter = NULL;
        IDXGIFactory *factory = NULL;
        // The older way to present: a window region cuts holes only into that.
        DXGI_SWAP_CHAIN_DESC sd = {0};
        sd.BufferDesc.Width = (UINT)rc.right;
        sd.BufferDesc.Height = (UINT)rc.bottom;
        sd.BufferDesc.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
        sd.SampleDesc.Count = 1;
        sd.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        sd.BufferCount = 1;
        sd.OutputWindow = g.hwnd;
        sd.Windowed = TRUE;
        sd.SwapEffect = DXGI_SWAP_EFFECT_DISCARD;
        if (SUCCEEDED(ID3D11Device_QueryInterface(g.device, &IID_IDXGIDevice1, (void **)&dxgi))) {
            IDXGIDevice1_SetMaximumFrameLatency(dxgi, 1);
            if (SUCCEEDED(IDXGIDevice1_GetAdapter(dxgi, &adapter)) && SUCCEEDED(IDXGIAdapter_GetParent(adapter, &IID_IDXGIFactory, (void **)&factory))) {
                IDXGIFactory_CreateSwapChain(factory, (IUnknown *)g.device, &sd, &g.swap);
                IDXGIFactory_MakeWindowAssociation(factory, g.hwnd, DXGI_MWA_NO_WINDOW_CHANGES | DXGI_MWA_NO_ALT_ENTER);
            }
        }
        RELEASE(factory);
        RELEASE(adapter);
        RELEASE(dxgi);
        if (!g.swap) return 0;
    } else {
        DXGI_SWAP_CHAIN_DESC sd = {0};
        IDXGISwapChain_GetDesc(g.swap, &sd);
        if (sd.BufferDesc.Width != (UINT)rc.right || sd.BufferDesc.Height != (UINT)rc.bottom) {
            ID3D11DeviceContext_OMSetRenderTargets(g.ctx, 0, NULL, NULL);
            if (FAILED(IDXGISwapChain_ResizeBuffers(g.swap, 0, (UINT)rc.right, (UINT)rc.bottom, DXGI_FORMAT_UNKNOWN, 0))) return 0;
        }
    }
    ID3D11Texture2D *back = NULL;
    ID3D11RenderTargetView *target = NULL;
    int ok = 0;
    if (SUCCEEDED(IDXGISwapChain_GetBuffer(g.swap, 0, &IID_ID3D11Texture2D, (void **)&back)) &&
        SUCCEEDED(ID3D11Device_CreateRenderTargetView(g.device, (ID3D11Resource *)back, NULL, &target))) {
        ok = render(f, mode, high, target, rc.right, rc.bottom);
    }
    ID3D11DeviceContext_OMSetRenderTargets(g.ctx, 0, NULL, NULL);
    RELEASE(target);
    RELEASE(back);
    return ok && SUCCEEDED(IDXGISwapChain_Present(g.swap, 0, 0));
}

// Draws all of the picture on its own, and keeps the pixels in `g.shot`.
static void take_shot(const FrameFormat *f, int mode, int high) {
    int w = (int)((double)f->height * shape_of(f) + 0.5), h = f->height;
    // Anime4K has more to show than the file has.
    if (mode > 0 && w <= 2048 && h <= 2048) { w *= 2; h *= 2; }
    D3D11_TEXTURE2D_DESC td = {0};
    td.Width = (UINT)w;
    td.Height = (UINT)h;
    td.MipLevels = td.ArraySize = td.SampleDesc.Count = 1;
    td.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
    td.BindFlags = D3D11_BIND_RENDER_TARGET;
    ID3D11Texture2D *drawn = NULL, *copy = NULL;
    ID3D11RenderTargetView *target = NULL;
    uint8_t *pixels = NULL;
    int fit = g.drawn_fit;
    g.drawn_fit = 0;
    if (SUCCEEDED(ID3D11Device_CreateTexture2D(g.device, &td, NULL, &drawn)) &&
        SUCCEEDED(ID3D11Device_CreateRenderTargetView(g.device, (ID3D11Resource *)drawn, NULL, &target)) &&
        render(f, mode, high, target, w, h)) {
        td.BindFlags = 0;
        td.Usage = D3D11_USAGE_STAGING;
        td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        D3D11_MAPPED_SUBRESOURCE map;
        if (SUCCEEDED(ID3D11Device_CreateTexture2D(g.device, &td, NULL, &copy))) {
            ID3D11DeviceContext_CopyResource(g.ctx, (ID3D11Resource *)copy, (ID3D11Resource *)drawn);
            if (SUCCEEDED(ID3D11DeviceContext_Map(g.ctx, (ID3D11Resource *)copy, 0, D3D11_MAP_READ, 0, &map))) {
                pixels = malloc((size_t)w * (size_t)h * 4);
                for (int y = 0; pixels && y < h; y++) memcpy(pixels + (size_t)y * (size_t)w * 4, (uint8_t *)map.pData + (size_t)y * map.RowPitch, (size_t)w * 4);
                ID3D11DeviceContext_Unmap(g.ctx, (ID3D11Resource *)copy, 0);
            }
        }
    }
    g.drawn_fit = fit;
    ID3D11DeviceContext_OMSetRenderTargets(g.ctx, 0, NULL, NULL);
    RELEASE(copy);
    RELEASE(target);
    RELEASE(drawn);
    EnterCriticalSection(&g.lock);
    free(g.shot);
    g.shot = pixels;
    g.shot_w = w;
    g.shot_h = h;
    LeaveCriticalSection(&g.lock);
}

static DWORD WINAPI prepare_main(LPVOID arg) {
    (void)arg;
    create_device();
    kw_prepare_graphics_decoder();
    return 0;
}

static DWORD WINAPI render_main(LPVOID arg) {
    (void)arg;
    if (g.preparing) WaitForSingleObject(g.preparing, INFINITE);
    uint8_t *mine = NULL;
    size_t mine_cap = 0;
    FrameFormat format = {0};
    int have = 0;
    int told = 0;
    int failures = 0;
    for (;;) {
        WaitForSingleObject(g.wake, INFINITE);
        EnterCriticalSection(&g.lock);
        int quit = g.quit, mode = g.mode, high = g.high;
        memcpy(g.drawn_adjust, g.adjust, sizeof(g.adjust));
        g.drawn_fit = g.fit;
        int shot = g.shot_wanted;
        int fresh = g.frame_is_new;
        if (fresh) {
            // Swap the buffers, so that the next frame can arrive while this one is drawn.
            uint8_t *bytes = g.frame;
            size_t cap = g.frame_cap;
            g.frame = mine;
            g.frame_cap = mine_cap;
            mine = bytes;
            mine_cap = cap;
            format = g.format;
            g.frame_is_new = 0;
        }
        LeaveCriticalSection(&g.lock);
        if (quit) break;
        if (fresh) have = 1;
        if (!have) continue;
        int ok = create_device() && ((!fresh && g.luma_view) || upload(mine, &format));
        // The driver may take seconds to prepare a preset the first time. Show the plain picture until then.
        int preset = 1 << (mode * 2 + high);
        if (ok && mode > 0 && !(g.prepared & preset)) ok = present(&format, 0, 0);
        ok = ok && present(&format, mode, high);
        if (ok) g.prepared |= preset;
        if (ok && !told) told = PostMessageW(GetParent(g.hwnd), KW_FIRST_FRAME, (WPARAM)g.hwnd, 0);
        if (ok && shot) {
            take_shot(&format, mode, high);
            EnterCriticalSection(&g.lock);
            g.shot_wanted = 0;
            LeaveCriticalSection(&g.lock);
            SetEvent(g.shot_done);
        }
        if (ok) {
            failures = 0;
        } else {
            // The driver may have restarted. Try again with a new device, but not forever.
            release_device();
            if (++failures == 3) {
                EnterCriticalSection(&g.lock);
                g.broken = g.given_up = 1;
                LeaveCriticalSection(&g.lock);
                break;
            }
            SetEvent(g.wake);
        }
    }
    // The device stays for the next file; the window does not.
    if (g.ctx) ID3D11DeviceContext_ClearState(g.ctx);
    RELEASE(g.swap);
    if (g.ctx) ID3D11DeviceContext_Flush(g.ctx);
    free(mine);
    return 0;
}

// ---- Frames from Media Foundation ----

// Two numbers that Media Foundation packs into one attribute.
static int read_pair(IMFMediaType *type, REFGUID key, UINT32 *a, UINT32 *b) {
    UINT64 both = 0;
    if (FAILED(IMFMediaType_GetUINT64(type, key, &both))) return 0;
    *a = (UINT32)(both >> 32);
    *b = (UINT32)both;
    return *a > 0 && *b > 0;
}

static int aspect_and_color(IMFMediaType *type, FrameFormat *f) {
    UINT32 a = 0, b = 0, v = 0;
    if (read_pair(type, &MF_MT_PIXEL_ASPECT_RATIO, &a, &b)) f->pixel_aspect = (float)a / (float)b;
    if (SUCCEEDED(IMFMediaType_GetUINT32(type, &MF_MT_YUV_MATRIX, &v)) && v != MFVideoTransferMatrix_Unknown) f->bt601 = v == MFVideoTransferMatrix_BT601;
    if (SUCCEEDED(IMFMediaType_GetUINT32(type, &MF_MT_VIDEO_NOMINAL_RANGE, &v)) && v != MFNominalRange_Unknown) f->full_range = v == MFNominalRange_0_255;
    if (!read_pair(type, &MF_MT_FRAME_SIZE, &a, &b)) return 0;
    f->width = (int)a;
    f->height = (int)b;
    return 1;
}

// How the decoder lays out a frame of `size` bytes. It may change after the first ones are decoded.
static int read_format(size_t size, FrameFormat *f) {
    memset(f, 0, sizeof(*f));
    f->pixel_aspect = 1.0f;
    int ok = 0;
    if (g.source_type) {
        UINT32 w = 0, h = 0;
        read_pair(g.source_type, &MF_MT_FRAME_SIZE, &w, &h);
        f->bt601 = h > 0 && h < 720;
        ok = aspect_and_color(g.source_type, f);
    }
    IMFMediaType *type = NULL;
    if (g.decoder && SUCCEEDED(IMFTransform_GetOutputCurrentType(g.decoder, 0, &type)) && type) {
        ok = aspect_and_color(type, f) || ok;
        f->rows = f->height;
        f->stride = f->width;
        MFVideoArea area = {0};
        if (SUCCEEDED(IMFMediaType_GetBlob(type, &MF_MT_MINIMUM_DISPLAY_APERTURE, (UINT8 *)&area, sizeof(area), NULL)) && area.Area.cx > 0 && area.Area.cy > 0) {
            f->left = area.OffsetX.value;
            f->top = area.OffsetY.value;
            f->width = area.Area.cx;
            f->height = area.Area.cy;
        }
        IMFMediaType_Release(type);
    } else {
        f->rows = f->height;
        f->stride = f->width;
    }
    if (!ok) return 0;
    // Rows may be padded.
    size_t lines = (size_t)f->rows + (size_t)(f->rows + 1) / 2;
    if (size / lines > (size_t)f->stride) f->stride = (int)(size / lines);
    return f->left >= 0 && f->top >= 0 && f->left + f->width <= f->stride && f->top + f->height <= f->rows && lines * (size_t)f->stride <= size;
}

static HRESULT STDMETHODCALLTYPE cb_query(IMFSampleGrabberSinkCallback *self, REFIID iid, void **out) {
    if (IsEqualIID(iid, &IID_IUnknown) || IsEqualIID(iid, &IID_IMFClockStateSink) || IsEqualIID(iid, &IID_IMFSampleGrabberSinkCallback)) {
        *out = self;
        return S_OK;
    }
    *out = NULL;
    return E_NOINTERFACE;
}
// One object for as long as the app runs.
static ULONG STDMETHODCALLTYPE cb_ref(IMFSampleGrabberSinkCallback *self) { (void)self; return 1; }
static HRESULT STDMETHODCALLTYPE cb_start(IMFSampleGrabberSinkCallback *self, MFTIME at, LONGLONG offset) { (void)self; (void)at; (void)offset; return S_OK; }
static HRESULT STDMETHODCALLTYPE cb_time(IMFSampleGrabberSinkCallback *self, MFTIME at) { (void)self; (void)at; return S_OK; }
static HRESULT STDMETHODCALLTYPE cb_rate(IMFSampleGrabberSinkCallback *self, MFTIME at, float rate) { (void)self; (void)at; (void)rate; return S_OK; }
static HRESULT STDMETHODCALLTYPE cb_clock(IMFSampleGrabberSinkCallback *self, IMFPresentationClock *clock) { (void)self; (void)clock; return S_OK; }
static HRESULT STDMETHODCALLTYPE cb_shutdown(IMFSampleGrabberSinkCallback *self) { (void)self; return S_OK; }

static int ends_before(LONGLONG time, LONGLONG duration, LONGLONG from) {
    return time + (duration > 0 ? duration : 400000) <= from;
}

// Whether a frame only leads up to the place of the last jump.
int kw_a4k_leads_up(LONGLONG time, LONGLONG duration) {
    EnterCriticalSection(&g.lock);
    int early = ends_before(time, duration, g.from_time);
    LeaveCriticalSection(&g.lock);
    return early;
}

static HRESULT STDMETHODCALLTYPE on_frame(IMFSampleGrabberSinkCallback *self, REFGUID major, DWORD flags, LONGLONG time, LONGLONG duration, const BYTE *bytes, DWORD size) {
    (void)self; (void)major; (void)flags;
    ULONGLONG tick = GetTickCount64();
    // After a jump, late frames come all at once. Those are no sign of a slow graphics card.
    int in_time = (LONGLONG)(tick - g.last_tick) * 20000 > time - g.last_time;
    g.last_time = time;
    g.last_tick = tick;
    if (size != g.known_size) {
        FrameFormat f;
        if (!read_format(size, &f)) return S_OK;
        g.known = f;
        g.known_size = size;
    }
    EnterCriticalSection(&g.lock);
    if (ends_before(time, duration, g.from_time) || (g.still && g.still_done)) {
        LeaveCriticalSection(&g.lock);
        return S_OK;
    }
    if (g.frame_cap < size) {
        uint8_t *grown = (uint8_t *)realloc(g.frame, size);
        if (grown) {
            g.frame = grown;
            g.frame_cap = size;
        }
    }
    if (g.frame_cap >= size) {
        memcpy(g.frame, bytes, size);
        if (in_time) {
            g.arrived++;
            if (g.frame_is_new) g.skipped++;
        }
        g.frame_is_new = 1;
        g.still_done = 1;
        g.format = g.known;
    }
    LeaveCriticalSection(&g.lock);
    SetEvent(g.wake);
    return S_OK;
}

static IMFSampleGrabberSinkCallbackVtbl g_callback_vtbl = {
    cb_query, cb_ref, cb_ref, cb_start, cb_time, cb_time, cb_time, cb_rate, cb_clock, on_frame, cb_shutdown,
};
static IMFSampleGrabberSinkCallback g_callback = { &g_callback_vtbl };

// ---- Called from the UI thread ----

static LRESULT CALLBACK surface_wndproc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
    switch (msg) {
        case WM_NCHITTEST:
            return HTTRANSPARENT; // The video window handles the mouse.
        case WM_ERASEBKGND:
            return 1;
        case WM_PAINT:
            ValidateRect(hwnd, NULL);
            SetEvent(g.wake);
            return 0;
        default:
            return DefWindowProcW(hwnd, msg, wp, lp);
    }
}

static int adjusted(void) {
    return g.adjust[0] != 1.0f || g.adjust[1] != 1.0f || g.adjust[2] != 1.0f;
}

int kw_a4k_wanted(void) {
    return g.lock_ready && !g.given_up && (g.ready || g.mode != 0 || adjusted());
}

// Creates the sink for a video stream in place of the renderer of Windows, or returns NULL.
IMFActivate *kw_a4k_create_sink(IMFStreamDescriptor *sd) {
    if (!g.lock_ready) return NULL;
    IMFMediaTypeHandler *handler = NULL;
    IMFMediaType *type = NULL, *source = NULL;
    IMFActivate *activate = NULL;
    if (SUCCEEDED(IMFStreamDescriptor_GetMediaTypeHandler(sd, &handler))) {
        IMFMediaTypeHandler_GetCurrentMediaType(handler, &source);
        IMFMediaTypeHandler_Release(handler);
    }
    UINT32 transfer = 0;
    if (source) IMFMediaType_GetUINT32(source, &MF_MT_TRANSFER_FUNCTION, &transfer);
    // Anime4K knows only the colors of normal video, not HDR.
    int hdr = transfer == 15 || transfer == 16;
    if (!hdr && SUCCEEDED(MFCreateMediaType(&type))) {
        IMFMediaType_SetGUID(type, &MF_MT_MAJOR_TYPE, &MFMediaType_Video);
        IMFMediaType_SetGUID(type, &MF_MT_SUBTYPE, &MFVideoFormat_NV12);
        if (FAILED(MFCreateSampleGrabberSinkActivate(type, &g_callback, &activate))) activate = NULL;
        IMFMediaType_Release(type);
    }
    if (activate) {
        RELEASE(g.source_type);
        g.source_type = source;
    } else if (source) {
        IMFMediaType_Release(source);
    }
    return activate;
}

static void finish_preparing(void) {
    if (!g.preparing) return;
    WaitForSingleObject(g.preparing, INFINITE);
    CloseHandle(g.preparing);
    g.preparing = NULL;
}

// Lets the decoder of the video use the graphics card, when it hands its frames straight to the filter.
static void use_graphics_decoder(IMFTopology *topo) {
    WORD count = 0;
    IMFTopology_GetNodeCount(topo, &count);
    for (WORD i = 0; i < count; i++) {
        IMFTopologyNode *node = NULL, *after = NULL;
        IUnknown *object = NULL, *taker = NULL;
        IMFTransform *mft = NULL;
        DWORD port = 0;
        if (FAILED(IMFTopology_GetNode(topo, i, &node))) continue;
        if (SUCCEEDED(IMFTopologyNode_GetObject(node, &object)) && SUCCEEDED(IUnknown_QueryInterface(object, &IID_IMFTransform, (void **)&mft))
            && mft != g.decoder && SUCCEEDED(IMFTopologyNode_GetOutput(node, 0, &after, &port)) && SUCCEEDED(IMFTopologyNode_GetObject(after, &taker))
            && taker == (IUnknown *)g.decoder) {
            kw_decode_on_graphics_card(mft, g.decoder);
        }
        RELEASE(taker);
        RELEASE(after);
        RELEASE(mft);
        RELEASE(object);
        RELEASE(node);
    }
}

// Finds the decoder in front of the sink and starts drawing. Returns whether this session uses Anime4K.
int kw_a4k_start(IMFMediaSession *session, HWND parent) {
    if (!g.source_type || g.thread) return 0;
    IMFTopology *topo = NULL;
    IMFCollection *outputs = NULL;
    if (SUCCEEDED(IMFMediaSession_GetFullTopology(session, MFSESSION_GETFULLTOPOLOGY_CURRENT, 0, &topo)) && topo &&
        SUCCEEDED(IMFTopology_GetOutputNodeCollection(topo, &outputs))) {
        DWORD count = 0;
        IMFCollection_GetElementCount(outputs, &count);
        for (DWORD i = 0; i < count && !g.decoder; i++) {
            IMFTopologyNode *node = NULL, *before = NULL;
            IUnknown *object = NULL;
            DWORD port = 0;
            if (FAILED(IMFCollection_GetElement(outputs, i, (IUnknown **)&node))) continue;
            if (SUCCEEDED(IMFTopologyNode_GetInput(node, 0, &before, &port)) && SUCCEEDED(IMFTopologyNode_GetObject(before, &object))) {
                IMFTransform *mft = NULL;
                IMFMediaType *type = NULL;
                GUID major = {0};
                if (SUCCEEDED(IUnknown_QueryInterface(object, &IID_IMFTransform, (void **)&mft)) && SUCCEEDED(IMFTransform_GetOutputCurrentType(mft, 0, &type))) {
                    IMFMediaType_GetGUID(type, &MF_MT_MAJOR_TYPE, &major);
                }
                RELEASE(type);
                if (IsEqualGUID(&major, &MFMediaType_Video)) {
                    g.decoder = mft;
                } else {
                    RELEASE(mft);
                }
            }
            RELEASE(object);
            RELEASE(before);
            RELEASE(node);
        }
    }
    if (g.decoder) {
        finish_preparing();
        kw_prepare_graphics_decoder();
        use_graphics_decoder(topo);
    }
    RELEASE(outputs);
    RELEASE(topo);

    static int registered = 0;
    HINSTANCE hinst = GetModuleHandleW(NULL);
    if (!registered) {
        WNDCLASSW wc = {0};
        wc.lpfnWndProc = surface_wndproc;
        wc.hInstance = hinst;
        wc.lpszClassName = L"KinetoAnime4K";
        RegisterClassW(&wc);
        registered = 1;
    }
    RECT rc = {0};
    GetClientRect(parent, &rc);
    g.hwnd = CreateWindowExW(WS_EX_NOPARENTNOTIFY, L"KinetoAnime4K", L"", WS_CHILD | WS_VISIBLE, 0, 0, rc.right, rc.bottom, parent, NULL, hinst, NULL);
    if (!g.hwnd) return 0;
    // Below the picture from before. Drawing still reaches the screen, because neither window clips the other.
    SetWindowPos(g.hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
    g.quit = g.broken = 0;
    g.arrived = g.skipped = 0;
    g.from_time = 0;
    g.still = g.still_done = 0;
    g.thread = CreateThread(NULL, 0, render_main, NULL, 0, NULL);
    return g.thread != NULL;
}

// Call when frames no longer arrive.
void kw_a4k_fail(void) {
    EnterCriticalSection(&g.lock);
    g.broken = g.given_up = 1;
    LeaveCriticalSection(&g.lock);
}

// Call before a file is opened for this renderer, to have the graphics card ready in time.
void kw_a4k_prepare(void) {
    if (!kw_a4k_wanted() || g.thread || g.device || g.preparing) return;
    g.preparing = CreateThread(NULL, 0, prepare_main, NULL, 0, NULL);
}

// Call after the session has shut down.
void kw_a4k_stop(void) {
    if (!g.lock_ready) return;
    if (g.thread) {
        EnterCriticalSection(&g.lock);
        g.quit = 1;
        LeaveCriticalSection(&g.lock);
        SetEvent(g.wake);
        // Direct3D may send messages to the window, which belongs to this thread.
        while (MsgWaitForMultipleObjects(1, &g.thread, FALSE, INFINITE, QS_SENDMESSAGE) == WAIT_OBJECT_0 + 1) {
            MSG msg;
            PeekMessageW(&msg, NULL, 0, 0, PM_NOREMOVE | PM_QS_SENDMESSAGE);
        }
        CloseHandle(g.thread);
        g.thread = NULL;
    }
    if (g.hwnd) DestroyWindow(g.hwnd);
    g.hwnd = NULL;
    finish_preparing();
    // Otherwise the next video would be read with the size of this one, and stay black.
    RELEASE(g.decoder);
    RELEASE(g.source_type);
    g.known_size = 0;
    g.frame_is_new = 0;
}

static void make_lock(void);

void kw_a4k_set_fit(int fit) {
    make_lock();
    EnterCriticalSection(&g.lock);
    g.fit = fit;
    LeaveCriticalSection(&g.lock);
    SetEvent(g.wake);
}

// Width over height of the video that this renderer draws, or 0 before its first frame.
double kw_a4k_aspect(void) {
    if (!g.thread) return 0;
    EnterCriticalSection(&g.lock);
    double aspect = g.known_size && g.known.height > 0 ? shape_of(&g.known) : 0;
    LeaveCriticalSection(&g.lock);
    return aspect;
}

// The picture that shows now, as blue, green, red, and an unused byte for each pixel, or NULL. Free it.
uint8_t *kw_a4k_picture(int *w, int *h) {
    if (!g.thread) return NULL;
    ResetEvent(g.shot_done);
    EnterCriticalSection(&g.lock);
    g.shot_wanted = 1;
    LeaveCriticalSection(&g.lock);
    SetEvent(g.wake);
    HANDLE either[2] = { g.shot_done, g.thread };
    ULONGLONG until = GetTickCount64() + 3000;
    for (;;) {
        ULONGLONG now = GetTickCount64();
        // As in kw_a4k_stop, the thread may need this one to answer.
        if (now >= until || MsgWaitForMultipleObjects(2, either, FALSE, (DWORD)(until - now), QS_SENDMESSAGE) != WAIT_OBJECT_0 + 2) break;
        MSG msg;
        PeekMessageW(&msg, NULL, 0, 0, PM_NOREMOVE | PM_QS_SENDMESSAGE);
    }
    EnterCriticalSection(&g.lock);
    uint8_t *pixels = g.shot;
    *w = g.shot_w;
    *h = g.shot_h;
    g.shot = NULL;
    g.shot_wanted = 0;
    LeaveCriticalSection(&g.lock);
    return pixels;
}

int kw_a4k_running(void) {
    return g.thread != NULL;
}

HWND kw_a4k_window(void) {
    return g.hwnd;
}

// Tells of a jump to `time`. With `still`, only the frame there is shown.
void kw_a4k_jump(int64_t time, int still) {
    if (!g.thread) return;
    EnterCriticalSection(&g.lock);
    g.from_time = time;
    g.still = still;
    g.still_done = 0;
    LeaveCriticalSection(&g.lock);
}

// Whether the frame of a still jump has arrived.
int kw_a4k_still_done(void) {
    EnterCriticalSection(&g.lock);
    int done = g.still_done;
    LeaveCriticalSection(&g.lock);
    return done;
}

// Shows all frames again.
void kw_a4k_end_still(void) {
    if (!g.thread) return;
    EnterCriticalSection(&g.lock);
    g.still = 0;
    LeaveCriticalSection(&g.lock);
}

static void make_lock(void) {
    if (g.lock_ready) return;
    InitializeCriticalSection(&g.lock);
    g.wake = CreateEventW(NULL, FALSE, FALSE, NULL);
    g.shot_done = CreateEventW(NULL, TRUE, FALSE, NULL);
    g.adjust[0] = g.adjust[1] = g.adjust[2] = 1.0f;
    g.lock_ready = 1;
}

// Sets the colors of the picture. Each goes from 0 to 2, and 1 leaves it as it is. They show at once when
// this renderer draws the open video; see kineto_mf_needs_reopen.
void kineto_set_video_adjust(float brightness, float contrast, float saturation) {
    make_lock();
    EnterCriticalSection(&g.lock);
    g.adjust[0] = brightness;
    g.adjust[1] = contrast;
    g.adjust[2] = saturation;
    if (!adjusted()) g.given_up = 0;
    LeaveCriticalSection(&g.lock);
    // Draws a paused picture again.
    SetEvent(g.wake);
}

void kw_a4k_shutdown(void) {
    kw_a4k_stop();
    finish_preparing();
    release_device();
    kw_stop_graphics_decoder();
}

void kw_a4k_resize(int w, int h) {
    if (g.hwnd) SetWindowPos(g.hwnd, NULL, 0, 0, w, h, SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOMOVE);
    if (g.hwnd) SetEvent(g.wake);
}

// `mode` is 0 for off, or 1 to 3 for the modes A to C. Changes show at once when this renderer draws the
// open video; see kineto_mf_needs_reopen. With `ready`, this renderer draws also while it is off.
void kineto_set_anime4k(int32_t mode, int32_t high, int32_t ready) {
    make_lock();
    EnterCriticalSection(&g.lock);
    if (mode > 0) g.given_up = 0;
    g.mode = mode < 0 || mode > 3 ? 0 : mode;
    g.high = high ? 1 : 0;
    g.ready = ready ? 1 : 0;
    g.arrived = g.skipped = 0;
    LeaveCriticalSection(&g.lock);
    SetEvent(g.wake);
}

// 0 when Windows draws the open video, 1 when this renderer does, 2 when the graphics card is too slow for it,
// and -1 when Direct3D has failed.
int32_t kineto_anime4k_state(void) {
    if (!g.thread) return 0;
    EnterCriticalSection(&g.lock);
    int state = g.broken ? -1 : 1;
    if (g.arrived >= 120) {
        if (state == 1 && g.skipped * 5 > g.arrived) state = 2;
        g.arrived = g.skipped = 0;
    }
    LeaveCriticalSection(&g.lock);
    return state;
}

#endif
