#import "PythonRunner.h"
#include <Python/Python.h>

static NSString *gHome;
static NSString *gDocs;

static void BBWriteError(NSString *text) {
    NSString *state = [gHome stringByAppendingPathComponent:@"state"];
    [[NSFileManager defaultManager] createDirectoryAtPath:state withIntermediateDirectories:YES attributes:nil error:nil];
    [text writeToFile:[state stringByAppendingPathComponent:@"error.txt"] atomically:YES
             encoding:NSUTF8StringEncoding error:nil];
    NSLog(@"[BangBang] %@", text);
}

static BOOL BBCheck(PyStatus status, NSString *step, PyConfig *config) {
    if (PyStatus_Exception(status)) {
        BBWriteError([NSString stringWithFormat:@"Python lỗi ở bước %@: %s", step,
                      status.err_msg ? status.err_msg : "?"]);
        if (config) PyConfig_Clear(config);
        return NO;
    }
    return YES;
}

@implementation PythonRunner

+ (void)startWithHome:(NSString *)home docs:(NSString *)docs {
    gHome = [home copy];
    gDocs = [docs copy];
    NSThread *thread = [[NSThread alloc] initWithTarget:self selector:@selector(run) object:nil];
    thread.name = @"python";
    thread.stackSize = 16 * 1024 * 1024; // Python needs a deep stack
    thread.qualityOfService = NSQualityOfServiceUserInitiated;
    [thread start];
}

+ (void)run {
    @autoreleasepool {
        NSString *resources = [[NSBundle mainBundle] resourcePath];
        NSString *pythonHome = [resources stringByAppendingPathComponent:@"python"];
        NSString *appPath = [resources stringByAppendingPathComponent:@"app"];
        NSString *script = [appPath stringByAppendingPathComponent:@"ios_main.py"];

        setenv("BB_BUNDLE", resources.UTF8String, 1);
        setenv("BB_HOME", gHome.UTF8String, 1);
        setenv("BB_DOCS", gDocs.UTF8String, 1);
        setenv("NO_COLOR", "1", 1);
        setenv("PYTHON_COLORS", "0", 1);

        PyPreConfig preconfig;
        PyConfig config;
        PyPreConfig_InitIsolatedConfig(&preconfig);
        PyConfig_InitIsolatedConfig(&config);
        preconfig.utf8_mode = 1;
        config.buffered_stdio = 0;
        config.write_bytecode = 0;
        config.install_signal_handlers = 0;

        if (!BBCheck(Py_PreInitialize(&preconfig), @"PreInitialize", &config)) return;

        wchar_t *wide = Py_DecodeLocale(pythonHome.UTF8String, NULL);
        PyStatus status = PyConfig_SetString(&config, &config.home, wide);
        PyMem_RawFree(wide);
        if (!BBCheck(status, @"home", &config)) return;

        wide = Py_DecodeLocale(script.UTF8String, NULL);
        status = PyConfig_SetString(&config, &config.run_filename, wide);
        PyMem_RawFree(wide);
        if (!BBCheck(status, @"run_filename", &config)) return;

        if (!BBCheck(PyConfig_Read(&config), @"Read", &config)) return;

        char *argv[] = {"BangBang"};
        if (!BBCheck(PyConfig_SetBytesArgv(&config, 1, argv), @"argv", &config)) return;

        wide = Py_DecodeLocale(appPath.UTF8String, NULL);
        status = PyWideStringList_Insert(&config.module_search_paths, 0, wide);
        PyMem_RawFree(wide);
        if (!BBCheck(status, @"sys.path", &config)) return;

        status = Py_InitializeFromConfig(&config);
        PyConfig_Clear(&config);
        if (!BBCheck(status, @"Initialize", NULL)) return;

        chdir(appPath.UTF8String);
        int code = Py_RunMain();
        NSString *errorFile = [[gHome stringByAppendingPathComponent:@"state"] stringByAppendingPathComponent:@"error.txt"];
        if (![[NSFileManager defaultManager] fileExistsAtPath:errorFile]) {
            BBWriteError([NSString stringWithFormat:@"Server Python đã dừng (mã %d). Xem log trong app Tệp → BangBang → logs.", code]);
        }
    }
}

@end
