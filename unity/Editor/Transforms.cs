// SPDX-License-Identifier: MIT
using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace BlendLink
{
    public sealed partial class Receiver
    {
        [Serializable]
        sealed class Request
        {
            public int version = 1;
            public string source, revision, token;
            public List<Change> changes = new List<Change>();
        }

        [Serializable]
        sealed class Change
        {
            public string id;
            public float[] p, q, s;
        }

        readonly struct Pose
        {
            readonly Vector3 position, scale;
            readonly Quaternion rotation;

            public Pose(Transform t)
            {
                position = t.localPosition;
                rotation = t.localRotation;
                scale = t.localScale;
            }

            public Pose(Item i)
            {
                position = new Vector3(i.p[0], i.p[1], i.p[2]);
                rotation = new Quaternion(i.q[0], i.q[1], i.q[2], i.q[3]);
                scale = new Vector3(i.s[0], i.s[1], i.s[2]);
            }

            public bool Matches(Pose other)
            {
                // q and -q represent the same rotation. Dot alone loses small rotations.
                return (position - other.position).sqrMagnitude < 1e-12f &&
                       (scale - other.scale).sqrMagnitude < 1e-12f &&
                       SameRotation(rotation, other.rotation);
            }

            static bool SameRotation(Quaternion a, Quaternion b)
            {
                float sign = Quaternion.Dot(a, b) < 0 ? -1f : 1f;
                return Mathf.Abs(a.x - sign*b.x) < 1e-6f && Mathf.Abs(a.y - sign*b.y) < 1e-6f &&
                       Mathf.Abs(a.z - sign*b.z) < 1e-6f && Mathf.Abs(a.w - sign*b.w) < 1e-6f;
            }

            public void Apply(Transform t)
            {
                if (!t.localPosition.Equals(position)) t.localPosition = position;
                if (!SameRotation(t.localRotation, rotation)) t.localRotation = rotation;
                if (!t.localScale.Equals(scale)) t.localScale = scale;
            }

            public Change Encode(string id) => new Change {
                id = id, p = new[] { position.x, position.y, position.z },
                q = new[] { rotation.x, rotation.y, rotation.z, rotation.w },
                s = new[] { scale.x, scale.y, scale.z }
            };
        }

        // Incoming Blender pose and last locally observed pose may differ when enabling mid-link.
        struct Baseline { public Pose incoming, local; }
        readonly Dictionary<string, Baseline> tracked = new Dictionary<string, Baseline>();
        readonly Dictionary<string, Pose> sent = new Dictionary<string, Pose>();
        readonly string outbound;
        string token;
        public bool TwoWay { get; private set; }
        public bool AcceptsTransforms { get; private set; }
        public bool AwaitingReply => token != null;
        public int Rejected { get; private set; }

        bool Eligible(BlendLinkObject link) =>
            link && !link.archived && !link.keepUnityTransform && root && link.transform.parent == root
            && link.source == Source && link.gameObject.scene == scene;

        void CancelPending()
        {
            if (File.Exists(outbound)) File.Delete(outbound);
            token = null;
            sent.Clear();
        }

        public void SetTwoWay(bool enabled)
        {
            if (enabled == TwoWay) return;
            CancelPending();
            TwoWay = enabled;
            Rejected = 0;
            if (!enabled) return;
            // Do not export placements made before the user opted in.
            foreach (var pair in links)
            {
                if (!Eligible(pair.Value) || !tracked.TryGetValue(pair.Key, out var state)) continue;
                state.local = new Pose(pair.Value.transform);
                tracked[pair.Key] = state;
            }
        }

        public int SendTransforms()
        {
            if (!TwoWay || !AcceptsTransforms || AwaitingReply || Revision == null) return 0;
            CheckScene();
            Request request = null;
            foreach (var pair in links)
            {
                var link = pair.Value;
                if (!Eligible(link) || link.objectId != pair.Key)
                {
                    tracked.Remove(pair.Key);
                    continue;
                }
                var current = new Pose(link.transform);
                if (!tracked.TryGetValue(pair.Key, out var state))
                {
                    tracked[pair.Key] = new Baseline { local = current, incoming = current };
                    continue;
                }
                if (current.Matches(state.local)) continue;
                request ??= new Request { source = Source, revision = Revision, token = Guid.NewGuid().ToString("N") };
                request.changes.Add(current.Encode(pair.Key));
                sent[pair.Key] = current;
            }
            if (request == null) return 0;
            string temp = outbound + "." + request.token + ".tmp";
            try
            {
                File.WriteAllText(temp, JsonUtility.ToJson(request));
                File.Move(temp, outbound);
                token = request.token;
                return request.changes.Count;
            }
            finally { if (File.Exists(temp)) File.Delete(temp); }
        }

        void ApplyPose(BlendLinkObject link, Item item, Snapshot packet, bool force)
        {
            if (link.keepUnityTransform)
            {
                tracked.Remove(item.id);
                return;
            }
            var tr = link.transform;
            var incoming = new Pose(item);
            bool preserve = false;
            if (!force && TwoWay && packet.acceptsTransforms && AcceptsTransforms && Eligible(link)
                && tracked.TryGetValue(item.id, out var before))
            {
                var current = new Pose(tr);
                if (token != null && packet.reply == token && sent.TryGetValue(item.id, out var submitted))
                {
                    // A drag continued while Blender processed this sample. Queue its newest pose.
                    preserve = !current.Matches(submitted);
                }
                else
                {
                    // Unrelated Blender edits rebase the request. Same-object conflicts favor Blender.
                    preserve = incoming.Matches(before.incoming) && !current.Matches(before.local);
                }
            }
            if (!preserve) incoming.Apply(tr);
            tracked[item.id] = new Baseline { incoming = incoming, local = preserve ? incoming : new Pose(tr) };
        }

        void CompleteSnapshot(Snapshot packet)
        {
            if (AwaitingReply)
            {
                Rejected = token == packet.reply ? packet.rejected : 0;
                CancelPending();
            }
            AcceptsTransforms = packet.acceptsTransforms;
        }
    }
}
