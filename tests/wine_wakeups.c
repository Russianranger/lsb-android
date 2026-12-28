/* Checks native/wine-wakeups.c without Wine. Built twice: once as a stand-in for Wine's ntdll.so with
 * a copy of its wait, and once as the program, which also makes the same kernel call itself. */
#define _GNU_SOURCE
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
enum { ALERTED = 1, TIME_OVER = 2 };
#ifdef STAND_IN
int wait_for_alert(atomic_int *flag, double seconds) {
    struct timespec end, now, left;
    clock_gettime(CLOCK_MONOTONIC, &end);
    double until = end.tv_sec + end.tv_nsec / 1e9 + seconds;
    while (!atomic_exchange(flag, 0)) {
        long result;
        if (seconds >= 0) {
            clock_gettime(CLOCK_MONOTONIC, &now);
            double rest = until - (now.tv_sec + now.tv_nsec / 1e9);
            if (rest < 0) rest = 0;
            left.tv_sec = (time_t)rest; left.tv_nsec = (long)((rest - (double)left.tv_sec) * 1e9);
            result = syscall(SYS_futex, flag, 128, 0, &left, 0, 0);
        } else result = syscall(SYS_futex, flag, 128, 0, NULL, 0, 0);
        if (result == -1 && errno == ETIMEDOUT) return TIME_OVER;
    }
    return ALERTED;
}
void alert(atomic_int *flag) { if (!atomic_exchange(flag, 1)) syscall(SYS_futex, flag, 129, 1, NULL, 0, 0); }
#else
extern int wait_for_alert(atomic_int *, double);
extern void alert(atomic_int *);
static int failures;
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec / 1e9; }
static void check(int ok, const char *what, double value) {
    printf("%s %s (%.3f)\n", ok ? "ok  " : "FAIL", what, value);
    failures += !ok;
}
/* The upper bounds leave room for a busy build machine. The lower ones are exact. */
static void expect(atomic_int *flag, double limit, int result, double least, double most, const char *what) {
    double t = now(); int got = wait_for_alert(flag, limit); t = now() - t;
    check(got == result && t >= least && t < most, what, t);
    check(atomic_load(flag) == 0, "  and left no wake-up behind", atomic_load(flag));
}
struct later { atomic_int *flag; double after; };
static void *later(void *p) { struct later *l = p; usleep((useconds_t)(l->after * 1e6)); alert(l->flag); return NULL; }
static void *other_library(void *p) {
    atomic_int *flag = p;
    while (!atomic_load(flag)) syscall(SYS_futex, flag, 128, 0, NULL, 0, 0);
    return NULL;
}
static void *fresh_thread(void *p) { expect(p, -1, ALERTED, .049, .8, "a new thread starts with its own early look"); return NULL; }
int main(void) {
    atomic_int flag = 0;
    pthread_t thread;
    expect(&flag, -1, ALERTED, .049, .8, "a wait without a limit ends early once");
    expect(&flag, -1, ALERTED, .999, 1.8, "and then once a second");
    expect(&flag, -1, ALERTED, .999, 1.8, "and again");
    atomic_store(&flag, 1);
    expect(&flag, -1, ALERTED, 0, .04, "a wake-up that is already there is taken at once");
    struct later wake = {&flag, .2};
    pthread_create(&thread, NULL, later, &wake);
    expect(&flag, -1, ALERTED, .199, .8, "a real wake-up ends a long wait");
    pthread_join(thread, NULL);
    expect(&flag, -1, ALERTED, .049, .8, "after it the next early look is soon again");
    pthread_create(&thread, NULL, fresh_thread, &flag);
    pthread_join(thread, NULL);
    pthread_create(&thread, NULL, later, &(struct later){&flag, .01});
    expect(&flag, 5, ALERTED, .009, .048, "a real wake-up ends a wait with a limit");
    pthread_join(thread, NULL);
    expect(&flag, .3, ALERTED, .049, .28, "a wait with a limit gets one early look");
    expect(&flag, .3, TIME_OVER, .299, .8, "and then keeps its limit");
    expect(&flag, .3, ALERTED, .049, .28, "the next one gets its look again");
    expect(&flag, .3, TIME_OVER, .299, .8, "and keeps its limit too");
    expect(&flag, .02, TIME_OVER, .0199, .049, "a short limit stays as it is");
    /* Nobody else's wait may end, and nobody else's number may change. */
    atomic_int theirs = 0;
    pthread_create(&thread, NULL, other_library, &theirs);
    usleep(1300000);
    check(atomic_load(&theirs) == 0 && pthread_tryjoin_np(thread, NULL) == EBUSY, "the same call from elsewhere sleeps on", atomic_load(&theirs));
    atomic_store(&theirs, 1); syscall(SYS_futex, &theirs, 129, 1, NULL, 0, 0); pthread_join(thread, NULL);
    /* All other calls: arguments, results and errors as before. */
    check(syscall(SYS_getpid) == getpid(), "other calls return their result", 0);
    errno = 0; check(syscall(SYS_close, -1) == -1 && errno == EBADF, "other calls report their error", errno);
    errno = 0; check(syscall(SYS_futex, &theirs, 128, 7, NULL, 0, 0) == -1 && errno == EAGAIN, "another value is passed on", errno);
    char name[] = "/tmp/wine-wakeups-XXXXXX"; int file = mkstemp(name); long page = sysconf(_SC_PAGESIZE);
    if (file < 0 || ftruncate(file, 2 * page) || pwrite(file, "second page", 12, page) != 12) return 2;
    unlink(name);
    char *map = (char *)syscall(SYS_mmap, NULL, page, PROT_READ, MAP_PRIVATE, file, page);
    check(map != MAP_FAILED && !strcmp(map, "second page"), "a call with six arguments", 0);
    long child = syscall(SYS_clone, SIGCHLD, 0, 0, 0, 0);
    if (!child) _exit(7);
    int status = 0; waitpid((pid_t)child, &status, 0);
    check(child > 0 && WIFEXITED(status) && WEXITSTATUS(status) == 7, "a call that returns twice", status);
    puts(failures ? "WAKEUPS FAIL" : "WAKEUPS PASS");
    return failures != 0;
}
#endif
