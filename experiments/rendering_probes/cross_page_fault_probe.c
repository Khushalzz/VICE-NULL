#define _GNU_SOURCE
#ifdef _WIN32
#include <windows.h>
#include <stdio.h>

static char *boundary;
static DWORD page_size;
static ULONG_PTR access_type;
static LONG faults;
static LONG clzero_illegal;

static LONG CALLBACK handle_exception(EXCEPTION_POINTERS *info) {
    EXCEPTION_RECORD *record = info->ExceptionRecord;
    if (record->ExceptionCode == EXCEPTION_ILLEGAL_INSTRUCTION) {
        clzero_illegal = 1;
        info->ContextRecord->Rip += 3; // skip 0f 01 fc (clzero)
        return EXCEPTION_CONTINUE_EXECUTION;
    }
    if (record->ExceptionCode != EXCEPTION_ACCESS_VIOLATION ||
        record->NumberParameters < 2 ||
        record->ExceptionInformation[1] != (ULONG_PTR)boundary || faults != 0)
        return EXCEPTION_CONTINUE_SEARCH;
    access_type = record->ExceptionInformation[0];
    faults = 1;
    DWORD old;
    if (!VirtualProtect(boundary, page_size, PAGE_READWRITE, &old))
        return EXCEPTION_CONTINUE_SEARCH;
    return EXCEPTION_CONTINUE_EXECUTION;
}

int main(void) {
    setvbuf(stdout, NULL, _IONBF, 0);
    SYSTEM_INFO info;
    GetSystemInfo(&info);
    page_size = info.dwPageSize;
    char *base = VirtualAlloc(NULL, 2 * page_size, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE);
    if (!base)
        return 1;
    boundary = base + page_size;
    if (!AddVectoredExceptionHandler(1, handle_exception))
        return 2;
    DWORD old;
    if (!VirtualProtect(boundary, page_size, PAGE_NOACCESS, &old))
        return 3;
    __asm__ volatile("vmovdqu (%0), %%ymm0" :: "r"(boundary - 16) : "ymm0", "memory");
    if (faults != 1)
        return 4;
    printf("Wine cross-page read: access=%llu\n", (unsigned long long)access_type);
    int read_misclassified = access_type != 0;
    faults = 0;
    if (!VirtualProtect(boundary, page_size, PAGE_READONLY, &old))
        return 5;
    __asm__ volatile("vmovdqu %%ymm0, (%0)" :: "r"(boundary - 16) : "memory");
    if (faults != 1)
        return 6;
    printf("Wine cross-page write: access=%llu\n", (unsigned long long)access_type);
    int write_misclassified = access_type != 1;
    faults = 0;
    clzero_illegal = 0;
    if (!VirtualProtect(boundary, page_size, PAGE_READONLY, &old))
        return 8;
    __asm__ volatile(".byte 0x0f, 0x01, 0xfc" :: "a"(boundary) : "memory");
    if (!clzero_illegal) {
        if (faults != 1)
            return 9;
        printf("Wine clzero write: access=%llu\n", (unsigned long long)access_type);
        if (access_type != 1)
            write_misclassified = 1;
    } else {
        printf("Wine clzero: not supported natively (SIGILL)\n");
    }
    return read_misclassified || write_misclassified ? 7 : 0;
}
#else
#include <signal.h>
#include <stdio.h>
#include <sys/mman.h>
#include <ucontext.h>
#include <unistd.h>

static char *boundary;
static long page_size;
static volatile sig_atomic_t error_bits;
static volatile sig_atomic_t signal_code;
static volatile sig_atomic_t faults;
static volatile sig_atomic_t clzero_illegal;

static void handle_sigill(int sig, siginfo_t *info, void *context) {
    (void)sig; (void)info;
    ucontext_t *uc = context;
    clzero_illegal = 1;
    uc->uc_mcontext.gregs[REG_RIP] += 3;
}

static void handle_fault(int sig, siginfo_t *info, void *context) {
    ucontext_t *uc = context;
    if (sig != SIGSEGV || info->si_addr != boundary || faults != 0)
        _exit(10);
    error_bits = uc->uc_mcontext.gregs[REG_ERR];
    signal_code = info->si_code;
    faults = 1;
    if (mprotect(boundary, page_size, PROT_READ | PROT_WRITE) != 0)
        _exit(11);
}

int main(void) {
    page_size = sysconf(_SC_PAGESIZE);
    char *base = mmap(NULL, page_size * 2, PROT_READ | PROT_WRITE,
                      MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (base == MAP_FAILED)
        return 1;
    boundary = base + page_size;
    struct sigaction sa = {.sa_flags = SA_SIGINFO, .sa_sigaction = handle_fault};
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGSEGV, &sa, NULL) != 0)
        return 2;
    struct sigaction si = {.sa_flags = SA_SIGINFO, .sa_sigaction = handle_sigill};
    sigemptyset(&si.sa_mask);
    sigaction(SIGILL, &si, NULL);
    if (mprotect(boundary, page_size, PROT_NONE) != 0)
        return 3;
    __asm__ volatile("vmovdqu (%0), %%ymm0" :: "r"(boundary - 16) : "ymm0", "memory");
    if (faults != 1)
        return 4;
    printf("cross-page read: write=%d si_code=%d\n", !!(error_bits & 2), signal_code);
    int read_misclassified = !!(error_bits & 2);
    faults = 0;
    if (mprotect(boundary, page_size, PROT_READ) != 0)
        return 5;
    __asm__ volatile("vmovdqu %%ymm0, (%0)" :: "r"(boundary - 16) : "memory");
    if (faults != 1)
        return 6;
    printf("cross-page write: write=%d si_code=%d\n", !!(error_bits & 2), signal_code);
    int write_misclassified = !(error_bits & 2);
    faults = 0;
    clzero_illegal = 0;
    if (mprotect(boundary, page_size, PROT_READ) != 0)
        return 8;
    __asm__ volatile(".byte 0x0f, 0x01, 0xfc" :: "a"(boundary) : "memory");
    if (!clzero_illegal) {
        if (faults != 1)
            return 9;
        printf("clzero write: write=%d si_code=%d\n", !!(error_bits & 2), signal_code);
        if (!(error_bits & 2))
            write_misclassified = 1;
    } else {
        printf("clzero: not supported natively (SIGILL)\n");
    }
    return read_misclassified || write_misclassified ? 7 : 0;
}
#endif
