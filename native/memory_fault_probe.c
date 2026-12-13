
#include <windows.h>
#include <stdio.h>
#include <immintrin.h>

static volatile LONG g_ro_hits = 0;
static volatile LONG g_guard_hits = 0;
static volatile void *g_ro_page = NULL;
static volatile LONG g_bad_write_faults = 0;

static LONG CALLBACK TestVEH(PEXCEPTION_POINTERS ep) {
    DWORD c = ep->ExceptionRecord->ExceptionCode;
    ULONG_PTR is_write = ep->ExceptionRecord->NumberParameters > 0 ? ep->ExceptionRecord->ExceptionInformation[0] : 99;
    ULONG_PTR fault_addr = ep->ExceptionRecord->NumberParameters > 1 ? ep->ExceptionRecord->ExceptionInformation[1] : 0;
    printf("  VEH code=0x%08lX is_write=%llu fault_addr=0x%llx rip=%p\n",
           c, (unsigned long long)is_write, (unsigned long long)fault_addr, (void*)ep->ContextRecord->Rip);
    if (c == 0xC0000005 && g_ro_page && fault_addr >= (ULONG_PTR)g_ro_page && fault_addr < (ULONG_PTR)g_ro_page + 65536) {
        if (is_write != 1) InterlockedIncrement(&g_bad_write_faults);
        InterlockedIncrement(&g_ro_hits);
        DWORD oldp = 0;
        VirtualProtect((LPVOID)g_ro_page, 65536, PAGE_READWRITE, &oldp);
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (c == 0x80000001) { // STATUS_GUARD_PAGE_VIOLATION
        InterlockedIncrement(&g_guard_hits);
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

int main(void) {
    setvbuf(stdout, NULL, _IONBF, 0);
    setvbuf(stderr, NULL, _IONBF, 0);
    AddVectoredExceptionHandler(1, TestVEH);

    // 1. MEM_WRITE_WATCH + GetWriteWatch (no VEH intervention needed if Wine handles it!)
    void *ww = VirtualAlloc(NULL, 65536, MEM_COMMIT | MEM_RESERVE | MEM_WRITE_WATCH, PAGE_READWRITE);
    printf("TEST1 VirtualAlloc(MEM_WRITE_WATCH)=%p gle=%lu\n", ww, GetLastError());
    ((volatile char*)ww)[4096] = 0x5A;
    ((volatile char*)ww)[16384] = 0x7B;
    void *addrs[8] = {0}; ULONG_PTR cnt = 8; ULONG gran = 0;
    UINT r = GetWriteWatch(WRITE_WATCH_FLAG_RESET, ww, 65536, addrs, &cnt, &gran);
    printf("TEST1 GetWriteWatch r=%u cnt=%llu a0=%p a1=%p gran=%lu val=0x%02X\n",
           r, (unsigned long long)cnt, addrs[0], addrs[1], gran, ((volatile unsigned char*)ww)[4096]);
    VirtualFree(ww, 0, MEM_RELEASE);

    // 2. PAGE_READONLY write trap -> must deliver 0xC0000005 with is_write=1 (VIctory physical-page guard!)
    g_ro_page = VirtualAlloc(NULL, 65536, MEM_COMMIT | MEM_RESERVE, PAGE_READONLY);
    printf("TEST2 PAGE_READONLY read=%d\n", ((volatile char*)g_ro_page)[0]);
    ((volatile char*)g_ro_page)[8192] = 0x33;
    printf("TEST2 PAGE_READONLY after VEH unprotect hits=%ld val=0x%02X\n", g_ro_hits, ((volatile unsigned char*)g_ro_page)[8192]);
    VirtualFree((LPVOID)g_ro_page, 0, MEM_RELEASE);
    g_ro_page = NULL;

    // 3. PAGE_GUARD trap -> must deliver 0x80000001
    volatile char *gp = (volatile char*)VirtualAlloc(NULL, 65536, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE | PAGE_GUARD);
    gp[0] = 0x11;
    printf("TEST3 PAGE_GUARD hits=%ld val=0x%02X\n", g_guard_hits, gp[0]);
    VirtualFree((LPVOID)gp, 0, MEM_RELEASE);

    // The AVX2 masked-store opcode is different from VMOVDQU. Missing it
    // makes VIctory's protected GPU readbacks silently leave stale bytes.
    g_ro_page = VirtualAlloc(NULL, 65536, MEM_COMMIT | MEM_RESERVE, PAGE_READONLY);
    __m256i mask = _mm256_setr_epi32(-1, 0, -1, 0, -1, 0, -1, 0);
    __m256i values = _mm256_set1_epi32(0x12345678);
    _mm256_maskstore_epi32((int*)g_ro_page, mask, values);
    int masked_ok = 1;
    for (int i = 0; i < 8; ++i) {
        if (((volatile int*)g_ro_page)[i] != (i % 2 ? 0 : 0x12345678)) masked_ok = 0;
    }
    printf("TEST4 AVX2_MASKSTORE ok=%d bad_write_faults=%ld ro_hits=%ld\n",
           masked_ok, g_bad_write_faults, g_ro_hits);
    VirtualFree((LPVOID)g_ro_page, 0, MEM_RELEASE);
    g_ro_page = NULL;
    int ok = r == 0 && cnt == 2 && gran == 4096 && g_ro_hits == 2 &&
             g_guard_hits == 1 && masked_ok && g_bad_write_faults == 0;
    printf("MEMORY_FAULTS result=%s\n", ok ? "PASS" : "FAIL");
    return ok ? 0 : 1;
}
