#define _GNU_SOURCE
#include <dlfcn.h>
#include <signal.h>
#include <ucontext.h>
#include <stdint.h>

static void (*real_segv_sa)(int, siginfo_t *, void *) = NULL;
static void (*real_segv_h)(int) = NULL;
static int (*real_sigaction)(int, const struct sigaction *, struct sigaction *) = NULL;

static int is_probable_write(const ucontext_t *uc, const siginfo_t *si) {
    uint64_t rip = (uint64_t)uc->uc_mcontext.gregs[REG_RIP];
    uint64_t cr2 = (uint64_t)si->si_addr;
    if (rip == cr2 || rip < 0x10000) return 0;
    const uint8_t *p = (const uint8_t *)(uintptr_t)rip;
    int i = 0;
    int has_66 = 0;
    while (i < 8) {
        uint8_t b = p[i];
        if (b == 0x66) has_66 = 1;
        if (b == 0x66 || b == 0x67 || b == 0xF0 || b == 0xF2 || b == 0xF3 ||
            b == 0x26 || b == 0x2E || b == 0x36 || b == 0x3E || b == 0x64 || b == 0x65 ||
            (b & 0xF0) == 0x40) {
            i++;
        } else {
            break;
        }
    }
    uint8_t op = p[i];
    // AVX VEX 2-byte (C5): always 0F map; low 2 bits of p[i+1] encode pp (1=66)
    if (op == 0xC5) {
        uint8_t pp = p[i + 1] & 3;
        uint8_t op2 = p[i + 2];
        if (op2 == 0x7E) return pp == 1; // VMOVD/VMOVQ r/m, xmm (F3 7E is load)
        return (op2 == 0x11 || op2 == 0x13 || op2 == 0x17 || op2 == 0x29 ||
                op2 == 0x2B || op2 == 0x7F || op2 == 0xD6 || op2 == 0xE7);
    }
    // AVX VEX 3-byte (C4)
    if (op == 0xC4) {
        uint8_t map = p[i + 1] & 0x1F;
        uint8_t pp = p[i + 2] & 3;
        uint8_t op2 = p[i + 3];
        if (map == 1) {
            if (op2 == 0x7E) return pp == 1;
            return (op2 == 0x11 || op2 == 0x13 || op2 == 0x17 || op2 == 0x29 ||
                    op2 == 0x2B || op2 == 0x7F || op2 == 0xD6 || op2 == 0xE7);
        }
        // 0F38 masked stores used by VIctory's AVX2 readback merge:
        // VMASKMOVPS/PD and VPMASKMOVD/Q. Their load counterparts have
        // different opcodes and must remain read faults.
        if (map == 2) {
            return op2 == 0x2E || op2 == 0x2F || op2 == 0x8E;
        }
        if (map == 3) {
            return (op2 == 0x14 || op2 == 0x15 || op2 == 0x16 || op2 == 0x17 || op2 == 0x19 || op2 == 0x1D || op2 == 0x39);
        }
        return 0;
    }
    // EVEX (62)
    if (op == 0x62) {
        uint8_t map = p[i + 1] & 0x07;
        uint8_t pp = p[i + 2] & 3;
        uint8_t op2 = p[i + 4];
        if (map == 1) {
            if (op2 == 0x7E) return pp == 1;
            return (op2 == 0x11 || op2 == 0x13 || op2 == 0x29 || op2 == 0x2B || op2 == 0x7F || op2 == 0xE7);
        }
        if (map == 3) {
            return (op2 == 0x14 || op2 == 0x15 || op2 == 0x16 || op2 == 0x17 ||
                    op2 == 0x19 || op2 == 0x39 || op2 == 0x3B);
        }
        return 0;
    }
    if (op == 0x88 || op == 0x89 || op == 0xC6 || op == 0xC7 || op == 0x86 || op == 0x87 ||
        op == 0xA2 || op == 0xA3 || op == 0xAA || op == 0xAB ||
        op == 0x00 || op == 0x01 || op == 0x08 || op == 0x09 ||
        op == 0x10 || op == 0x11 || op == 0x18 || op == 0x19 ||
        op == 0x20 || op == 0x21 || op == 0x28 || op == 0x29 ||
        op == 0x30 || op == 0x31) {
        return 1;
    }
    if (op == 0x8F && (((p[i + 1] >> 3) & 7) == 0)) return 1; // POP r/m64
    if ((op == 0x80 || op == 0x81 || op == 0x83) && (((p[i + 1] >> 3) & 7) != 7)) return 1;
    if ((op == 0xFE || op == 0xFF) && (((p[i + 1] >> 3) & 7) <= 1 || ((p[i + 1] >> 3) & 7) == 6)) return 1;
    if ((op == 0xF6 || op == 0xF7) && (((p[i + 1] >> 3) & 7) == 2 || ((p[i + 1] >> 3) & 7) == 3)) return 1;
    if (op == 0xC0 || op == 0xC1 || (op >= 0xD0 && op <= 0xD3)) return 1;
    if ((op == 0xA4 || op == 0xA5) && cr2 >= (uint64_t)uc->uc_mcontext.gregs[REG_RDI] &&
        cr2 < (uint64_t)uc->uc_mcontext.gregs[REG_RDI] + 64) return 1;
    if (op == 0x0F) {
        uint8_t op2 = p[i + 1];
        if (op2 == 0x01 && p[i + 2] == 0xFC) return 1; // AMD CLZERO: writes 64-byte line at [rax]/[eax]
        if (op2 == 0x7E) return has_66; // 66 0F 7E MOVD/MOVQ r/m, xmm
        if (op2 == 0xF7) return 1; // MASKMOVQ / MASKMOVDQU r/m at [rdi]
        if (op2 >= 0x90 && op2 <= 0x9F) return 1; // SETcc r/m8
        if (op2 == 0xBA && (((p[i + 2] >> 3) & 7) >= 5)) return 1; // BTS/BTR/BTC r/m, imm8
        if (op2 == 0x38 && p[i + 2] == 0xF1) return 1; // MOVBE m, r
        if (op2 == 0x3A) {
            uint8_t op3 = p[i + 2];
            if (op3 == 0x14 || op3 == 0x15 || op3 == 0x16 || op3 == 0x17) return 1; // PEXTR* / EXTRACTPS
        }
        if (op2 == 0x11 || op2 == 0x13 || op2 == 0x17 || op2 == 0x29 || op2 == 0x2B ||
            op2 == 0x7F || op2 == 0xD6 || op2 == 0xE7 || op2 == 0xB0 || op2 == 0xB1 ||
            op2 == 0xC0 || op2 == 0xC1 || op2 == 0xC3 || op2 == 0xAB || op2 == 0xB3 || op2 == 0xBB) return 1;
        if (op2 == 0xC7 && (p[i + 2] >> 6) != 3) {
            uint8_t reg = (p[i + 2] >> 3) & 7;
            if (reg == 1 || reg == 4 || reg == 5) return 1; // CMPXCHG8B/16B, XSAVEC, XSAVES
        }
        if (op2 == 0xAE && ((((p[i + 2] >> 3) & 7) == 0) || (((p[i + 2] >> 3) & 7) == 4) || (((p[i + 2] >> 3) & 7) == 6))) return 1;
    }
    return 0;
}

