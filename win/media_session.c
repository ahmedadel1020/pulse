// Media Foundation playback: opening files, transport, volume, speed, and position.
#include "kineto_internal.h"

uint64_t kineto_mf_position_ms(void);

static void cancel_seek(void) {
    kw_ctx.seek_active = 0;
    kw_ctx.seek_queued = 0;
    kw_ctx.seek_settling = 0;
    kw_ctx.ended = 0;
    kw_ctx.still_active = 0;
}

static void release_session(void) {
    if (kw_ctx.session) {
        IMFMediaSession_Close(kw_ctx.session);
        IMFMediaSession_Shutdown(kw_ctx.session);
    }
    if (kw_ctx.source) {
        IMFMediaSource_Shutdown(kw_ctx.source);
    }
    kw_a4k_stop();
    if (kw_ctx.rate_ctrl) { IMFRateControl_Release(kw_ctx.rate_ctrl); kw_ctx.rate_ctrl = NULL; }
    if (kw_ctx.video_display) { IMFVideoDisplayControl_Release(kw_ctx.video_display); kw_ctx.video_display = NULL; }
    if (kw_ctx.audio_vol) { IMFSimpleAudioVolume_Release(kw_ctx.audio_vol); kw_ctx.audio_vol = NULL; }
    if (kw_ctx.clock) { IMFPresentationClock_Release(kw_ctx.clock); kw_ctx.clock = NULL; }
    if (kw_ctx.source) { IMFMediaSource_Release(kw_ctx.source); kw_ctx.source = NULL; }
    if (kw_ctx.session) { IMFMediaSession_Release(kw_ctx.session); kw_ctx.session = NULL; }
    kw_ctx.has_session = 0;
    kw_ctx.has_video = 0;
    kw_ctx.has_audio = 0;
    kw_ctx.has_equalizer = 0;
    kw_ctx.audio_number = 0;
    kw_ctx.play_from_100ns = 0;
    kw_ctx.missing_audio = 0;
    kw_ctx.is_playing = 0;
    kw_ctx.duration_100ns = 0;
    kw_ctx.last_pos_100ns = 0;
    kw_ctx.starts_pending = 0;
    cancel_seek();
    if (kw_holding()) return;
    if (kw_ctx.sub_hwnd) ShowWindow(kw_ctx.sub_hwnd, SW_HIDE);
    if (kw_ctx.video_hwnd) ShowWindow(kw_ctx.video_hwnd, SW_HIDE);
}

// The volume to play at: zero while muted.
float kw_effective_volume(void) {
    if (kw_ctx.muted || kw_ctx.still_active || kw_ctx.volume < 0.0f) return 0.0f;
    return kw_ctx.volume > 1.0f ? 1.0f : kw_ctx.volume;
}

static void apply_audio_volume(void) {
    if (!kw_ctx.audio_vol && kw_ctx.session) {
        MFGetService((IUnknown *)kw_ctx.session, &MR_POLICY_VOLUME_SERVICE, &IID_IMFSimpleAudioVolume, (void **)&kw_ctx.audio_vol);
    }
    if (!kw_ctx.audio_vol) return;
    IMFSimpleAudioVolume_SetMasterVolume(kw_ctx.audio_vol, kw_effective_volume());
    IMFSimpleAudioVolume_SetMute(kw_ctx.audio_vol, kw_ctx.muted || kw_ctx.still_active ? TRUE : FALSE);
}

static HRESULT add_stream_node(
    IMFTopology *topo,
    IMFPresentationDescriptor *pd,
    IMFStreamDescriptor *sd,
    HWND video_hwnd,
    int *out_has_video
) {
    IMFMediaTypeHandler *handler = NULL;
    HRESULT hr = IMFStreamDescriptor_GetMediaTypeHandler(sd, &handler);
    if (FAILED(hr)) return hr;

    GUID major = {0};
    hr = IMFMediaTypeHandler_GetMajorType(handler, &major);
    IMFMediaTypeHandler_Release(handler);
    if (FAILED(hr)) return hr;

    IMFActivate *activate = NULL;
    // Changes the decoded sound or picture on its way: the equalizer, or the filter for jumps.
    IMFTransform *between = NULL;
    if (IsEqualGUID(&major, &MFMediaType_Audio)) {
        hr = MFCreateAudioRendererActivate(&activate);
        kw_ctx.has_audio = 1;
        if (kw_eq_wanted() && !kw_ctx.plain_audio) between = kw_eq_create_transform();
        kw_ctx.has_equalizer = between != NULL;
    } else if (IsEqualGUID(&major, &MFMediaType_Video)) {
        if (out_has_video) *out_has_video = 1;
        if (kw_a4k_wanted() && !kw_ctx.plain_video) activate = kw_a4k_create_sink(sd);
        if (activate) between = kw_create_lead_filter();
        else hr = MFCreateVideoRendererActivate(video_hwnd, &activate);
    } else {
        return S_FALSE;
    }
    if (FAILED(hr)) {
        if (between) IMFTransform_Release(between);
        return hr;
    }

    IMFTopologyNode *src_node = NULL;
    IMFTopologyNode *between_node = NULL;
    IMFTopologyNode *out_node = NULL;
    hr = MFCreateTopologyNode(MF_TOPOLOGY_SOURCESTREAM_NODE, &src_node);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUnknown(src_node, &MF_TOPONODE_SOURCE, (IUnknown *)kw_ctx.source);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUnknown(src_node, &MF_TOPONODE_PRESENTATION_DESCRIPTOR, (IUnknown *)pd);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUnknown(src_node, &MF_TOPONODE_STREAM_DESCRIPTOR, (IUnknown *)sd);
    if (SUCCEEDED(hr)) hr = MFCreateTopologyNode(MF_TOPOLOGY_OUTPUT_NODE, &out_node);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetObject(out_node, (IUnknown *)activate);
    if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetUINT32(out_node, &MF_TOPONODE_STREAMID, 0);
    if (SUCCEEDED(hr)) hr = IMFTopology_AddNode(topo, src_node);
    if (SUCCEEDED(hr)) hr = IMFTopology_AddNode(topo, out_node);
    if (between) {
        // Windows adds the decoder in front of it.
        if (SUCCEEDED(hr)) hr = MFCreateTopologyNode(MF_TOPOLOGY_TRANSFORM_NODE, &between_node);
        if (SUCCEEDED(hr)) hr = IMFTopologyNode_SetObject(between_node, (IUnknown *)between);
        if (SUCCEEDED(hr)) hr = IMFTopology_AddNode(topo, between_node);
        if (SUCCEEDED(hr)) hr = IMFTopologyNode_ConnectOutput(src_node, 0, between_node, 0);
        if (SUCCEEDED(hr)) hr = IMFTopologyNode_ConnectOutput(between_node, 0, out_node, 0);
    } else if (SUCCEEDED(hr)) {
        hr = IMFTopologyNode_ConnectOutput(src_node, 0, out_node, 0);
    }

    if (between_node) IMFTopologyNode_Release(between_node);
    if (between) IMFTransform_Release(between);
    if (out_node) IMFTopologyNode_Release(out_node);
    if (src_node) IMFTopologyNode_Release(src_node);
    if (activate) IMFActivate_Release(activate);
    return hr;
}

