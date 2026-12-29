// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using UnityEngine;
using UnityEngine.Rendering;

namespace BlendLink
{
    [Serializable] public sealed class Snapshot
    {
        public int version;
        public string revision, source;
        public Item[] objects;
        // Optional v1 extensions. Older senders stay one-way.
        public bool acceptsTransforms;
        public string reply;
        public int rejected;
    }

    [Serializable] public sealed class Item
    {
        public string id, name, mesh;
        public float[] p, q, s;
        public Surface[] materials;
    }

    [Serializable] public sealed class Surface
    {
        public string key, texture;
        public float[] color;
        public float metallic, roughness;
    }

    public static class Protocol
    {
        static readonly Regex Id = new Regex(@"\A[0-9a-f]{32}\z");
        static readonly Regex Image = new Regex(@"\A[0-9a-f]{32}\.(png|jpg)\z");

        static void Require(bool valid, string message)
        {
            if (!valid) throw new InvalidDataException(message);
        }

        static bool Vector(float[] data, int size)
        {
            return data != null && data.Length == size && Array.TrueForAll(data, float.IsFinite);
        }

        public static Snapshot Read(string path, string knownRevision = null)
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete);
            Require(stream.Length <= 16 * 1024 * 1024, "Scene metadata exceeds 16 MiB.");
            using var reader = new StreamReader(stream, Encoding.UTF8);
            // Check a small prefix on timestamp fallback polls. Older senders put revision last.
            if (knownRevision != null)
            {
                string prefix = "{\"revision\":\"" + knownRevision + "\",";
                var buffer = new char[prefix.Length];
                if (reader.ReadBlock(buffer, 0, buffer.Length) == buffer.Length && new string(buffer) == prefix)
                    return null;
                reader.DiscardBufferedData();
                stream.Position = 0;
            }
            var data = JsonUtility.FromJson<Snapshot>(reader.ReadToEnd());
            Require(data != null && data.version == 1 && Id.IsMatch(data.revision ?? "") &&
                    Id.IsMatch(data.source ?? "") && data.objects != null && data.objects.Length <= 10000,
                    "Invalid BlendLink scene or unsupported protocol.");
            var seen = new HashSet<string>();
            foreach (var item in data.objects)
            {
                Require(item != null && Id.IsMatch(item.id ?? "") && seen.Add(item.id)
                        && Id.IsMatch(item.mesh ?? "") && !string.IsNullOrEmpty(item.name)
                        && Vector(item.p, 3) && Vector(item.q, 4) && Vector(item.s, 3)
                        && item.materials != null && item.materials.Length > 0 && item.materials.Length <= 256,
                        "Invalid or duplicate object in snapshot.");
                float magnitude = 0;
                foreach (float f in item.q) magnitude += f * f;
                Require(Math.Abs(magnitude - 1f) < 0.002f, "Invalid object rotation.");
                foreach (var mat in item.materials)
                    Require(mat != null && Id.IsMatch(mat.key ?? "") && Vector(mat.color, 4)
                            && float.IsFinite(mat.metallic) && float.IsFinite(mat.roughness)
                            && (string.IsNullOrEmpty(mat.texture) || Image.IsMatch(mat.texture)),
                            "Invalid material or image key.");
            }
            return data;
        }

        public sealed class Geometry
        {
            public Vector3[] vertices, normals;
            public Vector2[] uv;
            public List<int>[] faces;

            public void Apply(Mesh mesh)
            {
                mesh.Clear();
                mesh.indexFormat = vertices.Length > 65535 ? IndexFormat.UInt32 : IndexFormat.UInt16;
                mesh.vertices = vertices;
                mesh.normals = normals;
                mesh.uv = uv;
                mesh.subMeshCount = faces.Length;
                for (int i = 0; i < faces.Length; i++) mesh.SetTriangles(faces[i], i, false);
                mesh.RecalculateBounds();
                if (vertices.Length > 0) mesh.RecalculateTangents();
            }
        }

        static float Number(BinaryReader r)
        {
            float f = r.ReadSingle();
            Require(float.IsFinite(f), "Non-finite vertex data.");
            return f;
        }

        public static Geometry ReadMesh(string path, int materialCount)
        {
            using var r = new BinaryReader(File.OpenRead(path));
            Require(r.ReadUInt32() == 0x314d4c42, "Invalid BLM1 signature.");
            int count = r.ReadInt32(), triangles = r.ReadInt32(), slots = r.ReadInt32();
            Require(count >= 0 && count <= 2000000 && triangles >= 0 && triangles <= 2000000
                    && slots == materialCount && slots >= 1 && slots <= 256
                    && r.BaseStream.Length == 16L + count * 32L + triangles * 16L,
                    "Mesh size or material count mismatch.");
            var data = new Geometry
            {
                vertices = new Vector3[count], normals = new Vector3[count],
                uv = new Vector2[count], faces = new List<int>[slots]
            };
            for (int i = 0; i < slots; i++) data.faces[i] = new List<int>();
            for (int i = 0; i < count; i++)
            {
                data.vertices[i] = new Vector3(Number(r), Number(r), Number(r));
                data.normals[i] = new Vector3(Number(r), Number(r), Number(r));
                data.uv[i] = new Vector2(Number(r), Number(r));
            }
            for (int i = 0; i < triangles; i++)
            {
                int a = r.ReadInt32(), b = r.ReadInt32(), c = r.ReadInt32(), sub = r.ReadInt32();
                Require((uint)a < count && (uint)b < count && (uint)c < count && (uint)sub < slots,
                        "Mesh index out of range.");
                var target = data.faces[sub];
                target.Add(a);
                target.Add(b);
                target.Add(c);
            }
            return data;
        }
    }
}
