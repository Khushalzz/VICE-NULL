struct MeshOut {
    float4 pos : SV_Position;
    float4 col : COLOR0;
};

[numthreads(1, 1, 1)]
[OutputTopology("triangle")]
void MSMain(out vertices MeshOut verts[3], out indices uint3 tris[1]) {
    SetMeshOutputCounts(3, 1);
    verts[0].pos = float4(0.0, 0.5, 0.0, 1.0); verts[0].col = float4(1, 0, 0, 1);
    verts[1].pos = float4(0.5, -0.5, 0.0, 1.0); verts[1].col = float4(0, 1, 0, 1);
    verts[2].pos = float4(-0.5, -0.5, 0.0, 1.0); verts[2].col = float4(0, 0, 1, 1);
    tris[0] = uint3(0, 1, 2);
}

float4 PSMain(MeshOut input) : SV_Target {
    return input.col;
}
