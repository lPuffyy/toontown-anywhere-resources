"""Build the Toontown Texture Restoration set at Open Toontown's texture sizes.

Starts from the packs in main (Open Toontown's textures plus the contributor additions), then:

  * every texture that is still exactly Open Toontown's own file is replaced by the matching
    picture from the Toontown Texture Restoration project (master, jpg/), scaled DOWN to the size
    Open Toontown's file has, so nothing gets bigger in memory;
  * textures that toons (heads, bodies, clothes), the menus and HUD (models/gui), the chat buttons and every tree model draw with are kept at twice Open Toontown's
    size (never over 512 px on the long side) instead, because at Open Toontown's size they look soft
    on a phone;
  * the shticker book map (toontown_map + alpha) is the restoration file at full size;
  * the chat buttons (phase_3_palette_4alla_1 and gamegui_palette_2tlla_1, with their alpha masks)
    come from Gremzy's remaster, and nothing else does;
  * everything else (contributor additions, models, sounds, DNA) is copied unchanged.

A restoration picture is only used where it lines up with ours: it is shrunk to our size and
compared with our picture (alpha included) and with every 1/16th tile of it, so a sheet with a
different layout, or a tile that carries extra art such as classic characters, keeps our texture.
A source that is smaller than ours is never scaled up; ours is kept.

    python build_restoration_pack.py <restoration jpg folder> <output folder> [<zip with the round chat buttons>]

Run it from the repository folder. Packs are written ZIP_STORED with the same file lists, order and
file dates as main.
"""
import argparse
import hashlib
import io
import json
import os
import re
import zlib
import subprocess
import sys
import zipfile
from collections import Counter

from PIL import Image, ImageChops, ImageStat

OT_REV = "8d88e9c"      # the first commit: Open Toontown's own resources
GREMZY_REV = "f94fb65"  # holds Gremzy's remastered chat button sheets
BASE_REV = "f269620"    # main before the restoration set (Open Toontown plus the contributor additions)
RESTORATION_REV = "9a6b9055"  # last automated restoration build before post-restoration custom art
SHARP_SCALE = 2          # most chat button / tree pictures are kept at twice our size ...
SHARP_SMALL_SCALE = 4    # ... the small ones (128 px or less on the long side) at four times
SHARP_CAP = 512
HOOD_CAP = 1024          # pictures only one neighbourhood draws with may go up to this, others to SHARP_CAP
HOOD_WORDS = ("safezone", "streets_palette", "melody_land", "daisys_garden", "dreamland", "donalds_dock", "burrrgh")

MAD_MAX = 14.0
BLOCK_MAX = 40.0
RATIO_TOL = 0.02

BOOK_MAP = {"phase_3.5/maps/toontown_map.jpg", "phase_3.5/maps/toontown_map_a.rgb"}
CHAT = {
    "phase_3/maps/phase_3_palette_4alla_1.jpg",
    "phase_3/maps/phase_3_palette_4alla_1_a.rgb",
    "phase_3.5/maps/gamegui_palette_2tlla_1.jpg",
    "phase_3.5/maps/gamegui_palette_2tlla_1_a.rgb",
}


# the three round chat buttons (and their alpha mask) come from this zip when it is given as the third argument
CHAT_ZIP_PREFIX = "Resources-Upscaled-4x/"
CHAT_ZIP_FILES = {
    "phase_3.5/maps/gamegui_palette_4alla_3.jpg",
    "phase_3.5/maps/gamegui_palette_4alla_3_a.rgb",
}

CUSTOM_ART = {
    "phase_3.5/maps/GS_sign.jpg",
    "phase_3.5/maps/GS_sign_a.rgb",
    "phase_8/maps/GS_signBIG_BR.jpg",
    "phase_8/maps/GS_signBIG_BR_a.rgb",
    "phase_3/maps/pat_sky_backdrop.jpg",
}

PROTECTED_FILES = CHAT | CHAT_ZIP_FILES | CUSTOM_ART


def git_zip(rev, name):
    blob = subprocess.run(["git", "show", rev + ":" + name], capture_output=True, check=True).stdout
    return zipfile.ZipFile(io.BytesIO(blob))


