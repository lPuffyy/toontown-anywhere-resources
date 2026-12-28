# toontown-anywhere-resources

Game resource packs (textures, models, sounds) served by Toontown: Anywhere. Private repo.
Each `phase_*.zip` is one pack; `models.zip` holds shared models.

## What is in `main`

The textures are the Toontown Texture Restoration set, scaled down to the size Open Toontown's own file has
(about 1,470 textures), plus the following. Everything else is Open Toontown's original, unchanged.

- **Kept bigger than Open Toontown's:** the pictures that toons (heads, bodies, clothes), the menus and HUD
  (`models/gui`) and every tree model draw with. Four times the size when 128 px or less on the long side,
  otherwise twice (up to 512 px, or 1024 px for sheets only one neighbourhood uses), never past what the
  restoration has. That adds about 350 MB of decoded texture memory across the whole game; a scene loads only part of it.
- **Full size:** the shticker book map (`phase_3.5/maps/toontown_map` and its alpha).
- **Chat buttons:** the sheet with the three round buttons, `gamegui_palette_4alla_3` (512 px, with its alpha mask),
  comes from the `Resources-Upscaled-4x` zip, because the restoration has no bigger version of it.
- **Our own work, never overwritten:** the holiday cosmetics, the Lawbot Field Offices, the redrawn Fish Album
  scroll triangles and chat chevrons, and every other contributor addition.

Built by `build_restoration_pack.py`:

```
python -I build_restoration_pack.py <restoration jpg folder> <output folder> [<upscaled-4x zip>]
```

## Native HD overlay pack

Native desktop clients (not browsers) can mount an optional texture-only `hd_restoration.zip`
overlay on top of `resources/` via Panda3D's VirtualFileSystem when the machine has enough RAM.
Download the prebuilt pack from the [`hd-restoration-v1` release](https://github.com/lPuffyy/toontown-anywhere-resources/releases/tag/hd-restoration-v1)
and place it in `resources/` (or pass `--hd-pack <path>`). It is hosted as a release asset rather
than tracked in git/LFS so browser builds and nightly updates do not need Git LFS.
The overlay uses `ZIP_DEFLATED` for `.jpg` and `ZIP_STORED` for `_a.rgb` alpha masks (so Panda3D's
SGI reader can seek inside them), never touches models/sounds/DNA, and skips contributor additions
and post-restoration custom art (Gag Shop signs, Pick a Toon sky, chat button sheets).

Build from the full Toontown Texture Restoration `jpg/` folder:

```
python -I build_restoration_pack.py --hd-overlay hd_restoration.zip --manifest hd_restoration.json <restoration jpg folder>
```

Or extract the 5x subset already in git history (`1188059d`) without the external folder:

```
python -I build_restoration_pack.py --hd-overlay hd_restoration.zip --from-rev 1188059d --manifest hd_restoration.json
```

## Credits

- **Toontown Texture Restoration**: the source of the upgraded textures.
- **Gremzy**: the remastered chat sheets.
- Contributors: Darth (Lawbot Field Offices), MissPickles (phase_4 update), MildMikeX (holiday cosmetics and Holly Jolly Games assets), DaddyDino (cog suit outfits and Senior VP accessories), Baby Girl (Valentine's Day clothing, accessories and furnishings).

## Earlier sets

Each is a commit; check out its packs to get it back. `downscale_textures.py` rebuilds the 256 px and 128 px sets.

| Set | Commit |
|---|---|
| Original Open Toontown textures (plus contributor additions, book map at 1024 px) | `f269620` |
| 256 px set | `3ae0b07` |
| 128 px set (too soft for the Pick a Toon screen) | `a0d57b4` |
| 5x full-size set | `07d4921` |