// Not for web links. Call from any thread.
HRESULT kw_resolve_file(const wchar_t *wpath, const HeaderPatch *patch, IMFMediaSource **out) {
    IMFSourceResolver *resolver = NULL;
    HRESULT hr = MFCreateSourceResolver(&resolver);
    if (FAILED(hr)) return hr;

    MF_OBJECT_TYPE obj_type = MF_OBJECT_INVALID;
    IUnknown *unk_src = NULL;
    const DWORD flags = MF_RESOLUTION_MEDIASOURCE | MF_RESOLUTION_CONTENT_DOES_NOT_HAVE_TO_MATCH_EXTENSION_OR_MIME_TYPE;
    IMFByteStream *stream = patch->len > 0 ? kw_open_patched_file(wpath, patch->bytes, patch->len, patch->resume_at) : NULL;
    if (stream) {
        hr = IMFSourceResolver_CreateObjectFromByteStream(resolver, stream, wpath, flags, NULL, &obj_type, &unk_src);
        IMFByteStream_Release(stream);
    }
    if (!unk_src) {
        hr = IMFSourceResolver_CreateObjectFromURL(resolver, wpath, flags, NULL, &obj_type, &unk_src);
    }
    IMFSourceResolver_Release(resolver);
    if (FAILED(hr)) return hr;
    if (!unk_src) return E_FAIL;
    hr = IUnknown_QueryInterface(unk_src, &IID_IMFMediaSource, (void **)out);
    IUnknown_Release(unk_src);
    return hr;
}

// Resolves a file into `kw_ctx.source`. Returns 0 or a negative error code.
static int32_t open_source(const wchar_t *wpath, const HeaderPatch *patch) {
    if (kw_is_link(wpath)) return SUCCEEDED(kw_take_link(wpath, &kw_ctx.source)) ? 0 : -4;
    HRESULT hr = kw_resolve_file(wpath, patch, &kw_ctx.source);
    if (FAILED(hr)) {
        kw_set_last_hr_error("Open URL", hr);
        return -4;
    }
    return 0;
}

static int is_audio_stream(IMFStreamDescriptor *sd) {
    IMFMediaTypeHandler *handler = NULL;
    GUID major = {0};
    if (FAILED(IMFStreamDescriptor_GetMediaTypeHandler(sd, &handler))) return 0;
    HRESULT hr = IMFMediaTypeHandler_GetMajorType(handler, &major);
    IMFMediaTypeHandler_Release(handler);
    return SUCCEEDED(hr) && IsEqualGUID(&major, &MFMediaType_Audio);
}

// Which audio stream to play: these, or the index of a stream.
#define AUDIO_DEFAULT (-1)
#define AUDIO_NONE (-2)

// The same three letters for "en", "en-US", and "eng". Empty when the file does not say.
static void plain_language(const wchar_t *from, wchar_t out[16]) {
    static const wchar_t *older[][2] = {
        { L"fre", L"fra" }, { L"ger", L"deu" }, { L"chi", L"zho" }, { L"dut", L"nld" }, { L"per", L"fas" }, { L"cze", L"ces" },
        { L"gre", L"ell" }, { L"rum", L"ron" }, { L"may", L"msa" }, { L"slo", L"slk" }, { L"ice", L"isl" }, { L"alb", L"sqi" },
    };
    wchar_t base[16] = {0};
    for (int i = 0; i < 15 && from[i] && from[i] != L'-'; i++) base[i] = (wchar_t)towlower(from[i]);
    if (wcscmp(base, L"und") == 0) base[0] = 0;
    if (wcslen(base) != 2 || !GetLocaleInfoEx(base, LOCALE_SISO639LANGNAME2, out, 16)) wcscpy_s(out, 16, base);
    for (size_t i = 0; i < sizeof(older) / sizeof(older[0]); i++) {
        if (wcscmp(out, older[i][0]) == 0) wcscpy_s(out, 16, older[i][1]);
    }
}

