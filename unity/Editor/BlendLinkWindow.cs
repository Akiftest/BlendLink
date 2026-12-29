// SPDX-License-Identifier: MIT
using System;
using System.IO;
using UnityEditor;
using UnityEngine;

namespace BlendLink
{
    public sealed class BlendLinkWindow : EditorWindow
    {
        [SerializeField] bool boxes;
        bool twoWay;
        Vector2 scroll;
        string sceneFile;
        double rescan;
        [SerializeField] string directory;
        Receiver receiver;
        string status;
        double next;
        DateTime lastWrite;
        bool paused;
        bool failed;

        [MenuItem("Tools/BlendLink")]
        public static void Open()
        {
            var w = GetWindow<BlendLinkWindow>("BlendLink");
            w.minSize = new Vector2(340, 330);
            w.Show();
        }

        void OnEnable()
        {
            EditorApplication.update += Poll;
            EditorApplication.playModeStateChanged += OnPlay;
            status = "Start a link in the scene you want to edit.";
        }

        void OnDisable()
        {
            EditorApplication.update -= Poll;
            EditorApplication.playModeStateChanged -= OnPlay;
            EndSession();
        }

        void EndSession()
        {
            try { receiver?.SetTwoWay(false); }
            catch (IOException e) { Debug.LogWarning("BlendLink: " + e.Message); }
            receiver = null;
        }

        void SetDirection(bool enabled)
        {
            twoWay = enabled;
            try { receiver?.SetTwoWay(enabled && !paused); }
            catch (Exception e) { failed = true; Stop(e.Message); }
        }

        void OnPlay(PlayModeStateChange change)
        {
            if (change == PlayModeStateChange.ExitingEditMode && receiver != null)
                Stop("Stopped for Play Mode. Resume after returning to Edit Mode.");
        }

        void Stop(string text)
        {
            EndSession();
            paused = false;
            status = text;
            Repaint();
        }

        void Connect(bool fresh)
        {
            try
            {
                if (fresh || string.IsNullOrEmpty(directory))
                    directory = Path.GetFullPath(Path.Combine("Library", "BlendLink", Guid.NewGuid().ToString("N")));
                receiver = new Receiver(directory, boxes);
                receiver.SetTwoWay(twoWay);
                sceneFile = Path.Combine(directory, "scene.json");
                EditorGUIUtility.systemCopyBuffer = directory;
                status = "Path copied. In Blender choose Connect from Clipboard.";
                failed = paused = false;
                lastWrite = default;
                next = 0;
            }
            catch (Exception e) { failed = true; Stop(e.Message); }
        }

        void Poll()
        {
            if (receiver == null || paused || EditorApplication.timeSinceStartup < next) return;
            next = EditorApplication.timeSinceStartup + 0.05;
            try
            {
                var stamp = File.GetLastWriteTimeUtc(sceneFile);
                // Periodic fallback for file systems with coarse timestamps.
                if (stamp != lastWrite || EditorApplication.timeSinceStartup >= rescan)
                {
                    if (receiver.Poll())
                    {
                        status = $"{receiver.Count} linked   /   {receiver.Archived} inactive   /   {DateTime.Now:HH:mm:ss}";
                        Repaint();
                    }
                    lastWrite = stamp;
                    rescan = EditorApplication.timeSinceStartup + 2;
                }
                if (receiver.SendTransforms() != 0) Repaint();
            }
            catch (Exception e) { failed = true; Stop(e.Message); }
        }

        void OnGUI()
        {
            scroll = EditorGUILayout.BeginScrollView(scroll);
            GUILayout.Space(12);
            EditorGUILayout.LabelField("BlendLink", EditorStyles.largeLabel);
            EditorGUILayout.LabelField(twoWay ? "Two-way transforms   /   Edit Mode" : "Blender to Unity   /   Edit Mode", EditorStyles.miniLabel);
            GUILayout.Space(10);
            EditorGUILayout.HelpBox(status, failed ? MessageType.Error : MessageType.Info);
            GUILayout.Space(6);
            bool enabled = EditorGUILayout.ToggleLeft("Send Unity transforms to Blender", twoWay);
            if (enabled != twoWay) SetDirection(enabled);
            if (twoWay && receiver != null && receiver.Revision != null && !receiver.AcceptsTransforms)
                EditorGUILayout.HelpBox("One-way link. Enable Allow Unity transforms in Blender 0.2 or newer.", MessageType.Warning);
            else if (twoWay && receiver != null && receiver.Rejected > 0)
                EditorGUILayout.HelpBox($"Blender skipped {receiver.Rejected} transform(s). Check locks, parenting and Object Mode.", MessageType.Warning);
            else if (twoWay && receiver != null && receiver.AwaitingReply)
                EditorGUILayout.LabelField("Waiting for Blender...", EditorStyles.miniLabel);
            using (new EditorGUI.DisabledScope(receiver != null || EditorApplication.isPlayingOrWillChangePlaymode))
            {
                boxes = EditorGUILayout.ToggleLeft("Generate box colliders on meshes without colliders", boxes);
                if (receiver == null)
                {
                    if (GUILayout.Button("Start new link and copy path", GUILayout.Height(30))) Connect(true);
                    if (!string.IsNullOrEmpty(directory) && Directory.Exists(directory)
                        && GUILayout.Button("Resume previous link")) Connect(false);
                }
            }
            if (receiver != null)
            {
                if (GUILayout.Button("Copy link path", GUILayout.Height(26))) EditorGUIUtility.systemCopyBuffer = directory;
                EditorGUILayout.BeginHorizontal();
                if (GUILayout.Button(paused ? "Resume" : "Pause"))
                {
                    paused = !paused;
                    SetDirection(twoWay);
                }
                if (GUILayout.Button("Stop")) Stop("Link stopped. Scene objects stay in place.");
                EditorGUILayout.EndHorizontal();
                if (paused) EditorGUILayout.LabelField("Paused. Resume to apply the latest snapshot.");
            }
            GUILayout.Space(8);
            EditorGUILayout.HelpBox(twoWay
                ? "Move, rotate or scale linked objects in either editor. Blender wins simultaneous edits. Use Keep Unity Transform on an object to place it only in Unity."
                : "Blender controls meshes and placement. Use Keep Unity Transform on an object to place it only in Unity.", MessageType.None);
            EditorGUILayout.EndScrollView();
        }
    }
}
