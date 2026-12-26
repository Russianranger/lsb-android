/* Simulates a resume from sleep for one process: wall-clock time jumps ahead while the monotonic clock does not,
   which is what Linux does across suspend. The jump in seconds is read from $LSB_WAKE_FILE once per call. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
static long offset_(void){
    static const char *path; static int asked;
    if(!asked){path=getenv("LSB_WAKE_FILE");asked=1;}
    if(!path)return 0;
    int f=open(path,O_RDONLY|O_CLOEXEC); if(f<0)return 0;
    char b[32]; long n=read(f,b,31); close(f); if(n<=0)return 0; b[n]=0; return atol(b);
}
/* callers read errno around the clock, so leave it alone */
static long offset(void){int e=errno;long v=offset_();errno=e;return v;}
int clock_gettime(clockid_t id, struct timespec *t){
    int r=syscall(SYS_clock_gettime,id,t);
    if(!r&&(id==CLOCK_REALTIME||id==CLOCK_REALTIME_COARSE))t->tv_sec+=offset();
    return r;
}
int gettimeofday(struct timeval *t, void *z){(void)z; struct timespec s; clock_gettime(CLOCK_REALTIME,&s); t->tv_sec=s.tv_sec; t->tv_usec=s.tv_nsec/1000; return 0;}
time_t time(time_t *p){struct timespec s; clock_gettime(CLOCK_REALTIME,&s); if(p)*p=s.tv_sec; return s.tv_sec;}
