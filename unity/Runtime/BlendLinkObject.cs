// SPDX-License-Identifier: MIT
using UnityEngine;

namespace BlendLink
{
    // No Update method or network code in a game build.
    [DisallowMultipleComponent]
    [AddComponentMenu("")]
    public sealed class BlendLinkObject : MonoBehaviour
    {
        [HideInInspector] public string source;
        [HideInInspector] public string objectId;
        [HideInInspector] public string geometry;
        [HideInInspector] public string materialKeys;
        [HideInInspector] public bool archived;
        [HideInInspector] public bool wasActive;
        [HideInInspector] public BoxCollider generatedBox;
        [Tooltip("Keep the materials assigned in Unity when Blender materials change.")]
        public bool keepUnityMaterials;
        [Tooltip("Keep this object's placement local to Unity. Excludes its transform from both directions.")]
        public bool keepUnityTransform;
    }
}
