// Independent, host-only integer simulator for parameter search. Not synthesized.
// Inputs are *already measured* (signed Q11). No access to reference pixels.
#include <cstdint>
#include <cmath>
#include <vector>
#include <algorithm>
#include <cstdlib>
using namespace std;
using i64=int64_t;
constexpr int N=16384, S=128, D=2048;
using vec=vector<int>;
static inline int divpow(i64 v,int s,int nearest){
    return (int)((v+(nearest?(1LL<<(s-1)):0))>>s);
}
static inline int clampx(int x, int peak){return min(max(x,0),peak);}
static inline void fwht(vec& a){
    for(int s=1;s<N;s*=2)
        for(int j=0;j<N;j+=2*s)
            for(int i=j;i<j+s;i++){
                int u=a[i],v=a[i+s];
                a[i]=u+v; a[i+s]=u-v;
            }
}
static inline int project(int x,int n){
    int a=min(D,((abs(x)*D)+(n>>1))/n);return x<0?-a:a;
}
#ifdef _WIN32
#define ENTRY extern "C" __declspec(dllexport)
#else
#define ENTRY extern "C"
#endif
ENTRY void solve(const int* packed,const int* mask,const int* beta,const int* pars,int* out,int64_t* stats){
    const int K=pars[0], L=pars[1], lam0=pars[2], lam1=pars[3], cut=pars[4];
    const int warm=pars[5], mode=pars[6], extra=pars[7], debias=pars[8], box=pars[9];
    const int scale=1<<extra, peak=D*scale, restart=pars[10], mix=pars[11];
    const int rW=mode&1,rTV=mode&2,rM=mode&4;
    vec y(N),u(N),f(N),x(N),z(N),a(N),p(N),q(N);
    int j=0;
    for(int i=0;i<N;i++) if(mask[i]) y[i]=packed[j++]*scale;
    a=y;fwht(a);
    for(int i=0;i<N;i++) x[i]=z[i]=divpow(a[i],7,rW);
    int maxv=0,maxu=0,minu=0,maxg=0;
    i64 outside=0,over=0;
    auto dc=[&](){
        a=z;fwht(a);
        for(int i=0;i<N;i++) a[i]=mask[i]?divpow(a[i],7,rW)-y[i]:0;
        fwht(a);
        for(int i=0;i<N;i++) f[i]=z[i]-divpow(a[i],7,rW);
    };
    for(int k=0;k<K;k++){
        dc();
        const int lam=(k<cut?lam0:lam1)*scale;
        if(!warm){fill(p.begin(),p.end(),0);fill(q.begin(),q.end(),0);}
        for(int t=0;t<=L;t++){
            for(int i=0;i<N;i++){
                int div=p[i]+q[i]-(i>=S?p[i-S]:0)-(i%S?q[i-1]:0);
                u[i]=f[i]+divpow(div*lam,11,rTV);
                maxu=max(maxu,u[i]);minu=min(minu,u[i]);
                if(box==2) u[i]=clampx(u[i],peak);
            }
            if(t==L)break;
            for(int i=0;i<N;i++){
                int gx=i<N-S?u[i+S]-u[i]:0,gy=i%S<S-1?u[i+1]-u[i]:0;
                int vx=p[i]+(gx*256)/lam,vy=q[i]+(gy*256)/lam;
                maxg=max(maxg,max(abs(gx),abs(gy)));
                maxv=max(maxv,max(abs(vx),abs(vy)));
                over+=(int)(vx>32767||vy>32767||vx< -32768||vy< -32768);
                i64 a=i64(vx)*vx+i64(vy)*vy;
                if(a>i64(D)*D){
                    int n=int(sqrt(double(a)));
                    if(i64(n)*n>a)--n;
                    if(i64(n+1)*(n+1)<=a)++n;
                    vx=project(vx,n);vy=project(vy,n);outside++;
                }
                p[i]=vx;q[i]=vy;
            }
        }
        const int b=beta[restart?k%restart:k];
        for(int i=0;i<N;i++){
            int w=box?clampx(u[i],peak):u[i];
            z[i]=w+divpow(i64(w-x[i])*b,15,rM);x[i]=w;
        }
    }
    if(debias){
        for(int t=0;t<debias;t++){
            z=x;dc();
            for(int i=0;i<N;i++){
                int w=x[i]+divpow((f[i]-x[i])*mix,3,1);
                x[i]=t+1<debias?clampx(w,peak):w;
            }
        }
    }
    for(int i=0;i<N;i++)out[i]=clampx(extra?divpow(x[i],extra,1):x[i],D);
    stats[0]=maxv;stats[1]=maxu;stats[2]=minu;stats[3]=maxg;stats[4]=outside;stats[5]=over;
}