static int is_commentary(IMFStreamDescriptor *sd) {
    wchar_t name[128] = {0};
    IMFStreamDescriptor_GetString(sd, &MF_SD_STREAM_NAME, name, 128, NULL);
    return wcsstr(_wcslwr(name), L"comment") != NULL;
}

// Finds the audio stream that the user wants: the track with the chosen number, or else the first in the
// language chosen last. AUDIO_DEFAULT when there is none.
static int wanted_stream(IMFPresentationDescriptor *pd) {
    wchar_t wanted[16] = {0};
    plain_language(kw_ctx.audio_language, wanted);
    int found = AUDIO_DEFAULT, number = 0;
    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    for (DWORD i = 0; i < count; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (FAILED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) continue;
        if (is_audio_stream(sd)) {
            number++;
            if (kw_ctx.audio_wanted > 0) {
                if (number == kw_ctx.audio_wanted) found = (int)i;
            } else if (wanted[0]) {
                wchar_t code[16] = {0}, language[16] = {0};
                IMFStreamDescriptor_GetString(sd, &MF_SD_LANGUAGE, code, 16, NULL);
                plain_language(code, language);
                // The file's own choice wins among tracks in that language.
                if (wcscmp(language, wanted) == 0 && !is_commentary(sd) && (found == AUDIO_DEFAULT || selected)) found = (int)i;
            }
        }
        IMFStreamDescriptor_Release(sd);
    }
    return found;
}

// The number, counted from 1, of the audio track that `pd` has selected, or 0.
static int selected_audio_number(IMFPresentationDescriptor *pd) {
    int number = 0, found = 0;
    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    for (DWORD i = 0; i < count && !found; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (FAILED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) continue;
        if (is_audio_stream(sd)) {
            number++;
            if (selected) found = number;
        }
        IMFStreamDescriptor_Release(sd);
    }
    return found;
}

// Selects audio stream `choice` in place of the file's default.
static void select_audio(IMFPresentationDescriptor *pd, int choice) {
    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    for (DWORD i = 0; choice != AUDIO_DEFAULT && i < count; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (FAILED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) continue;
        if ((int)i == choice) {
            IMFPresentationDescriptor_SelectStream(pd, i);
        } else if (selected && is_audio_stream(sd)) {
            IMFPresentationDescriptor_DeselectStream(pd, i);
        }
        IMFStreamDescriptor_Release(sd);
    }
}

// Routes the selected streams to renderers. Returns 0 or a negative error code.
static int32_t set_topology(IMFPresentationDescriptor *pd, int *out_has_video, int *out_has_audio) {
    IMFTopology *topo = NULL;
    HRESULT hr = MFCreateTopology(&topo);
    if (FAILED(hr)) {
        kw_set_last_hr_error("MFCreateTopology", hr);
        return -8;
    }

    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    int added_streams = 0;
    HWND hwnd = kw_ensure_video_window();
    for (DWORD i = 0; i < count; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (SUCCEEDED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) {
            if (selected) {
                if (is_audio_stream(sd)) *out_has_audio = 1;
                HRESULT shr = add_stream_node(topo, pd, sd, hwnd, out_has_video);
                if (shr == S_OK) {
                    added_streams++;
                }
            }
            IMFStreamDescriptor_Release(sd);
        }
    }

    if (added_streams == 0) {
        IMFTopology_Release(topo);
        kw_set_last_error_str("No playable audio or video streams found");
        return -10;
    }

    hr = IMFMediaSession_SetTopology(kw_ctx.session, MFSESSION_SETTOPOLOGY_IMMEDIATE, topo);
    IMFTopology_Release(topo);
    if (FAILED(hr)) {
        kw_set_last_hr_error("SetTopology", hr);
        return -9;
    }
    return 0;
}

// Pumps session events until the topology is ready, so that the video, audio, and clock
// services can be bound on slower codecs instead of coming back NULL.
static HRESULT wait_for_topology(void) {
    ULONGLONG deadline = GetTickCount64() + 1800ULL;
    HRESULT topo_hr = S_OK;
    while (GetTickCount64() < deadline) {
        IMFMediaEvent *evt = NULL;
        HRESULT ehr = IMFMediaSession_GetEvent(kw_ctx.session, MF_EVENT_FLAG_NO_WAIT, &evt);
        if (ehr == MF_E_NO_EVENTS_AVAILABLE) {
            Sleep(15);
            continue;
        }
        if (FAILED(ehr) || !evt) break;
        MediaEventType met = MEUnknown;
        HRESULT status = S_OK;
        IMFMediaEvent_GetType(evt, &met);
        IMFMediaEvent_GetStatus(evt, &status);
        if (met == MESessionTopologyStatus) {
            UINT32 ts = 0;
            IMFMediaEvent_GetUINT32(evt, &MF_EVENT_TOPOLOGY_STATUS, &ts);
            IMFMediaEvent_Release(evt);
            if (FAILED(status)) {
                topo_hr = status;
                break;
            }
            if (ts == MF_TOPOSTATUS_READY) {
                break;
            }
            continue;
        }
        if (met == MESessionEnded || met == MESessionClosed || FAILED(status)) {
            if (FAILED(status)) topo_hr = status;
            IMFMediaEvent_Release(evt);
            break;
        }
        IMFMediaEvent_Release(evt);
    }
    return topo_hr;
}

