// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;

namespace BlendLink
{
    public sealed class Receiver
    {
        public string Source { get; private set; }
        public string Revision { get; private set; }
        public int Count { get; private set; }
        public int Archived { get; private set; }

        readonly string folder;
        readonly Scene scene;
        readonly bool boxes;
        readonly Dictionary<string, Material> materials = new Dictionary<string, Material>();
        readonly Dictionary<string, BlendLinkObject> links = new Dictionary<string, BlendLinkObject>();
        Transform root;
        string assets;

        public Receiver(string directory, bool createBoxes = false)
        {
            folder = Path.GetFullPath(directory);
            scene = SceneManager.GetActiveScene();
            boxes = createBoxes;
            Directory.CreateDirectory(folder);
            File.WriteAllText(Path.Combine(folder, "blendlink-v1"), "BlendLink local exchange, version 1");
        }

        void CheckScene()
        {
            if (EditorApplication.isPlayingOrWillChangePlaymode || EditorApplication.isCompiling ||
                PrefabStageUtility.GetCurrentPrefabStage() != null || !scene.isLoaded ||
                SceneManager.GetActiveScene() != scene)
                throw new InvalidOperationException("Return to the linked scene in Edit Mode and reconnect.");
        }

        void Bind(string source)
        {
            assets = "Assets/BlendLink/" + source;
            foreach (var obj in scene.GetRootGameObjects())
            {
                if (!obj.TryGetComponent<BlendLinkObject>(out var marker) || marker.source != source ||
                    !string.IsNullOrEmpty(marker.objectId)) continue;
                if (root) throw new InvalidOperationException("Multiple BlendLink roots for one source. Resolve the duplicate first.");
                root = obj.transform;
            }
            if (root)
            {
                foreach (var link in root.GetComponentsInChildren<BlendLinkObject>(true))
                {
                    if (link.transform == root || link.source != source) continue;
                    if (string.IsNullOrEmpty(link.objectId) || links.ContainsKey(link.objectId))
                        throw new InvalidOperationException("Duplicate BlendLink identity. Remove the marker from the local copy.");
                    links.Add(link.objectId, link);
                }
            }
            Source = source;
        }

        static void EnsureFolder(string path)
        {
            if (AssetDatabase.IsValidFolder(path)) return;
            int slash = path.LastIndexOf('/');
            if (slash <= 0 || string.IsNullOrEmpty(AssetDatabase.CreateFolder(path.Substring(0, slash), path.Substring(slash + 1)))
                || !AssetDatabase.IsValidFolder(path))
                throw new IOException("Cannot create generated asset directory " + path);
        }

        static T Existing<T>(string path) where T : UnityEngine.Object
        {
            T asset = AssetDatabase.LoadAssetAtPath<T>(path);
            if (!asset && File.Exists(path)) throw new IOException("Unexpected asset at " + path);
            return asset;
        }

        Material SurfaceAsset(Surface value)
        {
            if (materials.TryGetValue(value.key, out var cached) && cached) return cached;
            string path = assets + "/mat-" + value.key + ".mat";
            var mat = Existing<Material>(path);
            if (!mat)
            {
                var pipeline = GraphicsSettings.currentRenderPipeline;
                Shader shader = pipeline ? pipeline.defaultShader : Shader.Find("Standard");
                if (!shader) throw new InvalidOperationException("Unavailable default shader in this render pipeline.");
                Texture2D texture = null;
                if (!string.IsNullOrEmpty(value.texture))
                {
                    string dest = assets + "/" + value.texture;
                    texture = Existing<Texture2D>(dest);
                    if (!texture)
                    {
                        string image = Path.Combine(folder, value.texture);
                        if (new FileInfo(image).Length > 32 * 1024 * 1024) throw new InvalidDataException("Image too large.");
                        File.Copy(image, dest, false);
                        AssetDatabase.ImportAsset(dest, ImportAssetOptions.ForceSynchronousImport);
                        texture = Existing<Texture2D>(dest);
                        if (!texture) throw new InvalidDataException("Cannot import image.");
                    }
                }
                mat = new Material(shader);
                var c = value.color;
                var tint = new Color(c[0], c[1], c[2], 1f).gamma;
                string color = mat.HasProperty("_BaseColor") ? "_BaseColor" : "_Color";
                if (mat.HasProperty(color)) mat.SetColor(color, tint);
                if (mat.HasProperty("_Metallic")) mat.SetFloat("_Metallic", Mathf.Clamp01(value.metallic));
                string gloss = mat.HasProperty("_Smoothness") ? "_Smoothness" : "_Glossiness";
                if (mat.HasProperty(gloss)) mat.SetFloat(gloss, 1f - Mathf.Clamp01(value.roughness));
                if (texture) mat.mainTexture = texture;
                AssetDatabase.CreateAsset(mat, path);
            }
            materials[value.key] = mat;
            return mat;
        }

