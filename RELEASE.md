Move, rotate or scale linked objects in Unity and see the change in Blender. Two-way transforms are optional. Existing setups keep their one-way behavior.

## Upgrade

Save both scenes and stop the existing link. Install both archives below without extracting them.

1. **Blender** — Open **Edit → Preferences → Add-ons → Install from Disk**, select `BlendLink-Blender-0.2.0.zip`, enable BlendLink and restart Blender.
2. **Unity** — Open **Window → Package Manager → + → Install package from tarball** and select `com.akiftest.blendlink-0.2.0.tgz`.
3. **Connect** — Open **Tools → BlendLink**, choose **Start new link and copy path**. In Blender, press **N**, choose **BlendLink**, select your collection and click **Connect from Clipboard**.
4. **Opt in** — Check **Send Unity transforms to Blender** in Unity. Clear it any time for one-way sync. Blender also has an **Allow Unity transforms** switch.

## Other changes

- Enable **Keep Unity Transform** on a linked object to keep its placement local while its mesh updates.
- Drag updates are combined while awaiting a reply. Simultaneous edits to the same transform favor Blender. Blender skips locked, animated, constrained and Edit Mode objects.
- In a Windows Blender 5.3 test, packing a 32,512-corner mesh fell from 120.74 ms to 7.48 ms. Moving one cube in a 500-object snapshot fell from 21.96 ms to 12.69 ms. These are Blender-side timings.

Tested with Blender 5.2.2 LTS and 5.3.0 against Unity 6000.6.3f1 on Windows. Only linked object transforms travel back to Blender. Use Unity Edit Mode and Blender Object Mode. Save both scenes to keep your work. Live edits do not share Undo history.

[Setup and limits](https://github.com/Akiftest/BlendLink/blob/v0.2.0/README.md) · [Checks and benchmarks](https://github.com/Akiftest/BlendLink/blob/v0.2.0/tests/README.md)