// Fetches the clock, volume, video, and rate controls, then applies the current settings to them.
static void bind_services(void) {
    IMFClock *base_clock = NULL;
    if (SUCCEEDED(IMFMediaSession_GetClock(kw_ctx.session, &base_clock)) && base_clock) {
        IUnknown_QueryInterface((IUnknown *)base_clock, &IID_IMFPresentationClock, (void **)&kw_ctx.clock);
        IMFClock_Release(base_clock);
    }
    MFGetService((IUnknown *)kw_ctx.session, &MR_POLICY_VOLUME_SERVICE, &IID_IMFSimpleAudioVolume, (void **)&kw_ctx.audio_vol);
    MFGetService((IUnknown *)kw_ctx.session, &MR_VIDEO_RENDER_SERVICE, &IID_IMFVideoDisplayControl, (void **)&kw_ctx.video_display);
    MFGetService((IUnknown *)kw_ctx.session, &MF_RATE_CONTROL_SERVICE, &IID_IMFRateControl, (void **)&kw_ctx.rate_ctrl);

    apply_audio_volume();
    if (kw_ctx.rate_ctrl && kw_ctx.speed > 0.0f) {
        IMFRateControl_SetRate(kw_ctx.rate_ctrl, FALSE, kw_ctx.speed);
    }

    if (kw_ctx.video_display) {
        RECT rc = {0};
        GetClientRect(kw_ctx.video_hwnd, &rc);
        kw_size_video(rc.right, rc.bottom);
        // Match Kineto's pure black stage background for letterbox bars.
        IMFVideoDisplayControl_SetBorderColor(kw_ctx.video_display, RGB(0, 0, 0));
        // Request sharp native repaint.
        IMFVideoDisplayControl_RepaintVideo(kw_ctx.video_display);
    }
}

// Builds a ready-to-play session for `wpath`. The caller releases it when this fails.
static int32_t open_session(const wchar_t *wpath, const HeaderPatch *patch, int audio_choice, int *out_has_video, int *out_has_audio) {
    int32_t rc = open_source(wpath, patch);
    if (rc != 0) return rc;

    HRESULT hr = MFCreateMediaSession(NULL, &kw_ctx.session);
    if (FAILED(hr)) {
        kw_set_last_hr_error("MFCreateMediaSession", hr);
        return -6;
    }

    IMFPresentationDescriptor *pd = NULL;
    hr = IMFMediaSource_CreatePresentationDescriptor(kw_ctx.source, &pd);
    if (FAILED(hr)) {
        kw_set_last_hr_error("CreatePresentationDescriptor", hr);
        return -7;
    }
    UINT64 dur = 0;
    if (SUCCEEDED(IMFPresentationDescriptor_GetUINT64(pd, &MF_PD_DURATION, &dur))) {
        kw_ctx.duration_100ns = (int64_t)dur;
    }
    select_audio(pd, audio_choice == AUDIO_DEFAULT ? wanted_stream(pd) : audio_choice);
    kw_ctx.audio_number = selected_audio_number(pd);
    rc = set_topology(pd, out_has_video, out_has_audio);
    IMFPresentationDescriptor_Release(pd);
    if (rc != 0) return rc;

    hr = wait_for_topology();
    if (FAILED(hr)) {
        kw_set_last_hr_error("Resolve topology", hr);
        return -11;
    }
    if (*out_has_video) kw_a4k_start(kw_ctx.session, kw_ctx.video_hwnd);
    bind_services();
    return 0;
}

#define MAX_AUDIO_TRACKS 32

typedef struct {
    int stream;
    int number;      // Counted from 1 among the audio streams.
    GUID subtype;
    int own_decoder; // The caller can decode it: AC-3, E-AC-3, or DTS in Matroska.
    int rank;        // Lower is better.
    int tried;
} AudioTrack;

// The first is what Matroska files report. Not every Windows SDK has names for these.
static int is_dts(const GUID *type) {
    return type->Data1 == 0xa2e58eb7 || type->Data1 == 0xe06d8033 || IsEqualGUID(type, &MFAudioFormat_DTS);
}

static int is_matroska(const wchar_t *wpath) {
    // The caller decodes from files only.
    if (kw_is_link(wpath)) return 0;
    const wchar_t *ext = wcsrchr(wpath, L'.');
    return ext && (_wcsicmp(ext, L".mkv") == 0 || _wcsicmp(ext, L".webm") == 0);
}