        public bool Poll(bool force = false)
        {
            string path = Path.Combine(folder, "scene.json");
            if (!File.Exists(path)) return false;
            return ApplyFile(path, force);
        }

        public bool ApplyFile(string path, bool force = false)
        {
            CheckScene();
            var packet = Protocol.Read(path);
            if (Source == null) Bind(packet.source);
            if (packet.source != Source) throw new InvalidOperationException("Source scene changed. Start a new link.");
            if (!force && packet.revision == Revision) return false;

            // Preflight changed geometry before applying a single scene edit.
            var pending = new Dictionary<string, Protocol.Geometry>();
            var present = new HashSet<string>();
            long bytes = 0;
            foreach (var item in packet.objects)
            {
                present.Add(item.id);
                if (links.TryGetValue(item.id, out var existing) && existing && existing.geometry == item.mesh
                    && existing.TryGetComponent<MeshFilter>(out var filter) && filter.sharedMesh && !force)
                    continue;
                if (pending.ContainsKey(item.mesh)) continue;
                string file = Path.Combine(folder, item.mesh + ".blm");
                bytes += new FileInfo(file).Length;
                if (bytes > 256L * 1024 * 1024) throw new InvalidDataException("Use a smaller collection (256 MiB per update).");
                pending[item.mesh] = Protocol.ReadMesh(file, item.materials.Length);
            }
            EnsureFolder("Assets/BlendLink");
            EnsureFolder(assets);
            foreach (var item in packet.objects)
                foreach (var mat in item.materials) SurfaceAsset(mat);

            if (!root)
            {
                root = new GameObject("BlendLink").transform;
                root.gameObject.AddComponent<BlendLinkObject>().source = Source;
            }
            foreach (var item in packet.objects)
            {
                if (!links.TryGetValue(item.id, out var link) || !link)
                {
                    var go = new GameObject(item.name, typeof(MeshFilter), typeof(MeshRenderer));
                    go.transform.SetParent(root, false);
                    link = go.AddComponent<BlendLinkObject>();
                    links[item.id] = link;
                    link.source = Source;
                    link.objectId = item.id;
                }
                if (link.archived)
                {
                    link.gameObject.SetActive(link.wasActive);
                    link.archived = false;
                }
                var tr = link.transform;
                if (tr.name != item.name) tr.name = item.name;
                var p = item.p;
                var q = item.q;
                var s = item.s;
                var position = new Vector3(p[0], p[1], p[2]);
                var rotation = new Quaternion(q[0], q[1], q[2], q[3]);
                var scale = new Vector3(s[0], s[1], s[2]);
                if (!tr.localPosition.Equals(position)) tr.localPosition = position;
                if (tr.localRotation != rotation) tr.localRotation = rotation;
                if (!tr.localScale.Equals(scale)) tr.localScale = scale;
                if (!link.TryGetComponent<MeshFilter>(out var mf)) mf = link.gameObject.AddComponent<MeshFilter>();
                if (force || link.geometry != item.mesh || !mf.sharedMesh)
                {
                    string dest = assets + "/mesh-" + item.id + ".asset";
                    var mesh = Existing<Mesh>(dest);
                    bool create = !mesh;
                    if (create) mesh = new Mesh { name = item.name };
                    pending[item.mesh].Apply(mesh);
                    if (create) AssetDatabase.CreateAsset(mesh, dest);
                    else
                    {
                        EditorUtility.SetDirty(mesh);
                        AssetDatabase.SaveAssetIfDirty(mesh);
                    }
                    mf.sharedMesh = mesh;
                    link.geometry = item.mesh;
                }
                if (!link.TryGetComponent<MeshRenderer>(out var mr)) mr = link.gameObject.AddComponent<MeshRenderer>();
                string keys = string.Join(",", item.materials.Select(m => m.key));
                if (!link.keepUnityMaterials && (force || keys != link.materialKeys || mr.sharedMaterials.Length == 0))
                {
                    mr.sharedMaterials = item.materials.Select(m => materials[m.key]).ToArray();
                    link.materialKeys = keys;
                }
                if (boxes && !link.generatedBox && !link.TryGetComponent<Collider>(out _))
                    link.generatedBox = link.gameObject.AddComponent<BoxCollider>();
                if (boxes && link.generatedBox && pending.ContainsKey(item.mesh))
                {
                    var bounds = mf.sharedMesh.bounds;
                    link.generatedBox.center = bounds.center;
                    link.generatedBox.size = Vector3.Max(bounds.size, Vector3.one * 0.001f);
                }
            }
            Archived = 0;
            foreach (var pair in links)
            {
                if (present.Contains(pair.Key) || !pair.Value) continue;
                var link = pair.Value;
                Archived++;
                if (link.archived) continue;
                link.wasActive = link.gameObject.activeSelf;
                link.gameObject.SetActive(false);
                link.archived = true;
            }
            Count = packet.objects.Length;
            Revision = packet.revision;
            EditorSceneManager.MarkSceneDirty(scene);
            SceneView.RepaintAll();
            return true;
        }
    }
}
