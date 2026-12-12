#import <Foundation/Foundation.h>

/// Starts the embedded Python interpreter on a background thread and runs
/// app/ios_main.py from the app bundle. Call once.
@interface PythonRunner : NSObject
+ (void)startWithHome:(NSString *)home docs:(NSString *)docs;
@end
