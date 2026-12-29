// SPDX-License-Identifier: MIT
using System;
using System.IO;
using System.Threading;
using BlendLink;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

public static class BlendLinkRoundTrip
{
    static void Check(bool ok, string message)
    {
        if (!ok) throw new Exception("BlendLink round trip: " + message);
    }

    public static void Run(string directory)
    {
        Check(!SceneManager.GetActiveScene().isDirty, "Use an empty, clean test project.");
        EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var receiver = new Receiver(directory, true);
        var outbound = Path.Combine(directory, "transforms.json");
        void Begin(int step)
        {
            var end = DateTime.UtcNow.AddSeconds(45);
            while (!File.Exists(Path.Combine(directory, "ready" + step)))
            {
                Check(DateTime.UtcNow < end, "Blender timeout " + step);
                Thread.Sleep(20);
            }
            Check(receiver.Poll() == (step != 11), "Expected snapshot at " + step);
        }
        void Done(int step) => File.WriteAllText(Path.Combine(directory, "done" + step), "ok");

        Begin(1);
        var tr = GameObject.Find("Platform").transform;
        var link = tr.GetComponent<BlendLinkObject>();
        var locked = GameObject.Find("Locked").transform;
        Check(tr.localPosition.x == 3 && receiver.AcceptsTransforms, "Initial pose or capability");
        tr.localPosition = Vector3.right;
        Check(!receiver.TwoWay && receiver.SendTransforms() == 0 && !File.Exists(outbound), "Default");
        receiver.SetTwoWay(true);
        Check(receiver.SendTransforms() == 0, "Sent pre-enable change");
        tr.parent.position = Vector3.forward * 50;
        Check(receiver.SendTransforms() == 0, "Root movement leaked");
        tr.localPosition = new Vector3(4, 5, 6);
        tr.localRotation = Quaternion.AngleAxis(90, Vector3.up);
        tr.localScale = new Vector3(1, 2, 3);
        locked.localPosition = Vector3.one;
        Check(receiver.SendTransforms() == 2 && File.Exists(outbound), "Submit");
        tr.localPosition = new Vector3(7, 5, 6);
        Check(receiver.SendTransforms() == 0, "Overwrote request before acknowledgment");
        Done(1);

        Begin(2);
        Check(locked.localPosition == Vector3.zero && receiver.Rejected == 1, "Protected object");
        Check(tr.localPosition.x == 7 && receiver.SendTransforms() == 1, "Drag coalescing");
        Done(2);

        Begin(3);
        Check(tr.localPosition.x == 7 && receiver.SendTransforms() == 0 && !receiver.AwaitingReply, "Feedback");
        link.keepUnityTransform = true;
        tr.localPosition = Vector3.right * 200;
        Check(receiver.SendTransforms() == 0, "Override sent");
        Done(3);

        Begin(4);
        Check(tr.localPosition.x == 200, "Override lost");
        link.keepUnityTransform = false;
        receiver.SetTwoWay(false);
        Done(4);

        Begin(5);
        Check(tr.localPosition.x == 9, "One-way failed");
        receiver.SetTwoWay(true);
        Done(5);

        Begin(6);
        tr.localPosition = Vector3.one;
        Check(!receiver.AcceptsTransforms && receiver.SendTransforms() == 0, "Blender disabled");
        Done(6);

        Begin(7);
        Check(receiver.AcceptsTransforms && tr.localPosition.x == 9, "Re-enable");
        tr.localPosition = Vector3.right * 99;
        Check(receiver.SendTransforms() == 1, "Queue conflict");
        Done(7);

        Begin(8);
        Check(tr.localPosition.x == 10 && receiver.SendTransforms() == 0, "Same-object conflict");
        tr.localPosition = Vector3.right * 15;
        Check(receiver.SendTransforms() == 1, "Queue independent edit");
        Done(8);

        Begin(9);
        Check(tr.localPosition.x == 15 && receiver.SendTransforms() == 1, "Unrelated change lost Unity edit");
        Done(9);

        Begin(10);
        Check(tr.localPosition.x == 15 && receiver.SendTransforms() == 0, "Queue settled");
        tr.localPosition = Vector3.one;
        Check(receiver.SendTransforms() == 1, "Cancellation setup");
        receiver.SetTwoWay(false);
        Check(!File.Exists(outbound), "Cancellation");
        Done(10);

        Begin(11);
        Check(!receiver.AwaitingReply, "Still awaiting canceled reply");
        Done(11);
        Check(EditorSceneManager.SaveScene(SceneManager.GetActiveScene(),
              AssetDatabase.GenerateUniqueAssetPath("Assets/BlendLinkReturn.unity")), "Save");
        Debug.Log("BLENDLINK ROUNDTRIP PASS " + Application.unityVersion);
    }
}
