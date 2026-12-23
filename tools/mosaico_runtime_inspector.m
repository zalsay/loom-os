// Read-only helper. No capture, input, permission request, network or device IO.
// Build explicitly with Apple's clang; freeze source AND binary in live approval.
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>
#include <libproc.h>
#include <sys/sysctl.h>

static int number(const char *s) {
    char *end = NULL;
    long n = strtol(s, &end, 10);
    return end && !*end && n > 1 && n <= INT_MAX ? (int)n : -1;
}
static NSDictionary *processInfo(int pid, BOOL includeArgs) {
    struct proc_bsdinfo b = {0};
    char executable[PROC_PIDPATHINFO_MAXSIZE] = {0};
    if (proc_pidinfo(pid, PROC_PIDTBSDINFO, 0, &b, sizeof(b)) != sizeof(b) ||
        proc_pidpath(pid, executable, sizeof(executable)) <= 0 || b.pbi_pid != pid) return nil;
    NSMutableDictionary *result = [@{@"pid":@(pid), @"ppid":@(b.pbi_ppid),
        @"start_sec":@(b.pbi_start_tvsec), @"start_usec":@(b.pbi_start_tvusec),
        @"path":@(executable)} mutableCopy];
    if (includeArgs) {
        int mib[] = {CTL_KERN, KERN_PROCARGS2, pid};
        size_t length = 256 * 1024;
        NSMutableData *data = [NSMutableData dataWithLength:length];
        if (sysctl(mib, 3, data.mutableBytes, &length, NULL, 0) != 0 || length < sizeof(int)) return nil;
        const char *p = data.bytes, *end = p + length;
        int argc = 0; memcpy(&argc, p, sizeof(argc)); p += sizeof(argc);
        if (argc < 1 || argc > 32) return nil;
        size_t n = strnlen(p, end - p); if (p + n >= end) return nil;
        p += n + 1; while (p < end && !*p) p++;
        NSMutableArray *args = [NSMutableArray array];
        for (int i = 0; i < argc; i++) {
            n = strnlen(p, end - p); if (p + n >= end) return nil;
            NSString *arg = [[NSString alloc] initWithBytes:p length:n encoding:NSUTF8StringEncoding];
            if (!arg) return nil;
            [args addObject:arg]; p += n + 1;
        }
        result[@"argv"] = args;
    }
    return result;
}
int main(int argc, const char **argv) {
    @autoreleasepool {
        if (argc != 5) return 2;
        int a = number(argv[1]), b = number(argv[2]), c = number(argv[3]), d = number(argv[4]);
        if (a < 0 || b < 0 || c < 0 || d < 0 || a == b || c == d) return 2;
        NSArray *all = CFBridgingRelease(CGWindowListCopyWindowInfo(kCGWindowListOptionAll | kCGWindowListExcludeDesktopElements, kCGNullWindowID));
        NSMutableArray *windows = [NSMutableArray array], *processes = [NSMutableArray array];
        for (NSDictionary *w in all) {
            int wid = [w[(id)kCGWindowNumber] intValue];
            if (wid != a && wid != b) continue;
            [windows addObject:w];
            NSDictionary *p = processInfo([w[(id)kCGWindowOwnerPID] intValue], NO);
            if (!p) return 3; [processes addObject:p];
        }
        // Never collect arguments for arbitrary processes: only screencapture.
        for (NSNumber *pid in @[@(c), @(d)]) {
            NSDictionary *p = processInfo(pid.intValue, NO);
            if (![p[@"path"] isEqualToString:@"/usr/sbin/screencapture"]) return 3;
            p = processInfo(pid.intValue, YES); if (!p) return 3; [processes addObject:p];
        }
        NSData *json = [NSJSONSerialization dataWithJSONObject:@{@"allowed":@(CGPreflightScreenCaptureAccess()),
            @"windows":windows, @"processes":processes} options:0 error:nil];
        if (!json || json.length > 65536) return 4;
        if (fwrite(json.bytes, 1, json.length, stdout) != json.length) return 5;
        return 0;
    }
}
