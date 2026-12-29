Live mesh editing from Blender to the Unity Editor on one computer. This first release focuses on static level geometry.

**Install both files below.** Leave the archives compressed.

- In Blender, open **Edit → Preferences → Add-ons → Install from Disk**, choose `BlendLink-Blender-0.1.0.zip` and enable BlendLink.
- In Unity, open **Window → Package Manager**, select **+ → Install package from tarball** and select `com.akiftest.blendlink-0.1.0.tgz`.

Open **Tools → BlendLink** in Unity and click **Start new link and copy path**. In Blender's 3D Viewport, press **N**, open **BlendLink**, choose a collection and click **Connect from Clipboard**.

Tested on Windows with Blender 5.2.2, Blender 5.3.0 and Unity 6000.6.3f1. One-way sync in Edit Mode. Deletions deactivate linked objects. Save both scenes to keep link IDs. See [setup, limits and recovery](https://github.com/Akiftest/BlendLink#readme) before using with an existing project.
