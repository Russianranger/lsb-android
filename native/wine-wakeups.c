/* Keeps a lost wake-up from stopping a thread for good in the FEX runtime.
 *
 * Wine gives every thread one wake-up flag. Its locks and condition variables put the
 * thread in a queue and then wait for that flag (NtWaitForAlertByThreadId). In a 32-bit
 * process under FEX two sets of locks share it: those of the Windows program, and those
 * inside FEX. A program's thread queues itself. Before its wait begins, FEX may have to
 * wait for one of its own locks on the same thread, and then takes a wake-up that was
 * meant for the program. The thread is out of the queue by then, so no later wake-up
 * reaches it either. A game thread that sleeps like this stops the picture for good.
 *
 * So these waits have an end here. After a quiet while the thread gets a wake-up from
 * this library and looks again. Windows allows such an early return from each of them,
 * and Wine's own callers check again too.
 *
 * Loaded before Wine's ntdll.so. Every other call goes to the kernel unchanged.
 * It is linked without the compiler's own library, so it exchanges nothing atomically:
 * on some machines the compiler calls a helper for that. */
struct timespec { long sec, ns; };
struct place { const char *file; void *base; const char *symbol; void *address; };
extern int dladdr(const void *, struct place *);
extern int *__errno_location(void);

#define FIRST_LOOK 50000000L /* 0.05 s: longer than a frame, too short to stop a game */
#define NEXT_LOOK 1L         /* 1 s, for a thread that has nothing to do */
#define NO_VALUE 11          /* EAGAIN: the flag was already set */
#define INTERRUPTED 4        /* EINTR */
#define TIME_OVER 110        /* ETIMEDOUT */

static long futex_wait(int *flag, const struct timespec *limit) {
#if defined(__aarch64__)
    register long number __asm__("x8") = 98, a __asm__("x0") = (long)flag, b __asm__("x1") = 128,
        c __asm__("x2") = 0, d __asm__("x3") = (long)limit, e __asm__("x4") = 0, f __asm__("x5") = 0;
    __asm__ volatile("svc #0" : "+r"(a) : "r"(number), "r"(b), "r"(c), "r"(d), "r"(e), "r"(f) : "memory", "cc");
    return a;
#else /* The same code on the build machine, for tests/native/wine-wakeups.c. */
    long a;
    register const struct timespec *d __asm__("r10") = limit;
    register long e __asm__("r8") = 0, f __asm__("r9") = 0;
    __asm__ volatile("syscall" : "=a"(a) : "a"(202L), "D"(flag), "S"(128L), "d"(0L), "r"(d), "r"(e), "r"(f)
                     : "rcx", "r11", "memory");
    return a;
#endif
}
__attribute__((used, visibility("hidden"))) long wakeups_result(long result) {
    if (result < 0 && result >= -4095) { *__errno_location() = (int)-result; return -1; }
    return result;
}
/* Only Wine's own wait may be ended here: other libraries use the same kernel call. */
static int from_wine(void *caller) {
    static void *known[2][4];
    for (int wine = 0; wine < 2; wine++)
        for (int i = 0; i < 4; i++)
            if (__atomic_load_n(&known[wine][i], __ATOMIC_RELAXED) == caller) return wine;
    static const char expected[] = "ntdll.so";
    struct place at;
    int wine = 0;
    if (dladdr(caller, &at) && at.file) {
        const char *name = at.file;
        for (const char *c = at.file; *c; c++) if (*c == '/') name = c + 1;
        unsigned i = 0;
        while (i < sizeof(expected) && name[i] == expected[i]) i++;
        wine = i == sizeof(expected);
    }
    /* Two threads may both write here. Then one of them looks the caller up again later. */
    for (int i = 0; i < 4; i++)
        if (!__atomic_load_n(&known[wine][i], __ATOMIC_RELAXED)) { __atomic_store_n(&known[wine][i], caller, __ATOMIC_RELAXED); break; }
    return wine;
}
/* The arguments of syscall(): number, address, operation, value, time limit. */
__attribute__((used, visibility("hidden")))
long wakeups_wait(long number, int *flag, long operation, long value, const struct timespec *limit) {
    static __thread int looked; /* This thread already had one early look, and nobody has woken it since. */
    (void)number; (void)operation; (void)value;
    if (!from_wine(__builtin_return_address(0))) return wakeups_result(futex_wait(flag, limit));
    struct timespec quiet = {looked ? NEXT_LOOK : 0, looked ? 0 : FIRST_LOOK};
    /* A wait with its own limit gets one early look. Then it keeps its limit, because
     * programs also use it as a clock. */
    if (limit && (looked || limit->sec < 0 || (!limit->sec && limit->ns <= FIRST_LOOK))) {
        long result = futex_wait(flag, limit);
        if (result != -INTERRUPTED) looked = 0;
        return wakeups_result(result);
    }
    long result = futex_wait(flag, &quiet);
    if (result == -TIME_OVER) {
        looked = 1;
        __atomic_store_n(flag, 1, __ATOMIC_SEQ_CST);
        return 0;
    }
    if (result != -INTERRUPTED) looked = 0;
    return wakeups_result(result);
}
#if defined(__aarch64__)
/* As in glibc, no stack is used for any other call. */
__asm__(
    ".text\n.globl syscall\n.type syscall, %function\n.balign 16\n"
    "syscall:\n"
    "    cmp w0, #98\n    b.ne 2f\n"
    "    cmp w2, #128\n    b.ne 2f\n"
    "    cbz w3, wakeups_wait\n"
    "2:  uxtw x8, w0\n"
    "    mov x0, x1\n    mov x1, x2\n    mov x2, x3\n    mov x3, x4\n    mov x4, x5\n    mov x5, x6\n    mov x6, x7\n"
    "    svc #0\n"
    "    cmn x0, #4095\n"
    "    b.cs 1f\n"
    "    ret\n"
    "1:  b wakeups_result\n"
    ".size syscall, .-syscall\n");
#else
__asm__(
    ".text\n.globl syscall\n.type syscall, @function\n.balign 16\n"
    "syscall:\n"
    "    cmpl $202, %edi\n    jne 2f\n"
    "    cmpl $128, %edx\n    jne 2f\n"
    "    testl %ecx, %ecx\n    je wakeups_wait\n"
    "2:  movq %rdi, %rax\n"
    "    movq %rsi, %rdi\n    movq %rdx, %rsi\n    movq %rcx, %rdx\n    movq %r8, %r10\n    movq %r9, %r8\n    movq 8(%rsp), %r9\n"
    "    syscall\n"
    "    cmpq $-4095, %rax\n    jae 1f\n"
    "    ret\n"
    "1:  movq %rax, %rdi\n    jmp wakeups_result\n"
    ".size syscall, .-syscall\n");
#endif
