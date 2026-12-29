# Integration checks

Run tests only with a new, disposable Unity project. They create or replace the active scene, generate assets and save a result scene. Use empty output directories. The Blender script changes the factory cube and writes a small test texture.

## Blender to Unity replay

1. From the repository root, run the Blender executable with the arguments below. Replace the last path with an empty folder named `Packets` directly under your disposable Unity project root.
2. Install the Unity package in that project, then copy `tests/BlendLinkTest.cs` to its `Assets/Editor/` folder. Use a Built-in Render Pipeline project with physics enabled.
3. Close that test project before using the batch command. Use a licensed Unity installation. Substitute your executable and project paths.

```sh
blender -b --factory-startup --python-exit-code 1 --python tests/blender_test.py -- /path/to/BlendLab/Packets
Unity -batchmode -projectPath /path/to/BlendLab -executeMethod BlendLinkTest.Replay -quit -logFile /path/to/blendlink-test.log
```

Expected markers are `BLENDLINK BLENDER PASS` and `BLENDLINK UNITY PASS`. A failed expectation throws an exception. The Unity test checks a fresh scene, the original object and Rigidbody, the mesh asset identity, bounds, winding, texture import, archive and restore, persistence, reconnect and invalid input handling.

## Concurrent check

Use a fresh folder called `Live` in the disposable project root. Launch the following Blender command first. Then invoke `BlendLinkTest.Run("Live", true)` from a test-only Unity Editor method with an empty, clean scene. Blender waits up to 120 seconds for the initial acknowledgment. The Unity test waits up to 20 seconds per step.

```sh
blender -b --factory-startup --python-exit-code 1 --python tests/blender_test.py -- /path/to/BlendLab/Live --live
```

Each step calls the actual Blender sender tick and Unity receiver poll. The test waits for a separate acknowledgment after each update so intermediate states cannot be silently skipped. The normal plugin needs no acknowledgments. This exercises the exchange and scene processing, independently of clipboard UI and editor timer scheduling.

| Step | Check |
| --- | --- |
| 1 | Create cube and verify axes, rotations, scale, topology and collider |
| 2 | Rename and move while keeping existing components |
| 3 | Stretch vertices in Edit Mode and check exported coordinates and collider width |
| 4 | Apply bevel and metallic changes |
| 5 | Create a duplicate with a distinct ID |
| 6 | Remove the duplicate from the selected collection |
| 7 | Restore the duplicate and import a PNG |
| 8 | Delete it, save and reopen the scene, reconnect and reject malformed metadata |

## Two-way transforms

Copy `tests/BlendLinkRoundTrip.cs` into the disposable project's `Assets/Editor/` directory. From the repository root, launch Blender against a fresh folder under that project.

```sh
blender -b --factory-startup --python-exit-code 1 --python tests/roundtrip.py -- /path/to/BlendLab/Round
```

In the next 120 seconds, invoke `BlendLinkRoundTrip.Run("Round")` in that Unity Editor with a clean active scene. For example, put the following method in a temporary static class inside the test project's Editor folder before running Blender and choose **Tests → BlendLink round trip**.

```cs
[UnityEditor.MenuItem("Tests/BlendLink round trip")]
public static void RunRoundTrip() => BlendLinkRoundTrip.Run("Round");
```

The test uses synchronous handshakes to exercise the sending and receiving methods directly. Both editors should report `BLENDLINK ROUNDTRIP PASS`. This is independent of clipboard input and UI timer scheduling.

| Steps | Checks |
| --- | --- |
| 1–3 | Default off, no pre-enable export, root offset, scene units, parent offset, rotation, scale, locks, drag coalescing and feedback prevention |
| 4–6 | Per-object placement override, one-way restoration and Blender's receive switch |
| 7–9 | Re-enable, same-object conflict and an unrelated edit while an update is pending |
| 10–11 | Final placement and cancellation when switching off |

Run the Blender-only safety and bulk mesh checks separately.

```sh
blender -b --factory-startup --python-exit-code 1 --python tests/blender_safety.py
```

These cover foreign scenes, stale revisions, duplicate IDs, bad quaternions, malformed numbers, replayed tokens, constrained meshes, Edit Mode, singular scales and per-corner checks of a two-material mesh with and without UVs.

## Performance

Save the previous add-on's source as a separate file, then run both versions against the same generated objects.

```sh
git show v0.1.0:blender/blendlink.py > baseline.py
blender -b --factory-startup --python-exit-code 1 --python tests/benchmark.py -- baseline.py
```

Run three times and compare the median of each column across runs. Each run warms up once per operation, then measures 11 mesh packs and 31 iterations each of the move and unchanged scans. It asserts byte-identical geometry for the two versions. The move includes a view-layer update and writing scene metadata to a temporary local folder. This benchmark excludes Unity import, editor timers and network storage.
