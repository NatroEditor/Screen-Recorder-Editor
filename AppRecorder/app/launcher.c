/* App Recorder source bootstrap launcher. Opens the visible setup console. */
typedef unsigned short WCHAR;
typedef unsigned long DWORD;
typedef void *HANDLE;
typedef const WCHAR *LPCWSTR;
__declspec(dllimport) DWORD __stdcall GetModuleFileNameW(HANDLE,WCHAR*,DWORD);
__declspec(dllimport) unsigned int __stdcall GetSystemDirectoryW(WCHAR*,unsigned int);
__declspec(dllimport) void __stdcall ExitProcess(unsigned int);
__declspec(dllimport) HANDLE __stdcall ShellExecuteW(HANDLE,LPCWSTR,LPCWSTR,LPCWSTR,LPCWSTR,int);
__declspec(dllimport) int __stdcall MessageBoxW(HANDLE,LPCWSTR,LPCWSTR,unsigned int);
static WCHAR app[32768], cmd[32768];
static void fail(void) { MessageBoxW(0,L"Could not start App Recorder. Extract the entire ZIP and keep the app folder next to START.exe.",L"App Recorder",0x10); ExitProcess(1); }
void start(void) {
    DWORD n=GetModuleFileNameW(0,app,32768);
    if (!n || n>=32760) fail();
    while (n && app[n-1]!='\\' && app[n-1]!='/') --n;
    if (!n) fail();
    app[n++]='a';app[n++]='p';app[n++]='p';app[n]=0;
    unsigned int s=GetSystemDirectoryW(cmd,32768);
    if (!s || s>=32758) fail();
    const WCHAR *tail=L"\\cmd.exe";
    while (*tail) cmd[s++]=*tail++;
    cmd[s]=0;
    HANDLE result=ShellExecuteW(0,L"open",cmd,L"/d /c setup.bat",app,1);
    if ((unsigned long long)result<=32) fail();
    ExitProcess(0);
}
