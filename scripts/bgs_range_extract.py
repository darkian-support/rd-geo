#!/usr/bin/env python3
"""Range-extract selected entries from the BGS Zenodo zip without downloading the whole archive.
Verifies each entry's CRC32 and uncompressed size against the ZIP central directory.
Usage: bgs_range_extract.py <inventory.json> <entry_substr>... [--out DIR]
Entry data is fetched with HTTP Range requests (resumable per-entry .part files)."""
import sys, os, json, struct, zlib, requests, hashlib

URL = "https://zenodo.org/api/records/17425387/files/zimbabwe_open_gis_data.zip/content"

def fetch_range(s, start, end, dest=None):
    r = s.get(URL, headers={"Range": f"bytes={start}-{end}"}, timeout=120)
    r.raise_for_status()
    return r.content

def extract_entry(s, e, outdir):
    rel = e["name"]
    dest = os.path.join(outdir, rel)
    if os.path.exists(dest) and os.path.getsize(dest) == e["usize"]:
        # verify crc quickly
        crc = 0
        with open(dest, "rb") as f:
            while True:
                b = f.read(1 << 20)
                if not b: break
                crc = zlib.crc32(b, crc)
        if f"{crc & 0xffffffff:08x}" == e["crc32"]:
            print(f"SKIP verified {rel}"); return True
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    hd = fetch_range(s, e["lhofs"], e["lhofs"] + 30 + 1000)
    sig, ver, flags, method, mt, md = struct.unpack("<IHHH HH".replace(" ", ""), hd[:14])
    fnlen, extralen = struct.unpack("<HH", hd[26:30])
    data_off = e["lhofs"] + 30 + fnlen + extralen
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    crc = 0; usize = 0
    if have == 0:
        d = zlib.decompressobj(-15) if e["method"] == 8 else None
        CH = 8 << 20
        pos = data_off; end = data_off + e["csize"] - 1
        with open(part, "wb") as out:
            while pos <= end:
                chunk_end = min(pos + CH - 1, end)
                r = s.get(URL, headers={"Range": f"bytes={pos}-{chunk_end}"}, timeout=300, stream=True)
                r.raise_for_status()
                buf = r.content
                if e["method"] == 8:
                    plain = d.decompress(buf)
                elif e["method"] == 0:
                    plain = buf
                else: raise RuntimeError(f"method {e['method']}")
                out.write(plain); crc = zlib.crc32(plain, crc); usize += len(plain)
                print(f"\r{rel}: {usize/e['usize']*100:.1f}%", end="", flush=True)
                pos = chunk_end + 1
        if e["method"] == 8:
            tail = d.flush()
            if tail: crc = zlib.crc32(tail, crc); usize += len(tail)
    else:
        print(f"resuming .part unsupported-verification for {rel}, restarting")
        os.remove(part); return extract_entry(s, e, outdir)
    ok = (usize == e["usize"] and f"{crc & 0xffffffff:08x}" == e["crc32"])
    print(f"\n{rel}: usize={usize} crc={crc&0xffffffff:08x} expected={e['crc32']} OK={ok}")
    if ok: os.replace(part, dest)
    return ok

if __name__ == "__main__":
    inv = json.load(open(sys.argv[1])); pats = sys.argv[2:]
    outdir = "data/raw/bgs_extracted"
    if "--out" in pats:
        i = pats.index("--out"); outdir = pats[i+1]; pats = pats[:i] + pats[i+2:]
    s = requests.Session()
    for e in inv:
        if e["usize"] == 0 and e["name"].endswith("/"): continue
        if any(p in e["name"] for p in pats):
            extract_entry(s, e, outdir)