static void wrapped_segv_handler(int sig, siginfo_t *si, void *uctx) {
    ucontext_t *uc = (ucontext_t *)uctx;
    if (uc && si && (si->si_code == SEGV_MAPERR || si->si_code == SEGV_ACCERR) &&
        uc->uc_mcontext.gregs[REG_TRAPNO] == 0) {
        uc->uc_mcontext.gregs[REG_TRAPNO] = 14; // TRAP_x86_PAGEFLT
        uint64_t cr2 = (uint64_t)si->si_addr;
        uint64_t rip = (uint64_t)uc->uc_mcontext.gregs[REG_RIP];
        uc->uc_mcontext.gregs[REG_CR2] = cr2;
        uint64_t err = 0x4; // user
        if (si->si_code == SEGV_ACCERR) err |= 0x1; // present
        if (rip == cr2) err |= 0x10; // instr fetch
        else if (is_probable_write(uc, si)) err |= 0x2; // write
        uc->uc_mcontext.gregs[REG_ERR] = err;
    }
    if (real_segv_sa) real_segv_sa(sig, si, uctx);
    else if (real_segv_h) real_segv_h(sig);
}

int sigaction(int signum, const struct sigaction *act, struct sigaction *oldact) {
    if (!real_sigaction) real_sigaction = dlsym(RTLD_NEXT, "sigaction");
    if (signum == SIGSEGV && act) {
        struct sigaction mod = *act;
        if (act->sa_flags & SA_SIGINFO) {
            real_segv_sa = act->sa_sigaction;
            real_segv_h = NULL;
            mod.sa_sigaction = wrapped_segv_handler;
        } else if (act->sa_handler != SIG_DFL && act->sa_handler != SIG_IGN) {
            real_segv_h = act->sa_handler;
            real_segv_sa = NULL;
            mod.sa_flags |= SA_SIGINFO;
            mod.sa_sigaction = wrapped_segv_handler;
        }
        mod.sa_flags &= ~0x04000000;
        return real_sigaction(signum, &mod, oldact);
    }
    return real_sigaction(signum, act, oldact);
}
