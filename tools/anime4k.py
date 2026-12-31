"""Turns win/anime4k_frame.hlsl and the Anime4K shaders for mpv into Direct3D 11 bytecode, in win/anime4k_shaders.h.

Usage: python tools/anime4k.py PATH_TO_ANIME4K_CHECKOUT [PATH_TO_FXC]
Needs fxc.exe of the Windows SDK. Run it again only to update the shaders.
"""
import concurrent.futures, glob, os, re, struct, subprocess, sys, tempfile

SHADERS = [
    ("CLAMP", "Restore/Anime4K_Clamp_Highlights"),
    ("RESTORE_M", "Restore/Anime4K_Restore_CNN_M"),
    ("RESTORE_VL", "Restore/Anime4K_Restore_CNN_VL"),
    ("RESTORE_SOFT_M", "Restore/Anime4K_Restore_CNN_Soft_M"),
    ("RESTORE_SOFT_VL", "Restore/Anime4K_Restore_CNN_Soft_VL"),
    ("UPSCALE_S", "Upscale/Anime4K_Upscale_CNN_x2_S"),
    ("UPSCALE_M", "Upscale/Anime4K_Upscale_CNN_x2_M"),
    ("UPSCALE_VL", "Upscale/Anime4K_Upscale_CNN_x2_VL"),
    ("UPSCALE_DENOISE_M", "Upscale+Denoise/Anime4K_Upscale_Denoise_CNN_x2_M"),
    ("UPSCALE_DENOISE_VL", "Upscale+Denoise/Anime4K_Upscale_Denoise_CNN_x2_VL"),
]
MAX_INPUTS = 16


def split_passes(text):
    """[(directives, body)] of one mpv shader file."""
    passes, directives, body = [], [], []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("//!"):
            if body and any(b.strip() and not b.startswith("//") for b in body):
                passes.append((directives, "\n".join(body)))
                directives = []
            body = []
            key, _, value = line[3:].partition(" ")
            directives.append((key, value.strip()))
        else:
            body.append(line)
    passes.append((directives, "\n".join(body)))
    return passes


def to_hlsl(binds, body):
    out = ["cbuffer Sizes : register(b0) { float4 a4k_size[%d]; };" % MAX_INPUTS, "SamplerState a4k_linear : register(s0);", "static float2 a4k_pos;"]
    for i, name in enumerate(binds):
        out += [
            f"Texture2D<float4> {name} : register(t{i});",
            f"#define {name}_pos a4k_pos",
            f"#define {name}_size (a4k_size[{i}].xy)",
            f"#define {name}_pt (a4k_size[{i}].zw)",
            f"#define {name}_tex(p) ({name}.SampleLevel(a4k_linear, (p), 0))",
            f"#define {name}_texOff(o) ({name}.SampleLevel(a4k_linear, a4k_pos + (o) * a4k_size[{i}].zw, 0))",
        ]
    # GLSL fills matrices by column and HLSL by row, so the product changes sides.
    body, products = re.subn(r"mat4\(([^()]*)\) \* (g[o]?_\d+(?:\([^()]*\))?);", r"mul(\2, float4x4(\1));", body)
    assert "mat4" not in body, "matrix product not understood"
    body = re.sub(r"\bvec2\((\d+\.\d+)\)", r"float2(\1, \1)", body)
    body = re.sub(r"\bivec2\b", "int2", body)
    body = re.sub(r"\bvec([234])\b", r"float\1", body)
    body = re.sub(r"\bfract\b", "frac", body)
    out.append(body)
    out.append("float4 main(float4 at : SV_Position, float2 uv : TEXCOORD0) : SV_Target { a4k_pos = uv; return hook(); }")
    return "\n".join(out)