def jpg_bytes(im):
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=92, subsampling=0, optimize=True)
    return b.getvalue()


def rgb_bytes(im):
    b = io.BytesIO()
    im.convert("L").save(b, "SGI")
    return b.getvalue()


def sharp_textures():
    """Names (lower case, no folder) of the pictures that the chat buttons and the tree models draw with."""
    names = set()
    for pack in sorted(f for f in os.listdir(".") if f.endswith(".zip")):
        z = git_zip(BASE_REV, pack)
        for n in z.namelist():
            low = n.lower()
            wanted = low.endswith("models/gui/chat_input_gui.bam.pz") or (
                low.endswith(".bam.pz") and "tree" in os.path.basename(low) and "treehouse" not in low)
            if not wanted:
                continue
            try:
                data = zlib.decompress(z.read(n))
            except Exception:
                continue
            for m in re.findall(rb"[\w./-]*\.jpg", data):
                names.add(os.path.basename(m.decode()).lower())
    return names

TOON_MODEL = re.compile(r"^(tt_a_chr|avatar-|(bear|cat|duck|horse|monkey|mouse|pig|rabbit)-heads|dog(LL|MM|SS)_|dog-lashes)")


def toon_and_hud_textures():
    """Names (lower case) of the pictures that toons (heads, bodies, clothes) and the menus and HUD (models/gui) draw with."""
    names = set()
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "toon_clothing_textures.txt"), encoding="utf8") as f:
        names.update(line.strip().lower() for line in f if line.strip())
    for pack in sorted(f for f in os.listdir(".") if f.endswith(".zip")):
        z = git_zip(BASE_REV, pack)
        for n in z.namelist():
            low = n.lower()
            base = os.path.basename(low)
            if not low.endswith(".bam.pz"):
                continue
            toon = "/models/char/" in low and (TOON_MODEL.match(base) or base.endswith(("-clothes.bam.pz", "-clothes2.bam.pz", "-shirts.bam.pz")))
            if not (toon or "/models/gui/" in low):
                continue
            try:
                data = zlib.decompress(z.read(n))
            except Exception:
                continue
            for m in re.findall(rb"[\w./-]*\.jpg", data):
                names.add(os.path.basename(m.decode()).lower())
    return names


def decoded_mb(size):
    return size[0] * size[1] * 4 * 4 / 3 / 1e6