// Lists the audio streams of the open source, ranked as stand-ins for the one that should play: the same
// language first, then Dolby Digital that the caller decodes, and commentary after all others.
static int list_audio_tracks(const wchar_t *wpath, AudioTrack *tracks) {
    IMFPresentationDescriptor *pd = NULL;
    if (!kw_ctx.source || FAILED(IMFMediaSource_CreatePresentationDescriptor(kw_ctx.source, &pd))) return 0;
    wchar_t languages[MAX_AUDIO_TRACKS][16] = {{0}};
    int found = 0;
    int original = -1;
    int wanted = wanted_stream(pd);
    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    for (DWORD i = 0; i < count && found < MAX_AUDIO_TRACKS; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (FAILED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) continue;
        if (is_audio_stream(sd)) {
            AudioTrack *t = &tracks[found];
            memset(t, 0, sizeof(*t));
            t->stream = (int)i;
            t->number = found + 1;
            IMFMediaTypeHandler *handler = NULL;
            IMFMediaType *type = NULL;
            if (SUCCEEDED(IMFStreamDescriptor_GetMediaTypeHandler(sd, &handler))) {
                if (SUCCEEDED(IMFMediaTypeHandler_GetMediaTypeByIndex(handler, 0, &type))) {
                    IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, &t->subtype);
                    IMFMediaType_Release(type);
                }
                IMFMediaTypeHandler_Release(handler);
            }
            t->own_decoder = is_matroska(wpath)
                && (IsEqualGUID(&t->subtype, &MFAudioFormat_Dolby_AC3) || IsEqualGUID(&t->subtype, &MFAudioFormat_Dolby_DDPlus) || is_dts(&t->subtype));
            if (is_commentary(sd)) t->rank += 8;
            IMFStreamDescriptor_GetString(sd, &MF_SD_LANGUAGE, languages[found], 16, NULL);
            if (wanted == AUDIO_DEFAULT ? selected && original < 0 : (int)i == wanted) original = found;
            found++;
        }
        IMFStreamDescriptor_Release(sd);
    }
    IMFPresentationDescriptor_Release(pd);
    for (int i = 0; i < found; i++) {
        if (i == original) {
            tracks[i].rank = tracks[i].own_decoder ? 0 : 1;
            continue;
        }
        if (original >= 0 && _wcsicmp(languages[i], languages[original]) != 0) tracks[i].rank += 4;
        tracks[i].rank += tracks[i].own_decoder ? 1 : 2;
        // Media Foundation has already failed on the original's format.
        if (original >= 0 && !tracks[i].own_decoder && IsEqualGUID(&tracks[i].subtype, &tracks[original].subtype)) tracks[i].tried = 1;
    }
    if (original >= 0 && !tracks[original].own_decoder) tracks[original].tried = 1;
    return found;
}

// Opens a file whose default sound cannot be decoded: with another audio track that can, or with the
// video alone. Sets `kw_ctx.missing_audio` for the latter on success.
static int32_t open_with_other_audio(const wchar_t *wpath, const HeaderPatch *patch, int *out_has_video) {
    AudioTrack tracks[MAX_AUDIO_TRACKS];
    int count = list_audio_tracks(wpath, tracks);
    int has_audio = 0;
    int missing = -1;
    for (;;) {
        AudioTrack *best = NULL;
        for (int i = 0; i < count; i++) {
            if (!tracks[i].tried && (!best || tracks[i].rank < best->rank)) best = &tracks[i];
        }
        if (!best) break;
        if (best->own_decoder) {
            missing = best->number;
            break;
        }
        release_session();
        if (open_session(wpath, patch, best->stream, out_has_video, &has_audio) == 0) return 0;
        // Other tracks of this format would fail too.
        GUID failed = best->subtype;
        for (int i = 0; i < count; i++) {
            if (!tracks[i].own_decoder && IsEqualGUID(&tracks[i].subtype, &failed)) tracks[i].tried = 1;
        }
    }
    release_session();
    int32_t rc = open_session(wpath, patch, AUDIO_NONE, out_has_video, &has_audio);
    if (rc == 0) {
        kw_ctx.missing_audio = missing;
        kw_ctx.audio_number = missing > 0 ? missing : 0;
    }
    return rc;
}

// Opens a file with the sound that can be played.
static int32_t open_best(const wchar_t *wpath, const HeaderPatch *patch, int *out_has_video) {
    int has_audio = 0;
    int32_t rc = open_session(wpath, patch, AUDIO_DEFAULT, out_has_video, &has_audio);
    if (rc != 0 && kw_ctx.has_equalizer) {
        // Rule out that the equalizer is at fault.
        release_session();
        kw_ctx.plain_audio = 1;
        rc = open_session(wpath, patch, AUDIO_DEFAULT, out_has_video, &has_audio);
        kw_ctx.plain_audio = 0;
        if (rc == 0) kw_set_last_error_str("");
    }
    if (rc != 0 && *out_has_video && has_audio) {
        // One stream without a decoder fails the whole file. In movies that is usually the sound
        // (Dolby, DTS), so keep the video and look for sound that can be played.
        rc = open_with_other_audio(wpath, patch, out_has_video);
        if (rc == 0) kw_set_last_error_str("");
    }
    return rc;
}

