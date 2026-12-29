# BlendLink

Move a platform in Blender. See it move in Unity. Edit the mesh, add a bevel or change the material without exporting another FBX.

[**Download BlendLink 0.1.0**](https://github.com/Akiftest/BlendLink/releases/tag/v0.1.0) · [Test instructions](tests/README.md) · [Report an issue](https://github.com/Akiftest/BlendLink/issues)

BlendLink connects a Blender add-on to a Unity Editor window on the same computer. It sends changes in one direction, from Blender to Unity, while both apps are in use. No server, account or network port is needed.

## Install

Download both named assets from [the release](https://github.com/Akiftest/BlendLink/releases/tag/v0.1.0). Keep the files compressed. GitHub's automatic source archives contain the development tree.

| Application | File | Steps |
| --- | --- | --- |
| Blender | [BlendLink-Blender-0.1.0.zip](https://github.com/Akiftest/BlendLink/releases/download/v0.1.0/BlendLink-Blender-0.1.0.zip) | **Edit → Preferences → Add-ons**. Open the top-right menu, choose **Install from Disk**, select the ZIP and enable **BlendLink**. |
| Unity | [com.akiftest.blendlink-0.1.0.tgz](https://github.com/Akiftest/BlendLink/releases/download/v0.1.0/com.akiftest.blendlink-0.1.0.tgz) | Open **Window → Package Manager**, then **+ → Install package from tarball**. Choose the TGZ and wait for compilation. |

For a Git-based Unity install, use **Install package from git URL** with the following URL.

```text
https://github.com/Akiftest/BlendLink.git?path=/unity#v0.1.0
```

## Make your first edit

1. Start in an empty Unity scene, outside Play Mode. Choose **Tools → BlendLink**. For a platform level, turn on **Generate box colliders** before connecting.
2. Click **Start new link and copy path**. Leave the window open.
3. In Blender, put one cube in a collection. Press **N** in the 3D Viewport, open **BlendLink**, choose that collection and click **Connect from Clipboard**. An empty collection selector sends all local meshes in the active view layer.
4. Move the cube along Blender Z. Its linked GameObject moves along Unity Y. Enter Edit Mode, stretch the cube, then return to Object Mode to see evaluated modifiers.
5. Attach a gameplay script in Unity. Rename the cube in Blender. The same GameObject keeps the script.
6. Save both the Blender file and the Unity scene. The Blender scene and linked objects receive persistent `_blendlink_id` custom properties. The Unity marker stores the matching IDs.

**Try a small collection first.** BlendLink creates its own root. It won't adopt an existing FBX import by name. Keep a checkpoint before using a production scene. Use one Blender source per link and one collection scope per source scene. Changing the scope can deactivate objects outside it.

## What updates

| Blender edit | Unity result |
| --- | --- |
| Translate, rotate or scale | Local transform below a common root, using the Blender world transform and scene unit scale |
| Move vertices or extrude | Live edit cage, with mesh modifiers applied on return to Object Mode |
| Change geometry | Mesh updated in place with normals, active UV layer, material slots and triangle winding conversion |
| Duplicate, rename or remove | New ID for the duplicate, same ID on rename, inactive original on removal |
| Change a basic material | Opaque base color, metallic, roughness converted to smoothness, optional PNG or JPEG wired directly to Principled Base Color |
| Resize a mesh with generated boxes enabled | BlendLink's own BoxCollider follows the mesh bounds. Existing custom colliders are left alone |

Blender controls linked names, transforms and meshes. Keep linked objects directly under the generated root. Existing gameplay components stay on the object. To keep custom Unity materials, enable **Keep Unity Materials** on its Blend Link Object component before replacing the assigned materials.

## Stop, reconnect and recover

- **Pause** holds the Unity side. **Resume** picks up the latest snapshot. **Stop** leaves the current objects and generated assets in place. **Disconnect** on the Blender side stops sending.
- Entering Play Mode stops the receiver. After returning to Edit Mode, choose **Resume previous link** or start a new link and reconnect from Blender. A new path still matches objects through their saved IDs.
- **Resend All** refreshes the Blender export cache. For a missing object, check the view layer, collection and local mesh type. For a disappeared object, check inactive children under the BlendLink root.
- Avoid duplicating a linked GameObject inside Unity without removing its copied BlendLink marker. Duplicating from Blender gives the copy a distinct ID.
- Generated meshes, images and materials live under `Assets/BlendLink/<source-id>/`. Commit these, their metadata, the Unity package and the scene. Generated assets can be shared by scenes linked to the same Blender source. Old material and image assets are retained, so check references before cleaning them up.
- Temporary exchanges live in `Library/BlendLink/`. Geometry and images are content-addressed, and the scene manifest is replaced atomically. Only connect to a local folder you trust. Stop both sides before clearing stale exchange folders.

## Scope and testing

Tested on Windows with Blender **5.2.2 LTS** and **5.3.0**, and Unity **6000.6.3f1** using the Built-in Render Pipeline. Both Blender versions passed replay in Unity. A concurrent Blender 5.3 and Unity run also checked eight successive updates, including save/reopen and reconnect. See [how to reproduce](tests/README.md). GitHub Actions validates packaging separately.

- This first release is for static meshes in Edit Mode. It does not transfer rigs, animation clips, cameras, lights, arbitrary shader graphs, baked lighting or Unity changes back to Blender.
- Hierarchies are flattened below the root. Sheared transforms and instanced geometry may need to be applied or realized in Blender. Edit Mode previews the cage and approximates split normals.
- The material reader uses the first Principled BSDF. It cannot bake procedural textures. Use **Keep Unity Materials** for custom shaders. Other render pipelines have not been tested.
- Large edits can stall either editor. The sender checks for changes about every 80 ms. Transfer time depends on geometry size and editor load. Limits include 10,000 objects, 2 million mesh corners or triangles per object, 256 material slots, 32 MiB per image, 16 MiB per manifest and 256 MiB of distinct changed mesh files per update.
- The receiver marks scenes dirty. Live changes are not an Undo transaction. Removing a mesh deactivates the linked object and keeps its components so restoring it with the same ID can reactivate it.

## Development

Run `python tools/package.py` with Python 3.11 or newer to build and validate both installers in `dist/`. No external Python modules are required for packaging. To report a problem, include Blender and Unity versions, the render pipeline, the operation you performed and the first error. Small synthetic examples are welcome.

The [Blender add-on](blender/COPYING) is GPL-3.0-or-later. The [Unity package](unity/LICENSE.md) is MIT licensed. This is an independent community project.
