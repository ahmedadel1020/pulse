"""tables.blood from tables.json: make_tables.py tables.json > ../tables.blood"""
import json, sys
T = json.load(open(sys.argv[1]))
def rows(name, kind, v, per, doc, scale=None):
    print("\n/// " + doc)
    print("pub const %s: [%s; %d] = [" % (name, kind, len(v)))
    for i in range(0, len(v), per): print("    " + ", ".join(str(x) for x in v[i:i + per]) + ",")
    print("]")
print("/// Tables of ETSI TS 102 366 V1.4.1, written by `tools/make_tables.py`.\nnamespace ac3")
rows("FRAME_WORDS", "u16", [w for r in T["frames"] for w in (r[3], r[2], r[1])], 18, "Words of 16 bits in a frame by frmsizecod, for 48, 44.1 and 32 kHz (table 4.13).")
rows("HEARING", "i32", [x for r in T["hth"] for x in r], 25, "The threshold of hearing for 50 bands at 48, 44.1 and 32 kHz (table 6.15).")
rows("LOG_ADD", "i32", T["latab"], 32, "Adding powers as logarithms (table 6.14).")
rows("BAP", "u8", T["baptab"], 32, "Quantizer by the distance between signal and mask (table 6.16).")
rows("HEBAP", "u8", T["hebaptab"], 32, "The same with the adaptive hybrid transform (table E.2.1).")
rows("STRATEGY", "u8", [x for r in T["strategy"] for x in r], 24, "Exponent strategies of six blocks: 0 reuse, 1 D15, 2 D25, 3 D45 (table E.1.9).")
sg = lambda x: x - 65536 if x > 32767 else x
rm = []
for h in range(8, 20):
    p, n = T["remap"][str(h)]["pos"], T["remap"][str(h)]["neg"]
    for g in range(3): rm += [sg(p[2 * g]), sg(p[2 * g + 1]), sg(n[2 * g]), sg(n[2 * g + 1])]
rows("REMAP", "i32", rm, 12, "Large mantissas: a and b for x >= 0 and for x < 0; for the gains 1, 2 and 4; for the quantizers 8 to 19 (table E.2.6).")
rows("VECTORS", "i16", [x for t in T["vq"] for v in t for x in v], 24, "Six values for each vector of the quantizers 1 to 7, one table after another (tables E.3.1 to E.3.7).")
at = [0]
for t in T["vq"]: at.append(at[-1] + len(t))
rows("VECTOR_AT", "u64", at[:7], 7, "Where the table of each quantizer starts, in vectors.")