// Opens a file. When `header_len` is not zero, `header` stands in for its first `resume_at` bytes.
int32_t kineto_mf_open(
    const uint8_t *path_ptr, size_t path_len,
    const uint8_t *header, size_t header_len, uint64_t resume_at, uint64_t *out_dur_ms
) {
    const HeaderPatch patch = { header, header_len, resume_at };
    if (out_dur_ms) *out_dur_ms = 0;
    kw_set_last_error_str("");
    kw_ensure_init();
    if (!kw_ctx.mf_started) {
        kw_set_last_error_str("Media Foundation failed to start");
        return -1;
    }

    wchar_t wpath[2048];
    if (!kw_utf8_to_wide(path_ptr, path_len, wpath, 2048)) {
        kw_set_last_error_str("Invalid UTF-8 file path");
        return -2;
    }

    release_session();
    kw_seek_picture_file(NULL, NULL);
    kw_a4k_prepare();
    kw_ctx.tried_own_renderer = kw_a4k_wanted();
    kw_ctx.tried_equalizer = kw_eq_wanted();

    int has_video = 0;
    int32_t rc = open_best(wpath, &patch, &has_video);
    if (rc != 0 && has_video && kw_a4k_wanted()) {
        release_session();
        kw_ctx.plain_video = 1;
        rc = open_best(wpath, &patch, &has_video);
        kw_ctx.plain_video = 0;
        if (rc == 0) kw_set_last_error_str("");
    }
    if (out_dur_ms) *out_dur_ms = kineto_mf_duration_ms();
    if (rc != 0 || !has_video) kw_release_picture();
    if (rc != 0) {
        release_session();
        return rc;
    }

    kw_ctx.has_session = 1;
    kw_ctx.has_video = has_video ? 1 : 0;
    if (has_video && !kw_is_link(wpath)) kw_seek_picture_file(wpath, &patch);
    kw_ctx.last_pos_100ns = 0;
    kw_sync_video_window_to_host();
    return 0;
}

// Closes the open file, for when the next one is not ready yet.
void kineto_mf_close(void) {
    kw_seek_picture_file(NULL, NULL);
    kw_release_picture();
    release_session();
    kw_sync_video_window_to_host();
}

// 0 when the open file's sound plays here, or it has none. Otherwise only its video plays: a positive
// number is the audio track, counted from 1, that the caller should decode, and -1 means there is none.
int32_t kineto_mf_missing_audio(void) {
    return kw_ctx.missing_audio;
}

// Sets what the next file opens with: audio track `number`, counted from 1, or with 0 the first track in
// `language`, if the file has one.
void kineto_mf_want_audio(int32_t number, const uint8_t *language, size_t language_len) {
    kw_ctx.audio_wanted = number;
    if (!kw_utf8_to_wide(language, language_len, kw_ctx.audio_language, 16)) kw_ctx.audio_language[0] = 0;
}

// The audio track that plays, counted from 1, or 0.
int32_t kineto_mf_audio_number(void) {
    return kw_ctx.audio_number;
}

static const wchar_t *audio_format_name(const GUID *type) {
    if (IsEqualGUID(type, &MFAudioFormat_AAC)) return L"AAC";
    if (IsEqualGUID(type, &MFAudioFormat_Dolby_AC3)) return L"Dolby";
    if (IsEqualGUID(type, &MFAudioFormat_Dolby_DDPlus)) return L"Dolby+";
    if (IsEqualGUID(type, &MFAudioFormat_MP3)) return L"MP3";
    if (IsEqualGUID(type, &MFAudioFormat_FLAC)) return L"FLAC";
    if (IsEqualGUID(type, &MFAudioFormat_ALAC)) return L"ALAC";
    if (IsEqualGUID(type, &MFAudioFormat_Opus)) return L"Opus";
    if (is_dts(type)) return L"DTS";
    if (type->Data1 == 0xeb27cec4) return L"Dolby TrueHD";
    if (type->Data1 == 0x8d2fd10b) return L"Vorbis";
    if (IsEqualGUID(type, &MFAudioFormat_PCM) || IsEqualGUID(type, &MFAudioFormat_Float)) return L"PCM";
    return L"";
}

// Writes a line for each audio track of the open file: its language code, name, format, and number of
// channels, separated by tabs. Returns the length.
int32_t kineto_mf_audio_tracks(uint8_t *out, size_t cap) {
    IMFPresentationDescriptor *pd = NULL;
    if (!out || cap == 0 || !kw_ctx.source || FAILED(IMFMediaSource_CreatePresentationDescriptor(kw_ctx.source, &pd))) return 0;
    size_t used = 0;
    DWORD count = 0;
    IMFPresentationDescriptor_GetStreamDescriptorCount(pd, &count);
    for (DWORD i = 0; i < count; i++) {
        BOOL selected = FALSE;
        IMFStreamDescriptor *sd = NULL;
        if (FAILED(IMFPresentationDescriptor_GetStreamDescriptorByIndex(pd, i, &selected, &sd))) continue;
        if (is_audio_stream(sd)) {
            wchar_t language[16] = {0}, name[128] = {0}, line[256];
            GUID subtype = {0};
            UINT32 channels = 0;
            IMFMediaTypeHandler *handler = NULL;
            IMFMediaType *type = NULL;
            IMFStreamDescriptor_GetString(sd, &MF_SD_LANGUAGE, language, 16, NULL);
            IMFStreamDescriptor_GetString(sd, &MF_SD_STREAM_NAME, name, 128, NULL);
            if (SUCCEEDED(IMFStreamDescriptor_GetMediaTypeHandler(sd, &handler))) {
                if (SUCCEEDED(IMFMediaTypeHandler_GetMediaTypeByIndex(handler, 0, &type))) {
                    IMFMediaType_GetGUID(type, &MF_MT_SUBTYPE, &subtype);
                    IMFMediaType_GetUINT32(type, &MF_MT_AUDIO_NUM_CHANNELS, &channels);
                    IMFMediaType_Release(type);
                }
                IMFMediaTypeHandler_Release(handler);
            }
            for (wchar_t *c = name; *c; c++) if (*c < L' ') *c = L' ';
            swprintf_s(line, 256, L"%ls\t%ls\t%ls\t%u\n", language, name, audio_format_name(&subtype), channels);
            int n = WideCharToMultiByte(CP_UTF8, 0, line, -1, (char *)out + used, (int)(cap - used), NULL, NULL);
            if (n > 0) used += (size_t)n - 1;
        }
        IMFStreamDescriptor_Release(sd);
    }
    IMFPresentationDescriptor_Release(pd);
    return (int32_t)used;
}