def main(src_dir, out_dir, chat_zip=None):
    chat_zf = zipfile.ZipFile(chat_zip) if chat_zip else None
    os.makedirs(out_dir, exist_ok=True)
    packs = sorted(f for f in os.listdir(".") if f.endswith(".zip"))
    stats = Counter()
    skipped = Counter()
    sharp_skips = []
    notes = []
    mem_before = mem_after = 0.0
    sizes_ok = True
    sharp = sharp_textures() | toon_and_hud_textures()
    sharp_done = set()

    for pack in packs:
        base = git_zip(BASE_REV, pack)
        ot = git_zip(OT_REV, pack)
        gz = git_zip(GREMZY_REV, pack)
        names = set(base.namelist())
        ot_names = set(ot.namelist())
        plan = {}

        for n in base.namelist():
            if n in CHAT:
                plan[n] = gz.read(n)
                stats["chat button files from Gremzy"] += 1
                continue
            if chat_zf is not None and n in CHAT_ZIP_FILES:
                plan[n] = chat_zf.read(CHAT_ZIP_PREFIX + n)
                stats["round chat button files from the downloads zip"] += 1
                continue
            if n in BOOK_MAP:
                sp = os.path.join(src_dir, n)
                if os.path.exists(sp):
                    plan[n] = open(sp, "rb").read()
                    stats["book map files at full size"] += 1
                continue
            if not n.lower().endswith(".jpg") or n not in ot_names:
                continue
            # contributor edits to an Open Toontown file are theirs, never overwritten
            if hashlib.md5(base.read(n)).digest() != hashlib.md5(ot.read(n)).digest():
                skipped["edited by a contributor"] += 1; sharp_skips.append((n, "edited by a contributor"))
                continue
            sp = os.path.join(src_dir, n)
            if not os.path.exists(sp):
                skipped["no restoration file"] += 1; sharp_skips.append((n, "no restoration file"))
                continue
            try:
                o_img = Image.open(io.BytesIO(ot.read(n))).convert("RGB")
                s_img = Image.open(sp).convert("RGB")
            except Exception:
                skipped["unreadable"] += 1; sharp_skips.append((n, "unreadable"))
                continue
            osz, ssz = o_img.size, s_img.size
            if ssz[0] < osz[0] or ssz[1] < osz[1]:
                skipped["restoration is smaller, kept ours"] += 1; sharp_skips.append((n, "restoration is smaller, kept ours"))
                continue
            # the restoration sometimes redraws a sheet with other proportions but the same picture (the tree top is
            # 128x128 here and 256x512 there); for the chat button and tree textures that is squeezed to our shape,
            # and the same comparisons below still have to pass
            if (abs(ssz[0] / ssz[1] - osz[0] / osz[1]) > RATIO_TOL * osz[0] / osz[1]
                    and os.path.basename(n).lower() not in sharp):
                skipped["different proportions"] += 1; sharp_skips.append((n, "different proportions"))
                continue
            an = n[:-4] + "_a.rgb"
            has_a = an in names and an in ot_names
            s_alpha = None
            o_cmp = o_img
            s_small = s_img.resize(osz, Image.LANCZOS)
            s_cmp = s_small
            tsz = osz
            if os.path.basename(n).lower() in sharp:
                bn = os.path.basename(n).lower()
                cap = HOOD_CAP if any(w in bn for w in HOOD_WORDS) else SHARP_CAP
                scale = SHARP_SMALL_SCALE if max(osz) <= 128 else SHARP_SCALE
                if cap == HOOD_CAP:
                    scale = max(scale, 4)
                fx = min(scale, cap / osz[0], ssz[0] / osz[0])
                fy = min(scale, cap / osz[1], ssz[1] / osz[1])
                if fx > 1 or fy > 1:
                    tsz = (round(osz[0] * max(fx, 1)), round(osz[1] * max(fy, 1)))
            if has_a:
                ap = os.path.join(src_dir, an)
                if not os.path.exists(ap):
                    skipped["alpha mask missing in restoration"] += 1; sharp_skips.append((n, "alpha mask missing in restoration"))
                    continue
                try:
                    s_alpha = Image.open(ap).convert("L")
                    o_alpha = Image.open(io.BytesIO(ot.read(an))).convert("L")
                except Exception:
                    skipped["alpha unreadable"] += 1; sharp_skips.append((n, "alpha unreadable"))
                    continue
                if s_alpha.size != ssz or o_alpha.size != osz:
                    skipped["alpha size differs"] += 1; sharp_skips.append((n, "alpha size differs"))
                    continue
                grey = Image.new("RGB", osz, (128, 128, 128))
                o_cmp = Image.composite(o_img, grey, o_alpha)
                s_cmp = Image.composite(s_small, grey, s_alpha.resize(osz, Image.LANCZOS))
            diff = ImageChops.difference(o_cmp, s_cmp)
            mad = sum(ImageStat.Stat(diff).mean) / 3
            bw, bh = max(1, osz[0] // 16), max(1, osz[1] // 16)
            blk = max(diff.convert("L").resize((bw, bh), Image.BOX).getdata())
            # a tree the restoration has redrawn (other colours and leaves) still fits our model when its outline, the alpha
            # mask, lines up; the colour comparison is then skipped for it
            tree_redrawn = False
            if (mad > MAD_MAX or blk > BLOCK_MAX) and has_a and os.path.basename(n).lower() in sharp and "tree" in os.path.basename(n).lower():
                a_diff = ImageChops.difference(o_alpha, s_alpha.resize(osz, Image.LANCZOS))
                tree_redrawn = ImageStat.Stat(a_diff).mean[0] <= MAD_MAX
            if mad > MAD_MAX and not tree_redrawn:
                skipped["layout differs"] += 1; sharp_skips.append((n, "layout differs"))
                continue
            if blk > BLOCK_MAX and not tree_redrawn:
                skipped["a tile differs (extra art)"] += 1; sharp_skips.append((n, "a tile differs (extra art)"))
                continue
            out_img = s_img.resize(tsz, Image.LANCZOS) if tsz != ssz else s_img
            out_alpha = (s_alpha.resize(tsz, Image.LANCZOS) if tsz != ssz else s_alpha) if has_a else None
            plan[n] = jpg_bytes(out_img)
            if has_a:
                plan[an] = rgb_bytes(out_alpha)
            if tsz != osz:
                sharp_done.add(n)
                stats["chat button / tree pictures kept larger than our size"] += 1
            else:
                stats["pictures from restoration, at our size"] += 1
                if ssz != osz:
                    stats["  of which scaled down"] += 1

        out = os.path.join(out_dir, pack)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
            for i in base.infolist():
                data = plan.get(i.filename)
                if data is None:
                    data = base.read(i)
                zi = zipfile.ZipInfo(i.filename, i.date_time)
                zi.compress_type = zipfile.ZIP_STORED
                zi.external_attr = i.external_attr
                z.writestr(zi, data)
        chk = zipfile.ZipFile(out)
        assert chk.testzip() is None and chk.namelist() == base.namelist(), pack
        assert all(i.compress_type == 0 and not i.flag_bits & 8 for i in chk.infolist()), pack

        # memory and size check
        for i in base.infolist():
            if not i.filename.lower().endswith((".jpg", ".png")):
                continue
            try:
                b_sz = Image.open(io.BytesIO(base.read(i.filename))).size
                a_sz = Image.open(io.BytesIO(chk.read(i.filename))).size
            except Exception:
                continue
            mem_before += decoded_mb(b_sz)
            mem_after += decoded_mb(a_sz)
            if i.filename in plan and i.filename not in BOOK_MAP and i.filename not in CHAT and i.filename not in CHAT_ZIP_FILES and i.filename not in sharp_done and a_sz != b_sz:
                sizes_ok = False
                notes.append("SIZE MISMATCH " + i.filename)
        print("wrote", pack, round(os.path.getsize(out) / 1e6, 1), "MB", "(%d files replaced)" % len(plan))

    print()
    for k, v in sorted(stats.items()):
        print("%-48s %d" % (k, v))
    print("kept ours, by reason:")
    for k, v in skipped.most_common():
        print("  %-46s %d" % (k, v))
    print("decoded texture memory (RGBA + mips): main %.0f MB -> new %.0f MB" % (mem_before, mem_after))
    print("every swapped picture is at Open Toontown's size, apart from the chat button / tree ones:", sizes_ok)
    for m in notes:
        print(m)
    for sn, why in sharp_skips:
        if os.path.basename(sn).lower() in sharp:
            print("  tree/chat texture kept at our size: %-70s %s" % (sn, why))
    json.dump({"stats": stats, "skipped": skipped}, open(os.path.join(out_dir, "build_report.json"), "w"))


def _try_git_zip(rev, name):
    try:
        return git_zip(rev, name)
    except subprocess.CalledProcessError:
        return None


def _is_protected_or_custom(n, ot_z, base_z, rest_z, cur_z, ot_names, base_names, rest_names):
    """Return (is_protected, reason) for a texture path."""
    if n in PROTECTED_FILES:
        return True, "protected custom art"
    if n not in ot_names:
        return True, "not in Open Toontown"
    if n in base_names and hashlib.md5(base_z.read(n)).digest() != hashlib.md5(ot_z.read(n)).digest():
        return True, "edited by a contributor"
    if rest_z is not None and n in rest_names and hashlib.md5(cur_z.read(n)).digest() != hashlib.md5(rest_z.read(n)).digest():
        return True, "edited after restoration build"
    return False, None


def _target_hd_size(ssz, cur_sz, max_dim=0):
    """Return upgraded (w, h) if source beats cur_sz (respecting max_dim), else None."""
    tsz = ssz
    if max_dim and max_dim > 0 and max(ssz) > max_dim:
        scale = float(max_dim) / float(max(ssz))
        tsz = (
            max(cur_sz[0], int(round(ssz[0] * scale))),
            max(cur_sz[1], int(round(ssz[1] * scale))),
        )
    if tsz[0] > cur_sz[0] or tsz[1] > cur_sz[1]:
        return tsz
    return None


def build_hd_overlay(out_zip, src_dir=None, from_rev=None, base_rev="HEAD", max_dim=0, manifest_path=None):
    """Build a texture-only HD overlay zip for native clients (jpg deflated, rgb stored).

    Exactly one of src_dir (external Toontown Texture Restoration jpg/ folder) or
    from_rev (git commit in this repository, e.g. 1188059d) must be provided.
    """
    if bool(src_dir) == bool(from_rev):
        raise ValueError("Specify exactly one of src_dir or from_rev")

    out_parent = os.path.dirname(os.path.abspath(out_zip))
    if out_parent:
        os.makedirs(out_parent, exist_ok=True)

    packs = sorted(f for f in os.listdir(".") if f.endswith(".zip"))
    sharp = sharp_textures() | toon_and_hud_textures()
    skipped = Counter()
    entries = []  # list of (arcname, date_time, external_attr, bytes)
    upgraded_textures = 0
    mem_before = mem_after = 0.0

    for pack in packs:
        cur = git_zip(base_rev, pack)
        ot = git_zip(OT_REV, pack)
        base = git_zip(BASE_REV, pack)
        rest = _try_git_zip(RESTORATION_REV, pack)
        src_z = git_zip(from_rev, pack) if from_rev else None

        cur_names = set(cur.namelist())
        ot_names = set(ot.namelist())
        base_names = set(base.namelist())
        rest_names = set(rest.namelist()) if rest is not None else set()
        src_names = set(src_z.namelist()) if src_z is not None else set()
        pack_added = 0

        for info in cur.infolist():
            n = info.filename
            low = n.lower()
            if not low.endswith((".jpg", ".png")):
                continue
            try:
                cur_raw = cur.read(n)
                cur_sz = Image.open(io.BytesIO(cur_raw)).size
            except Exception:
                skipped["unreadable base image"] += 1
                continue
            mem_before += decoded_mb(cur_sz)
            final_sz = cur_sz

            if not low.endswith(".jpg"):
                mem_after += decoded_mb(final_sz)
                continue

            is_prot, why = _is_protected_or_custom(n, ot, base, rest, cur, ot_names, base_names, rest_names)
            if is_prot:
                skipped[why] += 1
                mem_after += decoded_mb(final_sz)
                continue

            if from_rev:
                if n not in src_names:
                    skipped["missing in source rev"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                s_raw = src_z.read(n)
            else:
                sp = os.path.join(src_dir, n)
                if not os.path.exists(sp):
                    skipped["no restoration file"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                with open(sp, "rb") as f:
                    s_raw = f.read()

            try:
                s_img_raw = Image.open(io.BytesIO(s_raw))
                s_img_raw.load()
                s_img = s_img_raw.convert("RGB")
                ssz = s_img.size
            except Exception:
                skipped["unreadable"] += 1
                mem_after += decoded_mb(final_sz)
                continue

            an = n[:-4] + "_a.rgb"
            has_a = an in cur_names and an in ot_names
            if has_a and an in PROTECTED_FILES:
                skipped["protected custom art"] += 1
                mem_after += decoded_mb(final_sz)
                continue

            a_raw = None
            s_alpha_raw = None
            s_alpha = None
            if has_a:
                if from_rev:
                    if an not in src_names:
                        skipped["alpha mask missing in source"] += 1
                        mem_after += decoded_mb(final_sz)
                        continue
                    a_raw = src_z.read(an)
                else:
                    ap = os.path.join(src_dir, an)
                    if not os.path.exists(ap):
                        skipped["alpha mask missing in restoration"] += 1
                        mem_after += decoded_mb(final_sz)
                        continue
                    with open(ap, "rb") as f:
                        a_raw = f.read()
                try:
                    s_alpha_raw = Image.open(io.BytesIO(a_raw))
                    s_alpha_raw.load()
                    s_alpha = s_alpha_raw.convert("L")
                except Exception:
                    skipped["alpha unreadable"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                if s_alpha.size != ssz:
                    skipped["alpha size differs"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue

            if src_dir:
                try:
                    o_img = Image.open(io.BytesIO(ot.read(n))).convert("RGB")
                except Exception:
                    skipped["unreadable OT image"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                osz = o_img.size
                if ssz[0] < osz[0] or ssz[1] < osz[1]:
                    skipped["restoration is smaller, kept ours"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                if (abs(ssz[0] / ssz[1] - osz[0] / osz[1]) > RATIO_TOL * osz[0] / osz[1]
                        and os.path.basename(n).lower() not in sharp):
                    skipped["different proportions"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                o_cmp = o_img
                s_small = s_img.resize(osz, Image.LANCZOS)
                s_cmp = s_small
                o_alpha = None
                if has_a:
                    try:
                        o_alpha = Image.open(io.BytesIO(ot.read(an))).convert("L")
                    except Exception:
                        skipped["alpha unreadable"] += 1
                        mem_after += decoded_mb(final_sz)
                        continue
                    if o_alpha.size != osz:
                        skipped["alpha size differs"] += 1
                        mem_after += decoded_mb(final_sz)
                        continue
                    grey = Image.new("RGB", osz, (128, 128, 128))
                    o_cmp = Image.composite(o_img, grey, o_alpha)
                    s_cmp = Image.composite(s_small, grey, s_alpha.resize(osz, Image.LANCZOS))
                diff = ImageChops.difference(o_cmp, s_cmp)
                mad = sum(ImageStat.Stat(diff).mean) / 3
                bw, bh = max(1, osz[0] // 16), max(1, osz[1] // 16)
                blk = max(diff.convert("L").resize((bw, bh), Image.BOX).getdata())
                tree_redrawn = False
                if (mad > MAD_MAX or blk > BLOCK_MAX) and has_a and os.path.basename(n).lower() in sharp and "tree" in os.path.basename(n).lower():
                    a_diff = ImageChops.difference(o_alpha, s_alpha.resize(osz, Image.LANCZOS))
                    tree_redrawn = ImageStat.Stat(a_diff).mean[0] <= MAD_MAX
                if mad > MAD_MAX and not tree_redrawn:
                    skipped["layout differs"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue
                if blk > BLOCK_MAX and not tree_redrawn:
                    skipped["a tile differs (extra art)"] += 1
                    mem_after += decoded_mb(final_sz)
                    continue

            tsz = _target_hd_size(ssz, cur_sz, max_dim=max_dim)
            if tsz is None:
                skipped["already at or above source size"] += 1
                mem_after += decoded_mb(final_sz)
                continue

            if tsz == ssz and s_img_raw.mode == "RGB" and s_img_raw.format == "JPEG":
                out_jpg = s_raw
            else:
                out_img = s_img.resize(tsz, Image.LANCZOS) if tsz != ssz else s_img
                out_jpg = jpg_bytes(out_img)

            entries.append((n, info.date_time, info.external_attr, out_jpg))
            pack_added += 1
            upgraded_textures += 1
            final_sz = tsz

            if has_a:
                if tsz == s_alpha.size and s_alpha_raw.mode == "L" and s_alpha_raw.format == "SGI":
                    out_alpha = a_raw
                else:
                    out_a_img = s_alpha.resize(tsz, Image.LANCZOS) if tsz != s_alpha.size else s_alpha
                    out_alpha = rgb_bytes(out_a_img)
                a_info = cur.getinfo(an)
                entries.append((an, a_info.date_time, a_info.external_attr, out_alpha))
                pack_added += 1

            mem_after += decoded_mb(final_sz)

        print("scanned %-14s (%d overlay files)" % (pack, pack_added))

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
        for arcname, date_time, external_attr, data in entries:
            # Panda3D's SGI reader seeks inside uncompressed .rgb alpha masks, which fails
            # on non-seekable ZIP_DEFLATED streams inside VirtualFileMountZip.
            ctype = zipfile.ZIP_STORED if arcname.lower().endswith(".rgb") else zipfile.ZIP_DEFLATED
            zi = zipfile.ZipInfo(arcname, date_time)
            zi.compress_type = ctype
            zi.external_attr = external_attr
            if ctype == zipfile.ZIP_DEFLATED:
                z.writestr(zi, data, compress_type=ctype, compresslevel=6)
            else:
                z.writestr(zi, data, compress_type=ctype)

    with zipfile.ZipFile(out_zip) as chk:
        assert chk.testzip() is None, "corrupt output zip: " + out_zip

    zip_size = os.path.getsize(out_zip)
    print()
    print("wrote %s (%.1f MB, jpg deflated / rgb stored)" % (out_zip, zip_size / 1e6))
    print("textures upgraded: %d (%d files written)" % (upgraded_textures, len(entries)))
    print("decoded texture memory (RGBA + mips): %.0f MB -> %.0f MB" % (mem_before, mem_after))
    print("skipped, by reason:")
    for k, v in skipped.most_common():
        print("  %-46s %d" % (k, v))

    if manifest_path:
        sha = hashlib.sha256()
        with open(out_zip, "rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                sha.update(chunk)
        manifest = {
            "file": os.path.basename(out_zip),
            "size": zip_size,
            "sha256": sha.hexdigest(),
            "textures": upgraded_textures,
            "files": len(entries),
            "base_rev": base_rev,
            "source": from_rev if from_rev else os.path.basename(os.path.abspath(src_dir)),
            "max_dim": max_dim,
            "decoded_mb_base": round(mem_before, 1),
            "decoded_mb_hd": round(mem_after, 1),
        }
        m_parent = os.path.dirname(os.path.abspath(manifest_path))
        if m_parent:
            os.makedirs(m_parent, exist_ok=True)
        with open(manifest_path, "w", encoding="utf-8") as f:
            json.dump(manifest, f, indent=2, sort_keys=True)
        print("wrote manifest %s" % manifest_path)


if __name__ == "__main__":
    _FLAGS = ("--hd-overlay", "--from-rev", "--base-rev", "--max-dim", "--manifest", "-h", "--help")
    if any(arg == flag or arg.startswith(flag + "=") for arg in sys.argv[1:] for flag in _FLAGS):
        parser = argparse.ArgumentParser(
            description="Build Toontown Texture Restoration packs or a native HD overlay zip."
        )
        parser.add_argument("--hd-overlay", default="", help="Write a texture-only HD overlay zip here")
        parser.add_argument("--from-rev", default="", help="Extract HD textures from a git commit (e.g. 1188059d)")
        parser.add_argument("--base-rev", default="HEAD", help="Base git commit to compare against (default: HEAD)")
        parser.add_argument("--max-dim", type=int, default=0, help="Optional max edge size for HD textures (0 = uncapped)")
        parser.add_argument("--manifest", default="", help="Optional path to write a JSON manifest for the HD overlay")
        parser.add_argument("positional", nargs="*", help="<src_dir> for --hd-overlay, or legacy <src_dir> <out_dir> [chat_zip]")
        args = parser.parse_args()
        if args.hd_overlay:
            src_dir = None
            from_rev = args.from_rev or None
            if from_rev:
                if args.positional:
                    parser.error("Do not pass <src_dir> together with --from-rev")
            else:
                if len(args.positional) != 1:
                    parser.error("--hd-overlay without --from-rev requires exactly one <restoration jpg folder>")
                src_dir = args.positional[0]
            build_hd_overlay(
                out_zip=args.hd_overlay,
                src_dir=src_dir,
                from_rev=from_rev,
                base_rev=args.base_rev,
                max_dim=args.max_dim,
                manifest_path=args.manifest or None,
            )
        else:
            if len(args.positional) not in (2, 3):
                parser.error("Legacy pack build requires <src_dir> <out_dir> [chat_zip]")
            main(args.positional[0], args.positional[1], args.positional[2] if len(args.positional) > 2 else None)
    else:
        main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
