// SPDX-License-Identifier: MIT
// Place only in the Editor folder of an empty test project.
using System;
using System.IO;
using System.Linq;
using System.Threading;
using BlendLink;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class BlendLinkTest
{
    static void Check(bool ok, string message)
    {
        if (!ok) throw new Exception("BlendLink test: " + message);
    }

    static BlendLinkObject[] Linked()
    {
        return SceneManager.GetActiveScene().GetRootGameObjects()
            .SelectMany(o => o.GetComponentsInChildren<BlendLinkObject>(true))
            .Where(x => !string.IsNullOrEmpty(x.objectId)).ToArray();
    }

    public static void Replay() => Run("Packets", false);

    public static void Run(string directory, bool live)
    {
        Check(!SceneManager.GetActiveScene().isDirty, "Use a clean, dedicated test project.");
        string path = AssetDatabase.GenerateUniqueAssetPath("Assets/BlendLinkResult.unity");
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var sentinel = new GameObject("Unrelated object");
        var receiver = new Receiver(directory, true);
        BlendLinkObject original = null, twin = null;
        Mesh mesh = null;
        Rigidbody body = null;
        for (int step = 1; step <= 8; step++)
        {
            if (live)
            {
                var end = DateTime.UtcNow.AddSeconds(20);
                while (!receiver.Poll())
                {
                    Check(DateTime.UtcNow < end, "Timed out at step " + step);
                    Thread.Sleep(20);
                }
                Check(!receiver.Poll(), "Repeated revisions should be ignored");
            }
            else
            {
                string packet = Path.Combine(directory, step.ToString("00") + ".json");
                Check(receiver.ApplyFile(packet), "Failed to apply packet");
                Check(!receiver.ApplyFile(packet), "Duplicate revision was not ignored");
            }
            var all = Linked();
            Check(sentinel && sentinel.activeSelf, "Changed unrelated scene object");
            Check(receiver.Count == ((step == 5 || step == 7) ? 2 : 1), "Object count " + step);
            if (step == 1)
            {
                original = all.Single();
                var tr = original.transform;
                Check(tr.name == "Balcony" && tr.localPosition == new Vector3(1,3,2), "Translation");
                Check(tr.localScale == new Vector3(2,4,3), "Scale");
                Check(Quaternion.Angle(tr.localRotation, Quaternion.AngleAxis(-0.35f * Mathf.Rad2Deg, Vector3.up)) < 0.1f, "Rotation");
                mesh = original.GetComponent<MeshFilter>().sharedMesh;
                Check(mesh.vertexCount == 24 && mesh.triangles.Length == 36 && mesh.uv.Length == 24, "Cube data");
                var ids = mesh.triangles;
                var v = mesh.vertices;
                Check(Vector3.Dot(Vector3.Cross(v[ids[1]]-v[ids[0]], v[ids[2]]-v[ids[0]]), mesh.normals[ids[0]]) > 0, "Winding");
                body = original.gameObject.AddComponent<Rigidbody>();
                body.isKinematic = true;
                Check(original.generatedBox && original.generatedBox.size == mesh.bounds.size, "Box collider");
            }
            else
            {
                Check(all.Contains(original) && original.GetComponent<Rigidbody>() == body && body.isKinematic, "Component lost");
                Check(original.name == "Platform" && original.transform.localPosition.x == 5, "Rename and move");
                Check(original.GetComponent<MeshFilter>().sharedMesh == mesh, "Mesh asset identity");
            }
            if (step == 3) Check(Mathf.Abs(original.generatedBox.size.x - 3f) < 0.001f, "Edit Mode box bounds");
            if (step == 4)
            {
                Check(mesh.vertexCount > 24, "Applied bevel");
                var mat = original.GetComponent<MeshRenderer>().sharedMaterial;
                Check(Mathf.Approximately(mat.GetFloat("_Metallic"), 0.75f), "Updated metallic");
            }
            if (step == 5) twin = all.Single(x => x != original);
            if (step == 6 || step == 8) Check(twin && !twin.gameObject.activeSelf && receiver.Archived == 1, "Archive");
            if (step == 7)
            {
                Check(twin && twin.gameObject.activeSelf && receiver.Archived == 0, "Restore");
                Check(original.GetComponent<MeshRenderer>().sharedMaterial.mainTexture != null, "Image import");
            }
            if (live) File.WriteAllText(Path.Combine(directory, receiver.Revision + ".ack"), "ok");
        }
        Check(EditorSceneManager.SaveScene(SceneManager.GetActiveScene(), path), "Save");
        EditorSceneManager.OpenScene(path, OpenSceneMode.Single);
        var restored = Linked().Single(x => x.gameObject.activeSelf);
        Check(restored.GetComponent<MeshFilter>().sharedMesh.vertexCount > 24 &&
              restored.GetComponent<MeshRenderer>().sharedMaterial.mainTexture &&
              restored.GetComponent<Rigidbody>().isKinematic, "Scene persistence");
        var again = new Receiver(directory, true);
        Check(again.Poll() && Linked().Length == 2, "Reconnect duplicated objects");
        Check(EditorSceneManager.SaveScene(SceneManager.GetActiveScene()), "Save after reconnect");
        string invalid = Path.Combine(directory, "invalid.json");
        File.WriteAllText(invalid, "{\"version\":1,\"source\":\"../bad\",\"objects\":[]}");
        try { again.ApplyFile(invalid); throw new Exception("Invalid scene accepted"); }
        catch (InvalidDataException) { Check(Linked().Length == 2, "Invalid scene modified hierarchy"); }
        Debug.Log("BLENDLINK UNITY PASS " + Application.unityVersion);
    }
}
