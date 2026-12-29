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
            w.minSize = new Vector2(330, 285);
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
            receiver = null;
        }

        void OnPlay(PlayModeStateChange change)
        {
            if (change == PlayModeStateChange.ExitingEditMode && receiver != null)
                Stop("Stopped for Play Mode. Resume after returning to Edit Mode.");
        }

        void Stop(string text)
        {
            receiver = null;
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
                var file = new FileInfo(Path.Combine(directory, "scene.json"));
                if (!file.Exists || lastWrite == file.LastWriteTimeUtc) return;
                var stamp = file.LastWriteTimeUtc;
                if (receiver.Poll())
                {
                    status = $"{receiver.Count} linked   /   {receiver.Archived} inactive   /   {DateTime.Now:HH:mm:ss}";
                    Repaint();
                }
                lastWrite = stamp;
            }
            catch (Exception e) { failed = true; Stop(e.Message); }
        }

        void OnGUI()
        {
            GUILayout.Space(12);
            EditorGUILayout.LabelField("BlendLink", EditorStyles.largeLabel);
            EditorGUILayout.LabelField("Blender to Unity   /   Edit Mode", EditorStyles.miniLabel);
            GUILayout.Space(10);
            EditorGUILayout.HelpBox(status, failed ? MessageType.Error : MessageType.Info);
            GUILayout.Space(6);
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
                if (GUILayout.Button(paused ? "Resume" : "Pause")) paused = !paused;
                if (GUILayout.Button("Stop")) Stop("Link stopped. Scene objects stay in place.");
                EditorGUILayout.EndHorizontal();
                if (paused) EditorGUILayout.LabelField("Paused. Resume to apply the latest snapshot.");
            }
            GUILayout.Space(8);
            EditorGUILayout.HelpBox("Blender controls linked transforms and meshes. Removed objects become inactive. Save the Unity scene and the .blend file to keep the link IDs.", MessageType.None);
        }
    }
}