static void end_still(void) {
    if (!kw_ctx.still_active) return;
    kw_ctx.still_active = 0;
    kw_a4k_end_still();
    apply_audio_volume();
}

void kineto_mf_play(void) {
    if (!kw_ctx.has_session || !kw_ctx.session) return;
    end_still();
    PROPVARIANT var;
    PropVariantInit(&var);
    var.vt = VT_EMPTY;
    if (SUCCEEDED(IMFMediaSession_Start(kw_ctx.session, &GUID_NULL, &var))) {
        kw_ctx.starts_pending++;
        kw_ctx.is_playing = 1;
        kw_ctx.ended = 0;
    }
    PropVariantClear(&var);
}

void kineto_mf_pause(void) {
    if (!kw_ctx.has_session || !kw_ctx.session) return;
    if (SUCCEEDED(IMFMediaSession_Pause(kw_ctx.session))) {
        kw_ctx.is_playing = 0;
    }
}

void kineto_mf_stop(void) {
    if (!kw_ctx.has_session || !kw_ctx.session) return;
    end_still();
    cancel_seek();
    IMFMediaSession_Stop(kw_ctx.session);
    kw_ctx.is_playing = 0;
    kw_ctx.last_pos_100ns = 0;
}

static void start_seek(void) {
    PROPVARIANT var;
    PropVariantInit(&var);
    var.vt = VT_I8;
    var.hVal.QuadPart = kw_ctx.seek_target_100ns;
    kw_ctx.seek_queued = 0;
    int still = !kw_ctx.is_playing && kw_a4k_running();
    if (still) {
        kw_ctx.still_active = 1;
        kw_ctx.still_tick = GetTickCount64();
        apply_audio_volume();
    }
    kw_a4k_jump(kw_ctx.seek_target_100ns, still);
    InterlockedExchange64(&kw_ctx.play_from_100ns, kw_ctx.seek_target_100ns);
    if (SUCCEEDED(IMFMediaSession_Start(kw_ctx.session, &GUID_NULL, &var))) {
        kw_ctx.starts_pending++;
        kw_ctx.seek_active = 1;
        kw_ctx.seek_tick = GetTickCount64();
    }
    PropVariantClear(&var);
    if (!kw_ctx.is_playing && !still) {
        IMFMediaSession_Pause(kw_ctx.session);
    }
}

// Notices when a jump has finished, and then starts the one that waits.
void kw_pump_session(void) {
    if (!kw_ctx.has_session || !kw_ctx.session) return;
    IMFMediaEvent *evt = NULL;
    while (SUCCEEDED(IMFMediaSession_GetEvent(kw_ctx.session, MF_EVENT_FLAG_NO_WAIT, &evt)) && evt) {
        MediaEventType type = MEUnknown;
        IMFMediaEvent_GetType(evt, &type);
        IMFMediaEvent_Release(evt);
        evt = NULL;
        if (type == MESessionStarted && kw_ctx.starts_pending > 0) kw_ctx.starts_pending--;
        // A jump that was asked for at the last moment goes on instead.
        if (type == MESessionEnded && !kw_ctx.seek_active && !kw_ctx.seek_queued) kw_ctx.ended = 1;
    }
    ULONGLONG now = GetTickCount64();
    if (kw_ctx.seek_active && now - kw_ctx.seek_tick > 15000ULL) kw_ctx.starts_pending = 0;
    if (kw_ctx.seek_active && kw_ctx.starts_pending == 0) {
        kw_ctx.seek_active = 0;
        kw_ctx.seek_settling = 1;
        kw_ctx.seek_tick = now;
    }
    if (kw_ctx.still_active && !kw_ctx.seek_active && !kw_ctx.seek_queued && (kw_a4k_still_done() || now - kw_ctx.still_tick > 5000ULL)) {
        IMFMediaSession_Pause(kw_ctx.session);
        end_still();
    }
    if (kw_ctx.seek_queued && !kw_ctx.seek_active) start_seek();
}

void kineto_mf_seek_ms(uint64_t pos_ms) {
    if (!kw_ctx.has_session || !kw_ctx.session) return;
    kw_ctx.seek_target_100ns = (int64_t)(pos_ms * 10000ULL);
    kw_ctx.last_pos_100ns = kw_ctx.seek_target_100ns;
    kw_ctx.seek_queued = 1;
    kw_ctx.ended = 0;
    kw_pump_session();
}

// Whether the open file has played to its end. Reports each end once.
int32_t kineto_mf_take_ended(void) {
    kw_pump_session();
    int ended = kw_ctx.ended;
    kw_ctx.ended = 0;
    return ended;
}