def compile_hlsl(fxc, name, source, folder, entry="main", profile="ps_5_0"):
    src, obj = os.path.join(folder, name + ".hlsl"), os.path.join(folder, name + ".cso")
    with open(src, "w") as f:
        f.write(source)
    done = subprocess.run([fxc, "/nologo", "/T", profile, "/E", entry, "/O3", "/Qstrip_reflect", "/Qstrip_debug", "/Fo", obj, src], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{name}:\n{done.stdout}{done.stderr}")
    with open(obj, "rb") as f:
        return f.read()


def main():
    repo = sys.argv[1]
    fxc = sys.argv[2] if len(sys.argv) > 2 else sorted(glob.glob(r"C:\Program Files (x86)\Windows Kits\10\bin\*\x64\fxc.exe"))[-1]
    commit = subprocess.run(["git", "-C", repo, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    jobs, files = [], []
    for name, path in SHADERS:
        with open(os.path.join(repo, "glsl", path + ".glsl"), encoding="utf-8") as f:
            # Two names for the picture so far.
            passes = split_passes(f.read().replace("HOOKED", "MAIN"))
        rows = []
        for i, (directives, body) in enumerate(passes):
            get = lambda key: [v for k, v in directives if k == key]
            binds = get("BIND")
            assert len(binds) <= MAX_INPUTS
            save = (get("SAVE") or ["MAIN"])[0]
            width, height = (get("WIDTH") or ["MAIN.w"])[0], (get("HEIGHT") or ["MAIN.h"])[0]
            # Both sides always follow the same input, once or twice as large.
            size = re.fullmatch(r"(\w+)\.w( 2 \*)?", width)
            assert size and height == width.replace(".w", ".h"), (name, width, height)
            when = (get("WHEN") or [""])[0]
            assert when in ("", "OUTPUT.w MAIN.w / 1.200 > OUTPUT.h MAIN.h / 1.200 > *"), when
            assert get("HOOK")[0] in ("MAIN", "PREKERNEL")
            symbol = f"a4k_{name.lower()}_{i}"
            jobs.append((symbol, to_hlsl(binds, body)))
            rows.append((symbol, binds, save, size.group(1), 2 if size.group(2) else 1, 1 if get("HOOK")[0] == "PREKERNEL" else 0))
        assert len({bool([v for k, v in d if k == "WHEN"]) for d, _ in passes}) == 1, "a condition for some passes only"
        files.append((name, rows))
    with tempfile.TemporaryDirectory() as folder, concurrent.futures.ThreadPoolExecutor(8) as pool:
        code = dict(zip([j[0] for j in jobs], pool.map(lambda j: compile_hlsl(fxc, j[0], j[1], folder), jobs)))
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "win", "anime4k_frame.hlsl")) as f:
            frame = f.read()
        for entry in ("vs", "from_nv12", "copy", "to_window"):
            code["a4k_frame_" + entry] = compile_hlsl(fxc, "a4k_frame_" + entry, frame, folder, entry, "vs_5_0" if entry == "vs" else "ps_5_0")
    text = [
        "// Generated by tools/anime4k.py from Anime4K, commit " + commit + ". Do not edit.",
        "// https://github.com/bloc97/Anime4K - MIT License, Copyright (c) 2019 bloc97. See installer/THIRD-PARTY-NOTICES.txt.",
        "",
    ]
    for symbol, data in code.items():
        words = struct.unpack("<%dI" % (len(data) // 4), data)
        text.append(f"static const uint32_t {symbol}[] = {{")
        text += [",".join("%#x" % w for w in words[i:i + 24]) + "," for i in range(0, len(words), 24)]
        text.append("};")
    for name, rows in files:
        text.append(f"static const A4kPass a4k_{name.lower()}[] = {{")
        for symbol, binds, save, size, scale, last in rows:
            names = ", ".join(f'"{b}"' for b in binds)
            text.append(f'    {{ {symbol}, sizeof({symbol}), {{ {names} }}, {len(binds)}, "{save}", "{size}", {scale}, {last} }},')
        text.append("};")
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "win", "anime4k_shaders.h")
    with open(out, "w", newline="\n") as f:
        f.write("\n".join(text) + "\n")
    print(f"{len(code)} passes, {sum(map(len, code.values()))} bytes of bytecode")


main()
