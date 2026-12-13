// SM 6.6 Compute Shader testing ResourceDescriptorHeap[], WaveOps, and 64-bit integer ops
[numthreads(64, 1, 1)]
void CSMain(uint3 tid : SV_DispatchThreadID) {
    RWStructuredBuffer<uint> outBuf = ResourceDescriptorHeap[0];
    uint laneSum = WaveActiveSum(tid.x + 1u);
    uint64_t bigVal = (uint64_t)laneSum * 1000003ULL;
    if (tid.x == 0) {
        outBuf[0] = (uint)(bigVal & 0xFFFFFFFFu);
        outBuf[1] = (uint)(bigVal >> 32);
        outBuf[2] = WaveGetLaneCount();
        ByteAddressBuffer raw = ResourceDescriptorHeap[1];
        ByteAddressBuffer empty = ResourceDescriptorHeap[2];
        outBuf[3] = raw.Load(0);
        outBuf[4] = raw.Load(1024);
        outBuf[5] = empty.Load(0);
    }
}