// Finds the full pictures around `pos_ms`, which show up without decoding others first. Times are
// rounded up, because a target just before a full picture needs all those since the previous one.
// Returns 0 when the source does not know them.
int32_t kineto_mf_quick_spots(uint64_t pos_ms, uint64_t *out_before_ms, uint64_t *out_after_ms) {
    IMFSeekInfo *info = NULL;
    if (!kw_ctx.source) return 0;
    if (FAILED(MFGetService((IUnknown *)kw_ctx.source, &MF_SCRUBBING_SERVICE, &IID_IMFSeekInfo, (void **)&info))) return 0;
    PROPVARIANT at, before, after;
    PropVariantInit(&at);
    PropVariantInit(&before);
    PropVariantInit(&after);
    at.vt = VT_I8;
    at.hVal.QuadPart = (LONGLONG)(pos_ms * 10000ULL);
    HRESULT hr = IMFSeekInfo_GetNearestKeyFrames(info, &GUID_NULL, &at, &before, &after);
    IMFSeekInfo_Release(info);
    int ok = SUCCEEDED(hr) && before.vt == VT_I8 && after.vt == VT_I8 && before.hVal.QuadPart >= 0 && after.hVal.QuadPart >= 0;
    if (ok) {
        *out_before_ms = (uint64_t)((before.hVal.QuadPart + 9999) / 10000);
        *out_after_ms = (uint64_t)((after.hVal.QuadPart + 9999) / 10000);
    }
    PropVariantClear(&before);
    PropVariantClear(&after);
    return ok;
}

void kineto_mf_set_volume(float volume) {
    kw_ctx.volume = volume;
    apply_audio_volume();
    kw_apply_wasapi_volume();
}

void kineto_mf_set_muted(int32_t muted) {
    kw_ctx.muted = muted ? 1 : 0;
    apply_audio_volume();
    kw_apply_wasapi_volume();
}

void kineto_mf_set_speed(float speed) {
    if (speed < 0.25f) speed = 0.25f;
    if (speed > 4.0f) speed = 4.0f;
    kw_ctx.speed = speed;
    if (!kw_ctx.rate_ctrl && kw_ctx.session) {
        MFGetService((IUnknown *)kw_ctx.session, &MF_RATE_CONTROL_SERVICE, &IID_IMFRateControl, (void **)&kw_ctx.rate_ctrl);
    }
    if (kw_ctx.rate_ctrl) {
        InterlockedExchange64(&kw_ctx.play_from_100ns, (LONG64)kineto_mf_position_ms() * 10000);
        IMFRateControl_SetRate(kw_ctx.rate_ctrl, FALSE, speed);
    }
}

// Whether the file should be opened again, because the settings now need Pulse's own video renderer or its
// equalizer. Not when that was tried and does not work with this file.
int32_t kineto_mf_needs_reopen(void) {
    if (!kw_ctx.has_session || !kw_ctx.session) return 0;
    if (kw_ctx.has_video && kw_a4k_wanted() && !kw_a4k_running() && !kw_ctx.tried_own_renderer) return 1;
    return kw_ctx.has_audio && kw_eq_wanted() && !kw_ctx.has_equalizer && !kw_ctx.tried_equalizer;
}

// Whether the open file plays sound that the equalizer cannot change.
int32_t kineto_mf_equalizer_failed(void) {
    return kw_ctx.has_session && kw_ctx.has_audio && kw_eq_wanted() && !kw_ctx.has_equalizer;
}

uint64_t kineto_mf_position_ms(void) {
    kw_pump_session();
    // The clock reads zero during a jump, so report where it is going.
    if (kw_ctx.seek_active || kw_ctx.seek_queued) return (uint64_t)(kw_ctx.seek_target_100ns / 10000LL);
    if (kw_ctx.clock) {
        MFTIME now = 0;
        if (SUCCEEDED(IMFPresentationClock_GetTime(kw_ctx.clock, &now)) && now >= 0) {
            if (kw_ctx.seek_settling) {
                int arrived = now + 5000000LL >= kw_ctx.seek_target_100ns;
                if (!arrived && GetTickCount64() - kw_ctx.seek_tick < 1000ULL) {
                    return (uint64_t)(kw_ctx.seek_target_100ns / 10000LL);
                }
                kw_ctx.seek_settling = 0;
            }
            kw_ctx.last_pos_100ns = (int64_t)now;
            return (uint64_t)(now / 10000LL);
        }
    }
    return kw_ctx.last_pos_100ns > 0 ? (uint64_t)(kw_ctx.last_pos_100ns / 10000LL) : 0ULL;
}

uint64_t kineto_mf_duration_ms(void) {
    return kw_ctx.duration_100ns > 0 ? (uint64_t)(kw_ctx.duration_100ns / 10000LL) : 0ULL;
}

void kineto_mf_shutdown(void) {
    kw_release_picture();
    release_session();
    kw_forget_link();
    kw_a4k_shutdown();
    if (kw_ctx.sub_hwnd) {
        DestroyWindow(kw_ctx.sub_hwnd);
        kw_ctx.sub_hwnd = NULL;
    }
    if (kw_ctx.video_hwnd) {
        DestroyWindow(kw_ctx.video_hwnd);
        kw_ctx.video_hwnd = NULL;
    }
    if (kw_ctx.mf_started) {
        MFShutdown();
        kw_ctx.mf_started = 0;
    }
}
