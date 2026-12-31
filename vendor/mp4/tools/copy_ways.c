// Ways to copy a file on Linux, to find out where the time goes. Written for the measurements in docs/mp4.md; the
// tool itself does not use it.
//
//   gcc -O2 -pthread -o copy_ways copy_ways.c
//   copy_ways WAY THREADS PIECE_KB IN OUT [SPACE]     SPACE: 1 reserve the space first, 2 set the size first
//
//  0 pread and pwrite                  1 copy_file_range             2 pwrite from a mapped input
//  3 sendfile (one thread)             5 pread into a mapped output  6 pwrite with O_DIRECT
//  7 pwrite with RWF_DONTCACHE         8 sync_file_range after each piece
//  9 only writing                     10 way 0 with a lock around the write     11 only reading
// 12, 14 posix_fadvise(WILLNEED) on the place in the output before way 0
// 13 reading the place in the output first, all threads through one open file
// 15 the same, each thread with an open file of its own: what bbmp4 does      16 and with POSIX_FADV_SEQUENTIAL
//
// The variable SLAB sets how many KB a thread takes at a time.
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>
#include <errno.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/sendfile.h>
#include <sys/time.h>
#include <sys/resource.h>
#include <stdatomic.h>
#include <sys/uio.h>
static int in,out,mode,T; static size_t piece; static off_t so,dn; static size_t N; static _Atomic size_t nxt; static pthread_mutex_t mu=PTHREAD_MUTEX_INITIALIZER;static char*map,*omap; static size_t slab=32<<20;
static double now(){struct timespec t;clock_gettime(CLOCK_MONOTONIC,&t);return t.tv_sec+t.tv_nsec*1e-9;}
static void ck(ssize_t r,const char*w){if(r<0){perror(w);exit(1);}}
static char*oname;static void*work(void*a){char*b=NULL;int hf=-1; if(mode>=15){hf=open(oname,O_RDONLY);ck(hf,"hf");if(mode==16)posix_fadvise(hf,0,0,POSIX_FADV_SEQUENTIAL);} if(mode==0||mode>=4) b=aligned_alloc(4096,piece);
 for(;;){size_t s=atomic_fetch_add(&nxt,slab); if(s>=N)break; size_t e=s+slab<N?s+slab:N;
  while(s<e){size_t n=e-s<piece?e-s:piece; ssize_t r=0;
   if(mode==0){r=pread(in,b,n,so+s);ck(r,"pread"); size_t d=0; while(d<r){ssize_t w=pwrite(out,b+d,r-d,dn+s+d);ck(w,"pwrite");d+=w;}}
   if(mode==1){loff_t x=so+s,y=dn+s;r=copy_file_range(in,&x,out,&y,n,0);ck(r,"cfr");}
   if(mode==2){r=pwrite(out,map+so+s,n,dn+s);ck(r,"pwrite map");}
   if(mode==3){off_t x=so+s;r=sendfile(out,in,&x,n);ck(r,"sendfile");}
   if(mode==5){size_t d=0;while(d<n){r=pread(in,omap+dn+s+d,n-d,so+s+d);ck(r,"pread omap");d+=r;}r=n;}
   if(mode==6){r=pread(in,b,n,so+s);ck(r,"pread");size_t a=(r+4095)&~4095UL;ssize_t w=pwrite(out,b,a,dn+s);ck(w,"dio");}
   if(mode==7){r=pread(in,b,n,so+s);ck(r,"pread");struct iovec v={b,r};ssize_t w=pwritev2(out,&v,1,dn+s,0x80);ck(w,"dontcache");}
   if(mode==8){r=pread(in,b,n,so+s);ck(r,"pread");ssize_t w=pwrite(out,b,r,dn+s);ck(w,"pwrite");sync_file_range(out,dn+s,r,2);}
   if(mode==9){r=pwrite(out,b,n,dn+s);ck(r,"floor");}
   if(mode==10){r=pread(in,b,n,so+s);ck(r,"pread");pthread_mutex_lock(&mu);ssize_t w=pwrite(out,b,r,dn+s);pthread_mutex_unlock(&mu);ck(w,"pwrite");}
   if(mode==12){posix_fadvise(out,dn+s,n,POSIX_FADV_WILLNEED);r=pread(in,b,n,so+s);ck(r,"pread");ssize_t w=pwrite(out,b,r,dn+s);ck(w,"pwrite");}
   if(mode==13){r=pread(out,b,n,dn+s);r=pread(in,b,n,so+s);ck(r,"pread");ssize_t w=pwrite(out,b,r,dn+s);ck(w,"pwrite");}
   if(mode==14){r=pread(in,b,n,so+s);ck(r,"pread");posix_fadvise(out,dn+s,n,POSIX_FADV_WILLNEED);ssize_t w=pwrite(out,b,r,dn+s);ck(w,"pwrite");}
   if(mode==15||mode==16){r=pread(hf,b,n,dn+s);ck(r,"hole");r=pread(in,b,n,so+s);ck(r,"pread");ssize_t w=pwrite(out,b,r,dn+s);ck(w,"pwrite");}
   if(mode==11){r=pread(in,b,n,so+s);ck(r,"read only");}
   s+=r;}}
 return 0;}
int main(int c,char**v){mode=atoi(v[1]);oname=v[5];T=atoi(v[2]);piece=atol(v[3])*1024;in=open(v[4],O_RDONLY);int pre=c>6?atoi(v[6]):0;so=c>7?atol(v[7]):0;dn=c>8?atol(v[8]):0;
 struct stat st;fstat(in,&st);N=st.st_size-so; if(getenv("SLAB"))slab=atol(getenv("SLAB"))*1024; if(piece>slab)slab=piece;
 double t0=now(); out=open(v[5],O_RDWR|O_CREAT|O_TRUNC|(mode==6?O_DIRECT:0),0644);ck(out,"open");
 if(pre==1)ck(fallocate(out,0,0,N+dn),"fallocate"); if(pre==2)ck(ftruncate(out,N+dn),"trunc");
 if(mode==2){map=mmap(0,st.st_size,PROT_READ,MAP_SHARED,in,0);if(map==MAP_FAILED)ck(-1,"mmap");}
 if(mode==5){omap=mmap(0,N+dn,PROT_READ|PROT_WRITE,MAP_SHARED,out,0);if(omap==MAP_FAILED)ck(-1,"omap");}
 if(mode==3&&T==1)lseek(out,dn,0);
 pthread_t t[64];for(int i=1;i<T;i++)pthread_create(t+i,0,work,0);work(0);for(int i=1;i<T;i++)pthread_join(t[i],0);
 if(mode==6)ck(ftruncate(out,N+dn),"trim"); if(getenv("FL"))fsync(out);
 close(out);double t1=now();struct rusage u;getrusage(RUSAGE_SELF,&u);
 printf("mode %d T %d piece %zuK pre %d: wall %.3f user %.3f sys %.3f\n",mode,T,piece/1024,pre,t1-t0,u.ru_utime.tv_sec+u.ru_utime.tv_usec*1e-6,u.ru_stime.tv_sec+u.ru_stime.tv_usec*1e-6);return 0;}
